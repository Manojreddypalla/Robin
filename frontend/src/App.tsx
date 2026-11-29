import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  BookOpen,
  Brain,
  Check,
  ChevronDown,
  Code2,
  FileText,
  FolderArchive,
  Menu,
  Paperclip,
  Plus,
  ShieldCheck,
  Sparkles,
  Square,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { api } from "./api";
import { BooksPanel } from "./components/BooksPanel";
import { CitationCards } from "./components/CitationCards";
import { ConfirmationCard } from "./components/ConfirmationCard";
import { MarkdownMessage } from "./components/MarkdownMessage";
import { McpAgentsPanel } from "./components/McpAgentsPanel";
import { MemoryPanel } from "./components/MemoryPanel";
import { ModelsHealthPanel } from "./components/ModelsHealthPanel";
import { PipelineBadge } from "./components/PipelineBadge";
import { ReposPanel } from "./components/ReposPanel";
import { ResearchPanel } from "./components/ResearchPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { type ActiveTab, Sidebar } from "./components/Sidebar";
import { ToolsPanel } from "./components/ToolsPanel";
import { VaultPanel } from "./components/VaultPanel";
import type {
  AgentMode,
  AttachmentMeta,
  ChatMessage,
  Citation,
  HealthStatus,
  ModelChoice,
  PendingConfirmation,
  PipelineStep,
  ThreadSummary,
} from "./types";

export function App() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [modelChoice, setModelChoice] = useState<ModelChoice>("2");
  const [agentMode, setAgentMode] = useState<AgentMode>("auto");
  const [sourceOnly, setSourceOnly] = useState(false);
  const [temporaryChat, setTemporaryChat] = useState(false);
  const [catalogModels, setCatalogModels] = useState<any[]>([]);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [selectedModelId, setSelectedModelId] = useState<string | null>(null);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [quickKeyOpen, setQuickKeyOpen] = useState(false);
  const [quickProv, setQuickProv] = useState({ provider_type: "gemini", name: "Google Gemini", base_url: "https://generativelanguage.googleapis.com", api_key: "", default_model: "gemini-2.5-flash" });
  const [quickMsg, setQuickMsg] = useState("");

  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState<PipelineStep[]>([]);
  const [liveContent, setLiveContent] = useState("");
  const [liveCitations, setLiveCitations] = useState<Citation[]>([]);
  const [pendingConfirmation, setPendingConfirmation] = useState<PendingConfirmation | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [fileContext, setFileContext] = useState("");
  const [folderContext, setFolderContext] = useState("");
  const [attachments, setAttachments] = useState<AttachmentMeta[]>([]);
  const [uploading, setUploading] = useState(false);
  const [plusMenuOpen, setPlusMenuOpen] = useState(false);
  const [engineMenuOpen, setEngineMenuOpen] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const zipInputRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<HTMLDivElement | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (composerRef.current && !composerRef.current.contains(e.target as Node)) {
        setPlusMenuOpen(false);
        setEngineMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const refreshHealth = async () => {
    try {
      setHealth(await api.getHealth());
    } catch {
      // backend might be restarting
    }
  };

  const refreshThreads = async (selectFirst = false) => {
    const list = await api.listThreads();
    setThreads(list);
    if (selectFirst && list.length > 0) {
      await selectThread(list[0].id);
    } else if (selectFirst && list.length === 0) {
      const created = await api.createThread("New Chat", modelChoice);
      setThreads([created]);
      setActiveThreadId(created.id);
      setMessages([]);
    }
  };

  const selectThread = async (id: string) => {
    setActiveThreadId(id);
    setPendingConfirmation(null);
    setErrorBanner(null);
    const detail = await api.getThread(id);
    setMessages(detail.messages);
    if (detail.model_choice === "1" || detail.model_choice === "2") {
      setModelChoice(detail.model_choice);
    }
  };

  useEffect(() => {
    refreshHealth();
    refreshThreads(true);
    fetch("/api/providers/catalog")
      .then((r) => r.json())
      .then((d) => setCatalogModels(d.models || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
        setCmdQuery("");
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, liveContent, liveSteps]);

  const handleNewThread = async () => {
    const created = await api.createThread("New Chat", modelChoice);
    setThreads((prev) => [created, ...prev]);
    setActiveThreadId(created.id);
    setMessages([]);
    setPendingConfirmation(null);
    setActiveTab("chat");
  };

  const handleRenameThread = async (id: string, title: string) => {
    await api.updateThread(id, { title });
    setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, title } : t)));
  };

  const handleDeleteThread = async (id: string) => {
    await api.deleteThread(id);
    const remaining = threads.filter((t) => t.id !== id);
    setThreads(remaining);
    if (activeThreadId === id) {
      if (remaining.length > 0) {
        await selectThread(remaining[0].id);
      } else {
        await handleNewThread();
      }
    }
  };

  const handleChangeModel = async (m: ModelChoice) => {
    setModelChoice(m);
    if (activeThreadId) {
      await api.updateThread(activeThreadId, { model_choice: m }).catch(() => {});
    }
  };

  const handleUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setErrorBanner(null);
    try {
      const res = await api.parseAttachment(file);
      if (res.meta.kind === "folder") {
        setFolderContext(res.context);
        setFileContext("");
      } else {
        setFileContext(res.context);
        setFolderContext("");
      }
      setAttachments([res.meta]);
    } catch (e) {
      setErrorBanner((e as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const clearAttachments = () => {
    setFileContext("");
    setFolderContext("");
    setAttachments([]);
  };

  const handleStop = async () => {
    abortRef.current?.abort();
    if (runIdRef.current) {
      await api.cancelRun(runIdRef.current).catch(() => {});
    }
  };

  const handleSend = async () => {
    const prompt = input.trim();
    if (!prompt || isStreaming) return;

    let tid = activeThreadId;
    if (!tid) {
      const created = await api.createThread("New Chat", modelChoice);
      tid = created.id;
      setActiveThreadId(tid);
      setThreads((prev) => [created, ...prev]);
    }

    const userMsg: ChatMessage = {
      id: `local-${Date.now()}`,
      thread_id: tid,
      role: "user",
      content: prompt,
      citations: [],
      pipeline_steps: [],
      attachments,
      stopped: false,
      created_at: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setErrorBanner(null);
    setPendingConfirmation(null);
    setIsStreaming(true);
    setLiveSteps([]);
    setLiveContent("");
    setLiveCitations([]);

    const sentFileCtx = fileContext;
    const sentFolderCtx = folderContext;
    const sentAtts = attachments;
    clearAttachments();

    const controller = new AbortController();
    abortRef.current = controller;
    runIdRef.current = null;

    try {
      await api.streamChat(
        {
          thread_id: tid,
          message: prompt,
          model_choice: modelChoice,
          provider_id: selectedProviderId,
          model_id: selectedModelId,
          agent_mode: agentMode,
          source_only: sourceOnly,
          temporary: temporaryChat,
          file_context: sentFileCtx,
          folder_context: sentFolderCtx,
          attachments: sentAtts,
        },
        (ev) => {
          if (ev.type === "run_started") {
            runIdRef.current = ev.run_id;
          } else if (ev.type === "step") {
            setLiveSteps((prev) => {
              const idx = prev.findIndex((s) => s.node === ev.node);
              const nextStep = { node: ev.node, label: ev.label, status: ev.status, detail: (ev as any).detail };
              if (idx >= 0) {
                const copy = [...prev];
                copy[idx] = nextStep;
                return copy;
              }
              return [...prev, nextStep];
            });
          } else if (ev.type === "token") {
            setLiveContent((prev) => prev + ev.content);
          } else if (ev.type === "citations") {
            setLiveCitations(ev.citations);
          } else if (ev.type === "confirmation_required") {
            setPendingConfirmation(ev.confirmation);
          } else if (ev.type === "error") {
            setErrorBanner(ev.message);
          }
        },
        controller.signal
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError") {
        setErrorBanner((e as Error).message);
      }
    } finally {
      setIsStreaming(false);
      abortRef.current = null;
      runIdRef.current = null;
      setLiveSteps([]);
      setLiveContent("");
      setLiveCitations([]);
      await selectThread(tid);
      await refreshThreads(false);
      await refreshHealth();
    }
  };

  const handleConfirmDecision = async (approved: boolean) => {
    if (!pendingConfirmation) return;
    setConfirmBusy(true);
    try {
      const res = await api.confirmTool(pendingConfirmation.id, approved);
      setPendingConfirmation(null);
      setMessages((prev) => [...prev, res.message]);
    } catch (e) {
      setErrorBanner((e as Error).message);
    } finally {
      setConfirmBusy(false);
    }
  };

  const speakText = (text: string) => {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text.slice(0, 600));
    window.speechSynthesis.speak(utter);
  };

  return (
    <div className="app-shell">
      {!sidebarCollapsed && (
        <Sidebar
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          activeTab={activeTab}
          onSelectTab={(tab) => {
            setActiveTab(tab);
            if (tab === "repos" || tab === "books") setSidebarCollapsed(true);
          }}
          threads={threads}
          activeThreadId={activeThreadId}
          onSelectThread={selectThread}
          onNewThread={handleNewThread}
          onRenameThread={handleRenameThread}
          onDeleteThread={handleDeleteThread}
          health={health}
        />
      )}

      <main className="main-area">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button
              type="button"
              className="btn"
              onClick={() => {
                if (window.innerWidth <= 820) setSidebarOpen((v) => !v);
                else setSidebarCollapsed((v) => !v);
              }}
              style={{ padding: "5px 8px" }}
              title="Toggle Sidebar"
            >
              <Menu size={16} />
            </button>
            <strong style={{ fontSize: "0.95rem" }}>
              {activeTab === "chat"
                ? threads.find((t) => t.id === activeThreadId)?.title || "Robin 3.0"
                : activeTab.toUpperCase()}
            </strong>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
            <span>
              Engine:{" "}
              <strong style={{ color: "var(--text-primary)" }}>
                {selectedModelId || (modelChoice === "2"
                  ? health?.services.gemini.model || "Gemini Cloud"
                  : health?.services.ollama.oracle_model || "Local Ollama")}
              </strong>
            </span>
          </div>
        </header>

        {activeTab === "books" && <BooksPanel modelChoice={modelChoice} providerId={selectedProviderId} modelId={selectedModelId} />}
        {activeTab === "repos" && <ReposPanel modelChoice={modelChoice} providerId={selectedProviderId} modelId={selectedModelId} />}
        {activeTab === "research" && <ResearchPanel modelChoice={modelChoice} providerId={selectedProviderId} modelId={selectedModelId} />}
        {activeTab === "vault" && <VaultPanel />}
        {activeTab === "memory" && <MemoryPanel />}
        {activeTab === "models" && <ModelsHealthPanel />}
        {activeTab === "mcp" && <McpAgentsPanel />}
        {activeTab === "tools" && <ToolsPanel />}
        {activeTab === "settings" && (
          <SettingsPanel
            onSaved={() => {
              refreshHealth();
              fetch("/api/providers/catalog")
                .then((r) => r.json())
                .then((d) => setCatalogModels(d.models || []))
                .catch(() => {});
            }}
          />
        )}

        {activeTab === "chat" && (
          <>
            <div ref={scrollRef} className="chat-scroll">
              {messages.length === 0 && !isStreaming && (
                <div style={{ maxWidth: 680, margin: "60px auto 20px", textAlign: "center", display: "flex", flexDirection: "column", gap: 14, alignItems: "center" }}>
                  <div style={{ fontSize: "1.65rem", fontWeight: 700, letterSpacing: "-0.02em" }}>
                    {health?.app_name || "Robin 3.0"}
                  </div>
                  <p style={{ margin: 0, color: "var(--text-secondary)", fontSize: "0.94rem", maxWidth: 520, lineHeight: 1.5 }}>
                    Local-first AI Archaeologist & Engineering Co-Pilot. Grounded in your PDFs, codebases, personal memory, and research tools.
                  </p>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8, justifyContent: "center", marginTop: 6 }}>
                    {[
                      ["Explain page 12 of AI Engineering.pdf", "book_search"],
                      ["Search my Robin repo architecture", "repo_search"],
                      ["What do you remember about my goals?", "personal_search"],
                      ["Latest AI engineering news", "specialist"],
                    ].map(([q, mode]) => (
                      <button
                        key={q}
                        type="button"
                        className="btn"
                        style={{ borderRadius: 999, fontSize: "0.78rem", color: "var(--text-secondary)" }}
                        onClick={() => {
                          setAgentMode(mode as AgentMode);
                          setInput(q);
                        }}
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m) => (
                <div key={m.id} className="msg-row">
                  {m.role === "assistant" && m.pipeline_steps.length > 0 && (
                    <PipelineBadge steps={m.pipeline_steps} />
                  )}
                  <div className={`msg-bubble ${m.role === "user" ? "msg-user" : "msg-assistant"}`}>
                    {m.attachments.length > 0 && (
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 8 }}>
                        {m.attachments.map((a, idx) => (
                          <span key={idx} className="badge badge-ok">
                            {a.kind === "folder" ? `📁 ${a.name} (${a.file_count} files)` : `📄 ${a.name}`}
                            {a.truncated ? " (truncated)" : ""}
                          </span>
                        ))}
                      </div>
                    )}
                    {m.role === "user" ? (
                      <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>
                    ) : (
                      <>
                        <MarkdownMessage content={m.content || (m.stopped ? "*(stopped)*" : "")} />
                        <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 8 }}>
                          {m.stopped && (
                            <span style={{ fontSize: "0.75rem", color: "var(--warning)" }}>Stopped by user</span>
                          )}
                          <button
                            type="button"
                            onClick={() => speakText(m.content)}
                            title="Read aloud"
                            style={{
                              background: "none",
                              border: "none",
                              cursor: "pointer",
                              color: "var(--text-muted)",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                              fontSize: "0.74rem",
                              padding: 0,
                            }}
                          >
                            <Volume2 size={13} /> Speak
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                  {m.role === "assistant" && <CitationCards citations={m.citations} />}
                </div>
              ))}

              {isStreaming && (
                <div className="msg-row">
                  <PipelineBadge steps={liveSteps} />
                  <div className="msg-bubble msg-assistant">
                    <MarkdownMessage content={(liveContent || "Thinking…") + " ▌"} />
                  </div>
                  <CitationCards citations={liveCitations} />
                </div>
              )}

              {pendingConfirmation && (
                <ConfirmationCard
                  confirmation={pendingConfirmation}
                  busy={confirmBusy}
                  onDecision={handleConfirmDecision}
                />
              )}

              {errorBanner && (
                <div
                  className="card"
                  style={{
                    maxWidth: 880,
                    margin: "0 auto",
                    width: "100%",
                    borderColor: "var(--danger)",
                    color: "#fca5a5",
                    fontSize: "0.86rem",
                  }}
                >
                  {errorBanner}
                </div>
              )}
            </div>

            <div className="composer-wrap">
              <div ref={composerRef} className="composer-shell">
                {/* Hidden file inputs */}
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.txt,.md,.py,.js,.ts,.tsx,.json,.yaml,.yml,.toml,.csv,.html,.xml,.rs,.go,.cpp,.c,.java"
                  style={{ display: "none" }}
                  disabled={isStreaming || uploading}
                  onChange={(e) => {
                    handleUpload(e.target.files?.[0]);
                    e.target.value = "";
                  }}
                />
                <input
                  ref={zipInputRef}
                  type="file"
                  accept=".zip"
                  style={{ display: "none" }}
                  disabled={isStreaming || uploading}
                  onChange={(e) => {
                    handleUpload(e.target.files?.[0]);
                    e.target.value = "";
                  }}
                />

                {/* Active mode / attachment chips */}
                {(agentMode !== "auto" || sourceOnly || attachments.length > 0 || uploading) && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 8, paddingLeft: 6 }}>
                    {agentMode !== "auto" && (
                      <span className="badge badge-ok" style={{ background: "#2f2f2f", color: "#ececec", border: "1px solid var(--border-strong)" }}>
                        Agent: {agentMode.replace("_", " ")}
                        <button type="button" onClick={() => setAgentMode("auto")} style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "var(--text-secondary)" }}>
                          <X size={12} />
                        </button>
                      </span>
                    )}
                    {sourceOnly && (
                      <span className="badge badge-ok" style={{ background: "#2f2f2f", color: "#34d399", border: "1px solid var(--border-strong)" }}>
                        Source-only
                        <button type="button" onClick={() => setSourceOnly(false)} style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "var(--text-secondary)" }}>
                          <X size={12} />
                        </button>
                      </span>
                    )}
                    {uploading && <span style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>Parsing attachment…</span>}
                    {attachments.map((a, i) => (
                      <span key={i} className="badge badge-ok">
                        {a.kind === "folder" ? `📁 ${a.name} (${a.file_count})` : `📄 ${a.name}`}
                        <button type="button" onClick={clearAttachments} style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "inherit" }}>
                          <X size={12} />
                        </button>
                      </span>
                    ))}
                    <div style={{ height: 1, background: "var(--border)", margin: "4px 6px" }} />
                    <button
                      type="button"
                      className="popover-item"
                      onClick={() => {
                        setEngineMenuOpen(false);
                        setQuickMsg("");
                        setQuickKeyOpen(true);
                      }}
                    >
                      <Plus size={14} />
                      <span style={{ fontSize: "0.82rem", fontWeight: 500 }}>Add API Key / Provider…</span>
                    </button>
                  </div>
                )}

                {/* + Popover Menu (ChatGPT style) */}
                {plusMenuOpen && (
                  <div className="popover-menu">
                    <button type="button" className="popover-item" onClick={() => { setPlusMenuOpen(false); fileInputRef.current?.click(); }}>
                      <Paperclip size={16} color="#a3a3a3" />
                      <div>
                        <div style={{ fontSize: "0.84rem", fontWeight: 500 }}>Add files <span style={{ color: "var(--text-muted)", fontWeight: 400 }}>PDF, code, or text</span></div>
                      </div>
                    </button>
                    <button type="button" className="popover-item" onClick={() => { setPlusMenuOpen(false); zipInputRef.current?.click(); }}>
                      <FolderArchive size={16} color="#a3a3a3" />
                      <div>
                        <div style={{ fontSize: "0.84rem", fontWeight: 500 }}>Add folder (.zip) <span style={{ color: "var(--text-muted)", fontWeight: 400 }}>Upload zipped project</span></div>
                      </div>
                    </button>
                    <div style={{ height: 1, background: "var(--border)", margin: "4px 6px" }} />
                    {[
                      { id: "auto", label: "Auto Router", desc: "Pick the best agent automatically", icon: <Sparkles size={16} color="#a3a3a3" /> },
                      { id: "book_search", label: "Books (PDF)", desc: "Search & cite original textbooks", icon: <BookOpen size={16} color="#f87171" /> },
                      { id: "repo_search", label: "Codebase", desc: "Investigate repos, symbols & lines", icon: <Code2 size={16} color="#60a5fa" /> },
                      { id: "personal_search", label: "Personal Memory", desc: "Recall saved notes & context", icon: <Brain size={16} color="#c084fc" /> },
                      { id: "specialist", label: "MCP & Web Tools", desc: "Web search, news & workspace", icon: <Wrench size={16} color="#34d399" /> },
                      { id: "oracle", label: "Oracle Chat", desc: "Direct reasoning without vault lookup", icon: <FileText size={16} color="#fbbf24" /> },
                    ].map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        className={`popover-item ${agentMode === item.id ? "active" : ""}`}
                        onClick={() => {
                          setAgentMode(item.id as AgentMode);
                          setPlusMenuOpen(false);
                        }}
                      >
                        {item.icon}
                        <div style={{ flex: 1 }}>
                          <span style={{ fontSize: "0.84rem", fontWeight: 500 }}>{item.label}</span>{" "}
                          <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{item.desc}</span>
                        </div>
                        {agentMode === item.id && <Check size={14} color="#ececec" />}
                      </button>
                    ))}
                    <div style={{ height: 1, background: "var(--border)", margin: "4px 6px" }} />
                    <button
                      type="button"
                      className={`popover-item ${sourceOnly ? "active" : ""}`}
                      onClick={() => setSourceOnly((v) => !v)}
                    >
                      <ShieldCheck size={16} color="#34d399" />
                      <div style={{ flex: 1 }}>
                        <span style={{ fontSize: "0.84rem", fontWeight: 500 }}>Source-only mode</span>{" "}
                        <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Strict verified evidence only</span>
                      </div>
                      {sourceOnly && <Check size={14} color="#34d399" />}
                    </button>
                    <button
                      type="button"
                      className={`popover-item ${temporaryChat ? "active" : ""}`}
                      onClick={() => setTemporaryChat((v) => !v)}
                    >
                      <Brain size={16} color="#fbbf24" />
                      <div style={{ flex: 1 }}>
                        <span style={{ fontSize: "0.84rem", fontWeight: 500 }}>Temporary chat</span>{" "}
                        <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Do not save to memory</span>
                      </div>
                      {temporaryChat && <Check size={14} color="#fbbf24" />}
                    </button>
                  </div>
                )}

                {/* Engine Popover Menu (Unified Provider Catalog + Quick Local/Gemini) */}
                {engineMenuOpen && (
                  <div className="popover-menu popover-menu-right" style={{ width: 290, maxHeight: 340, overflowY: "auto" }}>
                    <button
                      type="button"
                      className={`popover-item ${!selectedProviderId && modelChoice === "2" ? "active" : ""}`}
                      onClick={() => { setSelectedProviderId(null); setSelectedModelId(null); handleChangeModel("2"); setEngineMenuOpen(false); }}
                    >
                      <div style={{ flex: 1 }}>
                        <div style={{ fontSize: "0.84rem", fontWeight: 500 }}>Gemini Cloud (Default)</div>
                        <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>{health?.services.gemini.model || "gemini-2.5-flash"}</div>
                      </div>
                      {!selectedProviderId && modelChoice === "2" && <Check size={14} />}
                    </button>
                    <button
                      type="button"
                      className={`popover-item ${!selectedProviderId && modelChoice === "1" ? "active" : ""}`}
                      onClick={() => { setSelectedProviderId(null); setSelectedModelId(null); handleChangeModel("1"); setEngineMenuOpen(false); }}
                    >
                      <div style={{ flex: 1 }}>
                        <div style={{ fontSize: "0.84rem", fontWeight: 500 }}>Local Ollama (Default)</div>
                        <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>{health?.services.ollama.oracle_model || "local"}</div>
                      </div>
                      {!selectedProviderId && modelChoice === "1" && <Check size={14} />}
                    </button>
                    {catalogModels.length > 0 && <div style={{ height: 1, background: "var(--border)", margin: "4px 6px" }} />}
                    {catalogModels.map((cm, idx) => (
                      <button
                        key={`${cm.provider_id}-${cm.model}-${idx}`}
                        type="button"
                        className={`popover-item ${selectedProviderId === cm.provider_id && selectedModelId === cm.model ? "active" : ""}`}
                        onClick={() => {
                          setSelectedProviderId(cm.provider_id);
                          setSelectedModelId(cm.model);
                          handleChangeModel(cm.is_local ? "1" : "2");
                          setEngineMenuOpen(false);
                        }}
                      >
                        <div style={{ flex: 1 }}>
                          <div style={{ fontSize: "0.82rem", fontWeight: 500 }}>{cm.model}</div>
                          <div style={{ fontSize: "0.71rem", color: "var(--text-muted)" }}>{cm.provider_name} · {cm.is_local ? "Local" : "Cloud"}</div>
                        </div>
                        {selectedProviderId === cm.provider_id && selectedModelId === cm.model && <Check size={14} />}
                      </button>
                    ))}
                    <div style={{ height: 1, background: "var(--border)", margin: "4px 6px" }} />
                    <button
                      type="button"
                      className="popover-item"
                      onClick={() => {
                        setEngineMenuOpen(false);
                        setQuickMsg("");
                        setQuickKeyOpen(true);
                      }}
                    >
                      <Plus size={14} />
                      <span style={{ fontSize: "0.82rem", fontWeight: 500 }}>Add API Key / Provider…</span>
                    </button>
                  </div>
                )}

                {/* Sleek Pill Composer */}
                <div className="composer-pill">
                  <button
                    type="button"
                    className="composer-icon-btn"
                    title="Agents, files & options"
                    disabled={isStreaming}
                    onClick={() => { setPlusMenuOpen((v) => !v); setEngineMenuOpen(false); }}
                  >
                    <Plus size={18} />
                  </button>

                  <textarea
                    rows={1}
                    placeholder="Ask Robin"
                    value={input}
                    disabled={isStreaming}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        handleSend();
                      }
                    }}
                    style={{
                      flex: 1,
                      background: "transparent",
                      border: "none",
                      outline: "none",
                      resize: "none",
                      fontSize: "0.94rem",
                      lineHeight: 1.45,
                      padding: "6px 4px",
                      color: "var(--text-primary)",
                    }}
                  />

                  <button
                    type="button"
                    onClick={() => { setEngineMenuOpen((v) => !v); setPlusMenuOpen(false); }}
                    disabled={isStreaming}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "var(--text-secondary)",
                      fontSize: "0.8rem",
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      cursor: "pointer",
                      padding: "6px 8px",
                      borderRadius: 999,
                    }}
                  >
                    <span>{selectedModelId || (modelChoice === "2" ? "Gemini" : "Ollama")}</span>
                    <ChevronDown size={13} />
                  </button>

                  {isStreaming ? (
                    <button type="button" className="composer-send-btn" style={{ background: "#ef4444", color: "#fff" }} onClick={handleStop} title="Stop">
                      <Square size={13} fill="#fff" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="composer-send-btn"
                      disabled={!input.trim()}
                      onClick={handleSend}
                      title="Send"
                    >
                      <ArrowUp size={16} />
                    </button>
                  )}
                </div>
              </div>
            </div>
          </>
        )}
      </main>

      {/* Ctrl+K Command Palette */}
      {cmdOpen && (
        <div
          onClick={() => setCmdOpen(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.55)", zIndex: 100, display: "flex", justifyContent: "center", alignItems: "flex-start", paddingTop: "14vh" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{ width: 460, maxWidth: "92vw", background: "#242424", border: "1px solid var(--border-strong)", borderRadius: 14, padding: 10, boxShadow: "0 20px 50px rgba(0,0,0,0.6)", display: "flex", flexDirection: "column", gap: 6 }}
          >
            <input
              autoFocus
              className="input"
              placeholder="Jump to workspace or action… (Esc to close)"
              value={cmdQuery}
              onChange={(e) => setCmdQuery(e.target.value)}
            />
            {[
              { label: "New Chat", action: () => handleNewThread() },
              { label: "Go to Chat", action: () => setActiveTab("chat") },
              { label: "Go to PDF Viewer & Books", action: () => setActiveTab("books") },
              { label: "Go to Code Archaeologist", action: () => setActiveTab("repos") },
              { label: "Go to Deep Research", action: () => setActiveTab("research") },
              { label: "Go to Vault & Ingestion", action: () => setActiveTab("vault") },
              { label: "Go to Memory", action: () => setActiveTab("memory") },
              { label: "Go to Models & Health", action: () => setActiveTab("models") },
              { label: "Go to MCP & CLI Agents", action: () => setActiveTab("mcp") },
              { label: "Go to Settings & Providers", action: () => setActiveTab("settings") },
            ]
              .filter((c) => c.label.toLowerCase().includes(cmdQuery.toLowerCase()))
              .map((c) => (
                <button
                  key={c.label}
                  type="button"
                  className="popover-item"
                  onClick={() => {
                    c.action();
                    setCmdOpen(false);
                  }}
                >
                  <span style={{ fontSize: "0.86rem" }}>{c.label}</span>
                </button>
              ))}
          </div>
        </div>
      )}

      {/* Quick Add API Key / Provider Modal right from Chat */}
      {quickKeyOpen && (
        <div
          onClick={() => setQuickKeyOpen(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)", zIndex: 110, display: "flex", justifyContent: "center", alignItems: "center" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="card"
            style={{ width: 440, maxWidth: "92vw", display: "flex", flexDirection: "column", gap: 10 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>Add API Key / Model Provider</strong>
              <button type="button" onClick={() => setQuickKeyOpen(false)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)" }}><X size={16} /></button>
            </div>
            <select
              className="select"
              value={quickProv.provider_type}
              onChange={(e) => {
                const pt = e.target.value;
                const presets: Record<string, [string, string, string]> = {
                  gemini: ["Google Gemini", "https://generativelanguage.googleapis.com", "gemini-2.5-flash"],
                  openai: ["OpenAI", "https://api.openai.com/v1", "gpt-4o-mini"],
                  nvidia_nim: ["NVIDIA NIM", "https://integrate.api.nvidia.com/v1", "meta/llama-3.1-8b-instruct"],
                  anthropic: ["Anthropic Claude", "https://api.anthropic.com/v1", "claude-3-5-haiku-latest"],
                  openrouter: ["OpenRouter", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"],
                  deepseek: ["DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat"],
                  groq: ["Groq", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"],
                  ollama: ["Ollama (Local)", "http://127.0.0.1:11434", "qwen3:4b"],
                };
                const [nm, url, mdl] = presets[pt] || [pt, "", ""];
                setQuickProv({ provider_type: pt, name: nm, base_url: url, api_key: "", default_model: mdl });
              }}
            >
              <option value="gemini">Google Gemini</option>
              <option value="nvidia_nim">NVIDIA NIM / API Catalog</option>
              <option value="openai">OpenAI</option>
              <option value="anthropic">Anthropic Claude</option>
              <option value="openrouter">OpenRouter</option>
              <option value="deepseek">DeepSeek</option>
              <option value="groq">Groq</option>
              <option value="ollama">Ollama (Local)</option>
            </select>
            <input className="input" placeholder="Base URL" value={quickProv.base_url} onChange={(e) => setQuickProv((p) => ({ ...p, base_url: e.target.value }))} />
            <input type="password" className="input" placeholder="API Key (stored DPAPI-encrypted on backend)" value={quickProv.api_key} onChange={(e) => setQuickProv((p) => ({ ...p, api_key: e.target.value }))} />
            <input className="input" placeholder="Model ID (e.g. gemini-2.5-flash)" value={quickProv.default_model} onChange={(e) => setQuickProv((p) => ({ ...p, default_model: e.target.value }))} />
            {quickMsg && <div style={{ fontSize: "0.8rem", color: "var(--success)" }}>{quickMsg}</div>}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={async () => {
                  if (quickProv.provider_type === "gemini" && quickProv.api_key.trim()) {
                    await api.updateSettings({ gemini_keys: quickProv.api_key.split(",").map((k) => k.trim()).filter(Boolean) });
                  }
                  const created = await fetch("/api/providers", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(quickProv),
                  }).then((r) => r.json());
                  setSelectedProviderId(created.id);
                  setSelectedModelId(quickProv.default_model);
                  const cat = await fetch("/api/providers/catalog").then((r) => r.json());
                  setCatalogModels(cat.models || []);
                  await refreshHealth();
                  setQuickMsg("Saved & selected!");
                  setTimeout(() => setQuickKeyOpen(false), 600);
                }}
              >
                Save & Use
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
