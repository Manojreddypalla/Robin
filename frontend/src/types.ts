export type ModelChoice = "1" | "2";
export interface ModelSelection {
  modelChoice: ModelChoice;
  providerId?: string | null;
  modelId?: string | null;
}
export type AgentMode =
  | "auto"
  | "oracle"
  | "repo_search"
  | "book_search"
  | "personal_search"
  | "specialist"
  | "chat";

export interface Citation {
  type: "book" | "repo" | "web" | "news" | "memory" | "attachment";
  title: string;
  source: string;
  pages: number[];
  url: string | null;
  snippet: string;
}

export interface PipelineStep {
  node: string;
  label: string;
  status: "running" | "done" | "error";
  detail?: string;
}

export interface AttachmentMeta {
  name: string;
  kind: "file" | "folder";
  file_count: number;
  chars: number;
  truncated: boolean;
  skipped_files: string[];
}

export interface ChatMessage {
  id: string;
  thread_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations: Citation[];
  pipeline_steps: PipelineStep[];
  attachments: AttachmentMeta[];
  stopped: boolean;
  created_at: string;
}

export interface ThreadSummary {
  id: string;
  title: string;
  model_choice: ModelChoice | string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ThreadDetail extends ThreadSummary {
  messages: ChatMessage[];
}

export interface PendingConfirmation {
  id: string;
  thread_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  summary: string;
  status: string;
}

export interface HealthStatus {
  status: string;
  app_name: string;
  version: string;
  services: {
    gemini: {
      configured: boolean;
      key_count: number;
      active_key_index: number;
      last_rotation: string;
      model: string;
    };
    ollama: {
      reachable: boolean;
      url: string;
      oracle_model: string;
    };
    qdrant: {
      reachable: boolean;
      url: string;
    };
    mongodb: { reachable: boolean };
    neo4j: { reachable: boolean };
    newsapi: { configured: boolean; rss_fallback: boolean };
    memory: {
      mem0_connected: boolean;
      mem0_error: string | null;
      local_memory_count: number;
      saves_disabled: boolean;
    };
  };
}

export interface VaultStatus {
  qdrant_connected: boolean;
  qdrant_error?: string;
  collections: Record<string, { exists: boolean; points_count: number }>;
  books: string[];
  repos: string[];
}

export interface MemoryItem {
  id: string;
  content: string;
  source: string;
  synced_to_mem0: boolean;
  created_at: string;
}

export interface ToolInfo {
  name: string;
  description: string;
  args: Record<string, string>;
  requires_confirmation: boolean;
  category: string;
}

export interface MaskedSettings {
  user_id: string;
  user_name: string;
  user_college: string;
  user_grad_year: string;
  user_interests: string;
  user_vision: string;
  user_stack: string;
  robin_name: string;
  robin_role: string;
  robin_personality: string;
  robin_mentor_areas: string;
  app_version: string;
  gpu_name: string;
  qdrant_url: string;
  ollama_base_url: string;
  repo_collection: string;
  book_collection: string;
  mem_collection: string;
  router_model: string;
  rewrite_model: string;
  local_oracle_model: string;
  gemini_model: string;
  embed_model: string;
  memory_llm_model: string;
  disable_memory_saves: boolean;
  credentials: {
    gemini_key_count: number;
    gemini_keys_masked: string[];
    active_gemini_key_index: number;
    news_api_key_set: boolean;
    news_api_key_masked: string;
    mongo_uri_set: boolean;
    neo4j_password_set: boolean;
  };
}

export type StreamEvent =
  | { type: "run_started"; run_id: string }
  | { type: "step"; node: string; label: string; status: "running" | "done" | "error" }
  | { type: "token"; content: string }
  | { type: "citations"; citations: Citation[] }
  | { type: "confirmation_required"; confirmation: PendingConfirmation }
  | { type: "error"; message: string }
  | { type: "done"; stopped: boolean; message_id: string };
