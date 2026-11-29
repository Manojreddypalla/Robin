import { useEffect, useState } from "react";
import { Cpu, Download, RefreshCw, Trash2 } from "lucide-react";

export function ModelsHealthPanel() {
  const [inv, setInv] = useState<any>(null);
  const [metrics, setMetrics] = useState<any[]>([]);
  const [pullModelName, setPullModelName] = useState("qwen3:4b");
  const [pullStatus, setPullStatus] = useState<string>("");
  const [pulling, setPulling] = useState(false);

  const load = async () => {
    const [m1, m2] = await Promise.all([
      fetch("/api/models").then((r) => r.json()),
      fetch("/api/models/metrics").then((r) => r.json()),
    ]);
    setInv(m1);
    setMetrics(m2.metrics || []);
  };

  useEffect(() => {
    load();
  }, []);

  const handlePull = async (name = pullModelName) => {
    if (!name.trim() || pulling) return;
    setPulling(true);
    setPullStatus(`Starting pull for ${name.trim()}…`);
    try {
      const res = await fetch("/api/models/ollama/pull", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: name.trim() }),
      });
      if (!res.body) throw new Error("No stream body");
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n\n");
        buf = lines.pop() ?? "";
        for (const chunk of lines) {
          for (const ln of chunk.split("\n")) {
            if (ln.startsWith("data: ")) {
              try {
                const ev = JSON.parse(ln.slice(6));
                if (ev.error) setPullStatus(`Error: ${ev.error}`);
                else if (ev.total && ev.completed) {
                  const pct = Math.round((ev.completed / ev.total) * 100);
                  setPullStatus(`${ev.status || "downloading"}: ${pct}%`);
                } else if (ev.status) {
                  setPullStatus(ev.status);
                }
              } catch {
                // ignore
              }
            }
          }
        }
      }
      await load();
    } catch (e) {
      setPullStatus(`Error: ${(e as Error).message}`);
    } finally {
      setPulling(false);
    }
  };

  const handleDelete = async (name: string) => {
    await fetch(`/api/models/ollama/${encodeURIComponent(name)}`, { method: "DELETE" });
    await load();
  };

  if (!inv) return <div style={{ padding: 24 }}>Inspecting hardware & local runtimes…</div>;
  const hw = inv.hardware;

  return (
    <div style={{ padding: 24, maxWidth: 980, margin: "0 auto", width: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h2 style={{ margin: 0 }}>Models, Ollama Pull & Hardware Health</h2>
          <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.85rem" }}>
            RTX 4060 / local-first capability registry, direct Ollama model downloads, and inference telemetry.
          </p>
        </div>
        <button type="button" className="btn" onClick={load}><RefreshCw size={14} /> Refresh</button>
      </div>

      <div className="card" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
        <div>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>GPU</div>
          <strong><Cpu size={14} /> {hw.gpu_name || "None detected"}</strong>
          <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
            VRAM: {hw.vram_free_mb} / {hw.vram_total_mb} MiB free
          </div>
        </div>
        <div>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>System RAM</div>
          <strong>{hw.ram_available_gb} / {hw.ram_total_gb} GB</strong>
          <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>CPUs: {hw.cpu_count}</div>
        </div>
        <div>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Ollama Daemon</div>
          <span className={`badge ${inv.providers.ollama.reachable ? "badge-ok" : "badge-err"}`}>
            {inv.providers.ollama.reachable ? "Online" : "Offline (start Ollama app)"}
          </span>
        </div>
      </div>

      {/* Direct Ollama Pull */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <strong>Pull Local Model into Ollama</strong>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input"
            placeholder="e.g. qwen3:4b, qwen3:8b, qwen2.5:7b, llama3.1:8b"
            value={pullModelName}
            onChange={(e) => setPullModelName(e.target.value)}
          />
          <button type="button" className="btn btn-primary" disabled={pulling} onClick={() => handlePull()}>
            <Download size={14} /> {pulling ? "Pulling…" : "Pull Model"}
          </button>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {inv.recommended_local_candidates.map((c: any) => (
            <button
              key={c.name}
              type="button"
              className="btn"
              style={{ fontSize: "0.75rem", padding: "4px 9px" }}
              onClick={() => setPullModelName(c.name)}
            >
              {c.name} (~{c.vram_approx_gb}GB)
            </button>
          ))}
        </div>
        {pullStatus && <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>{pullStatus}</div>}
      </div>

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <strong>Installed Ollama Models ({inv.providers.ollama.models.length})</strong>
        {inv.providers.ollama.models.map((m: any) => (
          <div key={m.model} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.84rem", padding: "6px 8px", background: "var(--bg-root)", borderRadius: 8 }}>
            <span><strong>{m.model}</strong> ({m.source})</span>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ color: "var(--text-secondary)" }}>
                {m.embeddings ? "Embeddings" : "Chat"} · Tools: {String(m.tool_calling)} · Ctx: {m.default_context_tokens}
              </span>
              <button type="button" className="btn btn-danger" style={{ padding: "3px 7px" }} onClick={() => handleDelete(m.model)}>
                <Trash2 size={12} />
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <strong>Recent Inference Telemetry ({metrics.length})</strong>
        {metrics.length === 0 ? (
          <div style={{ color: "var(--text-muted)", fontSize: "0.84rem" }}>No inference calls recorded in this session yet.</div>
        ) : (
          metrics.map((m, idx) => (
            <div key={idx} style={{ fontSize: "0.8rem", fontFamily: "monospace" }}>
              {m.provider}/{m.model} · {m.latency_ms} ms · ~{m.approx_tokens} tok · {m.ok ? "OK" : `ERR: ${m.error}`}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
