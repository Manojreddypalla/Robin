import { useEffect, useState } from "react";
import { Plus, Search, Trash2 } from "lucide-react";
import { api } from "../api";
import type { HealthStatus, MemoryItem } from "../types";

export function MemoryPanel() {
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [status, setStatus] = useState<HealthStatus["services"]["memory"] | null>(null);
  const [query, setQuery] = useState("");
  const [newMemory, setNewMemory] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = async (q = query) => {
    try {
      const res = await api.listMemories(q);
      setMemories(res.memories);
      setStatus(res.status);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  useEffect(() => {
    load("");
  }, []);

  const handleAdd = async () => {
    if (!newMemory.trim()) return;
    setError(null);
    try {
      await api.addMemory(newMemory.trim());
      setNewMemory("");
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteMemory(id);
      setMemories((prev) => prev.filter((m) => m.id !== id));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div style={{ padding: 24, maxWidth: 900, margin: "0 auto", width: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div>
          <h2 style={{ margin: 0 }}>Personal Memory</h2>
          <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.86rem" }}>
            View, search, add, and delete persistent memories (Mem0 + SQLite local store).
          </p>
        </div>
        {status && (
          <span className={`badge ${status.mem0_connected ? "badge-ok" : "badge-warn"}`}>
            {status.mem0_connected ? "Mem0 + SQLite" : "SQLite Local Mode"}
          </span>
        )}
      </div>

      {error && <div className="card" style={{ borderColor: "var(--danger)", color: "var(--danger)" }}>{error}</div>}

      <div className="card" style={{ display: "flex", gap: 8 }}>
        <input
          className="input"
          placeholder="Add a memory (e.g., 'I prefer FastAPI + TypeScript for Greenfield AI')…"
          value={newMemory}
          onChange={(e) => setNewMemory(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleAdd()}
        />
        <button type="button" className="btn btn-primary" onClick={handleAdd}>
          <Plus size={14} /> Save
        </button>
      </div>

      <div style={{ display: "flex", gap: 8 }}>
        <input
          className="input"
          placeholder="Search memories…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && load(query)}
        />
        <button type="button" className="btn" onClick={() => load(query)}>
          <Search size={14} /> Search
        </button>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {memories.length === 0 ? (
          <div className="card" style={{ color: "var(--text-muted)" }}>No memories stored yet.</div>
        ) : (
          memories.map((m) => (
            <div key={m.id || m.content} className="card" style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: "0.9rem", lineHeight: 1.5 }}>{m.content}</div>
                <div style={{ fontSize: "0.73rem", color: "var(--text-muted)", marginTop: 4 }}>
                  Source: {m.source} · {m.synced_to_mem0 ? "Mem0 synced" : "Local SQLite"}
                </div>
              </div>
              {m.id && (
                <button type="button" className="btn btn-danger" style={{ padding: "5px 8px" }} onClick={() => handleDelete(m.id)}>
                  <Trash2 size={13} />
                </button>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
