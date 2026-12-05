# Runtime architecture

Robin keeps the existing React application and its REST/SSE API. The backend is a modular FastAPI application; the CLI calls the same services. This is an incremental internal rebuild, with the existing UI retained.

```text
React UI / native CLI
        |
REST / SSE routers
        |
Chat orchestrator and context budgets
        |-- Provider registry and selected-model adapters
        |-- Literature and repository evidence
        |-- Research source inspection and citation validation
        |-- Personal memory and local deletion tombstones
        |-- Reviewed developer edits and commands
        |-- Approved MCP clients and external CLI adapters
        `-- Durable ingestion and memory jobs
        |
SQLite by default / optional PostgreSQL
Original books and repository files / legacy auxiliary stores
```

## Request and execution boundaries

Chat loads a bounded recent history, retains the selected provider/model on its thread, and budgets the user question, system instructions, evidence, memory and response reserve together. Estimates use characters rather than an exact model tokenizer. Cancellation interrupts stalled routing and token reads, closes streams, and saves a partial stopped response once.

Registry-based calls respect the chosen endpoint and model. Legacy model-choice entry points remain supported. Local utility, generation and embedding calls share a process-wide permit, avoiding concurrent local inference inside one backend process. It does not control other programs or multiple backend processes. Embedding placement on CPU is not enforced by this permit.

Developer edits require a reviewed diff with an expected source hash, rechecked at apply time. Command execution reports exit code, timeout, cancellation and output truncation. Child cleanup is best effort. Commands retain the OS permissions of Robin's user; managed file paths and command checks are not an OS sandbox.

Both stdio and streamable HTTP MCP connections require a recorded approval. The official SDK negotiates tools, resources and prompts. Capability discovery and tool calls have bounds; tool calls validate arguments against the advertised schema. The existing reference server is a compatibility component, not the future separate MCP server product.

## Repository agents

Repository analysis is separate from literature retrieval. The selected-repository chat path delegates to the pinned OpenCode runtime through an authenticated private worker API. GitIngest builds filtered, hashed source snapshots; OpenCode performs actual tool investigation and optional snapshot edits. Original edits remain behind Robin's hash-checked approvals. Semantic candidates must match the selected repository/current source hash, with lexical inspection available offline. Sessions and manifests are private generated data; the active application database and legacy stores are preserved. See [repository agent behavior and limits](REPOSITORY_AGENT.md).

## Open-source research

The research endpoint runs the pinned dzhng/deep-research TypeScript recursion and report writer through a private Node worker. Robin supplies model and inspected-source ports, selected-provider handling, estimated context budgets, private-source controls, persistent progress/learnings and cancellation. No Firecrawl key or separate research UI is required. The former custom Python loop is replaced; missing engine dependencies are explicit failures. Existing research history remains readable. See [the evaluated integration](research/DEEP_RESEARCH_ENGINE_EVALUATION.md).

## Originals, indexing and caches

Uploaded originals are published atomically without overwriting a different existing file. Repeated identical ingestion produces stable chunk identifiers. Changed originals invalidate file-stat-based catalog/text caches; repository result caches have a byte limit, full-query keys, a short TTL and source-stat revalidation. PDF image/text caches also have byte and entry caps.

Direct PDF access reads requested pages. The browser reader serves the catalog-authorized original with range support and hash verification. Exact highlight behavior on rotated pages remains incomplete.

SQLite remains the active default store. Qdrant and optional Mem0/Neo4j compatibility remain available. PostgreSQL can be selected explicitly after migrations and reconciliation; see [database design](DATABASE_DESIGN.md). The normalized PostgreSQL source index provides full-text evidence even when embedding generation is unavailable. Semantic vectors are grouped by immutable model identity and dimension.

## Background work and recovery

One application-owned worker processes durable ingestion and conversation-memory jobs. Jobs are claimed transactionally and persisted through queued, running and terminal states. Cancellation signals active work; a dead worker lease becomes interrupted and requires an explicit retry. Storage errors pause the worker rather than silently terminating it. Progress is zero or complete until actual incremental reporting is implemented.

The worker is intended for a single local backend process. It is not a distributed queue, and synchronous dependency calls may finish their current bounded batch before cancellation takes effect.

## Privacy and limitations

Provider credentials entered through the API use Windows DPAPI. Legacy base64 records remain readable for compatibility; new unsupported-platform writes fail instead of silently weakening encryption. Logs and returned provider errors redact known credentials. Local memory rejects credential-like text and uses normalized hashes for deduplication and deletion tombstones.

The API binds locally, validates host headers and rejects foreign browser origins. Research fetching rejects private addresses and checks redirects, but it is not a complete defense against DNS rebinding. Provider capability labels are inferred rather than independently benchmarked. Existing upstream libraries, the reference server and legacy vector retrieval still require broader production acceptance work.
