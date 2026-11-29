import { useEffect, useState } from "react";
import { BookOpen, Code2, RefreshCw, Upload } from "lucide-react";
import { api } from "../api";
import type { VaultStatus } from "../types";

export function VaultPanel() {
  const [status, setStatus] = useState<VaultStatus | null>(null);
  const [repoUrl, setRepoUrl] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const refresh = async () => {
    try {
      setStatus(await api.getVaultStatus());
    } catch (e) {
      setFeedback({ ok: false, text: String(e) });
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const handleIngestRepo = async () => {
    if (!repoUrl.trim()) return;
    setBusy("repo");
    setFeedback(null);
    try {
      const res = await api.ingestRepo(repoUrl.trim());
      setFeedback({
        ok: true,
        text: `Repo '${res.repo_name}' ${res.action}: ${res.files_loaded} files, ${res.chunks_indexed} chunks indexed.`,
      });
      setRepoUrl("");
      await refresh();
    } catch (e) {
      setFeedback({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(null);
    }
  };

  const handleUploadBooks = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBusy("books");
    setFeedback(null);
    try {
      const res = await api.ingestBooks(files);
      setFeedback({
        ok: true,
        text: `Indexed ${res.files_saved.length} book(s) (${res.chunks_indexed} chunks): ${res.files_saved.join(", ")}`,
      });
      await refresh();
    } catch (e) {
      setFeedback({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(null);
    }
  };

  const handleUploadPersonal = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBusy("personal");
    setFeedback(null);
    try {
      const res = await api.ingestPersonal(files);
      setFeedback({
        ok: true,
        text: `Synced ${res.memories_synced} personal memory chunks from ${res.files_saved.join(", ")}`,
      });
      await refresh();
    } catch (e) {
      setFeedback({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div style={{ padding: 24, maxWidth: 960, margin: "0 auto", width: "100%", overflowY: "auto", display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div>
          <h2 style={{ margin: 0 }}>Knowledge Vault & Ingestion</h2>
          <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: "0.86rem" }}>
            Index GitHub repositories, PDF/TXT books (with page-level citations), and personal notes.
          </p>
        </div>
        <button type="button" className="btn" onClick={refresh}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {feedback && (
        <div className="card" style={{ borderColor: feedback.ok ? "var(--success)" : "var(--danger)", color: feedback.ok ? "var(--success)" : "var(--danger)" }}>
          {feedback.text}
        </div>
      )}

      {/* Qdrant Collections */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
          <strong>Vector Store (Qdrant)</strong>
          <span className={`badge ${status?.qdrant_connected ? "badge-ok" : "badge-err"}`}>
            {status?.qdrant_connected ? "Connected" : "Unavailable"}
          </span>
        </div>
        {status?.qdrant_error && (
          <div style={{ color: "var(--danger)", fontSize: "0.82rem", marginBottom: 8 }}>{status.qdrant_error}</div>
        )}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
          {Object.entries(status?.collections || {}).map(([name, info]) => (
            <div key={name} style={{ padding: 10, borderRadius: 8, background: "var(--bg-root)", border: "1px solid var(--border)" }}>
              <div style={{ fontSize: "0.82rem", fontWeight: 600 }}>{name}</div>
              <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)", marginTop: 4 }}>
                {info.exists ? `${info.points_count} vectors` : "Not created yet"}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* GitHub Repo Ingest */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
          <Code2 size={17} color="var(--accent)" /> Codebase Ingestion (GitHub)
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input"
            placeholder="https://github.com/user/repo"
            value={repoUrl}
            onChange={(e) => setRepoUrl(e.target.value)}
          />
          <button type="button" className="btn btn-primary" disabled={busy === "repo"} onClick={handleIngestRepo}>
            {busy === "repo" ? "Indexing…" : "Ingest Repo"}
          </button>
        </div>
        {status && status.repos.length > 0 && (
          <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            Cloned repos ({status.repos.length}): {status.repos.join(", ")}
          </div>
        )}
      </div>

      {/* Literature Ingest */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
          <BookOpen size={17} color="#facc15" /> Literature & Books (PDF / EPUB / MD / TXT)
        </div>
        <label className="btn" style={{ width: "fit-content" }}>
          <Upload size={14} /> {busy === "books" ? "Uploading & Indexing…" : "Select PDF/EPUB/TXT Files"}
          <input
            type="file"
            multiple
            accept=".pdf,.epub,.md,.txt"
            style={{ display: "none" }}
            disabled={busy === "books"}
            onChange={(e) => handleUploadBooks(e.target.files)}
          />
        </label>
        {status && status.books.length > 0 && (
          <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            Available in books/ ({status.books.length}): {status.books.join(", ")}
          </div>
        )}
      </div>

      {/* Personal Notes Ingest */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ fontWeight: 600 }}>Personal Context Notes (PDF / MD / TXT)</div>
        <label className="btn" style={{ width: "fit-content" }}>
          <Upload size={14} /> {busy === "personal" ? "Syncing…" : "Upload Personal Notes"}
          <input
            type="file"
            multiple
            accept=".pdf,.md,.txt"
            style={{ display: "none" }}
            disabled={busy === "personal"}
            onChange={(e) => handleUploadPersonal(e.target.files)}
          />
        </label>
      </div>
    </div>
  );
}
