# Research engine evaluation

Status: incomplete. No research engine has been selected or integrated into the clean runtime.

Initial upstream README review covered [LearningCircuit/local-deep-research](https://github.com/LearningCircuit/local-deep-research) and [dzhng/deep-research](https://github.com/dzhng/deep-research). Their advertised capabilities are not benchmarks on this machine. The current legacy research implementation does not establish parity with either engine.

Required next investigation: inspect pinned commits, source loops, cancellation/persistence, package requirements and full licenses for those projects plus [GPT Researcher](https://github.com/assafelovic/gpt-researcher), [local-deep-researcher](https://github.com/langchain-ai/local-deep-researcher), [open_deep_research](https://github.com/langchain-ai/open_deep_research), [DeerFlow](https://github.com/bytedance/deer-flow), [SearXNG](https://github.com/searxng/searxng), and [Firecrawl](https://github.com/mendableai/firecrawl). Inspect the supplied NetworkChuck demonstration as behavioral context, not evidence of implementation correctness.

Use a fixed evaluation question set with known source evidence. Compare local-model structured-output validity, inspected-source citation coverage, gap follow-up quality, time, network count, memory, cancellation, restart recovery, dependencies and license constraints. Measure a practical bounded adapter before choosing. Do not install every engine or infer small-model performance from upstream marketing.
