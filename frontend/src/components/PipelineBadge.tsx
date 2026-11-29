import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Loader2, XCircle } from "lucide-react";
import type { PipelineStep } from "../types";

export function PipelineBadge({ steps }: { steps: PipelineStep[] }) {
  const [expanded, setExpanded] = useState(true);
  if (!steps || steps.length === 0) return null;

  const isRunning = steps.some((s) => s.status === "running");

  return (
    <div style={{ marginBottom: 4 }}>
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        style={{
          background: "transparent",
          border: "none",
          padding: "2px 0",
          fontSize: "0.74rem",
          color: "var(--text-muted)",
          display: "inline-flex",
          alignItems: "center",
          gap: 5,
          cursor: "pointer",
        }}
      >
        {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        <span>{isRunning ? "Working…" : `Completed ${steps.length} step${steps.length > 1 ? "s" : ""}`}</span>
      </button>

      {expanded && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 4, paddingLeft: 6, borderLeft: "1px solid var(--border)" }}>
          {steps.map((s) => {
            const color = s.status === "done" ? "#34d399" : s.status === "error" ? "#f87171" : "#fbbf24";
            return (
              <div
                key={s.node}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: "0.74rem",
                  color: "var(--text-secondary)",
                }}
              >
                {s.status === "running" && <Loader2 size={12} color={color} className="spin" />}
                {s.status === "done" && <CheckCircle2 size={12} color={color} />}
                {s.status === "error" && <XCircle size={12} color={color} />}
                <span style={{ fontWeight: 500 }}>{s.label}</span>
                {s.detail && <span style={{ color: "var(--text-muted)" }}>— {s.detail}</span>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
