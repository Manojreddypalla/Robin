# Robin 3.0 — Everyday User Guide

## 1. Starting & Stopping Robin
```powershell
# Start Backend (127.0.0.1:8000) and Frontend (127.0.0.1:5173)
.\start.ps1

# Stop both
.\stop.ps1
```
Open **http://127.0.0.1:5173/** in your browser. Press **`Ctrl+K`** anywhere to open the Command Palette.

## 2. Reading Books & Grounded PDF Citations
1. Drop any `.pdf` into `books/` (or upload via **Vault & Ingestion**).
2. Open **PDF Viewer & Books** from the sidebar.
3. Browse chapters in **TOC**, bookmark pages, or search inside the book.
4. Ask questions in the **Book Assistant** pane on the right (no need to type the filename).
5. Click any `Proof: p.N` badge to jump straight to that page with translucent yellow highlights on the matching passage.

## 3. Code Archaeologist (VS Code-Style Repo Explorer)
1. Open **Code Archaeologist** from the sidebar.
2. Expand folders lazily in the left tree, open multiple files in tabs, jump to symbols or line numbers, and inspect Git commit history.
3. Ask architectural questions in the right **Code Assistant** pane; click any `file (start-end)` citation to jump to and highlight those lines.

## 4. Adding Model Providers (Local & Cloud)
1. Go to **Settings -> Providers**.
2. Choose a preset (`Ollama`, `llama.cpp`, `LM Studio`, `vLLM`, `NVIDIA NIM`, `OpenAI`, `Gemini`, `Anthropic`, `OpenRouter`, `DeepSeek`, `Groq`, etc.), enter your endpoint/API key, and click **Add Provider** -> **Test**.
3. Switch models anytime from the engine selector (`Gemini ⌄` / `Ollama ⌄`) in the chat pill.

## 5. Deep Research, MCP Servers & CLI Agents
- **Deep Research:** Choose `Standard`, `Deep`, `Academic (arXiv)`, `Local Only`, or `Combined` and export reports as Markdown.
- **MCP & CLI Agents:** Register/approve external MCP servers (`stdio`/`http`) and test `codex` CLI in `workspace/` with confirmation gates.
