import type {
  AgentMode,
  AttachmentMeta,
  ChatMessage,
  HealthStatus,
  MaskedSettings,
  MemoryItem,
  ModelChoice,
  StreamEvent,
  ThreadDetail,
  ThreadSummary,
  ToolInfo,
  VaultStatus,
} from "./types";

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => jsonFetch<HealthStatus>("/api/health"),

  listThreads: () => jsonFetch<ThreadSummary[]>("/api/threads"),
  createThread: (title = "New Chat", model_choice: ModelChoice = "2") =>
    jsonFetch<ThreadSummary>("/api/threads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, model_choice }),
    }),
  getThread: (id: string) => jsonFetch<ThreadDetail>(`/api/threads/${id}`),
  updateThread: (id: string, data: { title?: string; model_choice?: ModelChoice }) =>
    jsonFetch<ThreadDetail>(`/api/threads/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  deleteThread: (id: string) =>
    jsonFetch<{ deleted: boolean }>(`/api/threads/${id}`, { method: "DELETE" }),

  cancelRun: (runId: string) =>
    jsonFetch<{ cancelled: boolean }>(`/api/chat/cancel/${runId}`, { method: "POST" }),

  confirmTool: (confirmation_id: string, approved: boolean) =>
    jsonFetch<{ confirmation: unknown; message: ChatMessage }>("/api/chat/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirmation_id, approved }),
    }),

  parseAttachment: async (file: File): Promise<{ context: string; meta: AttachmentMeta }> => {
    const fd = new FormData();
    fd.append("file", file);
    return jsonFetch<{ context: string; meta: AttachmentMeta }>("/api/attachments/parse", {
      method: "POST",
      body: fd,
    });
  },

  getVaultStatus: () => jsonFetch<VaultStatus>("/api/vault/status"),
  ingestRepo: (repo_url: string) =>
    jsonFetch<{ repo_name: string; action: string; files_loaded: number; chunks_indexed: number }>(
      "/api/vault/ingest/repo",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_url }),
      }
    ),
  ingestBooks: async (files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    return jsonFetch<{ files_saved: string[]; chunks_indexed: number }>("/api/vault/ingest/books", {
      method: "POST",
      body: fd,
    });
  },
  ingestPersonal: async (files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    return jsonFetch<{ files_saved: string[]; memories_synced: number }>("/api/vault/ingest/personal", {
      method: "POST",
      body: fd,
    });
  },

  listMemories: (q = "") =>
    jsonFetch<{ status: HealthStatus["services"]["memory"]; memories: MemoryItem[] }>(
      `/api/memories?q=${encodeURIComponent(q)}`
    ),
  addMemory: (content: string) =>
    jsonFetch<MemoryItem>("/api/memories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, source: "manual" }),
    }),
  deleteMemory: (id: string) =>
    jsonFetch<{ deleted: boolean }>(`/api/memories/${id}`, { method: "DELETE" }),

  listTools: () => jsonFetch<{ tools: ToolInfo[] }>("/api/tools"),
  executeTool: (tool: string, args: Record<string, unknown>, confirmed = false) =>
    jsonFetch<{ requires_confirmation: boolean; tool: string; output?: string; summary?: string }>(
      "/api/tools/execute",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tool, args, confirmed }),
      }
    ),

  getSettings: () => jsonFetch<MaskedSettings>("/api/settings"),
  updateSettings: (updates: Record<string, unknown>) =>
    jsonFetch<MaskedSettings>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updates),
    }),

  streamChat: async (
    payload: {
      thread_id: string;
      message: string;
      model_choice: ModelChoice;
      provider_id?: string | null;
      model_id?: string | null;
      agent_mode: AgentMode;
      source_only?: boolean;
      temporary?: boolean;
      book_id?: string;
      repo_id?: string;
      repo_mode?: "analyze" | "code";
      file_context: string;
      folder_context: string;
      attachments: AttachmentMeta[];
    },
    onEvent: (ev: StreamEvent) => void,
    signal: AbortSignal
  ) => {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
    if (!res.ok || !res.body) {
      throw new Error(`Stream failed (HTTP ${res.status})`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        for (const line of frame.split("\n")) {
          if (line.startsWith("data: ")) {
            try {
              onEvent(JSON.parse(line.slice(6)) as StreamEvent);
            } catch {
              // ignore malformed SSE line
            }
          }
        }
      }
    }
  },
};
