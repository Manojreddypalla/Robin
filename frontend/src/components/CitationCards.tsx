import { useState } from "react";
import { BookOpen, Brain, ChevronDown, ChevronRight, Code2, ExternalLink, Globe, Newspaper } from "lucide-react";
import type { Citation } from "../types";

function citationIcon(type: Citation["type"]) {
  switch (type) {
    case "book":
      return <BookOpen size={13} color="#facc15" />;
    case "repo":
      return <Code2 size={13} color="#38bdf8" />;
    case "news":
      return <Newspaper size={13} color="#fb923c" />;
    case "memory":
      return <Brain size={13} color="#c084fc" />;
    default:
      return <Globe size={13} color="#4ade80" />;
  }
}

export function CitationCards({ citations }: { citations: Citation[] }) {
  const [open, setOpen] = useState(false);
  if (!citations || citations.length === 0) return null;

  return (
    <div style={{ marginTop: 6 }}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        style={{
          background: "transparent",
          border: "1px solid var(--border)",
          borderRadius: 8,
          padding: "4px 10px",
          fontSize: "0.78rem",
          color: "var(--text-secondary)",
          display: "inline-flex",
          alignItems: "center",
          gap: 6,
          cursor: "pointer",
        }}
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <span>{citations.length} Source Citation{citations.length > 1 ? "s" : ""}</span>
      </button>

      {open && (
        <div
          style={{
            marginTop: 8,
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))",
            gap: 8,
          }}
        >
          {citations.map((c, idx) => (
            <div
              key={`${c.title}-${idx}`}
              style={{
                background: "var(--bg-root)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                padding: "8px 10px",
                fontSize: "0.78rem",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
                {citationIcon(c.type)}
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", flex: 1 }}>
                  {c.title}
                </span>
                {c.url && (
                  <a href={c.url} target="_blank" rel="noreferrer" title="Open source">
                    <ExternalLink size={12} color="var(--accent)" />
                  </a>
                )}
              </div>
              {c.pages && c.pages.length > 0 && (
                <div style={{ color: "#facc15", marginTop: 3, fontSize: "0.73rem" }}>
                  Pages: {c.pages.map((p) => `p.${p}`).join(", ")}
                </div>
              )}
              <div style={{ color: "var(--text-muted)", marginTop: 2, fontSize: "0.72rem", wordBreak: "break-all" }}>
                {c.source}
              </div>
              {c.snippet && (
                <div style={{ color: "var(--text-secondary)", marginTop: 5, fontSize: "0.74rem", lineHeight: 1.4 }}>
                  {c.snippet.slice(0, 160)}
                  {c.snippet.length > 160 ? "…" : ""}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
