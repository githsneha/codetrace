import type {
  AssistantQueryResponse,
  BugInvestigationResponse,
  ChatMessage,
  ConversationItem,
  DashboardStats,
  EvalRunResponse,
  FileContentResponse,
  FileEntry,
  GraphResponse,
  HealthStatus,
  ImpactResponse,
  Repository,
  SearchResponse,
  SettingsView,
  SymbolEntry,
} from '../types';

const API_BASE = '/api/v1';

export function getSessionId(): string {
  const key = 'codetrace_session_id';
  let id = localStorage.getItem(key);
  if (!id || !/^[a-zA-Z0-9][a-zA-Z0-9_-]{3,63}$/.test(id)) {
    const rand = Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
    id = `ct_${rand}`.slice(0, 32);
    localStorage.setItem(key, id);
  }
  return id;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  headers.set('X-Session-Id', getSessionId());
  if (!(init.body instanceof FormData) && !headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) msg = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
    } catch {
      // ignore parse error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthStatus>('/health'),
  dashboard: () => request<DashboardStats>('/dashboard'),

  // Repositories
  listRepos: () => request<Repository[]>('/repositories'),
  getRepo: (repoId: string) => request<Repository>(`/repositories/${repoId}`),
  uploadZip: (file: File, name?: string, description?: string) => {
    const fd = new FormData();
    fd.append('file', file);
    if (name) fd.append('name', name);
    if (description) fd.append('description', description);
    return request<Repository>('/repositories/upload', { method: 'POST', body: fd });
  },
  ingestGitHub: (url: string, branch?: string, include_github_context = true) =>
    request<Repository>('/repositories/github', {
      method: 'POST',
      body: JSON.stringify({ url, branch: branch || undefined, include_github_context }),
    }),
  reindexRepo: (repoId: string) =>
    request<Repository>(`/repositories/${repoId}/reindex`, { method: 'POST' }),
  deleteRepo: (repoId: string) =>
    request<{ deleted: boolean }>(`/repositories/${repoId}`, { method: 'DELETE' }),

  listFiles: (repoId: string, q?: string, language?: string) => {
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (language) params.set('language', language);
    const qs = params.toString();
    return request<FileEntry[]>(`/repositories/${repoId}/files${qs ? `?${qs}` : ''}`);
  },
  getFile: (repoId: string, path: string) =>
    request<FileContentResponse>(`/repositories/${repoId}/file?path=${encodeURIComponent(path)}`),
  listSymbols: (repoId: string, q?: string, kind?: string) => {
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (kind) params.set('kind', kind);
    const qs = params.toString();
    return request<SymbolEntry[]>(`/repositories/${repoId}/symbols${qs ? `?${qs}` : ''}`);
  },

  // Search
  searchRepo: (
    repoId: string,
    payload: {
      query: string;
      top_k?: number;
      mode?: 'hybrid' | 'vector' | 'bm25';
      use_reranking?: boolean;
      use_graph_expansion?: boolean;
      language?: string;
    }
  ) =>
    request<SearchResponse>(`/repositories/${repoId}/search`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Assistant
  queryAssistant: (payload: {
    repo_id: string;
    question: string;
    conversation_id?: string;
    top_k?: number;
    use_reranking?: boolean;
    use_graph?: boolean;
  }) =>
    request<AssistantQueryResponse>('/assistant/query', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listConversations: (repoId?: string) =>
    request<ConversationItem[]>(`/assistant/conversations${repoId ? `?repo_id=${repoId}` : ''}`),
  getMessages: (conversationId: string) =>
    request<ChatMessage[]>(`/assistant/conversations/${conversationId}/messages`),
  deleteConversation: (conversationId: string) =>
    request<{ deleted: boolean }>(`/assistant/conversations/${conversationId}`, { method: 'DELETE' }),

  // Bug investigation
  investigateBug: (payload: {
    repo_id: string;
    error_text: string;
    description?: string;
    top_k?: number;
    include_github_context?: boolean;
  }) =>
    request<BugInvestigationResponse>('/bug-investigation', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Graph & Impact
  getGraph: (
    repoId: string,
    opts?: { rel_types?: string[]; node_types?: string[]; search?: string; limit?: number }
  ) => {
    const params = new URLSearchParams();
    if (opts?.rel_types?.length) params.set('rel_types', opts.rel_types.join(','));
    if (opts?.node_types?.length) params.set('node_types', opts.node_types.join(','));
    if (opts?.search) params.set('search', opts.search);
    if (opts?.limit) params.set('limit', String(opts.limit));
    const qs = params.toString();
    return request<GraphResponse>(`/repositories/${repoId}/graph${qs ? `?${qs}` : ''}`);
  },
  getNeighbors: (repoId: string, nodeId: string, depth = 2) =>
    request<GraphResponse>(`/repositories/${repoId}/graph/neighbors/${encodeURIComponent(nodeId)}?depth=${depth}`),
  analyzeImpact: (repoId: string, payload: { node_id?: string; symbol_name?: string; max_depth?: number }) =>
    request<ImpactResponse>(`/repositories/${repoId}/impact`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Evaluation
  runEvaluation: (payload: {
    repo_id: string;
    top_k?: number;
    use_reranking?: boolean;
    use_graph?: boolean;
    compare_reranking?: boolean;
    use_ragas?: boolean;
  }) =>
    request<EvalRunResponse>('/evaluation/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listEvalRuns: (repoId: string) => request<EvalRunResponse[]>(`/evaluation/runs/${repoId}`),

  // Settings
  getSettings: () => request<SettingsView>('/settings'),
  updateSettings: (payload: Partial<{
    top_k_final: number;
    enable_reranking: boolean;
    llm_provider: 'gemini' | 'openai_compatible' | 'none';
    gemini_model: string;
    openai_model: string;
    openai_base_url: string;
    reranker_provider: 'auto' | 'cross_encoder' | 'heuristic';
  }>) =>
    request<SettingsView>('/settings', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
};
