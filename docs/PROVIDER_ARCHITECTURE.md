# Robin 3.0 — Universal Provider Architecture

Current verification distinguishes model discovery from generation. Gemini and Anthropic discovery call their native model-list APIs; connection testing performs a short generation request with the selected model for all provider types. Static catalog entries do not prove connectivity. Model capability labels remain inferred. Existing provider/model choices are retained, and failed selected providers are surfaced instead of silently replaced. Local generation and embeddings share a permit within one backend process.

Windows DPAPI writes fail closed when encryption is unavailable. Existing base64 credential records are readable for compatibility, but new credentials are not written using that fallback. User data and provider records stay outside Git.

- **Backend-Only Secret Store (`backend/app/core/secrets.py`):** API keys entered in **Settings -> Providers** are encrypted with Windows DPAPI (`CryptProtectData`) before persistence in SQLite `providers.api_key_enc`. Raw keys are never returned by any API endpoint.
- **Adapters (`backend/app/services/provider_service.py`):**
  - **Local:** Ollama (`/api/tags`), llama.cpp / LM Studio / vLLM / Custom OpenAI-compatible (`/v1/models`, `/v1/chat/completions` SSE).
  - **Cloud:** Google Gemini (`langchain_google_genai` with multi-key rotation), Anthropic Claude (`/v1/messages` SSE), and OpenAI-compatible APIs (NVIDIA NIM `https://integrate.api.nvidia.com/v1`, OpenAI, OpenRouter, DeepSeek, Groq, Cerebras, Together, Fireworks, Mistral, xAI, SambaNova).
- **Unified Catalog (`/api/providers/catalog`):** Aggregates enabled provider models with inferred capabilities (`tool_calling`, `reasoning`, `vision`, `is_local`) for the in-chat model picker.
