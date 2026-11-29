# Robin open-source research worker

This backend component executes pinned **dzhng/deep-research** code. It is part of the existing application. FastAPI launches it and services model/search requests through private stdin/stdout JSON messages.

## Install and check

Use Node.js22 or newer, in this directory:

```powershell
npm ci --ignore-scripts
npm run check
npm audit --audit-level=moderate
```

Starting Robin does not install packages automatically. Missing dependencies produce an explicit error; the former custom research loop is not a hidden fallback.

## Ownership

- `vendor/dzhng/deep-research.ts`: actual upstream recursive module with documented transport/logging/failure-retention changes.
- `vendor/dzhng/prompt.ts`: upstream system prompt.
- `vendor/dzhng/LICENSE`, `UPSTREAM.json`: license, source revision and adaptation record.
- `src/ports/`: Robin structured-model and inspected-search transports.
- `src/transport.ts`, `src/worker.ts`: local protocol and bounded invocation.
- `package-lock.json`: exact worker dependency graph.

Provider keys are not passed to this process. It does not directly contact model/search providers. Python applies provider selection, private-source policy, validation, budgets, inspection, persistence and cancellation. The upstream algorithm requests work through those ports.

See [the evaluation](../../docs/research/DEEP_RESEARCH_ENGINE_EVALUATION.md) and [architecture](../../docs/ARCHITECTURE.md). Model/source output is untrusted; structural and citation URL checks are not claim-level verification or an OS sandbox.
