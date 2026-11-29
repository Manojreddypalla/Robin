# Deep Research — Upstream Architecture Comparison

Superseded for implementation decisions by [the pinned source evaluation and actual dzhng integration](research/DEEP_RESEARCH_ENGINE_EVALUATION.md). The material below remains historical design context.

Historical design notes, not a completed upstream benchmark or proof of feature adoption. The internal reliability pass verified source inspection and citation/provider boundaries in Robin itself; it did not re-evaluate these upstream repositories. Optional integrations listed below require implementation and acceptance checks before being advertised as available.

Date: 2026-11-29
Purpose: Architectural evaluation of open-source deep research projects to guide Robin 3.0's `research_service.py`.

---

## 1. Upstream Projects Evaluated

| Project | Core Pattern | Strengths | Limitations for Robin (8 GB VRAM Local-First) | Adopted in Robin 3.0 |
| --- | --- | --- | --- | --- |
| **`dzhng/deep-research`** | Recursive breadth × depth loop (`learnings` + `followUpQuestions`) | Cleanest minimal recursive loop; bounded breadth/depth; no heavy framework | Node/TS + Firecrawl/OpenAI-centric | **Yes (Pattern):** Breadth/depth bounds, iterative gap/follow-up loop |
| **`LearningCircuit/local-deep-research`** | Multi-engine local/online search + citation tracking | Designed for Ollama + local files + Wikipedia/arXiv | Heavy Python dependency tree | **Yes (Pattern):** Combined local + online search providers |
| **`langchain-ai/local-deep-researcher`** | LangGraph reflection loop (`generate_query -> web_research -> summarize -> reflect -> finalize`) | Explicitly tuned for small local Ollama models; sequential bounded steps | Single-query-per-step; assumes SearXNG/Tavily | **Yes (Pattern):** Reflection/gap-identification + sequential local budget |
| **`langchain-ai/open_deep_research`** | Parallel section-by-section report planner + researcher subgraphs | High report quality for complex topics | High token/concurrency cost (unsuitable for 8 GB VRAM local GPU) | **Partial:** Structured report sections without parallel local-GPU overload |
| **`assafelovic/gpt-researcher`** | Planner + parallel web scrapers + publisher | Mature citation & export pipeline | Heavy FastAPI/LangChain coupling + cloud API assumptions | **Partial:** Source deduplication + Markdown/JSON export |
| **`searxng/searxng`** | Self-hosted privacy-respecting metasearch | Zero API keys; aggregates 70+ engines | Requires separate Docker container | **Optional:** Configurable endpoint when user runs SearXNG |
| **`mendableai/firecrawl`** | Web-to-Markdown crawler service | Clean JS-rendered extraction | Heavy infra (Redis/Playwright/Docker) or paid API | **Optional:** Use lightweight `httpx` + `BeautifulSoup` locally by default |
| **`bytedance/deer-flow`** | Multi-agent LangGraph coordinator + coder + researcher | Rich UI & MCP integration | Heavy multi-agent token usage | **Reference only** |

---

## 2. Architectural Decision

Instead of importing an entire external research framework, Robin 3.0 retains its lightweight stateful `research_service.py` (persisted in SQLite `research_runs`) and adopts the **bounded breadth × depth + reflection/gap-identification** pattern from `dzhng/deep-research` and `local-deep-researcher`, paired with keyless local-friendly providers (Wikipedia, arXiv, DuckDuckGo, RSS, and local Books/Repos).
