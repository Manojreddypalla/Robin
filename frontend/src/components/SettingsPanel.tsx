import { useEffect, useState } from "react";
import { CheckCircle2, Plus, RefreshCw, Save, Trash2, XCircle } from "lucide-react";
import { api } from "../api";
import type { MaskedSettings } from "../types";

type SettingsCat = "providers" | "general" | "models" | "knowledge" | "agents" | "diagnostics";

export function SettingsPanel({ onSaved }: { onSaved: () => void }) {
  const [cat, setCat] = useState<SettingsCat>("providers");
  const [settings, setSettings] = useState<MaskedSettings | null>(null);
  const [form, setForm] = useState<Record<string, string | boolean>>({});
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  // Providers state
  const [providers, setProviders] = useState<any[]>([]);
  const [presets, setPresets] = useState<Record<string, any>>({});
  const [newProv, setNewProv] = useState({ name: "", provider_type: "nvidia_nim", base_url: "https://integrate.api.nvidia.com/v1", api_key: "", default_model: "" });
  const [provMsg, setProvMsg] = useState<string | null>(null);

  // External CLI agents & health
  const [cliAgents, setCliAgents] = useState<any[]>([]);
  const [health, setHealth] = useState<any>(null);

  const loadAll = async () => {
    const [s, pList, pPresets, ext, h] = await Promise.all([
      api.getSettings(),
      fetch("/api/providers").then((r) => r.json()),
      fetch("/api/providers/presets").then((r) => r.json()),
      fetch("/api/external-agents").then((r) => r.json()),
      api.getHealth(),
    ]);
    setSettings(s);
    setProviders(pList.providers || []);
    setPresets(pPresets.presets || {});
    setCliAgents(ext.agents || []);
    setHealth(h);
    setForm({
      user_name: s.user_name,
      user_college: s.user_college,
      user_grad_year: s.user_grad_year,
      user_interests: s.user_interests,
      user_vision: s.user_vision,
      user_stack: s.user_stack,
      robin_name: s.robin_name,
      robin_role: s.robin_role,
      robin_personality: s.robin_personality,
      robin_mentor_areas: s.robin_mentor_areas,
      qdrant_url: s.qdrant_url,
      ollama_base_url: s.ollama_base_url,
      gemini_model: s.gemini_model,
      local_oracle_model: s.local_oracle_model,
      router_model: s.router_model,
      rewrite_model: s.rewrite_model,
      embed_model: s.embed_model,
      disable_memory_saves: s.disable_memory_saves,
    });
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleSaveSettings = async () => {
    setSaving(true);
    setStatus(null);
    try {
      const updated = await api.updateSettings(form);
      setSettings(updated);
      setStatus({ ok: true, text: "Settings saved and reloaded." });
      onSaved();
    } catch (e) {
      setStatus({ ok: false, text: (e as Error).message });
    } finally {
      setSaving(false);
    }
  };

  const handleAddProvider = async () => {
    if (!newProv.name.trim()) return;
    setProvMsg(null);
    const res = await fetch("/api/providers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newProv),
    });
    if (res.ok) {
      setNewProv({ name: "", provider_type: "nvidia_nim", base_url: "https://integrate.api.nvidia.com/v1", api_key: "", default_model: "" });
      setProvMsg("Provider added securely (DPAPI-protected on backend).");
      await loadAll();
      onSaved();
    } else {
      setProvMsg("Failed to add provider.");
    }
  };

  const testProvider = async (id: string) => {
    setProvMsg("Testing connection & discovering models…");
    const res = await fetch(`/api/providers/${id}/test`, { method: "POST" }).then((r) => r.json());
    setProvMsg(res.ok ? `Connected! Models: ${(res.models || [res.model]).slice(0, 6).join(", ")}` : `Error: ${res.error}`);
    await loadAll();
    onSaved();
  };

  const toggleProvider = async (p: any) => {
    await fetch(`/api/providers/${p.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !p.enabled }),
    });
    await loadAll();
    onSaved();
  };

  const deleteProvider = async (id: string) => {
    await fetch(`/api/providers/${id}`, { method: "DELETE" });
    await loadAll();
    onSaved();
  };

  if (!settings) return <div style={{ padding: 24 }}>Loading settings…</div>;

  const categories: [SettingsCat, string][] = [
    ["providers", "Providers"],
    ["general", "General"],
    ["models", "Models & Routing"],
    ["knowledge", "Knowledge & Memory"],
    ["agents", "CLI Agents"],
    ["diagnostics", "Diagnostics"],
  ];

  return (
    <div style={{ display: "flex", height: "100%", overflow: "hidden" }}>
      <div style={{ width: 210, borderRight: "1px solid var(--border)", background: "var(--bg-panel)", padding: 12, display: "flex", flexDirection: "column", gap: 4 }}>
        <strong style={{ fontSize: "0.86rem", padding: "4px 8px", color: "var(--text-secondary)" }}>Settings</strong>
        {categories.map(([id, label]) => (
          <button
            key={id}
            type="button"
            className="btn"
            onClick={() => setCat(id)}
            style={{
              justifyContent: "flex-start",
              background: cat === id ? "var(--accent-soft)" : "transparent",
              borderColor: cat === id ? "var(--border-strong)" : "transparent",
            }}
          >
            {label}
          </button>
        ))}
      </div>

      <div style={{ flex: 1, overflowY: "auto", padding: 24, maxWidth: 880, display: "flex", flexDirection: "column", gap: 16 }}>
        {status && (
          <div className="card" style={{ borderColor: status.ok ? "var(--success)" : "var(--danger)", color: status.ok ? "var(--success)" : "var(--danger)" }}>
            {status.text}
          </div>
        )}

        {cat === "providers" && (
          <>
            <div>
              <h2 style={{ margin: 0 }}>Model Providers</h2>
              <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.85rem" }}>
                Configure local runtimes (Ollama, llama.cpp, LM Studio, vLLM) and cloud APIs (NVIDIA NIM, OpenAI, Gemini, Anthropic, OpenRouter, DeepSeek, Groq). Keys are DPAPI-encrypted on the backend.
              </p>
            </div>

            {provMsg && <div className="card" style={{ fontSize: "0.84rem" }}>{provMsg}</div>}

            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <strong>Add Provider Connection</strong>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <select
                  className="select"
                  value={newProv.provider_type}
                  onChange={(e) => {
                    const pt = e.target.value;
                    const pr = presets[pt] || {};
                    setNewProv((prev) => ({
                      ...prev,
                      provider_type: pt,
                      name: prev.name || pr.label || pt,
                      base_url: pr.base_url || "",
                    }));
                  }}
                >
                  {Object.entries(presets).map(([k, v]: [string, any]) => (
                    <option key={k} value={k}>{v.label}</option>
                  ))}
                </select>
                <input className="input" placeholder="Display Name" value={newProv.name} onChange={(e) => setNewProv((p) => ({ ...p, name: e.target.value }))} />
                <input className="input" placeholder="Base URL" value={newProv.base_url} onChange={(e) => setNewProv((p) => ({ ...p, base_url: e.target.value }))} />
                <input type="password" className="input" placeholder="API Key (optional for local)" value={newProv.api_key} onChange={(e) => setNewProv((p) => ({ ...p, api_key: e.target.value }))} />
                <input className="input" placeholder="Default Model ID (optional)" value={newProv.default_model} onChange={(e) => setNewProv((p) => ({ ...p, default_model: e.target.value }))} />
                <button type="button" className="btn btn-primary" onClick={handleAddProvider}><Plus size={14} /> Add Provider</button>
              </div>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {providers.map((p) => (
                <div key={p.id} className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <strong>{p.name}</strong>
                      <span className="badge" style={{ background: "rgba(255,255,255,0.07)" }}>{p.is_local ? "Local" : "Cloud"}</span>
                      <span className={`badge ${p.last_status === "ok" ? "badge-ok" : p.last_status === "error" ? "badge-err" : "badge-warn"}`}>
                        {p.last_status}
                      </span>
                    </div>
                    <div style={{ fontSize: "0.76rem", color: "var(--text-muted)", marginTop: 3 }}>
                      {p.base_url} · Key: {p.has_api_key ? p.api_key_masked : "None"} · Models: {p.models.length}
                    </div>
                    {p.last_error && <div style={{ fontSize: "0.75rem", color: "var(--danger)", marginTop: 2 }}>{p.last_error}</div>}
                  </div>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button type="button" className="btn" onClick={() => toggleProvider(p)}>{p.enabled ? "Disable" : "Enable"}</button>
                    <button type="button" className="btn btn-primary" onClick={() => testProvider(p.id)}><RefreshCw size={13} /> Test</button>
                    <button type="button" className="btn btn-danger" onClick={() => deleteProvider(p.id)}><Trash2 size={13} /></button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {cat === "general" && (
          <div className="card" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            {[
              ["robin_name", "Assistant Name"],
              ["robin_role", "Assistant Role"],
              ["robin_personality", "Personality"],
              ["robin_mentor_areas", "Mentor Areas"],
              ["user_name", "User Name"],
              ["user_interests", "Interests"],
            ].map(([k, lbl]) => (
              <div key={k}>
                <label style={{ display: "block", fontSize: "0.78rem", color: "var(--text-secondary)", marginBottom: 4 }}>{lbl}</label>
                <input className="input" value={String(form[k] ?? "")} onChange={(e) => setForm((p) => ({ ...p, [k]: e.target.value }))} />
              </div>
            ))}
            <div><button type="button" className="btn btn-primary" disabled={saving} onClick={handleSaveSettings}><Save size={14} /> Save</button></div>
          </div>
        )}

        {cat === "models" && (
          <div className="card" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            {[
              ["gemini_model", "Default Gemini Model"],
              ["local_oracle_model", "Default Local Ollama Model"],
              ["router_model", "Router Model"],
              ["rewrite_model", "Query Rewriter Model"],
              ["embed_model", "Embedding Model"],
              ["ollama_base_url", "Ollama Base URL"],
            ].map(([k, lbl]) => (
              <div key={k}>
                <label style={{ display: "block", fontSize: "0.78rem", color: "var(--text-secondary)", marginBottom: 4 }}>{lbl}</label>
                <input className="input" value={String(form[k] ?? "")} onChange={(e) => setForm((p) => ({ ...p, [k]: e.target.value }))} />
              </div>
            ))}
            <div><button type="button" className="btn btn-primary" disabled={saving} onClick={handleSaveSettings}><Save size={14} /> Save</button></div>
          </div>
        )}

        {cat === "knowledge" && (
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "var(--text-secondary)", marginBottom: 4 }}>Qdrant URL</label>
              <input className="input" value={String(form.qdrant_url ?? "")} onChange={(e) => setForm((p) => ({ ...p, qdrant_url: e.target.value }))} />
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.85rem" }}>
              <input type="checkbox" checked={Boolean(form.disable_memory_saves)} onChange={(e) => setForm((p) => ({ ...p, disable_memory_saves: e.target.checked }))} />
              Disable automatic background memory saves
            </label>
            <div><button type="button" className="btn btn-primary" disabled={saving} onClick={handleSaveSettings}><Save size={14} /> Save</button></div>
          </div>
        )}

        {cat === "agents" && (
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <strong>External CLI Agents</strong>
            {cliAgents.map((a) => (
              <div key={a.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: 8, background: "var(--bg-root)", borderRadius: 8 }}>
                <div>
                  <strong>{a.label}</strong>
                  <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", fontFamily: "monospace" }}>{a.executable || "Not found on PATH"}</div>
                </div>
                {a.installed ? <span className="badge badge-ok"><CheckCircle2 size={12} /> Installed</span> : <span className="badge badge-err"><XCircle size={12} /> Missing</span>}
              </div>
            ))}
          </div>
        )}

        {cat === "diagnostics" && health && (
          <pre className="card" style={{ margin: 0, fontSize: "0.78rem", overflowX: "auto" }}>
            {JSON.stringify(health, null, 2)}
          </pre>
        )}
      </div>
    </div>
  );
}
