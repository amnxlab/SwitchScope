export const API_BASE =
  (import.meta.env.VITE_API_BASE as string) || "http://localhost:8000";

// ---------------------------------------------------------------------------
// Types (mirror backend/app/schemas.py)
// ---------------------------------------------------------------------------

export interface HealthResponse {
  status: "ok" | "degraded" | "down";
  chromadb: boolean;
  llm_provider: string;
  llm_model: string;
  llm_key_configured: boolean;
  embedding_provider: string;
  embedding_model: string;
  collections: Record<string, number>;
  version: string;
  project: string;
}

export interface ProjectInfo {
  name: string;
  conversation_count: number;
}

export interface ProjectsListResponse {
  projects: ProjectInfo[];
  default: string;
}

export interface ProviderView {
  api_key: string;
  api_key_set: boolean;
  model: string;
  base_url: string;
}

export interface ProviderUpdate {
  api_key?: string;
  model?: string;
  base_url?: string;
}

export type Theme = "light" | "dark" | "midnight" | "slate";

export interface SettingsResponse {
  provider: string;
  providers: string[];
  available_models: Record<string, string[]>;
  theme: Theme;
  available_themes: Theme[];
  openai: ProviderView;
  gemini: ProviderView;
  claude: ProviderView;
  opencode: ProviderView;
}

export interface SettingsUpdateRequest {
  provider?: string;
  theme?: Theme;
  openai?: ProviderUpdate;
  gemini?: ProviderUpdate;
  claude?: ProviderUpdate;
  opencode?: ProviderUpdate;
}

export interface Citation {
  file_name: string;
  section: string;
  page_number: number;
  excerpt: string;
  verified: boolean;
}

export interface ChatResult {
  answer: string;
  evidence: Citation[];
  engineering_notes: string;
  verified: boolean;
  conversation_id: string;
  tool_calls: string[];
}

export interface DocumentInfo {
  file_name: string;
  doc_type: string;
  chunk_count: number;
  last_indexed: string | null;
  project: string;
}

export interface DocumentsListResponse {
  collections: Record<string, DocumentInfo[]>;
}

export interface JobStatus {
  id: string;
  type: string;
  status: "pending" | "running" | "done" | "failed" | "cancelled";
  progress: number;
  total: number;
  errors: string[];
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown>;
}

export interface ConversationSummary {
  id: string;
  title: string;
  project: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  sources: Citation[];
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  project: string;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
}

// ---------------------------------------------------------------------------
// SSE event types from /api/chat
// ---------------------------------------------------------------------------

export type ChatStreamEvent =
  | { type: "token"; text: string }
  | { type: "tool_call"; name: string; args: Record<string, unknown> }
  | { type: "evidence"; citation: Citation }
  | { type: "notes"; text: string }
  | { type: "done"; result: ChatResult }
  | { type: "error"; message: string };

// ---------------------------------------------------------------------------
// Fetch helpers
// ---------------------------------------------------------------------------

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: (project?: string) => jsonFetch<HealthResponse>(`/api/health${project ? `?project=${encodeURIComponent(project)}` : ""}`),

  listProjects: () => jsonFetch<ProjectsListResponse>("/api/projects"),
  createProject: (name: string) =>
    jsonFetch<ProjectInfo>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  getSettings: () => jsonFetch<SettingsResponse>("/api/settings"),
  updateSettings: (payload: SettingsUpdateRequest) =>
    jsonFetch<SettingsResponse>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  listDocuments: (project?: string) =>
    jsonFetch<DocumentsListResponse>(`/api/documents${project ? `?project=${encodeURIComponent(project)}` : ""}`),
  deleteDocument: (fileName: string, docType?: string, project?: string) => {
    const params = new URLSearchParams();
    if (docType) params.append("doc_type", docType);
    if (project) params.append("project", project);
    return jsonFetch<{ file_name: string; chunks_deleted: number }>(
      `/api/documents/${encodeURIComponent(fileName)}${params.toString() ? `?${params.toString()}` : ""}`,
      { method: "DELETE" },
    );
  },
  ingest: (docType: string, folderPath?: string, project?: string) =>
    jsonFetch<{ job_id: string }>("/api/ingest", {
      method: "POST",
      body: JSON.stringify({ doc_type: docType, folder_path: folderPath, project }),
    }),
  upload: async (file: File, docType: string, project?: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    if (project) form.append("project", project);
    const res = await fetch(`${API_BASE}/api/upload`, { method: "POST", body: form });
    if (!res.ok) throw new Error(`upload failed: ${res.status}`);
    return res.json() as Promise<{ job_id: string }>;
  },

  sync: (project?: string) =>
    jsonFetch<{ job_id: string }>("/api/sync", {
      method: "POST",
      body: JSON.stringify({ project }),
    }),

  getJob: (id: string) => jsonFetch<JobStatus>(`/api/jobs/${id}`),
  listJobs: (limit = 20) => jsonFetch<JobStatus[]>(`/api/jobs?limit=${limit}`),

  listConversations: (limit = 50, project?: string) =>
    jsonFetch<ConversationSummary[]>(`/api/conversations?limit=${limit}${project ? `&project=${encodeURIComponent(project)}` : ""}`),
  getConversation: (id: string) =>
    jsonFetch<ConversationDetail>(`/api/conversations/${id}`),
  deleteConversation: (id: string) =>
    jsonFetch<{ deleted: boolean }>(`/api/conversations/${id}`, { method: "DELETE" }),

  // SSE chat stream — returns an async generator of ChatStreamEvent
  chatStream: async function* (
    message: string,
    conversationId?: string,
    project?: string,
  ): AsyncGenerator<ChatStreamEvent> {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ message, conversation_id: conversationId, project }),
    });
    if (!res.ok || !res.body) throw new Error(`chat failed: ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed.startsWith("data:")) continue;
        const payload = trimmed.slice(5).trim();
        if (!payload || payload === "[DONE]") continue;
        try {
          yield JSON.parse(payload) as ChatStreamEvent;
        } catch {
          // skip malformed
        }
      }
    }
  },
};
