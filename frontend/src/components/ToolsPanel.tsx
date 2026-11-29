import { useEffect, useState } from "react";
import { Play, ShieldCheck, ShieldAlert } from "lucide-react";
import { api } from "../api";
import type { ToolInfo } from "../types";

export function ToolsPanel() {
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [selected, setSelected] = useState<ToolInfo | null>(null);
  const [argsText, setArgsText] = useState("{}");
  const [output, setOutput] = useState("");
  const [pendingConfirm, setPendingConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.listTools().then((r) => {
      setTools(r.tools);
      if (r.tools.length > 0) {
        setSelected(r.tools[0]);
        setArgsText(JSON.stringify(Object.fromEntries(Object.keys(r.tools[0].args).map((k) => [k, ""])), null, 2));
      }
    });
  }, []);

  const selectTool = (t: ToolInfo) => {
    setSelected(t);
    setOutput("");
    setPendingConfirm(false);
    setArgsText(JSON.stringify(Object.fromEntries(Object.keys(t.args).map((k) => [k, ""])), null, 2));
  };

  const runTool = async (confirmed = false) => {
    if (!selected) return;
    setBusy(true);
    setOutput("");
    try {
      const parsed = JSON.parse(argsText || "{}");
      const res = await api.executeTool(selected.name, parsed, confirmed);
      if (res.requires_confirmation) {
        setPendingConfirm(true);
        setOutput(res.summary || "Confirmation required.");
      } else {
        setPendingConfirm(false);
        setOutput(res.output || "(empty output)");
      }
    } catch (e) {
      setOutput(`Error: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ padding: 24, maxWidth: 960, margin: "0 auto", width: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 16 }}>
      <div>
        <h2 style={{ margin: 0 }}>Tools & Sandboxed MCP</h2>
        <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.86rem" }}>
          Inspect available MCP tools. Filesystem writes and shell commands are jailed to <code>workspace/</code> and require explicit confirmation.
        </p>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: 10 }}>
        {tools.map((t) => (
          <button
            key={t.name}
            type="button"
            onClick={() => selectTool(t)}
            className="card"
            style={{
              textAlign: "left",
              cursor: "pointer",
              borderColor: selected?.name === t.name ? "var(--accent)" : "var(--border)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
              <strong style={{ fontSize: "0.9rem" }}>{t.name}</strong>
              {t.requires_confirmation ? (
                <span className="badge badge-warn"><ShieldAlert size={11} /> Confirm</span>
              ) : (
                <span className="badge badge-ok"><ShieldCheck size={11} /> Safe</span>
              )}
            </div>
            <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)", marginTop: 6 }}>
              {t.description}
            </div>
          </button>
        ))}
      </div>

      {selected && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ fontWeight: 600 }}>Test Tool: <code>{selected.name}</code></div>
          <textarea
            className="textarea"
            rows={4}
            value={argsText}
            onChange={(e) => setArgsText(e.target.value)}
            style={{ fontFamily: "monospace" }}
          />
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => runTool(false)}>
              <Play size={14} /> {busy ? "Running…" : "Execute"}
            </button>
            {pendingConfirm && (
              <button type="button" className="btn btn-danger" disabled={busy} onClick={() => runTool(true)}>
                Confirm & Run
              </button>
            )}
          </div>
          {output && (
            <pre style={{ background: "var(--bg-root)", padding: 12, borderRadius: 8, border: "1px solid var(--border)", overflowX: "auto", fontSize: "0.82rem", margin: 0 }}>
              {output}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
