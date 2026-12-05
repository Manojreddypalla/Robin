# Reader dependency notices

## Repository agent and extraction

Robin executes OpenCode 1.19.6 (MIT), uses GitIngest 0.3.1 (MIT), and uses ollama-ai-provider-v2 2.0.0 (Apache-2.0) for native local-model transport. Sources: https://github.com/anomalyco/opencode, https://github.com/coderamp-labs/gitingest, and https://github.com/opencomp-eu/ollama-ai-provider-v2. License copies are retained in docs/licenses/OPENCODE-LICENSE.txt, GITINGEST-LICENSE.txt and OLLAMA-AI-PROVIDER-LICENSE.txt. The engine lockfile records dependency versions and integrity. Robin's provider wrapper supplies bounded request context/output settings; the upstream runtime is installed rather than copied into a custom reasoning loop. The additional local Python AST map is Robin code; it does not embed Aider implementation code.

## Open-source research engine

Robin includes and executes dzhng/deep-research at commit 1f8f3e285bbc23e80b98a66a64effab9069f3ad4, Copyright (c) 2025 David Zhang, under the MIT license. The full license is retained in ../backend/research_engine/vendor/dzhng/LICENSE. Source: https://github.com/dzhng/deep-research/tree/1f8f3e285bbc23e80b98a66a64effab9069f3ad4. Adaptations are recorded in UPSTREAM.json. The npm lockfile identifies worker dependency versions; their licenses accompany installed packages.

## PDF reader

The existing Books workspace now uses pdfjs-dist 6.5.438 for original-PDF rendering and selectable text. The full upstream Apache-2.0 license is retained in licenses/PDFJS-LICENSE.txt. Source: https://github.com/mozilla/pdf.js.

The current PyMuPDF extraction and citation implementation is retained. Its upstream AGPL/commercial licensing must be included in the full dependency review before distribution. This document is a record of the reader integration, not a complete license audit of the project or proposed research/memory engines.
