# Open-source research engine evaluation and integration

Inspected on 2026-11-29. This supersedes the earlier design-only comparison. README, license, runtime manifests and relevant source files were downloaded at the revisions below into ignored inspection storage. This is a source/runtime evaluation, not a comparative accuracy or GPU benchmark.

## Decision

Integrate **dzhng/deep-research** at `1f8f3e285bbc23e80b98a66a64effab9069f3ad4`. Robin runs its exported `deepResearch` and `writeFinalReport` functions in a private Node worker. The upstream module performs query generation, breadth/depth recursion, evidence-to-learnings extraction, follow-up research and report composition. Python supplies the existing selected-model registry and inspected-source transports through local JSON-RPC pipes.

This is actual upstream code reuse. The UI and existing REST request fields are retained. Firecrawl is not required: Robin supplies inspected content and authorized local passages through the search port. Raw provider credentials stay in Python.

This is also the repository referenced by the directive's NetworkChuck demonstration. Its source and README were studied directly. The video itself was not watched/transcribed during this evaluation.

## Inspected revisions and findings

| Project and revision | Source/runtime findings | Decision |
| --- | --- | --- |
| [dzhng/deep-research](https://github.com/dzhng/deep-research/tree/1f8f3e285bbc23e80b98a66a64effab9069f3ad4) | Core, providers and prompt inspected. TypeScript, Node22 upstream declaration; structured queries/learnings, recursive narrowing breadth/depth and p-limit concurrency. Defaults to AI SDK/Firecrawl. MIT LICENSE; package metadata separately says ISC. | Selected actual module and prompt; retain MIT license. Replace only external transports, serialize branches, cap context/searches and retain parent evidence on branch failure. |
| [LearningCircuit/local-deep-research](https://github.com/LearningCircuit/local-deep-research/tree/cfad94ce35b59ff03881ee84dc688aedd381a998) | API functions, search system, base strategy and manifest inspected. Extensive provider/search/settings/database/document stack. Current Python>=3.12; many browser, SQLCipher and model dependencies. MIT. | Strong broader candidate, but not a drop-in dependency for Robin's Python3.11. Installing its entire current application would expand runtime/storage scope. Not installed. |
| [GPT Researcher](https://github.com/assafelovic/gpt-researcher/tree/38bfe6814ef48dd9b8787b5f851a3c18236848ef) | Agent, deep-research skill, researcher, provider factory/config inspected. Recursive research plus broad scraping/report infrastructure. Current Python>=3.12; large dependency set. LICENSE is Apache2.0 while pyproject says MIT. | More migration/adapter work; resolve license metadata discrepancy before adoption. Not installed. |
| [LangChain local-deep-researcher](https://github.com/langchain-ai/local-deep-researcher/tree/96555649619b9c482442f2cba043312bd7692507) | Complete graph/state/prompts/config and utilities inspected. Sequential query/search/summary/reflection graph; Python>=3.9; Ollama/LM Studio. MIT. Examined routing permits an extra loop relative to a literal requested count. | Practical local alternative, but provider factories require adaptation and investigation is narrower than dzhng's recursive structure. Not used as a hidden second engine. |
| [LangChain open_deep_research](https://github.com/langchain-ai/open_deep_research/tree/1b7d2e80db9faa586165c60e09096dbbfd483a64) | Main researcher/state/config inspected. Supervisor/researcher orchestration, configurable model roles, tools and compression. Python>=3.10, many integrations. MIT; repository marked archived at inspection. | Heavier tool/provider contracts and concurrency for this integration. Not installed; no quality comparison claim. |
| [DeerFlow](https://github.com/bytedance/deer-flow/tree/b851fa686d67a80b5a8a37096207e67da0358da2) | README, harness/backend manifests and lead-agent factory inspected. Current2.x is a general agent harness with middleware/extensions/sandboxes, distinct from old1.x research code. Python>=3.12; FastAPI/Starlette versions differ substantially from Robin. MIT. | A separate architectural migration rather than a contained research replacement. Not installed. |
| [SearXNG](https://github.com/searxng/searxng/tree/254cb81591b13db0814f1dd2f38e20143839681a) | Search dispatch/webapp, README and requirements inspected. Self-hosted metasearch supplies discovery, not research planning/synthesis. AGPL3 license family. | Optional future search transport. No server launched and no code copied. |
| [Firecrawl](https://github.com/mendableai/firecrawl/tree/73aea360cd271c5b55a24634995c277a61e6a2b9) | Scrape controller, API/SDK manifests and README inspected. Crawl/scrape service with browser/queue/storage concerns. Main service AGPL3; component licenses require separate review. | Optional future extraction service. Robin currently supplies the inspected-source port; no paid key or new service required. |

## Required engineering criteria

| Criterion | Selected integration and limit |
| --- | --- |
| Local model compatibility | All calls go through Robin's selected endpoint/model. No inherited OpenAI default or silent substitution. |
| Small-model performance | Serial work and bounded estimated context suit one local model. Structured JSON still requires model-quality evaluation; no comparative accuracy claim. |
| Planning/recursive investigation | Actual upstream query/research-goal generation, learnings/follow-up extraction and breadth-halving recursion. |
| Search breadth/depth | Breadth2, depth1 for Standard and bounded1-4 for other modes; global8-search budget. |
| Evidence extraction | Original HTML/text/PDF extraction or local evidence passages; uninspected discovery snippets never masquerade as original content. |
| Citation reliability | Generated HTTP URLs checked against inspected evidence, plus upstream's visited-source list. Claim-level entailment remains open. |
| Context management | Node prompt cap and Robin's whole-input/response budget replace upstream's default128k assumption. Estimates are not exact tokens. |
| Search coverage | Existing Wikipedia/arXiv/web/books/repositories retained. Other requested providers remain future work. |
| Parallel processing/memory | Branch concurrency1, bounded sources/extraction and192MB Node heap cap. A heap setting is not a measured RSS or GPU benchmark. |
| Persistence | Engine revision, progress, learnings, errors, sources and partial report persist through existing research_runs fields on SQLite or the optional PostgreSQL adapter. Legacy plan lists remain readable. |
| Cancellation | Host cancellation interrupts waits and terminates worker/children; exercised by an actual subprocess test. |
| Extensibility | Explicit search/model ports and separately vendored source/provenance. |
| Dependency complexity | Existing Node runtime alongside Python3.11; exact worker lockfile. Worker package audit is separate from older frontend/Python dependencies. |
| License compatibility | MIT copyright/license retained. This is component attribution, not certification of all project dependency licenses. |

## Adapter differences and remaining work

`backend/research_engine/vendor/dzhng/UPSTREAM.json` records source hashes, immutable revision and adaptations. Core changes redirect imports, silence upstream console output on the transport and retain parent learnings/URLs on a failed child branch. Robin replaces the external structured-model and Firecrawl search transports. Patched Zod4 uses built-in JSON Schema conversion; the core's basic object/array/string schemas are compatible.

Research remains request-scoped. State is durable but automatic exact-tree resume/restart recovery is unfinished. Failed branches/synthesis produce a partial state/report. Combined research with a cloud model requires explicit API authorization to include private evidence; the unchanged UI has no new authorization control, so use a local model there or the explicit API flag.

Claim-level verification, contradiction checks, broader provider/source acceptance, exact token accounting and research-quality benchmarks remain open. API cancellation exists; the UI still waits for the final response. Local FUTURE_CHANGES.md and handoff/progress record executed checks without being published.
