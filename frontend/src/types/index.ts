export interface HealthStatus {
  status: string;
  app_name: string;
  version: string;
  qdrant_mode: string;
  qdrant_healthy: boolean;
  graph_backend: string;
  neo4j_configured: boolean;
  neo4j_connected: boolean;
  llm_provider: string;
  llm_model: string;
  llm_configured: boolean;
  embedding_provider: string;
  embedding_model: string;
  reranker_provider: string;
  github_token_configured: boolean;
}

export interface DashboardStats {
  total_repositories: number;
  indexed_repositories: number;
  total_files: number;
  total_lines: number;
  total_chunks: number;
  total_functions: number;
  total_classes: number;
  graph_nodes: number;
  graph_edges: number;
  recent_investigations: Array<{
    id: string;
    repo_id: string;
    kind: string;
    query: string;
    summary: string;
    created_at: string;
  }>;
  recent_activity: Array<{
    id: string;
    repo_id: string | null;
    action: string;
    detail: string;
    created_at: string;
  }>;
  languages: Record<string, number>;
  graph_backend: string;
  llm_configured: boolean;
}

export interface Repository {
  id: string;
  name: string;
  source_type: 'zip' | 'github';
  source_url: string;
  default_branch: string;
  description: string;
  status: 'queued' | 'indexing' | 'completed' | 'failed';
  progress: number;
  stage: string;
  error_message: string;
  total_files: number;
  total_lines: number;
  total_chunks: number;
  total_functions: number;
  total_classes: number;
  graph_nodes: number;
  graph_edges: number;
  languages: Record<string, number>;
  github_meta: Record<string, any>;
  embedding_model: string;
  graph_backend: string;
  created_at: string;
  updated_at: string;
  indexed_at: string | null;
}

export interface FileEntry {
  id: string;
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
  imports: string[];
}

export interface SymbolEntry {
  id?: string;
  name: string;
  qualified_name?: string;
  kind: string;
  parent_name: string;
  file_path?: string;
  language?: string;
  start_line: number;
  end_line: number;
  signature: string;
}

export interface FileContentResponse {
  repo_id: string;
  path: string;
  language: string;
  line_count: number;
  content: string;
  symbols: SymbolEntry[];
}

export interface RetrievedChunk {
  chunk_id: string;
  file_path: string;
  language: string;
  symbol_name: string;
  class_name: string;
  chunk_type: string;
  start_line: number;
  end_line: number;
  content: string;
  vector_score: number;
  bm25_score: number;
  rrf_score: number;
  rerank_score: number;
  final_score: number;
  source: string;
}

export interface SearchResponse {
  repo_id: string;
  query: string;
  mode: string;
  reranked: boolean;
  graph_expanded: boolean;
  reranker_used: string;
  latency_ms: number;
  results: RetrievedChunk[];
  graph_context: Array<{
    source: string;
    source_file: string;
    relation: string;
    target: string;
    target_file: string;
  }>;
}

export interface Citation {
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string;
  language: string;
  snippet: string;
  score: number;
  source: string;
}

export interface StructuredAnswer {
  summary: string;
  relevant_files: string[];
  investigation: string;
  possible_causes: string[];
  debugging_steps: string[];
  evidence_level: 'sufficient' | 'partial' | 'insufficient' | 'llm_unconfigured';
  routing_strategy: string;
  graph_paths: string[];
  citations: Citation[];
  model_used: string;
  prompt_injection_warnings: number;
}

export interface AssistantQueryResponse {
  conversation_id: string;
  message_id: string;
  answer: StructuredAnswer;
  raw_markdown: string;
  retrieved_chunks: RetrievedChunk[];
  latency_ms: number;
}

export interface ConversationItem {
  id: string;
  repo_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  structured?: {
    answer?: StructuredAnswer;
    retrieved_chunks?: RetrievedChunk[];
  };
  created_at: string;
}

export interface Hypothesis {
  title: string;
  confidence: 'high' | 'medium' | 'low';
  explanation: string;
  evidence_files: string[];
  is_confirmed_bug: boolean;
}

export interface BugInvestigationResponse {
  investigation_id: string;
  parsed_error: {
    exceptions: Array<{ type: string; message: string }>;
    frames: Array<{ file: string; line: number; symbol: string }>;
    symbols: string[];
    files_mentioned: string[];
  };
  summary: string;
  hypotheses: Hypothesis[];
  relevant_files: string[];
  debugging_steps: string[];
  github_context_used: Array<{ type: string; label: string; url: string }>;
  graph_traces: string[];
  citations: Citation[];
  retrieved_chunks: RetrievedChunk[];
  llm_configured: boolean;
  model_used: string;
  latency_ms: number;
}

export interface GraphNodeData {
  id: string;
  node_type: string;
  name: string;
  qualified_name: string;
  file_path: string;
  language: string;
  start_line: number;
  end_line: number;
  properties: Record<string, any>;
}

export interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  rel_type: string;
  weight: number;
}

export interface GraphResponse {
  repo_id: string;
  backend: string;
  total_nodes: number;
  total_edges: number;
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
}

export interface ImpactResponse {
  repo_id: string;
  backend: string;
  target_node: GraphNodeData;
  direct_callers: GraphNodeData[];
  indirect_dependents: GraphNodeData[];
  imported_modules: GraphNodeData[];
  related_classes: GraphNodeData[];
  affected_files: string[];
  risk_level: 'low' | 'medium' | 'high' | 'critical';
  risk_score: number;
  summary: string;
  subgraph: GraphResponse;
}

export interface EvalRunResponse {
  id: string;
  repo_id: string;
  top_k: number;
  use_reranking: boolean;
  use_graph: boolean;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  context_relevance: number | null;
  answer_relevance: number | null;
  faithfulness: number | null;
  ragas_used: boolean;
  baseline: {
    use_reranking: boolean;
    precision_at_k: number;
    recall_at_k: number;
    mrr: number;
    context_relevance: number;
  } | null;
  per_case: Array<{
    question: string;
    expected_files: string[];
    retrieved_files: string[];
    precision_at_k: number;
    recall_at_k: number;
    reciprocal_rank: number;
    context_relevance: number;
    reranker_used: string;
    latency_ms: number;
  }>;
  dataset_source: string;
  created_at: string;
}

export interface SettingsView {
  llm_provider: string;
  llm_configured: boolean;
  gemini_model: string;
  gemini_key_configured: boolean;
  openai_model: string;
  openai_base_url: string;
  openai_key_configured: boolean;
  embedding_provider_setting: string;
  active_embedding_provider: string;
  active_embedding_model: string;
  embedding_dimension: number;
  qdrant_mode: string;
  qdrant_healthy: boolean;
  qdrant_url: string;
  neo4j_enabled: boolean;
  neo4j_uri: string;
  active_graph_backend: string;
  top_k_final: number;
  enable_reranking: boolean;
  reranker_provider: string;
  github_token_configured: boolean;
  max_upload_size_mb: number;
  max_files_per_repo: number;
  session_isolation: boolean;
  available_parsers: string[];
}
