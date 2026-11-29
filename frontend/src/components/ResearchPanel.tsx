import { useEffect, useState } from "react";
import { Download, Play } from "lucide-react";
import { MarkdownMessage } from "./MarkdownMessage";

interface ResearchRun {
  id: string;
  query: string;
  mode: string;
  status: string;
  sources: { type: string; title: string; url: string; snippet: string }[];
  report_md: string;
  created_at: string;
}

export function ResearchPanel({ modelChoice, providerId, modelId }: import("../types").ModelSelection) {
  const [runs, setRuns] = useState<ResearchRun[]>([]);
  const [selected, setSelected] = useState<ResearchRun | null>(null);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("standard");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const res = await fetch("/api/research").then((r) => r.json());
    setRuns(res.runs || []);
    if (!selected && res.runs?.length) setSelected(res.runs[0]);
  };

  useEffect(() => {
    load();
  }, []);

  const startResearch = async () => {
    if (!query.trim() || busy) return;
    setBusy(true);
    try {
      const res = await fetch("/api/research/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: query.trim(), mode, model_choice: modelChoice, provider_id: providerId, model_id: modelId, max_iterations: 2 }),
      }).then((r) => r.json());
      setSelected(res);
      setQuery("");
      await load();
    } finally {
      setBusy(false);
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
      </div>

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
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>{selected.query}</strong>
              <button type="button" className="btn" onClick={exportMarkdown}>
                <Download size={14} /> Export .md
              </button>
            </div>
            <MarkdownMessage content={selected.report_md} />
          </div>
        ) : (
          <div className="card">Run a research query or select a previous report.</div>
        )}
      </div>
    </div>
  );
}
