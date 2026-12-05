# Third-party dependencies

- PDF.js / pdfjs-dist 6.5.438: Apache-2.0. Source https://github.com/mozilla/pdf.js. Full license copied into docs/licenses/PDFJS-LICENSE.txt. Retain upstream notices when redistributing bundled artifacts.
- PyMuPDF 1.27.1: upstream uses AGPL/commercial licensing. Existing extraction code was replaced with a small new integration; no assertion of permissive redistribution is made. Complete license/dependency review before distribution.
- pgvector 0.8.2 PostgreSQL extension: source https://github.com/pgvector/pgvector. Database image and extension are separate from application code. Record image digest and full license inventory before release.

This is an initial dependency record, not a completed license audit of all Python/npm transitive packages or proposed upstream engines. No Readest, Foliate, EmbedPDF or research-engine source code has been copied into the clean application.
