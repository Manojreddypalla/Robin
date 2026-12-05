# Reader integration — initial decision

Reviewed upstream README for [EmbedPDF](https://github.com/embedpdf/embed-pdf-viewer), and the current [PDF.js repository](https://github.com/mozilla/pdf.js) plus [official rendering examples](https://mozilla.github.io/pdf.js/examples/). Inspected the installed PDF.js text-layer declarations and Apache-2.0 license.

The first runnable slice integrates pdfjs-dist 6.5.438 directly: worker rendering, selectable text layer, fit-width sizing, page navigation, zoom and temporary evidence overlays. It uses a reusable renderer, not a new rendering engine. This is a first reader integration, not the requested complete reading application. It does not establish that PDF.js is preferable to EmbedPDF after a full comparison.

Full EmbedPDF React API/annotation evaluation and Foliate.js/Readest source and license review remain pending. Bookmarks, annotations, persistent position, thumbnails, continuous/two-page modes, TOC, themes, EPUB and keyboard navigation are not completed. Current overlay projection is enabled only on unrotated pages. Rotated/cropped coordinate verification, printed labels, evidence navigation and passage-level scrolling need fixtures and additional implementation.

Browser verification found the original iframe preview blank in headless Chromium; the PDF.js integration was then verified by waiting for rendered page pixels, text-layer spans and evidence rectangles, and visually inspecting a screenshot of actual book page 138.
