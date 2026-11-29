import { useEffect, useState } from "react";
import { Plug, Play, ShieldCheck, Terminal } from "lucide-react";

export function McpAgentsPanel() {
  const [servers, setServers] = useState<any[]>([]);
  const [extAgents, setExtAgents] = useState<any[]>([]);
  const [probeResult, setProbeResult] = useState<string>("");
  const [extPrompt, setExtPrompt] = useState("");
  const [extOutput, setExtOutput] = useState("");
  const [extAgentId, setExtAgentId] = useState("codex");

  const load = async () => {
    const [s, a] = await Promise.all([
      fetch("/api/mcp/servers").then((r) => r.json()),
      fetch("/api/external-agents").then((r) => r.json()),
    ]);
    setServers(s.servers || []);
    setExtAgents(a.agents || []);
  };

  useEffect(() => {
    load();
  }, []);

  const testServer = async (id: string) => {
    setProbeResult("Connecting via official MCP SDK…");
    const res = await fetch(`/api/mcp/servers/${id}/test`, { method: "POST" }).then((r) => r.json());
    setProbeResult(JSON.stringify(res, null, 2));
  };

  const runExt = async (confirmed: boolean) => {
    if (!extPrompt.trim()) return;
    const res = await fetch("/api/external-agents/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ agent_id: extAgentId, prompt: extPrompt.trim(), confirmed }),
    }).then((r) => r.json());
    setExtOutput(JSON.stringify(res, null, 2));
  };

  return (
    <div style={{ padding: 24, maxWidth: 980, margin: "0 auto", width: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 16 }}>
      <div>
        <h2 style={{ margin: 0 }}>MCP Client & External CLI Agents</h2>
        <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.85rem" }}>
          Connect to standalone MCP servers via the official MCP SDK, or invoke installed external coding agents (e.g. Codex CLI).
        </p>
      </div>

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <strong><Plug size={15} /> Registered MCP Servers ({servers.length})</strong>
        {servers.map((s) => (
          <div key={s.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: 10, background: "var(--bg-root)", borderRadius: 8, border: "1px solid var(--border)" }}>
            <div>
              <strong>{s.name}</strong> <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>({s.transport})</span>
              <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", fontFamily: "monospace" }}>
                {s.command_or_url} {s.args.join(" ")}
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <span className={`badge ${s.approved ? "badge-ok" : "badge-warn"}`}>
                <ShieldCheck size={11} /> {s.approved ? "Approved" : "Needs Approval"}
              </span>
              <button type="button" className="btn btn-primary" onClick={() => testServer(s.id)}>
                <Play size={13} /> Test & Discover Tools
              </button>
            </div>
          </div>
        ))}
        {probeResult && (
          <pre style={{ margin: 0, padding: 12, background: "var(--bg-root)", borderRadius: 8, fontSize: "0.78rem", overflowX: "auto" }}>
            {probeResult}
          </pre>
        )}
      </div>

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <strong><Terminal size={15} /> External CLI Agents</strong>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {extAgents.map((a) => (
            <span key={a.id} className={`badge ${a.installed ? "badge-ok" : "badge-err"}`}>
              {a.label}: {a.installed ? "Installed" : "Not Found"}
            </span>
          ))}
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <select className="select" value={extAgentId} onChange={(e) => setExtAgentId(e.target.value)} style={{ width: 170 }}>
            {extAgents.map((a) => (
              <option key={a.id} value={a.id}>{a.label}</option>
            ))}
          </select>
          <input
            className="input"
            placeholder="Task prompt for external agent (runs in workspace/ after confirmation)…"
            value={extPrompt}
            onChange={(e) => setExtPrompt(e.target.value)}
          />
          <button type="button" className="btn" onClick={() => runExt(false)}>Preview</button>
          <button type="button" className="btn btn-danger" onClick={() => runExt(true)}>Approve & Run</button>
        </div>
        {extOutput && (
          <pre style={{ margin: 0, padding: 12, background: "var(--bg-root)", borderRadius: 8, fontSize: "0.78rem", overflowX: "auto" }}>
            {extOutput}
          </pre>
        )}
      </div>
    </div>
  );
}
