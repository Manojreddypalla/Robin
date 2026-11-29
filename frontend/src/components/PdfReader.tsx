import { useEffect, useRef, useState } from "react";
import {
  getDocument, GlobalWorkerOptions, TextLayer,
  type PDFDocumentProxy, type RenderTask,
} from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import "pdfjs-dist/web/pdf_viewer.css";
import "./pdf-reader.css";

GlobalWorkerOptions.workerSrc = workerUrl;

interface HighlightBox { x0: number; y0: number; x1: number; y1: number }
interface ReaderProps {
  bookId: string;
  page: number;
  zoom: number;
  fitWidth: boolean;
  continuous: boolean;
  highlightPage: number | null;
  highlights: HighlightBox[];
  onVisiblePage: (page: number) => void;
}

function PdfPage({ pdf, pageNumber, current, zoom, fitWidth, highlights, onVisiblePage }: {
  pdf: PDFDocumentProxy; pageNumber: number; current: boolean;
  zoom: number; fitWidth: boolean; highlights: HighlightBox[];
  onVisiblePage: (page: number) => void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textRef = useRef<HTMLDivElement>(null);
  const visibleCallback = useRef(onVisiblePage);
  visibleCallback.current = onVisiblePage;
  const [near, setNear] = useState(false);
  const [availableWidth, setAvailableWidth] = useState(700);
  const [dimensions, setDimensions] = useState({ width: 700, height: 990, rotation: 0 });
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const active = near || current;

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const scrollRoot = host.closest(".book-reader-scroll");
    const prefetch = new IntersectionObserver(entries => setNear(entries[0].isIntersecting), {
      root: scrollRoot, rootMargin: "700px 0px",
    });
    const visibility = new IntersectionObserver(entries => {
      if (entries[0].isIntersecting && entries[0].intersectionRatio >= 0.5) {
        visibleCallback.current(pageNumber);
      }
    }, { root: scrollRoot, threshold: [0.5] });
    const resize = new ResizeObserver(entries => setAvailableWidth(entries[0].contentRect.width));
    prefetch.observe(host);
    visibility.observe(host);
    if (scrollRoot) resize.observe(scrollRoot);
    return () => { prefetch.disconnect(); visibility.disconnect(); resize.disconnect(); };
  }, [pageNumber]);

  useEffect(() => {
    if (!active) {
      if (canvasRef.current) { canvasRef.current.width = 0; canvasRef.current.height = 0; }
      textRef.current?.replaceChildren();
      setReady(false);
      return;
    }
    let disposed = false;
    let render: RenderTask | undefined;
    let layer: TextLayer | undefined;
    setReady(false);
    setError("");
    const paint = async () => {
      const pdfPage = await pdf.getPage(pageNumber);
      if (disposed || !canvasRef.current || !textRef.current) return;
      const base = pdfPage.getViewport({ scale: 1 });
      const scale = fitWidth ? Math.min(Math.max(160, availableWidth - 28), 860) / base.width : zoom;
      const viewport = pdfPage.getViewport({ scale });
      const canvas = canvasRef.current;
      const text = textRef.current;
      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(viewport.width * pixelRatio);
      canvas.height = Math.floor(viewport.height * pixelRatio);
      canvas.style.width = `${viewport.width}px`;
      canvas.style.height = `${viewport.height}px`;
      text.replaceChildren();
      text.style.setProperty("--scale-factor", String(scale));
      text.style.setProperty("--total-scale-factor", String(scale));
      setDimensions({ width: viewport.width, height: viewport.height, rotation: pdfPage.rotate });
      render = pdfPage.render({ canvas, viewport, transform: pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0] });
      await render.promise;
      if (disposed) return;
      const textContent = await pdfPage.getTextContent();
      if (disposed) return;
      layer = new TextLayer({ textContentSource: textContent, container: text, viewport });
      await layer.render();
      if (!disposed) setReady(true);
    };
    paint().catch(reason => {
      if (!disposed && reason.name !== "RenderingCancelledException") setError(String(reason));
    });
    return () => { disposed = true; render?.cancel(); layer?.cancel(); };
  }, [pdf, pageNumber, active, availableWidth, zoom, fitWidth]);

  return (
    <div ref={hostRef} id={`pdf-page-${pageNumber}`} className="robin-pdf-page"
      data-page={pageNumber} data-rendered={ready}
      style={{ width: dimensions.width, height: dimensions.height }}>
      <canvas ref={canvasRef} aria-label={`PDF page ${pageNumber}`} />
      <div ref={textRef} className="textLayer" />
      {!ready && <div className="pdf-page-placeholder">{error || `Loading page ${pageNumber}…`}</div>}
      {ready && dimensions.rotation === 0 && highlights.map((box, index) => (
        <div key={index} className="pdf-evidence-highlight" style={{
          left: `${box.x0 * 100}%`, top: `${box.y0 * 100}%`,
          width: `${(box.x1 - box.x0) * 100}%`, height: `${(box.y1 - box.y0) * 100}%`,
        }} />
      ))}
      {highlights.length > 0 && dimensions.rotation !== 0 && <div className="pdf-page-placeholder">Precise highlighting is unavailable for this rotated page.</div>}
    </div>
  );
}

export default function PdfReader(props: ReaderProps) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState("");
  const requestedPage = useRef(props.page);
  requestedPage.current = props.page;
  useEffect(() => {
    setPdf(null);
    setError("");
    const task = getDocument({ url: `/api/books/${encodeURIComponent(props.bookId)}/original` });
    let alive = true;
    task.promise.then(document => {
      if (!alive) return;
      setPdf(document);
      requestAnimationFrame(() => documentElementForPage(requestedPage.current)?.scrollIntoView({ block: "start" }));
    }).catch(reason => { if (alive) setError(String(reason)); });
    return () => { alive = false; void task.destroy(); };
  }, [props.bookId]);
  if (error) return <div role="alert" className="card">Could not open the original PDF: {error}</div>;
  if (!pdf) return <div role="status">Opening original PDF…</div>;
  const pages = props.continuous ? Array.from({ length: pdf.numPages }, (_, index) => index + 1) : [props.page];
  return <>{pages.map(number => <PdfPage key={number} pdf={pdf} pageNumber={number}
    current={number === props.page} zoom={props.zoom} fitWidth={props.fitWidth}
    highlights={number === props.highlightPage ? props.highlights : []}
    onVisiblePage={props.onVisiblePage} />)}</>;
}

function documentElementForPage(page: number) {
  return document.getElementById(`pdf-page-${page}`);
}
