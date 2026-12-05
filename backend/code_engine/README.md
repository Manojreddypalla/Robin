# Repository agent runtime

Robin executes the pinned OpenCode **1.19.6** binary over its authenticated localhost HTTP/SSE interface. It does not emulate the upstream reasoning loop. Install from the committed lockfile:

```powershell
npm ci --ignore-scripts --prefix backend/code_engine
npm test --prefix backend/code_engine
```

The Windows adapter launches the platform binary directly, so installation scripts are unnecessary on the verified Windows x64 configuration. Other platforms require separate acceptance.

`ollama-provider.mjs` adapts the pinned `ollama-ai-provider-v2` **2.0.0** package for native Ollama requests. It preserves the selected model and endpoint, sets bounded `num_ctx` and `num_predict` values per request, and caps model requests. Analysis uses 8,192 context tokens; coding uses 16,384. This does not alter the user's global Ollama settings or model definition. The native API avoids the context-control limitations of Ollama's OpenAI compatibility endpoint.

The Python adapter is `backend/app/services/opencode_runtime.py`. It owns filtered snapshots, session bindings, worker lifecycle, approvals and event translation. Windows workers use kill-on-close Job Objects for process cleanup. This is process lifetime control, not a filesystem sandbox.

Source and licensing:

- OpenCode: https://github.com/anomalyco/opencode (MIT).
- Native Ollama provider: https://github.com/opencomp-eu/ollama-ai-provider-v2 (Apache-2.0).
- Installed dependency integrity is recorded in `package-lock.json`; new-engine npm overrides pin patched `undici` and `@fastify/busboy` versions.
- Copies of the direct upstream licenses are in `docs/licenses/`.

See [the repository workflow guide](../../docs/REPOSITORY_AGENT.md).
