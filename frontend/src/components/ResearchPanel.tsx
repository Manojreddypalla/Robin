import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Download, Play, Square, Upload } from "lucide-react";
import { MarkdownMessage } from "./MarkdownMessage";

interface ResearchSource {
  type?: string;
  title?: string;
  url: string;
  snippet?: string;
  inspection_status?: string;
}

interface ResearchState {
  stage?: string;
  search_count?: number;
  max_searches?: number;
  learnings?: string[];
  errors?: { operation?: string; error?: string }[];
  progress?: {
    currentDepth?: number;
    totalDepth?: number;
    currentBreadth?: number;
    totalBreadth?: number;
    totalQueries?: number;
    completedQueries?: number;
    currentQuery?: string;
  };
}

interface ResearchRun {
  id: string;
  query: string;
  mode: string;
  status: string;
  plan?: string[];
  sources: ResearchSource[];
  report_md: string;
  state?: ResearchState;
  created_at: string;
}

export function ResearchPanel({ modelChoice, providerId, modelId }: import("../types").ModelSelection) {
  const [runs, setRuns] = useState<ResearchRun[]>([]);
  const [selected, setSelected] = useState<ResearchRun | null>(null);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("standard");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState("");
  const [traceOpen, setTraceOpen] = useState(false);

  const load = async () => {
    const res = await fetch("/api/research").then((r) => r.json());
    setRuns(res.runs || []);
    if (!selected && res.runs?.length) setSelected(res.runs[0]);
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!selected || selected.status !== "running") return;
    let active = true;
    const poll = async () => {
      try {
        const updated: ResearchRun = await fetch(`/api/research/${selected.id}`).then((r) => r.json());
        if (!active) return;
        setSelected(updated);
        setRuns((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
        if (updated.status !== "running") {
          setBusy(false);
          await load();
        }
      } catch {
        // Keep polling on transient network hiccups while running.
      }
    };
    const timer = window.setInterval(poll, 1000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [selected?.id, selected?.status]);

  const startResearch = async () => {
    if (!query.trim() || busy) return;
    setBusy(true);
    try {
      const res: ResearchRun = await fetch("/api/research/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: query.trim(), mode, model_choice: modelChoice, provider_id: providerId, model_id: modelId, max_iterations: 2 }),
      }).then((r) => r.json());
      setSelected(res);
      setTraceOpen(res.status === "running");
      setRuns((prev) => [res, ...prev.filter((r) => r.id !== res.id)]);
      setQuery("");
      if (res.status !== "running") {
        setBusy(false);
        await load();
      }
    } catch {
      setBusy(false);
    }
  };

  const cancelResearch = async () => {
    if (!selected || selected.status !== "running") return;
    await fetch(`/api/research/cancel/${selected.id}`, { method: "POST" });
  };

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || !files.length || uploading) return;
    setUploading(true);
    setUploadNotice("");
    try {
      const form = new FormData();
      Array.from(files).forEach((f) => form.append("files", f));
      const res = await fetch("/api/vault/ingest/books", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      const saved = Array.isArray(data.files_saved) ? data.files_saved.length : files.length;
      setUploadNotice(`Added ${saved} local file(s) (${data.chunks_indexed ?? 0} chunks indexed).`);
      if (mode === "standard") setMode("local");
    } catch (err) {
      setUploadNotice(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const exportMarkdown = () => {
    if (!selected) return;
    const blob = new Blob([selected.report_md], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `research-${selected.id.slice(0, 8)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ padding: 20, display: "flex", flexDirection: "column", gap: 14, overflowY: "auto", height: "100%" }}>
      <div>
        <h2 style={{ margin: 0 }}>Deep Research Workspace</h2>
        <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.85rem" }}>
          Bounded iterative research across Wikipedia, arXiv, DuckDuckGo, and local books/repos.
        </p>
      </div>

      <div className="card" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input
          className="input"
          placeholder="Research question…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ flex: 1, minWidth: 240 }}
        />
        <select className="select" value={mode} onChange={(e) => setMode(e.target.value)} style={{ width: 150 }}>
          <option value="standard">Standard</option>
          <option value="deep">Deep</option>
          <option value="academic">Academic (arXiv)</option>
          <option value="local">Local Only</option>
          <option value="combined">Combined</option>
        </select>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={startResearch}>
          <Play size={14} /> {busy ? "Researching…" : "Run Research"}
        </button>
        <label className="btn" title="Add PDF, EPUB, MD, or TXT files for local research">
          <Upload size={14} /> {uploading ? "Adding…" : "Add Papers / Books"}
          <input
            type="file"
            multiple
            accept=".pdf,.epub,.md,.txt"
            style={{ display: "none" }}
            disabled={uploading}
            onChange={(e) => {
              void handleUploadFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      {uploadNotice && (
        <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
          {uploadNotice}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "260px 1fr", gap: 14, minHeight: 0, flex: 1 }}>
        <div className="card" style={{ overflowY: "auto", display: "flex", flexDirection: "column", gap: 6 }}>
          <strong>Research History ({runs.length})</strong>
          {runs.map((r) => (
            <button
              key={r.id}
              type="button"
              className="btn"
              onClick={() => setSelected(r)}
              style={{
                justifyContent: "flex-start",
                flexDirection: "column",
                alignItems: "flex-start",
                borderColor: selected?.id === r.id ? "var(--accent)" : "var(--border)",
              }}
            >
              <span style={{ fontSize: "0.82rem", textAlign: "left" }}>{r.query}</span>
              <span style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                {r.mode} · {r.status} · {r.sources.length} sources
              </span>
            </button>
          ))}
        </div>

        {selected ? (
          <div className="card" style={{ overflowY: "auto", display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <strong>{selected.query}</strong>
              <div style={{ display: "flex", gap: 6 }}>
                {selected.status === "running" && (
                  <button type="button" className="btn" onClick={cancelResearch}>
                    <Square size={14} /> Cancel
                  </button>
                )}
                <button type="button" className="btn" onClick={exportMarkdown} disabled={!selected.report_md}>
                  <Download size={14} /> Export .md
                </button>
              </div>
            </div>

            {(selected.status === "running" || (selected.plan && selected.plan.length > 0) || (selected.state?.learnings && selected.state.learnings.length > 0) || selected.sources.length > 0) && (
              <div
                style={{
                  border: "1px solid var(--border)",
                  borderRadius: 8,
                  padding: "8px 12px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                  fontSize: "0.82rem",
                  background: "var(--bg-secondary, rgba(255,255,255,0.02))",
                }}
              >
                <button
                  type="button"
                  onClick={() => setTraceOpen((prev) => !prev)}
                  style={{
                    background: "none",
                    border: "none",
                    padding: 0,
                    color: "inherit",
                    cursor: "pointer",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: 8,
                    width: "100%",
                    textAlign: "left",
                  }}
                >
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
                    {traceOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                    {selected.status === "running" ? "Live Research Activity" : "Research Trace"} · {selected.state?.stage || selected.status}
                  </span>
                  <span style={{ color: "var(--text-muted)", fontSize: "0.78rem" }}>
                    Searches: {selected.state?.search_count ?? 0}/{selected.state?.max_searches ?? 8}
                    {selected.state?.progress?.totalQueries ? ` · Queries: ${selected.state.progress.completedQueries ?? 0}/${selected.state.progress.totalQueries}` : ""}
                    {` · Sources: ${selected.sources.length}`}
                  </span>
                </button>

                {traceOpen && (
                  <>
                    {selected.state?.progress?.currentQuery && selected.status === "running" && (
                      <div style={{ color: "var(--text-secondary)" }}>
                        Current step: <code>{selected.state.progress.currentQuery}</code>
                      </div>
                    )}

                    {selected.plan && selected.plan.length > 0 && (
                      <div style={{ color: "var(--text-secondary)" }}>
                        Queries: {selected.plan.map((q, i) => `${i + 1}. ${q}`).join(" · ")}
                      </div>
                    )}

                    {selected.sources.length > 0 && (
                      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                        <span style={{ color: "var(--text-muted)" }}>Sources ({selected.sources.length}):</span>
                        {selected.sources.slice(0, 8).map((s, idx) => (
                          <div key={s.url + idx} style={{ color: "var(--text-secondary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                            [{s.inspection_status || "discovered"}] {s.title || s.url}
                          </div>
                        ))}
                      </div>
                    )}

                    {selected.state?.learnings && selected.state.learnings.length > 0 && (
                      <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                        <span style={{ color: "var(--text-muted)" }}>Learnings ({selected.state.learnings.length}):</span>
                        {selected.state.learnings.map((item, idx) => (
                          <div key={idx} style={{ color: "var(--text-secondary)" }}>• {item}</div>
                        ))}
                      </div>
                    )}

                    {selected.state?.errors && selected.state.errors.length > 0 && (
                      <div style={{ color: "#f87171" }}>
                        {selected.state.errors.map((e, idx) => (
                          <div key={idx}>{e.operation || "error"}: {e.error}</div>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {selected.report_md ? (
              <MarkdownMessage content={selected.report_md} />
            ) : selected.status === "running" ? (
              <div style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>
                Synthesizing findings as sources are inspected…
              </div>
            ) : null}
          </div>
        ) : (
          <div className="card">Run a research query or select a previous report.</div>
        )}
      </div>
    </div>
  );
}
