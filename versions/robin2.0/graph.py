import os
import logging
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from config import RobinState, MONGO_URI
from nodes import (
    repo_search,
    book_search,
    personal_search,
    oracle,
    router,
    query_rewriter,
    specialist_node,
    chat_node,
)

logger = logging.getLogger("Robin.Graph")


def get_checkpointer():
    """Return MongoDBSaver when MongoDB is reachable, else fall back to MemorySaver."""
    if os.getenv("ROBIN_IN_MEMORY_CHECKPOINT", "false").lower() == "true":
        return MemorySaver()
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        return MongoDBSaver(client)
    except Exception as exc:
        logger.warning("MongoDB unavailable (%s); using in-memory checkpointer.", exc)
        return MemorySaver()


def build_graph(checkpointer=None):
    """Build and compile the Robin LangGraph workflow."""
    builder = StateGraph(RobinState)

    builder.add_node("router",          router)
    builder.add_node("query_rewriter",  query_rewriter)
    builder.add_node("repo_search",     repo_search)
    builder.add_node("book_search",     book_search)
    builder.add_node("personal_search", personal_search)
    builder.add_node("specialist",      specialist_node)
    builder.add_node("chat",            chat_node)
    builder.add_node("oracle",          oracle)

    builder.add_edge(START, "router")

    builder.add_conditional_edges(
        "router",
        lambda state: state["choice"],
        {
            "repo_search":     "query_rewriter",
            "book_search":     "query_rewriter",
            "personal_search": "personal_search",
            "specialist":      "specialist",
            "chat":            "chat",
            "oracle":          "oracle",
        },
    )

    builder.add_conditional_edges(
        "query_rewriter",
        lambda state: state.get("choice", "repo_search"),
        {
            "repo_search": "repo_search",
            "book_search": "book_search",
        },
    )

    builder.add_edge("repo_search",     "oracle")
    builder.add_edge("book_search",     "oracle")
    builder.add_edge("personal_search", "oracle")
    builder.add_edge("specialist",      "oracle")
    builder.add_edge("chat",            END)
    builder.add_edge("oracle",          END)

    return builder.compile(checkpointer=checkpointer or get_checkpointer())


_robin_app = None


def get_robin_app():
    """Lazy-initialize and return the compiled LangGraph application."""
    global _robin_app
    if _robin_app is None:
        _robin_app = build_graph()
    return _robin_app


def __getattr__(name: str):
    """Backward-compatible lazy export for `robin_app`."""
    if name == "robin_app":
        return get_robin_app()
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
