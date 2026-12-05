# Repository analysis, coding and CLI workflows

The Code Archaeologist workspace uses actual OpenCode 1.19.6 execution with the provider and model selected in Robin. GitIngest 0.3.1 supplies repository extraction. A local structural map, lexical ranking and current semantic candidates orient the agent; OpenCode's tools inspect source files before answering.

## Setup

Install the main Python/frontend dependencies described in the README and the isolated agent dependencies:

```powershell
npm ci --ignore-scripts --prefix backend/code_engine
```

For local use, start Ollama and select an installed tool-capable model in Robin. The verified local model is `gemma4:e4b`. The adapter uses Ollama's native API and sets bounded context/output limits per request. It does not create a model alias or change the global server configuration. Hardware capacity, tool support and answer quality still vary by model.

Other local OpenAI-compatible endpoints retain their configured URL/model. Cloud adapters retain the explicit selected provider and credentials; unavailable providers fail visibly without switching to a local or cloud substitute. Successful fixture/provider-mapping tests are separate from live cloud-provider acceptance.

## Analyze / Plan

Select a repository and use **Analyze / Plan** to investigate entry points, functions, configuration and execution paths. The agent can read, search and inspect files. Its activity entries expand to show actual tool inputs/results. Source buttons open file/line ranges in the existing editor. Repository answers use file evidence rather than book-page references.

Analysis works from a filtered source snapshot. A repository containing documentation is treated as documentation; the agent should explain what was actually inspected. Semantic matches are candidate files and must match both the selected repository and current content hashes. If Qdrant or embeddings are unavailable, lexical/source inspection remains available.

## Code and reviewed changes

Choose **Code · review diffs** to request a change. OpenCode edits the filtered snapshot, keeping original source files untouched during investigation. Robin presents proposed file diffs with their original hashes. **Approve and apply** uses the existing atomic, hash-checked edit workflow. If an original changed since inspection, applying that proposal is rejected.

Multiple file proposals are queued for individual review. Windows CRLF originals retain their line endings. New files can be proposed; deletions require manual review. Files excluded from extraction are never silently overwritten from a snapshot.

Agent-requested commands run in the snapshot only after the displayed runtime permission is approved. Results and failures appear in the activity transcript. Stopping a turn cancels pending permissions and terminates the owned worker tree. An explanation that reaches a model/output limit is marked partial; command/test success is never inferred from a proposal.

## Repository CLI

Expand **Repository CLI** to enter a command for the original selected repository. **Review command** prepares its working directory and exact text. **Approve and run** executes the reviewed command with a 60-second UI limit and bounded output. **Stop command** cancels a running command. Exit status, timeout and cancellation fields are retained in its result message. **Analyze latest results** continues the investigation using those actual results.

The snapshot has its own Git root and does not contain the original commit history. Use the reviewed original-repository CLI for history/status operations requiring that checkout. Dependency directories are excluded from snapshots, so tests may need appropriate project tooling or explicit dependency setup. Missing tools/dependencies are reported as failures.

## Sessions and recovery

Robin retains the conversation ID per repository in the browser, and saves the OpenCode session ID, source fingerprint and model/mode binding under private `data/code_sessions/`. An unchanged snapshot can resume after its worker restarts. Source, model or mode changes establish a fresh upstream session with bounded recent conversation context. Modified proposal snapshots are not silently reused as original source.

Switching repositories cancels/detaches the old turn and restores only the selected repository's conversation. Pending durable edit/command proposals are reloaded for review; transient runtime permissions expire when a worker stops. **New session** starts fresh without deleting the earlier saved conversation.

## Ingestion and bounds

GitIngest runs as a local Python library in an isolated extraction process, preserving its normal ignore handling while avoiding its process-global logging side effects in the backend. Files are staged with protected names, outside-root links, dependency directories, binaries and runtime configuration excluded. Extraction is capped at 3,000 text files, 24 MB total and 200 KB per file; the activity reports truncation.

Vector chunks retain original paths, file hashes and original line ranges. A local manifest records extraction/indexing state. Unchanged indexed files can skip embedding work. Indexing failures are returned explicitly; original checkout files and the extraction manifest remain available. Legacy vector collections are preserved; old/orphan points are filtered from this agent's candidate evidence rather than automatically deleted.

The lightweight additional map uses Python AST definitions and lexical ranking. Full Aider-style cross-language dependency ranking is not included in this slice. OpenCode supplies its own file investigation tools.

Runtime turns have bounded tool counts and a ten-minute event budget. The native Ollama adapter additionally limits model requests to 24. Commands run with the user's OS permissions; application path checks, snapshot copies and runtime approval rules are not an operating-system filesystem sandbox. No deployment, database cutover or automatic legacy-data cleanup is part of this workflow.
