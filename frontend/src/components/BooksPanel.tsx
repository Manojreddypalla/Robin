import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Bookmark,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  FileText,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Search,
  Square,
  X,
} from "lucide-react";
import { api } from "../api";
import type { ChatMessage, PipelineStep } from "../types";
import { MarkdownMessage } from "./MarkdownMessage";
import { PipelineBadge } from "./PipelineBadge";
import { ResizeHandle } from "./ResizeHandle";

interface BookItem {
  id: string;
  title: string;
  author: string;
  filename: string;
  page_count: number;
  toc: { level: number; title: string; page: number }[];
}

interface HighlightBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

interface BookmarkItem {
  id: string;
  page_num: number;
  label: string;
}

const PdfReader = lazy(() => import("./PdfReader"));

export function BooksPanel({ modelChoice, providerId, modelId }: import("../types").ModelSelection) {
  const [books, setBooks] = useState<BookItem[]>([]);
  const [openTabs, setOpenTabs] = useState<BookItem[]>([]);
  const [selected, setSelected] = useState<BookItem | null>(null);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1.4);
  const [fitWidth, setFitWidth] = useState(true);
  const [continuous, setContinuous] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);

  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [leftWidth, setLeftWidth] = useState(() => Number(localStorage.getItem("robin_books_left_w") || "240"));
  const [rightWidth, setRightWidth] = useState(() => Number(localStorage.getItem("robin_books_right_w") || "350"));
  const [leftTab, setLeftTab] = useState<"library" | "toc" | "bookmarks">("library");
  const [showRawText, setShowRawText] = useState(false);
  const [pageText, setPageText] = useState("");
  const [libFilter, setLibFilter] = useState("");

  const [docSearch, setDocSearch] = useState("");
  const [hits, setHits] = useState<{ book: string; page: number; snippet: string }[]>([]);
  const [highlightPage, setHighlightPage] = useState<number | null>(null);
  const [highlights, setHighlights] = useState<HighlightBox[]>([]);
  const [bookmarks, setBookmarks] = useState<BookmarkItem[]>([]);

  // Book-Aware Side Chat
  const [bookThreadId, setBookThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState<PipelineStep[]>([]);
  const [liveAnswer, setLiveAnswer] = useState("");
  const [sourceOnly, setSourceOnly] = useState(true);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/books")
      .then((r) => r.json())
      .then((d) => {
        if (!active) return;
        const list: BookItem[] = d.books || [];
        setBooks(list);
        if (list.length) openBook(list[0]);
      });
    return () => { active = false; };
  }, []);

  const scrollToPage = (p: number) => {
    setPage(p);
    if (continuous) {
      setTimeout(() => {
        document.getElementById(`pdf-page-${p}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 40);
    }
  };

  const openBook = (book: BookItem, targetPage?: number) => {
    setOpenTabs((prev) => (prev.some((b) => b.id === book.id) ? prev : [...prev, book]));
    setSelected(book);
    const savedPage = Number(localStorage.getItem(`robin_book_page_${book.id}`) || "1");
    const p = targetPage || Math.min(book.page_count, Math.max(1, savedPage));
    setHighlights([]);
    setHighlightPage(null);
    scrollToPage(p);
  };

  useEffect(() => {
    if (!selected) return;
    localStorage.setItem(`robin_book_page_${selected.id}`, String(page));
    fetch(`/api/books/${encodeURIComponent(selected.id)}/bookmarks`)
      .then((r) => r.json())
      .then((d) => setBookmarks(d.bookmarks || []))
      .catch(() => {});
    if (showRawText || !selected.filename.toLowerCase().endsWith(".pdf")) {
      fetch(`/api/books/${encodeURIComponent(selected.id)}/pages?start=${page}&end=${page}`)
        .then((r) => r.json())
        .then((d) => setPageText(d.pages?.[0]?.text || ""))
        .catch(() => {});
    }
  }, [selected, page, showRawText]);

  const jumpWithHighlight = async (targetPage: number, querySnippet: string) => {
    if (!selected) return;
    scrollToPage(targetPage);
    if (!querySnippet.trim()) {
      setHighlights([]);
      setHighlightPage(null);
      return;
    }
    try {
      const res = await fetch(
        `/api/books/${encodeURIComponent(selected.id)}/highlights?page=${targetPage}&q=${encodeURIComponent(querySnippet)}`
      ).then((r) => r.json());
      setHighlightPage(targetPage);
      setHighlights(res.boxes || []);
    } catch {
      setHighlights([]);
    }
  };

  const runDocSearch = async () => {
    if (!docSearch.trim() || !selected) return;
    const res = await fetch(
      `/api/books/search/lexical?q=${encodeURIComponent(docSearch)}&book=${encodeURIComponent(selected.filename)}`
    ).then((r) => r.json());
    setHits(res.hits || []);
    if (res.hits?.length) jumpWithHighlight(res.hits[0].page, docSearch);
  };

  const toggleBookmark = async () => {
    if (!selected) return;
    const existing = bookmarks.find((b) => b.page_num === page);
    if (existing) {
      await fetch(`/api/books/bookmarks/${existing.id}`, { method: "DELETE" });
      setBookmarks((prev) => prev.filter((b) => b.id !== existing.id));
    } else {
      const created = await fetch(`/api/books/${encodeURIComponent(selected.id)}/bookmarks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ page_num: page, label: `Page ${page}` }),
      }).then((r) => r.json());
      setBookmarks((prev) => [...prev, created].sort((a, b) => a.page_num - b.page_num));
    }
  };

  const sendBookQuestion = async (overridePrompt?: string) => {
    const q = (overridePrompt ?? chatInput).trim();
    if (!q || !selected || streaming) return;

    let tid = bookThreadId;
    if (!tid) {
      const t = await api.createThread(`Book: ${selected.filename}`, modelChoice);
      tid = t.id;
      setBookThreadId(tid);
    }

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      thread_id: tid,
      role: "user",
      content: q,
      citations: [],
      pipeline_steps: [],
      attachments: [],
      stopped: false,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    if (!overridePrompt) setChatInput("");
    setStreaming(true);
    setLiveSteps([]);
    setLiveAnswer("");

    const ctrl = new AbortController();
    abortRef.current = ctrl;

    const contextualQuery = /\b(this page|current page)\b/i.test(q)
      ? `${q} (referring to ${selected.filename} page ${page})`
      : q;

    try {
      await api.streamChat(
        {
          thread_id: tid,
          message: contextualQuery,
          model_choice: modelChoice,
          provider_id: providerId,
          model_id: modelId,
          agent_mode: "book_search",
          source_only: sourceOnly,
          book_id: selected.id,
          file_context: "",
          folder_context: "",
          attachments: [],
        },
        (ev) => {
          if (ev.type === "step") {
            setLiveSteps((prev) => {
              const idx = prev.findIndex((s) => s.node === ev.node);
              const nextStep: PipelineStep = { node: ev.node, label: ev.label, status: ev.status, detail: (ev as any).detail };
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = nextStep;
                return copy;
              }
              return [...prev, nextStep];
            });
          } else if (ev.type === "token") {
            setLiveAnswer((prev) => prev + ev.content);
          } else if (ev.type === "citations" && ev.citations.length > 0) {
            const first = ev.citations[0] as any;
            if (first.pages?.length) {
              scrollToPage(first.pages[0]);
              setHighlightPage(first.pages[0]);
              setHighlights(first.highlights || []);
            }
          }
        },
        ctrl.signal
      );
    } finally {
      setStreaming(false);
      setLiveSteps([]);
      setLiveAnswer("");
      const detail = await api.getThread(tid);
      setMessages(detail.messages);
    }
  };

  const filteredBooks = books.filter(
    (b) => b.filename.toLowerCase().includes(libFilter.toLowerCase()) || b.title.toLowerCase().includes(libFilter.toLowerCase())
  );
  const isBookmarked = bookmarks.some((b) => b.page_num === page);

  return (
    <div style={{ display: "flex", height: "100%", overflow: "hidden", position: fullscreen ? "fixed" : "relative", inset: fullscreen ? 0 : undefined, zIndex: fullscreen ? 60 : undefined, background: "var(--bg-root)" }}>
      {/* LEFT PANE */}
      {leftOpen && (
        <>
          <div style={{ width: leftWidth, flexShrink: 0, borderRight: "1px solid var(--border)", background: "var(--bg-panel)", display: "flex", flexDirection: "column", padding: 10, gap: 8 }}>
            <div style={{ display: "flex", gap: 4 }}>
              {(["library", "toc", "bookmarks"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  className={`btn ${leftTab === t ? "btn-primary" : ""}`}
                  onClick={() => setLeftTab(t)}
                  style={{ flex: 1, padding: "4px 6px", fontSize: "0.74rem", textTransform: "capitalize" }}
                >
                  {t}
                </button>
              ))}
            </div>

            {leftTab === "library" && (
              <>
                <input
                  className="input"
                  placeholder="Filter books…"
                  value={libFilter}
                  onChange={(e) => setLibFilter(e.target.value)}
                  style={{ padding: "5px 8px", fontSize: "0.8rem" }}
                />
                <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 4 }}>
                  {filteredBooks.map((b) => (
                    <button
                      key={b.id}
                      type="button"
                      onClick={() => openBook(b)}
                      style={{
                        textAlign: "left",
                        padding: "7px 8px",
                        borderRadius: 8,
                        border: `1px solid ${selected?.id === b.id ? "rgba(255,255,255,0.25)" : "transparent"}`,
                        background: selected?.id === b.id ? "var(--bg-elevated)" : "transparent",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        gap: 7,
                      }}
                    >
                      <BookOpen size={14} color="#a3a3a3" style={{ flexShrink: 0 }} />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: "0.8rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{b.filename}</div>
                        <div style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>{b.page_count} pages</div>
                      </div>
                    </button>
                  ))}
                </div>
              </>
            )}

            {leftTab === "toc" && (
              <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 3 }}>
                {selected?.toc.length ? (
                  selected.toc.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => { scrollToPage(item.page); setHighlights([]); }}
                      style={{
                        textAlign: "left",
                        background: "transparent",
                        border: "none",
                        padding: `4px 6px 4px ${Math.min(item.level, 4) * 10}px`,
                        fontSize: "0.78rem",
                        color: "var(--text-secondary)",
                        cursor: "pointer",
                        borderRadius: 6,
                      }}
                    >
                      {item.title} <span style={{ color: "var(--text-muted)" }}>p.{item.page}</span>
                    </button>
                  ))
                ) : (
                  <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", padding: 8 }}>No embedded TOC in this PDF.</div>
                )}
              </div>
            )}

            {leftTab === "bookmarks" && (
              <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 4 }}>
                {bookmarks.length === 0 ? (
                  <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", padding: 8 }}>No bookmarks yet.</div>
                ) : (
                  bookmarks.map((bm) => (
                    <button key={bm.id} type="button" className="btn" onClick={() => scrollToPage(bm.page_num)} style={{ justifyContent: "space-between", fontSize: "0.78rem" }}>
                      <span>{bm.label}</span>
                      <span>p.{bm.page_num}</span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
          <ResizeHandle
            side="left"
            onDelta={(dx) =>
              setLeftWidth((w) => {
                const next = Math.min(460, Math.max(180, w + dx));
                localStorage.setItem("robin_books_left_w", String(next));
                return next;
              })
            }
          />
        </>
      )}

      {/* CENTER PANE: Microsoft Edge-style Vertical Continuous PDF Reader */}
      <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", background: "#2b2b2b" }}>
        {openTabs.length > 0 && (
          <div style={{ display: "flex", alignItems: "center", gap: 2, padding: "4px 8px 0", background: "var(--bg-panel)", borderBottom: "1px solid var(--border)", overflowX: "auto" }}>
            {openTabs.map((b) => (
              <div
                key={b.id}
                onClick={() => openBook(b)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "5px 10px",
                  fontSize: "0.78rem",
                  borderRadius: "8px 8px 0 0",
                  background: selected?.id === b.id ? "#2b2b2b" : "transparent",
                  border: selected?.id === b.id ? "1px solid var(--border)" : "1px solid transparent",
                  borderBottom: "none",
                  cursor: "pointer",
                  maxWidth: 190,
                }}
              >
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{b.filename}</span>
                {openTabs.length > 1 && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      const next = openTabs.filter((x) => x.id !== b.id);
                      setOpenTabs(next);
                      if (selected?.id === b.id && next.length) openBook(next[0]);
                    }}
                    style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "var(--text-muted)" }}
                  >
                    <X size={12} />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Toolbar */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, padding: "6px 12px", borderBottom: "1px solid var(--border)", background: "var(--bg-panel)", flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <button type="button" className="btn" style={{ padding: "4px 7px" }} onClick={() => setLeftOpen((v) => !v)} title="Toggle sidebar">
              {leftOpen ? <PanelLeftClose size={14} /> : <PanelLeftOpen size={14} />}
            </button>
            <button type="button" className="btn" style={{ padding: "4px 7px" }} disabled={!selected || page <= 1} onClick={() => { scrollToPage(Math.max(1, page - 1)); setHighlights([]); }}>
              <ChevronLeft size={14} />
            </button>
            <input
              type="number"
              aria-label="Book page number"
              className="input"
              min={1}
              max={selected?.page_count || 1}
              value={page}
              onChange={(e) => { scrollToPage(Math.min(selected?.page_count || 1, Math.max(1, Number(e.target.value) || 1))); setHighlights([]); }}
              style={{ width: 62, padding: "3px 6px", fontSize: "0.8rem" }}
            />
            <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>/ {selected?.page_count || 0}</span>
            <button type="button" className="btn" style={{ padding: "4px 7px" }} disabled={!selected || page >= (selected?.page_count || 1)} onClick={() => { scrollToPage(Math.min(selected?.page_count || 1, page + 1)); setHighlights([]); }}>
              <ChevronRight size={14} />
            </button>
            <button type="button" className="btn" style={{ padding: "4px 8px", fontSize: "0.75rem" }} onClick={() => setContinuous((v) => !v)}>
              {continuous ? "Vertical Scroll" : "Single Page"}
            </button>
            <button type="button" className="btn" style={{ padding: "4px 8px", fontSize: "0.75rem" }} onClick={() => setFitWidth((v) => !v)}>
              {fitWidth ? "Fit Width" : `${zoom.toFixed(1)}x`}
            </button>
            {!fitWidth && (
              <select className="select" value={String(zoom)} onChange={(e) => setZoom(Number(e.target.value))} style={{ width: 68, padding: "3px 5px", fontSize: "0.74rem" }}>
                <option value="1">1.0x</option>
                <option value="1.4">1.4x</option>
                <option value="1.8">1.8x</option>
                <option value="2.2">2.2x</option>
              </select>
            )}
            <button type="button" className="btn" style={{ padding: "4px 7px", color: isBookmarked ? "#fbbf24" : undefined }} onClick={toggleBookmark} title="Bookmark page">
              <Bookmark size={14} fill={isBookmarked ? "#fbbf24" : "none"} />
            </button>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <input
              className="input"
              placeholder="Find in book…"
              value={docSearch}
              onChange={(e) => setDocSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && runDocSearch()}
              style={{ width: 140, padding: "3px 8px", fontSize: "0.78rem" }}
            />
            <button type="button" className="btn" style={{ padding: "4px 8px" }} onClick={runDocSearch}><Search size={13} /></button>
            <button type="button" className="btn" style={{ padding: "4px 8px", fontSize: "0.75rem" }} onClick={() => setShowRawText((v) => !v)} title="Inspect extracted text"><FileText size={13} /></button>
            <button type="button" className="btn" style={{ padding: "4px 7px" }} onClick={() => setFullscreen((v) => !v)} title="Toggle fullscreen">{fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}</button>
            <button type="button" className="btn" style={{ padding: "4px 7px" }} onClick={() => setRightOpen((v) => !v)} title="Toggle Book Chat">{rightOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}</button>
          </div>
        </div>

        {hits.length > 0 && (
          <div style={{ display: "flex", gap: 6, padding: "5px 12px", background: "#202020", borderBottom: "1px solid var(--border)", overflowX: "auto" }}>
            <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>Matches:</span>
            {hits.map((h, i) => (
              <button key={i} type="button" className="badge badge-warn" style={{ border: "none", cursor: "pointer" }} onClick={() => jumpWithHighlight(h.page, docSearch)}>
                p.{h.page}
              </button>
            ))}
            <button type="button" onClick={() => { setHits([]); setHighlights([]); setHighlightPage(null); }} style={{ background: "none", border: "none", color: "var(--text-muted)", cursor: "pointer", fontSize: "0.74rem" }}>Clear</button>
          </div>
        )}

        {/* Vertical Continuous / Single Page PDF Viewport */}
        <div className="book-reader-scroll" style={{ flex: 1, overflow: "auto", display: "flex", flexDirection: "column", alignItems: "center", padding: "16px 14px", gap: 16 }}>
          {selected ? (
            <>
              {selected.filename.toLowerCase().endsWith(".pdf") ? (
                <Suspense fallback={<div role="status">Loading PDF reader…</div>}>
                  <PdfReader
                    bookId={selected.id} page={page} zoom={zoom} fitWidth={fitWidth}
                    continuous={continuous} highlightPage={highlightPage} highlights={highlights}
                    onVisiblePage={(visiblePage) => { if (continuous) setPage(visiblePage); }}
                  />
                </Suspense>
              ) : <pre style={{ whiteSpace: "pre-wrap", width: "100%" }}>{pageText}</pre>}
              {showRawText && selected.filename.toLowerCase().endsWith(".pdf") && (
                <pre style={{ width: "100%", maxWidth: 860, margin: 0, padding: 12, background: "var(--bg-panel)", borderRadius: 8, border: "1px solid var(--border)", whiteSpace: "pre-wrap", fontSize: "0.8rem" }}>
                  {pageText}
                </pre>
              )}
            </>
          ) : (
            <div style={{ color: "var(--text-muted)", marginTop: 40 }}>Select a book from the library to start reading.</div>
          )}
        </div>
      </div>

      {/* RIGHT PANE: Book-Aware Side Chat */}
      {rightOpen && (
        <>
          <ResizeHandle
            side="right"
            onDelta={(dx) =>
              setRightWidth((w) => {
                const next = Math.min(620, Math.max(240, w + dx));
                localStorage.setItem("robin_books_right_w", String(next));
                return next;
              })
            }
          />
          <div style={{ width: rightWidth, flexShrink: 0, borderLeft: "1px solid var(--border)", background: "var(--bg-panel)", display: "flex", flexDirection: "column" }}>
            <div style={{ padding: "10px 12px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div>
                <strong style={{ fontSize: "0.86rem" }}>Book Assistant</strong>
                <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                  {selected ? `${selected.filename} · p.${page}` : "No book active"}
                </div>
              </div>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: "0.74rem", color: "var(--text-secondary)", cursor: "pointer" }}>
                <input type="checkbox" checked={sourceOnly} onChange={(e) => setSourceOnly(e.target.checked)} />
                Source-only
              </label>
            </div>

            <div style={{ flex: 1, overflowY: "auto", padding: 12, display: "flex", flexDirection: "column", gap: 12 }}>
              {messages.length === 0 && !streaming && (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                    Ask anything about <strong>{selected?.filename || "this book"}</strong>. Citations jump to the exact page & highlight the proof.
                  </div>
                  {["Give me the table of contents / index of this book", "Explain this page", "Give me revision notes from page 1 to 3"].map((q) => (
                    <button key={q} type="button" className="btn" style={{ justifyContent: "flex-start", fontSize: "0.77rem" }} onClick={() => sendBookQuestion(q)}>
                      {q}
                    </button>
                  ))}
                </div>
              )}

              {messages.map((m) => (
                <div key={m.id} style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                  {m.role === "assistant" && m.pipeline_steps?.length > 0 && <PipelineBadge steps={m.pipeline_steps} />}
                  <div className={`msg-bubble ${m.role === "user" ? "msg-user" : "msg-assistant"}`} style={{ fontSize: "0.85rem", padding: m.role === "user" ? "8px 12px" : 0 }}>
                    {m.role === "user" ? m.content : <MarkdownMessage content={m.content} />}
                  </div>
                  {m.citations?.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                      {m.citations.map((c, idx) =>
                        c.pages.map((p) => (
                          <button key={`${idx}-${p}`} type="button" className="badge badge-warn" style={{ border: "none", cursor: "pointer" }} onClick={() => jumpWithHighlight(p, c.snippet || "")}>
                            Proof: p.{p}
                          </button>
                        ))
                      )}
                    </div>
                  )}
                </div>
              ))}

              {streaming && (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <PipelineBadge steps={liveSteps} />
                  <div style={{ fontSize: "0.85rem" }}>
                    <MarkdownMessage content={(liveAnswer || "Thinking…") + " ▌"} />
                  </div>
                </div>
              )}
            </div>

            <div style={{ padding: 10, borderTop: "1px solid var(--border)" }}>
              <div className="composer-pill" style={{ borderRadius: 18, padding: "6px 8px" }}>
                <textarea
                  rows={1}
                  placeholder={`Ask about ${selected?.filename || "book"}…`}
                  value={chatInput}
                  disabled={streaming || !selected}
                  onChange={(e) => setChatInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendBookQuestion();
                    }
                  }}
                  style={{ flex: 1, background: "transparent", border: "none", outline: "none", resize: "none", fontSize: "0.85rem", padding: "4px 6px" }}
                />
                {streaming ? (
                  <button type="button" className="composer-send-btn" style={{ width: 28, height: 28, background: "#ef4444", color: "#fff" }} onClick={() => abortRef.current?.abort()}>
                    <Square size={11} fill="#fff" />
                  </button>
                ) : (
                  <button type="button" className="composer-send-btn" style={{ width: 28, height: 28 }} disabled={!chatInput.trim() || !selected} onClick={() => sendBookQuestion()}>
                    <ArrowUp size={14} />
                  </button>
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
