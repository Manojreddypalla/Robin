import { useEffect, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Copy,
  FileCode2,
  Folder,
  FolderOpen,
  GitBranch,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Search,
  Square,
  X,
} from "lucide-react";
import { api } from "../api";
import type { ChatMessage, PipelineStep } from "../types";
import { MarkdownMessage } from "./MarkdownMessage";
import { PipelineBadge } from "./PipelineBadge";
import { ResizeHandle } from "./ResizeHandle";

interface RepoItem {
  id: string;
  name: string;
  branch: string;
  commit_sha: string;
  is_dirty: boolean;
}

interface TreeNode {
  name: string;
  path: string;
  kind: "dir" | "file";
}

interface OpenTab {
  path: string;
  content: string;
  lineCount: number;
  symbols: { name: string; kind: string; start_line: number; end_line: number }[];
}

function detectLanguage(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase();
  const map: Record<string, string> = {
    py: "python",
    ts: "typescript",
    tsx: "typescript",
    js: "javascript",
    jsx: "javascript",
    json: "json",
    md: "markdown",
    rs: "rust",
    go: "go",
    cpp: "cpp",
    c: "c",
    h: "c",
    css: "css",
    html: "html",
    yml: "yaml",
    yaml: "yaml",
    sh: "shell",
    ps1: "powershell",
    sql: "sql",
  };
  return (ext && map[ext]) || "plaintext";
}

export function ReposPanel({ modelChoice, providerId, modelId }: import("../types").ModelSelection) {
  const [repos, setRepos] = useState<RepoItem[]>([]);
  const [selected, setSelected] = useState<RepoItem | null>(null);

  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [leftWidth, setLeftWidth] = useState(() => Number(localStorage.getItem("robin_repos_left_w") || "235"));
  const [rightWidth, setRightWidth] = useState(() => Number(localStorage.getItem("robin_repos_right_w") || "340"));
  const [leftTab, setLeftTab] = useState<"files" | "search" | "git">("files");

  const [treeMap, setTreeMap] = useState<Record<string, TreeNode[]>>({});
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(new Set());

  const [tabs, setTabs] = useState<OpenTab[]>([]);
  const [activePath, setActivePath] = useState("");
  const [highlightRange, setHighlightRange] = useState<[number, number] | null>(null);
  const [gotoLine, setGotoLine] = useState("");

  const [searchQ, setSearchQ] = useState("");
  const [hits, setHits] = useState<{ path: string; line: number; text: string }[]>([]);
  const [commits, setCommits] = useState<string[]>([]);

  // Code Archaeologist Side Chat
  const [repoThreadId, setRepoThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState<PipelineStep[]>([]);
  const [liveAnswer, setLiveAnswer] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const editorRef = useRef<any>(null);
  const decoRef = useRef<string[]>([]);

  useEffect(() => {
    fetch("/api/repos")
      .then((r) => r.json())
      .then((d) => {
        const list: RepoItem[] = d.repos || [];
        setRepos(list);
        if (list.length) selectRepo(list[0]);
      });
  }, []);

  const loadDir = async (repoId: string, dir = "") => {
    const res = await fetch(`/api/repos/${encodeURIComponent(repoId)}/tree?dir=${encodeURIComponent(dir)}`).then((r) => r.json());
    setTreeMap((prev) => ({ ...prev, [dir]: res.items || [] }));
  };

  const selectRepo = async (repo: RepoItem) => {
    setSelected(repo);
    setTreeMap({});
    setExpandedDirs(new Set());
    setTabs([]);
    setActivePath("");
    setHighlightRange(null);
    loadDir(repo.id, "");
    fetch(`/api/repos/${encodeURIComponent(repo.id)}/history`)
      .then((r) => r.json())
      .then((d) => setCommits(d.commits || []))
      .catch(() => {});
  };

  const toggleDir = async (dirPath: string) => {
    if (!selected) return;
    const next = new Set(expandedDirs);
    if (next.has(dirPath)) {
      next.delete(dirPath);
    } else {
      next.add(dirPath);
      if (!treeMap[dirPath]) await loadDir(selected.id, dirPath);
    }
    setExpandedDirs(next);
  };

  const applyHighlight = (range: [number, number] | null) => {
    const ed = editorRef.current;
    if (!ed) return;
    if (!range) {
      decoRef.current = ed.deltaDecorations(decoRef.current, []);
      return;
    }
    decoRef.current = ed.deltaDecorations(decoRef.current, [
      {
        range: { startLineNumber: range[0], startColumn: 1, endLineNumber: range[1], endColumn: 1 },
        options: { isWholeLine: true, className: "monaco-hl-line" },
      },
    ]);
    ed.revealLineInCenter(range[0]);
  };

  useEffect(() => {
    applyHighlight(highlightRange);
  }, [highlightRange, activePath]);

  const openFile = async (relPath: string, hlRange: [number, number] | null = null) => {
    if (!selected) return;
    setActivePath(relPath);
    setHighlightRange(hlRange);

    if (!tabs.some((t) => t.path === relPath)) {
      const [fileRes, symRes] = await Promise.all([
        fetch(`/api/repos/${encodeURIComponent(selected.id)}/file?path=${encodeURIComponent(relPath)}&start=1&end=1000`).then((r) => r.json()),
        fetch(`/api/repos/${encodeURIComponent(selected.id)}/symbols?path=${encodeURIComponent(relPath)}`).then((r) => r.json()).catch(() => ({ symbols: [] })),
      ]);
      const rawLines = String(fileRes.content || "")
        .split("\n")
        .map((ln: string) => ln.replace(/^\d+:\s?/, ""));
      setTabs((prev) => [
        ...prev,
        { path: relPath, content: rawLines.join("\n"), lineCount: rawLines.length, symbols: symRes.symbols || [] },
      ]);
    }
    if (hlRange) setTimeout(() => applyHighlight(hlRange), 80);
  };

  const runSearch = async () => {
    if (!selected || !searchQ.trim()) return;
    const res = await fetch(`/api/repos/${encodeURIComponent(selected.id)}/search?q=${encodeURIComponent(searchQ)}`).then((r) => r.json());
    setHits(res.hits || []);
    setLeftTab("search");
  };

  const sendCodeQuestion = async (override?: string) => {
    const q = (override ?? chatInput).trim();
    if (!q || !selected || streaming) return;

    let tid = repoThreadId;
    if (!tid) {
      const t = await api.createThread(`Repo: ${selected.name}`, modelChoice);
      tid = t.id;
      setRepoThreadId(tid);
    }
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, thread_id: tid!, role: "user", content: q, citations: [], pipeline_steps: [], attachments: [], stopped: false, created_at: new Date().toISOString() },
    ]);
    if (!override) setChatInput("");
    setStreaming(true);
    setLiveSteps([]);
    setLiveAnswer("");

    const ctrl = new AbortController();
    abortRef.current = ctrl;
    const contextual = activePath ? `${q} (active file: ${activePath})` : q;

    try {
      await api.streamChat(
        {
          thread_id: tid,
          message: contextual,
          model_choice: modelChoice,
          provider_id: providerId,
          model_id: modelId,
          agent_mode: "repo_search",
          source_only: true,
          repo_id: selected.name,
          file_context: "",
          folder_context: "",
          attachments: [],
        },
        (ev) => {
          if (ev.type === "step") {
            setLiveSteps((prev) => {
              const idx = prev.findIndex((s) => s.node === ev.node);
              const nextStep: PipelineStep = { node: ev.node, label: ev.label, status: ev.status, detail: (ev as any).detail };
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = nextStep;
                return copy;
              }
              return [...prev, nextStep];
            });
          } else if (ev.type === "token") {
            setLiveAnswer((p) => p + ev.content);
          }
        },
        ctrl.signal
      );
    } finally {
      setStreaming(false);
      setLiveSteps([]);
      setLiveAnswer("");
      const detail = await api.getThread(tid);
      setMessages(detail.messages);
    }
  };

  const renderTree = (dir = "", depth = 0) => {
    const nodes = treeMap[dir] || [];
    return nodes.map((n) => {
      if (n.kind === "dir") {
        const isOpen = expandedDirs.has(n.path);
        return (
          <div key={n.path}>
            <button
              type="button"
              onClick={() => toggleDir(n.path)}
              style={{
                width: "100%",
                display: "flex",
                alignItems: "center",
                gap: 5,
                padding: `3px 6px 3px ${8 + depth * 12}px`,
                background: "transparent",
                border: "none",
                cursor: "pointer",
                fontSize: "0.78rem",
                color: "#cccccc",
                textAlign: "left",
              }}
            >
              {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              {isOpen ? <FolderOpen size={13} color="#dcb67a" /> : <Folder size={13} color="#dcb67a" />}
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{n.name}</span>
            </button>
            {isOpen && renderTree(n.path, depth + 1)}
          </div>
        );
      }
      return (
        <button
          key={n.path}
          type="button"
          onClick={() => openFile(n.path)}
          style={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            gap: 5,
            padding: `3px 6px 3px ${22 + depth * 12}px`,
            background: activePath === n.path ? "#37373d" : "transparent",
            border: "none",
            cursor: "pointer",
            fontSize: "0.78rem",
            color: activePath === n.path ? "#ffffff" : "#cccccc",
            textAlign: "left",
          }}
        >
          <FileCode2 size={13} color="#519aba" style={{ flexShrink: 0 }} />
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{n.name}</span>
        </button>
      );
    });
  };

  const activeTab = tabs.find((t) => t.path === activePath);
  const activeLang = activePath ? detectLanguage(activePath) : "plaintext";

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden", background: "#1e1e1e" }}>
      <style>{`.monaco-hl-line { background: rgba(251, 191, 36, 0.18) !important; border-left: 2px solid #fbbf24; }`}</style>
      <div style={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden" }}>
        {/* LEFT PANE: VS Code Explorer */}
        {leftOpen && (
          <>
            <div style={{ width: leftWidth, flexShrink: 0, borderRight: "1px solid #2b2b2b", background: "#252526", display: "flex", flexDirection: "column" }}>
              <div style={{ padding: "8px 10px", borderBottom: "1px solid #2b2b2b", display: "flex", flexDirection: "column", gap: 6 }}>
                <div style={{ fontSize: "0.68rem", fontWeight: 600, letterSpacing: "0.06em", color: "#bbbbbb" }}>EXPLORER</div>
                <select
                  className="select"
                  value={selected?.id || ""}
                  onChange={(e) => {
                    const r = repos.find((x) => x.id === e.target.value);
                    if (r) selectRepo(r);
                  }}
                  style={{ fontSize: "0.78rem", padding: "4px 6px", background: "#3c3c3c", borderColor: "#3c3c3c" }}
                >
                  {repos.map((r) => (
                    <option key={r.id} value={r.id}>{r.name}</option>
                  ))}
                </select>
                <div style={{ display: "flex", gap: 4 }}>
                  <input
                    className="input"
                    placeholder="Search symbol…"
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && runSearch()}
                    style={{ padding: "3px 7px", fontSize: "0.76rem", background: "#3c3c3c", borderColor: "#3c3c3c" }}
                  />
                  <button type="button" className="btn" style={{ padding: "3px 7px", background: "#3c3c3c" }} onClick={runSearch}>
                    <Search size={12} />
                  </button>
                </div>
                <div style={{ display: "flex", gap: 4 }}>
                  {(["files", "search", "git"] as const).map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => setLeftTab(t)}
                      style={{
                        flex: 1,
                        padding: "3px 5px",
                        fontSize: "0.72rem",
                        textTransform: "uppercase",
                        background: leftTab === t ? "#37373d" : "transparent",
                        border: "none",
                        borderBottom: leftTab === t ? "1px solid #007acc" : "1px solid transparent",
                        color: leftTab === t ? "#ffffff" : "#999999",
                        cursor: "pointer",
                      }}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </div>

              <div style={{ flex: 1, overflowY: "auto", padding: "4px 0" }}>
                {leftTab === "files" && renderTree("")}
                {leftTab === "search" && (
                  <div style={{ padding: "0 8px", display: "flex", flexDirection: "column", gap: 4 }}>
                    {hits.map((h, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => openFile(h.path, [h.line, h.line])}
                        style={{ textAlign: "left", background: "#1e1e1e", border: "1px solid #333", borderRadius: 4, padding: "4px 6px", cursor: "pointer", fontSize: "0.73rem", fontFamily: "monospace" }}
                      >
                        <div style={{ color: "#4fc1ff" }}>{h.path}:{h.line}</div>
                        <div style={{ color: "#cccccc", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{h.text}</div>
                      </button>
                    ))}
                  </div>
                )}
                {leftTab === "git" && (
                  <div style={{ padding: "0 10px", display: "flex", flexDirection: "column", gap: 4, fontSize: "0.72rem", fontFamily: "monospace", color: "#cccccc" }}>
                    {commits.map((c, idx) => <div key={idx}>{c}</div>)}
                  </div>
                )}
              </div>
            </div>
            <ResizeHandle
              side="left"
              onDelta={(dx) =>
                setLeftWidth((w) => {
                  const next = Math.min(480, Math.max(170, w + dx));
                  localStorage.setItem("robin_repos_left_w", String(next));
                  return next;
                })
              }
            />
          </>
        )}

        {/* CENTER PANE: Monaco Editor (VS Code Core) */}
        <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", background: "#1e1e1e" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", background: "#252526", borderBottom: "1px solid #2b2b2b", paddingRight: 8, gap: 6 }}>
            <div style={{ display: "flex", alignItems: "center", overflowX: "auto", flex: 1 }}>
              <button type="button" onClick={() => setLeftOpen((v) => !v)} style={{ background: "none", border: "none", color: "#cccccc", padding: "7px 9px", cursor: "pointer" }} title="Toggle Explorer">
                {leftOpen ? <PanelLeftClose size={14} /> : <PanelLeftOpen size={14} />}
              </button>
              {tabs.map((t) => (
                <div
                  key={t.path}
                  onClick={() => setActivePath(t.path)}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "7px 12px",
                    background: activePath === t.path ? "#1e1e1e" : "#2d2d2d",
                    borderRight: "1px solid #252526",
                    borderTop: activePath === t.path ? "1px solid #007acc" : "1px solid transparent",
                    fontSize: "0.78rem",
                    color: activePath === t.path ? "#ffffff" : "#969696",
                    cursor: "pointer",
                  }}
                >
                  <FileCode2 size={13} color="#519aba" />
                  <span style={{ fontFamily: "monospace" }}>{t.path.split("/").pop()}</span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      const next = tabs.filter((x) => x.path !== t.path);
                      setTabs(next);
                      if (activePath === t.path) setActivePath(next[0]?.path || "");
                    }}
                    style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "#969696" }}
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <input
                className="input"
                placeholder="Ln"
                value={gotoLine}
                onChange={(e) => setGotoLine(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && Number(gotoLine) > 0) {
                    const ln = Number(gotoLine);
                    setHighlightRange([ln, ln]);
                  }
                }}
                style={{ width: 52, padding: "2px 6px", fontSize: "0.74rem", background: "#3c3c3c", borderColor: "#3c3c3c" }}
              />
              {activeTab && (
                <button type="button" onClick={() => navigator.clipboard?.writeText(activeTab.content)} style={{ background: "none", border: "none", color: "#cccccc", cursor: "pointer", padding: 4 }} title="Copy file">
                  <Copy size={13} />
                </button>
              )}
              <button type="button" onClick={() => setRightOpen((v) => !v)} style={{ background: "none", border: "none", color: "#cccccc", padding: 4, cursor: "pointer" }} title="Toggle Code Assistant">
                {rightOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
              </button>
            </div>
          </div>

          {activeTab && (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "3px 12px", background: "#1e1e1e", borderBottom: "1px solid #2b2b2b", fontSize: "0.73rem", color: "#969696", gap: 8 }}>
              <span style={{ fontFamily: "monospace" }}>{selected?.name} › {activeTab.path.replace(/\//g, " › ")}</span>
              {activeTab.symbols.length > 0 && (
                <select
                  className="select"
                  style={{ width: "auto", padding: "1px 6px", fontSize: "0.72rem", background: "#252526", borderColor: "#333" }}
                  onChange={(e) => {
                    const ln = Number(e.target.value);
                    if (ln > 0) setHighlightRange([ln, ln]);
                  }}
                >
                  <option value="">Outline ({activeTab.symbols.length})</option>
                  {activeTab.symbols.map((s, idx) => (
                    <option key={idx} value={s.start_line}>{s.kind} {s.name} (L{s.start_line})</option>
                  ))}
                </select>
              )}
            </div>
          )}

          <div style={{ flex: 1, minHeight: 0 }}>
            {activeTab ? (
              <Editor
                height="100%"
                theme="vs-dark"
                language={activeLang}
                value={activeTab.content}
                onMount={(ed) => {
                  editorRef.current = ed;
                  if (highlightRange) applyHighlight(highlightRange);
                }}
                options={{
                  readOnly: true,
                  minimap: { enabled: true },
                  fontSize: 13,
                  scrollBeyondLastLine: false,
                  automaticLayout: true,
                  folding: true,
                }}
              />
            ) : (
              <div style={{ padding: 32, color: "#888" }}>Select a file from the Explorer to inspect source code in Monaco Editor.</div>
            )}
          </div>
        </div>

        {/* RIGHT PANE: Code Archaeologist Chat */}
        {rightOpen && (
          <>
            <ResizeHandle
              side="right"
              onDelta={(dx) =>
                setRightWidth((w) => {
                  const next = Math.min(620, Math.max(240, w + dx));
                  localStorage.setItem("robin_repos_right_w", String(next));
                  return next;
                })
              }
            />
            <div style={{ width: rightWidth, flexShrink: 0, borderLeft: "1px solid #2b2b2b", background: "#252526", display: "flex", flexDirection: "column" }}>
              <div style={{ padding: "8px 12px", borderBottom: "1px solid #2b2b2b" }}>
                <div style={{ fontSize: "0.78rem", fontWeight: 600, color: "#cccccc" }}>CODE ARCHAEOLOGIST</div>
                <div style={{ fontSize: "0.71rem", color: "#888888" }}>{selected ? selected.name : "No repo"}</div>
              </div>

              <div style={{ flex: 1, overflowY: "auto", padding: 10, display: "flex", flexDirection: "column", gap: 10 }}>
                {messages.length === 0 && !streaming && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    <div style={{ fontSize: "0.78rem", color: "#aaaaaa" }}>
                      Ask about <strong>{selected?.name}</strong>. Click citations to jump to exact lines.
                    </div>
                    {["Where is the main entry point?", "Explain the architecture", activePath ? `Explain ${activePath}` : "How are errors handled?"].map((q) => (
                      <button key={q} type="button" className="btn" style={{ justifyContent: "flex-start", fontSize: "0.75rem", background: "#2d2d2d" }} onClick={() => sendCodeQuestion(q)}>
                        {q}
                      </button>
                    ))}
                  </div>
                )}

                {messages.map((m) => (
                  <div key={m.id} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    {m.role === "assistant" && m.pipeline_steps?.length > 0 && <PipelineBadge steps={m.pipeline_steps} />}
                    <div className={`msg-bubble ${m.role === "user" ? "msg-user" : "msg-assistant"}`} style={{ fontSize: "0.82rem", padding: m.role === "user" ? "7px 10px" : 0 }}>
                      {m.role === "user" ? m.content : <MarkdownMessage content={m.content} />}
                    </div>
                    {m.citations?.length > 0 && (
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        {m.citations.map((c, idx) => {
                          const [fpath, range] = c.source.split(":");
                          const [sLine, eLine] = (range || "1-1").split("-").map(Number);
                          return (
                            <button key={idx} type="button" className="badge badge-ok" style={{ border: "none", cursor: "pointer" }} onClick={() => openFile(fpath, [sLine || 1, eLine || sLine || 1])}>
                              {c.title} ({range || "open"})
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ))}

                {streaming && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    <PipelineBadge steps={liveSteps} />
                    <div style={{ fontSize: "0.82rem" }}>
                      <MarkdownMessage content={(liveAnswer || "Thinking…") + " ▌"} />
                    </div>
                  </div>
                )}
              </div>

              <div style={{ padding: 8, borderTop: "1px solid #2b2b2b" }}>
                <div className="composer-pill" style={{ borderRadius: 12, padding: "5px 8px", background: "#3c3c3c" }}>
                  <textarea
                    rows={1}
                    placeholder={`Ask about ${selected?.name || "repo"}…`}
                    value={chatInput}
                    disabled={streaming || !selected}
                    onChange={(e) => setChatInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        sendCodeQuestion();
                      }
                    }}
                    style={{ flex: 1, background: "transparent", border: "none", outline: "none", resize: "none", fontSize: "0.82rem", padding: "3px 4px" }}
                  />
                  {streaming ? (
                    <button type="button" className="composer-send-btn" style={{ width: 26, height: 26, background: "#ef4444", color: "#fff" }} onClick={() => abortRef.current?.abort()}>
                      <Square size={10} fill="#fff" />
                    </button>
                  ) : (
                    <button type="button" className="composer-send-btn" style={{ width: 26, height: 26 }} disabled={!chatInput.trim() || !selected} onClick={() => sendCodeQuestion()}>
                      <ArrowUp size={13} />
                    </button>
                  )}
                </div>
              </div>
            </div>
          </>
        )}
      </div>

      {/* VS Code Bottom Status Bar */}
      <div style={{ height: 22, background: "#007acc", color: "#ffffff", fontSize: "0.72rem", display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 10px", flexShrink: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <GitBranch size={11} /> {selected?.branch || "main"} ({selected?.commit_sha || "HEAD"})
          </span>
          <span>Monaco Read-Only</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          {activeTab && <span>{activeTab.lineCount} lines</span>}
          <span style={{ textTransform: "uppercase" }}>{activeLang}</span>
          <span>UTF-8</span>
        </div>
      </div>
    </div>
  );
}
