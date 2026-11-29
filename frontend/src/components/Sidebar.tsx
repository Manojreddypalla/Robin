import { useState } from "react";
import {
  BookOpen,
  Brain,
  Code2,
  Cpu,
  Database,
  Globe,
  MessageSquare,
  Pencil,
  Plug,
  Plus,
  Settings,
  Trash2,
  Wrench,
} from "lucide-react";
import type { HealthStatus, ThreadSummary } from "../types";

export type ActiveTab =
  | "chat"
  | "books"
  | "repos"
  | "research"
  | "vault"
  | "memory"
  | "models"
  | "mcp"
  | "tools"
  | "settings";

export function Sidebar({
  open,
  onClose,
  activeTab,
  onSelectTab,
  threads,
  activeThreadId,
  onSelectThread,
  onNewThread,
  onRenameThread,
  onDeleteThread,
  health,
}: {
  open: boolean;
  onClose: () => void;
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  threads: ThreadSummary[];
  activeThreadId: string | null;
  onSelectThread: (id: string) => void;
  onNewThread: () => void;
  onRenameThread: (id: string, title: string) => void;
  onDeleteThread: (id: string) => void;
  health: HealthStatus | null;
}) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");

  const navItems: { id: ActiveTab; label: string; icon: React.ReactNode }[] = [
    { id: "chat", label: "Chat", icon: <MessageSquare size={15} /> },
    { id: "books", label: "PDF Viewer & Books", icon: <BookOpen size={15} /> },
    { id: "repos", label: "Code Archaeologist", icon: <Code2 size={15} /> },
    { id: "research", label: "Deep Research", icon: <Globe size={15} /> },
    { id: "vault", label: "Vault & Ingestion", icon: <Database size={15} /> },
    { id: "memory", label: "Memory", icon: <Brain size={15} /> },
    { id: "models", label: "Models & Health", icon: <Cpu size={15} /> },
    { id: "mcp", label: "MCP & CLI Agents", icon: <Plug size={15} /> },
    { id: "tools", label: "Tools", icon: <Wrench size={15} /> },
    { id: "settings", label: "Settings", icon: <Settings size={15} /> },
  ];

  return (
    <aside className={`sidebar ${open ? "open" : ""}`}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: "1.05rem" }}>
            {health?.app_name || "Robin 3.0"}
          </div>
          <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>
            AI Archaeologist & Co-Pilot
          </div>
        </div>
        <button type="button" className="btn btn-primary" onClick={onNewThread} style={{ padding: "6px 10px" }}>
          <Plus size={14} /> New
        </button>
      </div>

      {/* Navigation Tabs */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {navItems.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => {
              onSelectTab(item.id);
              onClose();
            }}
            className="btn"
            style={{
              justifyContent: "flex-start",
              background: activeTab === item.id ? "var(--accent-soft)" : "transparent",
              borderColor: activeTab === item.id ? "var(--accent)" : "transparent",
              color: activeTab === item.id ? "var(--accent)" : "var(--text-secondary)",
            }}
          >
            {item.icon}
            <span>{item.label}</span>
          </button>
        ))}
      </div>

      {/* Thread History */}
      <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", fontWeight: 600, textTransform: "uppercase", marginTop: 4 }}>
        Conversations ({threads.length})
      </div>
      <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 4 }}>
        {threads.map((t) => {
          const active = t.id === activeThreadId && activeTab === "chat";
          return (
            <div
              key={t.id}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 4,
                padding: "6px 8px",
                borderRadius: 8,
                background: active ? "var(--bg-elevated)" : "transparent",
                border: `1px solid ${active ? "var(--border-strong)" : "transparent"}`,
                cursor: "pointer",
              }}
              onClick={() => {
                onSelectThread(t.id);
                onSelectTab("chat");
                onClose();
              }}
            >
              {editingId === t.id ? (
                <input
                  className="input"
                  value={draftTitle}
                  autoFocus
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => setDraftTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && draftTitle.trim()) {
                      onRenameThread(t.id, draftTitle.trim());
                      setEditingId(null);
                    } else if (e.key === "Escape") {
                      setEditingId(null);
                    }
                  }}
                  onBlur={() => setEditingId(null)}
                  style={{ padding: "3px 6px", fontSize: "0.8rem" }}
                />
              ) : (
                <>
                  <span
                    style={{
                      flex: 1,
                      fontSize: "0.82rem",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                    title={t.title}
                  >
                    {t.title}
                  </span>
                  <button
                    type="button"
                    title="Rename"
                    onClick={(e) => {
                      e.stopPropagation();
                      setEditingId(t.id);
                      setDraftTitle(t.title);
                    }}
                    style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 2 }}
                  >
                    <Pencil size={12} />
                  </button>
                  <button
                    type="button"
                    title="Delete"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteThread(t.id);
                    }}
                    style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 2 }}
                  >
                    <Trash2 size={12} />
                  </button>
                </>
              )}
            </div>
          );
        })}
      </div>

      {/* System Status Footer */}
      {health && (
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10, display: "flex", flexWrap: "wrap", gap: 5 }}>
          <span className={`badge ${health.services.gemini.configured ? "badge-ok" : "badge-warn"}`}>
            Gemini {health.services.gemini.configured ? `(${health.services.gemini.key_count} keys)` : "Off"}
          </span>
          <span className={`badge ${health.services.ollama.reachable ? "badge-ok" : "badge-err"}`}>
            Ollama {health.services.ollama.reachable ? "Up" : "Down"}
          </span>
          <span className={`badge ${health.services.qdrant.reachable ? "badge-ok" : "badge-err"}`}>
            Qdrant {health.services.qdrant.reachable ? "Up" : "Down"}
          </span>
        </div>
      )}
    </aside>
  );
}
