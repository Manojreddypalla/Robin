# ============================================================
# nodes.py — Robin 2.0  (Performance-optimised)
# ============================================================

import logging
import asyncio
import re

from langchain_ollama import ChatOllama
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, AIMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser, StrOutputParser

from database import get_repo_vault, get_embeddings
from memory_engine import search_memory, add_to_memory
from prompts import get_combined_prompt
from config import (
    GEMINI_KEYS, GEMINI_MODEL, RobinState, OLLAMA_BASE_URL,
    ROUTER_MODEL, REWRITE_MODEL, LOCAL_ORACLE_MODEL,
)
from mcp_bridge import call_mcp_agent
from book_search import book_search  # noqa: F401

logging.getLogger("httpx").setLevel(logging.WARNING)

# ============================================================
# MEMORY SAVE QUEUE
# ============================================================
import threading
import queue
import os

_memory_queue = queue.Queue(maxsize=100)
_memory_thread = None
_memory_stop_event = threading.Event()

DISABLE_MEMORY_SAVES = os.getenv("DISABLE_MEMORY_SAVES", "false").lower() == "true"

def _memory_worker():
    """Background thread to save memories without blocking LLM."""
    while not _memory_stop_event.is_set():
        try:
            user_msg, ai_msg = _memory_queue.get(timeout=1)
            if not DISABLE_MEMORY_SAVES:
                try:
                    add_to_memory(user_msg, ai_msg)
                except Exception:
                    pass
        except queue.Empty:
            continue

def queue_memory_save(user_input: str, ai_response: str):
    """Queue conversation for memory saving (non-blocking)."""
    global _memory_thread

    if DISABLE_MEMORY_SAVES:
        return

    if _memory_thread is None or not _memory_thread.is_alive():
        _memory_stop_event.clear()
        _memory_thread = threading.Thread(target=_memory_worker, daemon=True)
        _memory_thread.start()

    try:
        _memory_queue.put_nowait((user_input, ai_response))
    except queue.Full:
        try:
            _memory_queue.get_nowait()
            _memory_queue.put_nowait((user_input, ai_response))
        except Exception:
            pass


# ============================================================
# MODELS
# ============================================================

router_llm = ChatOllama(
    model=ROUTER_MODEL, temperature=0, num_predict=128,
    base_url=OLLAMA_BASE_URL,
)
rewrite_llm = ChatOllama(
    model=REWRITE_MODEL, temperature=0, num_predict=256,
    base_url=OLLAMA_BASE_URL,
)
local_oracle_llm = ChatOllama(
    # FIX 4: reduced num_predict from 2048 → 1024 to cut worst-case local latency
    model=LOCAL_ORACLE_MODEL, temperature=0.3, num_predict=1024,
    base_url=OLLAMA_BASE_URL,
)

# ============================================================
# FIX 3: Pre-warm ALL Gemini clients at import time
# Each key gets its own cached client — no lazy init, no per-call recreation
# ============================================================
_gemini_cache: dict[int, ChatGoogleGenerativeAI] = {}

def _prewarm_gemini():
    """Eagerly initialise one Gemini client per API key."""
    if not GEMINI_KEYS:
        print("⚠️ No GEMINI_KEYS found — skipping Gemini pre-warm")
        return
    for idx, key in enumerate(GEMINI_KEYS):
        _gemini_cache[idx] = ChatGoogleGenerativeAI(
            model=GEMINI_MODEL,
            google_api_key=key,
            temperature=0.2,
            request_timeout=30,
        )
    print(f"🔑 Pre-warmed {len(GEMINI_KEYS)} Gemini client(s)")

_prewarm_gemini()

current_key_index = 0

def get_current_gemini() -> ChatGoogleGenerativeAI:
    """Return cached Gemini client for the current key index."""
    idx = current_key_index % max(len(GEMINI_KEYS), 1)
    return _gemini_cache[idx]


# ============================================================
# SEARCH CACHE
# ============================================================
_search_cache: dict[str, list] = {}
_search_cache_maxsize = 50

def _get_cache_key(query: str, vault_type: str) -> str:
    return f"{vault_type}:{query.lower().strip()[:100]}"

def _cache_search(key: str, results: list):
    if len(_search_cache) >= _search_cache_maxsize:
        oldest = next(iter(_search_cache))
        del _search_cache[oldest]
    _search_cache[key] = results

def _get_cached_search(key: str):
    return _search_cache.get(key)


# ============================================================
# LLM INVOCATION  (sync + async wrappers)
# ============================================================

def _invoke_llm(messages, model_choice: str):
    """Blocking LLM call — never call this directly from an async node."""
    global current_key_index
    response = None

    if model_choice == "1":
        print("🧠 [LLM → LOCAL]")
        try:
            response = local_oracle_llm.invoke(messages)
        except Exception as e:
            response = AIMessage(content=f"Local model error: {e}")

    elif model_choice == "2":
        attempts = 0
        while attempts < len(GEMINI_KEYS):
            try:
                response = get_current_gemini().invoke(messages)
                break
            except Exception:
                current_key_index += 1
                attempts += 1
        if not response:
            print("🌪️ All Gemini keys failed → local fallback")
            try:
                response = local_oracle_llm.invoke(messages)
            except Exception as e:
                response = AIMessage(content=f"Fallback error: {e}")

    else:
        print(f"⚠️ Unknown model_choice '{model_choice}' → local")
        try:
            response = local_oracle_llm.invoke(messages)
        except Exception as e:
            response = AIMessage(content=f"Local model error: {e}")

    return response or AIMessage(content="Error: LLM invocation failed.")


# FIX 1: Async wrapper using run_in_executor (safer than asyncio.to_thread
# under nest_asyncio + Streamlit's loop.run_until_complete pattern).
# This keeps the event loop free while the LLM generates.
import concurrent.futures
_thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)

async def _invoke_llm_async(messages, model_choice: str):
    """Non-blocking LLM call — runs in a dedicated thread pool executor."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        _thread_pool,
        lambda: _invoke_llm(messages, model_choice)
    )


# ============================================================
# INTENT SIGNALS
# ============================================================

_SPECIALIST_KEYWORDS = {
    "news", "search", "web", "browse", "find", "fetch", "get",
    "latest", "current", "today", "trending", "recent",
    "weather", "price", "stock", "save", "write", "create file",
    "list directory", "run", "execute", "speak", "read file",
}
_BOOK_KEYWORDS = {
    "book", "paper", "research", "explain", "theory", "concept",
    "architecture", "transformer", "attention", "embedding",
    "algorithm", "chapter", "literature", "study",
}
_REPO_KEYWORDS = {
    "code", "function", "class", "bug", "error", "debug",
    "implement", "refactor", "my code", "codebase", "repo",
    "fix", "traceback", "exception", "import", "module",
}
_PURE_FOLLOWUP = re.compile(
    r"^(tell me more|more details|elaborate|continue|go on|"
    r"can you explain that|expand on that|what does that mean|"
    r"give me an example|another example|"
    r"why(?: is| does| did| so)?|how(?: so| come)?|"
    r"interesting|makes sense|got it|i see|okay|ok|sure|"
    r"really\??|seriously\??|wow|and\??|so\??)\.?$",
    re.IGNORECASE,
)


def _force_route(user_input: str) -> str | None:
    text  = user_input.lower().strip()
    words = set(text.split())

    # FIX 5: Fast-path for very short messages with no action intent
    # Saves ~150ms by skipping the router LLM call entirely
    if len(words) <= 3 and not (words & (_SPECIALIST_KEYWORDS | _BOOK_KEYWORDS | _REPO_KEYWORDS)):
        return "oracle"

    if words & _SPECIALIST_KEYWORDS:
        if not (words & _BOOK_KEYWORDS and "explain" in words):
            return "specialist"
    if words & _REPO_KEYWORDS:
        return "repo_search"
    if words & _BOOK_KEYWORDS:
        return "book_search"
    return None


def _is_pure_followup(user_input: str, messages: list) -> bool:
    if not _PURE_FOLLOWUP.match(user_input.strip()):
        return False
    for msg in reversed(messages[:-1]):
        if isinstance(msg, AIMessage) or getattr(msg, "type", "") == "ai":
            return True
    return False


# ============================================================
# ROUTER
# ============================================================

def router(state: RobinState):
    # 1. Attachment check
    file_context   = (state.get("file_context")   or "").strip()
    folder_context = (state.get("folder_context") or "").strip()
    if file_context or folder_context:
        print("🧠 [ROUTER] Attachment → chat")
        return {"choice": "chat"}

    messages   = list(state.get("messages", []))
    user_input = messages[-1].content if messages else ""
    print(f"🧠 [ROUTER] Input: '{user_input[:80]}'")

    # 2. Hard keyword signals (includes short-message fast-path)
    forced = _force_route(user_input)
    if forced:
        print(f"🧠 [ROUTER] Forced → {forced}")
        return {"choice": forced}

    # 3. Pure follow-up detection
    prior_choice = state.get("choice", "oracle")
    if _is_pure_followup(user_input, messages):
        continuable = prior_choice if prior_choice in {"oracle", "chat"} else "oracle"
        print(f"🔁 [ROUTER] Pure follow-up → {continuable}")
        return {"choice": continuable}

    # 4. LLM classification with recent context
    recent_lines = []
    for msg in messages[-5:-1]:
        role    = "User" if isinstance(msg, HumanMessage) else "Assistant"
        content = (msg.content or "")[:200]
        recent_lines.append(f"{role}: {content}")

    recent_ctx = "\n".join(recent_lines)
    llm_input  = (
        f"RECENT CONVERSATION:\n{recent_ctx}\n\nCURRENT MESSAGE: {user_input}"
        if recent_ctx else user_input
    )

    system_prompt = """
You are Robin's intent classifier.

Given the conversation context and the current message, choose EXACTLY ONE route.

Routes:
repo_search     → user's own code, debugging, implementation questions about THEIR codebase
book_search     → AI/ML theory, concepts from books/papers, academic explanations
personal_search → personal memory, past goals, prior conversations
specialist      → web search, news, file operations, tools, current events, anything external
chat            → general questions, analysis, document Q&A
oracle          → greetings, casual conversation, opinions, follow-ups

KEY RULE: If the current message is a NEW request (even if short), classify it properly.
Only use the prior route if the message is clearly continuing the SAME topic with no new action.

Return ONLY valid JSON:
{"choice":"repo_search"}
{"choice":"book_search"}
{"choice":"personal_search"}
{"choice":"specialist"}
{"choice":"chat"}
{"choice":"oracle"}
"""

    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("user", "{input}"),
    ])
    chain = prompt | router_llm | JsonOutputParser()

    try:
        result = chain.invoke({"input": llm_input})
        choice = result.get("choice", "oracle")
        print(f"🧠 [ROUTER → LLM] {choice}")
        return {"choice": choice}
    except Exception as e:
        print(f"⚠️ Router fallback: {e}")
        return {"choice": "oracle"}


# ============================================================
# QUERY REWRITER
# ============================================================

REWRITE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Rewrite the user query to be optimal for vector similarity search. "
               "Return ONLY the rewritten query, no explanation."),
    ("placeholder", "{messages}"),
    ("user", "{input}"),
])

def query_rewriter(state: RobinState):
    user_input   = state["messages"][-1].content
    print(f"🔄 [REWRITE → {REWRITE_MODEL}]")
    chain        = REWRITE_PROMPT | rewrite_llm | StrOutputParser()
    better_query = chain.invoke({
        "messages": state["messages"][:-1],
        "input":    user_input,
    }).strip()
    print(f"✅ Rewritten: {better_query}")
    return {"reasoning": better_query}


# ============================================================
# REPO SEARCH
# ============================================================

def repo_search(state: RobinState):
    query = state.get("reasoning") or state["messages"][-1].content
    print(f"🔍 [REPO SEARCH] {query}")
    try:
        cache_key   = _get_cache_key(query, "repo")
        cached_docs = _get_cached_search(cache_key)
        if cached_docs:
            print("   ⚡ Cache hit!")
            docs = cached_docs
        else:
            docs = get_repo_vault().similarity_search(query, k=4)
            _cache_search(cache_key, docs)
        context = "CODEBASE CONTEXT:\n\n" + "\n\n".join(d.page_content for d in docs)
    except Exception as e:
        context = f"Repo search failed: {e}"
    return {"context": context}


# ============================================================
# PERSONAL SEARCH
# ============================================================

def personal_search(state: RobinState):
    query = state["messages"][-1].content
    print("🧠 [MEMORY SEARCH]")
    try:
        mems    = search_memory(query)
        context = "PERSONAL MEMORY:\n\n" + "\n".join(mems)
    except Exception as e:
        context = f"Memory search failed: {e}"
    return {"context": context}


# ============================================================
# SPECIALIST (MCP)
# ============================================================

async def specialist_node(state: RobinState):
    print("🔌 [SPECIALIST → MCP]")
    query    = state["messages"][-1].content
    history  = state["messages"][:-1]
    response = await call_mcp_agent(query, history)
    print(f"📡 TOOL RESULT ({len(response)} chars)")
    return {"context": response}


# ============================================================
# SHARED STREAMING HELPER
# ============================================================

def _get_llm(model_choice: str):
    """Return the right LLM object for streaming (.stream() calls)."""
    global current_key_index
    if model_choice == "2" and GEMINI_KEYS:
        # Try each Gemini key in order
        for attempt in range(len(GEMINI_KEYS)):
            idx = (current_key_index + attempt) % len(GEMINI_KEYS)
            try:
                client = _gemini_cache.get(idx)
                if client:
                    return client
            except Exception:
                continue
        current_key_index = 0  # reset on full failure
    # Local fallback
    return local_oracle_llm


def _stream_llm(messages, model_choice: str):
    """
    Generator that yields AIMessage chunks from the LLM.
    Falls back to local if Gemini fails.
    Works with LangGraph astream(stream_mode='messages') —
    each yielded chunk appears in the UI immediately.
    """
    llm = _get_llm(model_choice)
    try:
        for chunk in llm.stream(messages):
            yield chunk
    except Exception as e:
        print(f"⚠️ Stream failed ({e}), retrying local…")
        for chunk in local_oracle_llm.stream(messages):
            yield chunk


# ============================================================
# CHAT NODE
# ============================================================

async def chat_node(state: RobinState):
    print("💬 [CHAT NODE]")

    model_choice   = state.get("model_choice", "1")
    file_context   = (state.get("file_context")   or "").strip()
    folder_context = (state.get("folder_context") or "").strip()

    last_msg      = state["messages"][-1]
    user_question = last_msg.content if hasattr(last_msg, "content") else str(last_msg)

    # Local 8b models choke on huge contexts — cap them
    MAX_CTX = 5000 if model_choice == "1" else 14000

    if folder_context:
        ctx = folder_context[:MAX_CTX] + ("\n\n[TRUNCATED]" if len(folder_context) > MAX_CTX else "")
        system_content = "You are a helpful assistant. Answer using the folder contents provided."
        enriched_human = f"{user_question}\n\nFOLDER CONTENTS:\n{ctx}"
    elif file_context:
        ctx = file_context[:MAX_CTX] + ("\n\n[TRUNCATED]" if len(file_context) > MAX_CTX else "")
        system_content = "You are a helpful assistant. Answer using the file content provided."
        enriched_human = f"{user_question}\n\nFILE CONTENT:\n{ctx}"
    else:
        system_content = "You are a helpful assistant. Answer clearly and directly."
        enriched_human = user_question

    history  = list(state["messages"][:-1])[-6:]
    messages = (
        [SystemMessage(content=system_content)]
        + history
        + [HumanMessage(content=enriched_human)]
    )

    # Stream tokens so the UI shows output immediately
    full_text = ""
    async for chunk in _astream_llm(messages, model_choice):
        full_text += chunk.content or ""

    return {
        "messages":       [AIMessage(content=full_text)],
        "file_context":   "",
        "folder_context": "",
    }


# ============================================================
# ORACLE  (RAG + Robin persona)
# ============================================================

async def oracle(state: RobinState):
    print("🔮 [ORACLE]")

    context      = state.get("context", "") or ""
    model_choice = state.get("model_choice", "1")

    recent_history = list(state["messages"])[-6:]
    messages = [
        SystemMessage(content=get_combined_prompt(context)),
        *recent_history,
    ]

    # Stream tokens — first token appears in UI within 1-2s
    full_text = ""
    async for chunk in _astream_llm(messages, model_choice):
        full_text += chunk.content or ""

    try:
        user_msg = state["messages"][-1].content
        queue_memory_save(user_msg, full_text)
        print("💾 Memory save queued.")
    except Exception as e:
        print(f"⚠️ Memory save failed: {e}")

    return {"messages": [AIMessage(content=full_text)]}


# ============================================================
# ASYNC STREAMING WRAPPER
# Runs the blocking .stream() generator in a thread so the
# event loop stays free between chunks.
# ============================================================

async def _astream_llm(messages, model_choice: str):
    """
    Async generator wrapping the sync _stream_llm.
    Yields AIMessage chunks one at a time via run_in_executor,
    keeping the event loop (and Streamlit UI) responsive.
    """
    loop   = asyncio.get_event_loop()
    q: asyncio.Queue = asyncio.Queue()
    DONE   = object()

    def _producer():
        try:
            for chunk in _stream_llm(messages, model_choice):
                loop.call_soon_threadsafe(q.put_nowait, chunk)
        finally:
            loop.call_soon_threadsafe(q.put_nowait, DONE)

    _thread_pool.submit(_producer)

    while True:
        chunk = await q.get()
        if chunk is DONE:
            break
        yield chunk