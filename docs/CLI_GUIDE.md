# Robin 3.0 — CLI Usage Guide

Run any command using `.\robin.ps1 <command>` (or `.\venv\Scripts\python.exe cli\robin_cli.py <command>`).

---

## 1. System & Diagnostics
```powershell
.\robin.ps1 doctor          # Hardware (GPU VRAM, RAM), Ollama, and external CLI readiness
.\robin.ps1 status          # Service health (Ollama, Qdrant, Gemini, NewsAPI, Memory)
.\robin.ps1 status --json   # Machine-readable JSON output
```

## 2. Chat & Single-Shot Q&A
```powershell
# Interactive multi-turn terminal chat (local Ollama by default)
.\robin.ps1 chat --engine 1

# Single question with the configured local Ollama model
.\robin.ps1 ask "Explain attention in 3 bullets" --engine 1

# Scoped to a specific book with strict source-only mode
.\robin.ps1 ask "Explain page 12" --agent book_search --book "AI Engineering.pdf" --source-only --engine 1

# Scoped to a specific repository
.\robin.ps1 ask "Where is the entry point?" --agent repo_search --repo Robin --engine 1
```
Inside `.\robin.ps1 chat`, you can switch modes on the fly:
- `/agent auto|book_search|repo_search|personal_search|specialist|oracle`
- `/engine 1|2` (`1` = Local Ollama, `2` = Gemini Cloud)
- `/model <model_id>`
- `/source-only`
- `/exit`

## 3. Models & Providers
```powershell
.\robin.ps1 models list                 # Hardware + installed Ollama models + capabilities
.\robin.ps1 models pull qwen3:4b        # Download a model directly into Ollama
.\robin.ps1 providers list              # List configured providers (keys masked)
.\robin.ps1 providers catalog           # Unified model catalog
.\robin.ps1 providers add "My NIM" --type nvidia_nim --key "nvapi-..." --model "meta/llama-3.1-8b-instruct"
.\robin.ps1 providers test <provider_id>
```

## 4. Literature & Original PDFs
```powershell
.\robin.ps1 books list
.\robin.ps1 books pages "AI Engineering.pdf" --start 1 --end 2
.\robin.ps1 books search "evaluation" --book "AI Engineering.pdf"
.\robin.ps1 books highlights "AI Engineering.pdf" 1 "Chip Huyen"
```

## 5. Code Archaeologist (Repositories)
```powershell
.\robin.ps1 repos list
.\robin.ps1 repos tree Robin
.\robin.ps1 repos search Robin "stream_chat_turn"
.\robin.ps1 repos history Robin --limit 5
```

## 6. Deep Research, Memory, MCP & External Agents
```powershell
.\robin.ps1 research "Local RAG architectures" --mode academic --engine 1
.\robin.ps1 memory search "Greenfield"
.\robin.ps1 memory add "Prefer FastAPI + SQLite for local tools"
.\robin.ps1 mcp list
.\robin.ps1 mcp test <server_id>
.\robin.ps1 agents list
.\robin.ps1 agents run codex "List files in workspace" --yes
```
