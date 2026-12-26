"""Pydantic models for API requests and responses."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


# --- Common / Health / Settings ---

class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    qdrant_mode: str
    qdrant_healthy: bool
    graph_backend: str
    neo4j_configured: bool
    neo4j_connected: bool
    llm_provider: str
    llm_model: str
    llm_configured: bool
    embedding_provider: str
    embedding_model: str
    reranker_provider: str
    github_token_configured: bool


class DashboardStats(BaseModel):
    total_repositories: int
    indexed_repositories: int
    total_files: int
    total_lines: int
    total_chunks: int
    total_functions: int
    total_classes: int
    graph_nodes: int
    graph_edges: int
    recent_investigations: List[Dict[str, Any]]
    recent_activity: List[Dict[str, Any]]
    languages: Dict[str, int]
    graph_backend: str
    llm_configured: bool


# --- Repository Ingestion ---

class GitHubIngestRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=500, description="Public GitHub repository URL")
    branch: Optional[str] = Field(default=None, max_length=120)
    include_github_context: bool = Field(default=True, description="Fetch commits, issues, and PRs when possible")

    @field_validator("url")
    @classmethod
    def validate_github_url(cls, v: str) -> str:
        s = v.strip()
        if not (s.startswith("https://github.com/") or s.startswith("http://github.com/")):
            raise ValueError("URL must be a valid https://github.com/<owner>/<repo> URL.")
        return s


class RepositoryResponse(BaseModel):
    id: str
    name: str
    source_type: str
    source_url: str
    default_branch: str
    description: str
    status: str
    progress: int
    stage: str
    error_message: str
    total_files: int
    total_lines: int
    total_chunks: int
    total_functions: int
    total_classes: int
    graph_nodes: int
    graph_edges: int
    languages: Dict[str, int]
    github_meta: Dict[str, Any]
    embedding_model: str
    graph_backend: str
    created_at: str
    updated_at: str
    indexed_at: Optional[str] = None


class FileEntry(BaseModel):
    id: str
    path: str
    language: str
    size_bytes: int
    line_count: int
    imports: List[str] = Field(default_factory=list)


class FileContentResponse(BaseModel):
    repo_id: str
    path: str
    language: str
    line_count: int
    content: str
    symbols: List[Dict[str, Any]] = Field(default_factory=list)


# --- Search & Retrieval ---

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=30)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    use_reranking: bool = True
    use_graph_expansion: bool = True
    language: Optional[str] = None
    file_prefix: Optional[str] = None


class RetrievedChunk(BaseModel):
    chunk_id: str
    file_path: str
    language: str
    symbol_name: str
    class_name: str
    chunk_type: str
    start_line: int
    end_line: int
    content: str
    vector_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    final_score: float = 0.0
    source: str = "hybrid"  # vector | bm25 | hybrid | graph


class SearchResponse(BaseModel):
    repo_id: str
    query: str
    mode: str
    reranked: bool
    graph_expanded: bool
    reranker_used: str
    latency_ms: float
    results: List[RetrievedChunk]
    graph_context: List[Dict[str, Any]] = Field(default_factory=list)


# --- AI Assistant ---

class Citation(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str = ""
    language: str = ""
    snippet: str = ""
    score: float = 0.0
    source: str = "hybrid"


class StructuredAnswer(BaseModel):
    summary: str
    relevant_files: List[str] = Field(default_factory=list)
    investigation: str
    possible_causes: List[str] = Field(default_factory=list)
    debugging_steps: List[str] = Field(default_factory=list)
    evidence_level: Literal["sufficient", "partial", "insufficient", "llm_unconfigured"] = "sufficient"
    routing_strategy: str = "hybrid+graph"
    graph_paths: List[str] = Field(default_factory=list)
    citations: List[Citation] = Field(default_factory=list)
    model_used: str = ""
    prompt_injection_warnings: int = 0


class AssistantQueryRequest(BaseModel):
    repo_id: str
    conversation_id: Optional[str] = None
    question: str = Field(..., min_length=2, max_length=4000)
    top_k: int = Field(default=8, ge=1, le=20)
    use_reranking: bool = True
    use_graph: bool = True


class AssistantQueryResponse(BaseModel):
    conversation_id: str
    message_id: str
    answer: StructuredAnswer
    raw_markdown: str
    retrieved_chunks: List[RetrievedChunk]
    latency_ms: float


# --- Bug Investigation ---

class BugInvestigationRequest(BaseModel):
    repo_id: str
    error_text: str = Field(..., min_length=5, max_length=20000)
    description: str = Field(default="", max_length=4000)
    top_k: int = Field(default=10, ge=1, le=25)
    include_github_context: bool = True


class Hypothesis(BaseModel):
    title: str
    confidence: Literal["high", "medium", "low"]
    explanation: str
    evidence_files: List[str] = Field(default_factory=list)
    is_confirmed_bug: bool = False


class BugInvestigationResponse(BaseModel):
    investigation_id: str
    parsed_error: Dict[str, Any]
    summary: str
    hypotheses: List[Hypothesis]
    relevant_files: List[str]
    debugging_steps: List[str]
    github_context_used: List[Dict[str, Any]]
    graph_traces: List[str]
    citations: List[Citation]
    retrieved_chunks: List[RetrievedChunk]
    llm_configured: bool
    model_used: str
    latency_ms: float


# --- Graph & Impact Analysis ---

class GraphNode(BaseModel):
    id: str
    node_type: str
    name: str
    qualified_name: str
    file_path: str = ""
    language: str = ""
    start_line: int = 0
    end_line: int = 0
    properties: Dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    rel_type: str
    weight: float = 1.0


class GraphResponse(BaseModel):
    repo_id: str
    backend: str
    total_nodes: int
    total_edges: int
    nodes: List[GraphNode]
    edges: List[GraphEdge]


class ImpactRequest(BaseModel):
    node_id: Optional[str] = None
    symbol_name: Optional[str] = None
    max_depth: int = Field(default=4, ge=1, le=6)


class ImpactResponse(BaseModel):
    repo_id: str
    backend: str
    target_node: GraphNode
    direct_callers: List[GraphNode]
    indirect_dependents: List[GraphNode]
    imported_modules: List[GraphNode]
    related_classes: List[GraphNode]
    affected_files: List[str]
    risk_level: Literal["low", "medium", "high", "critical"]
    risk_score: int
    summary: str
    subgraph: GraphResponse


# --- Evaluation ---

class EvalCase(BaseModel):
    question: str
    expected_files: List[str]
    reference_answer: Optional[str] = None


class EvalRunRequest(BaseModel):
    repo_id: str
    top_k: int = Field(default=5, ge=1, le=20)
    use_reranking: bool = True
    use_graph: bool = True
    compare_reranking: bool = True
    use_ragas: bool = False
    cases: Optional[List[EvalCase]] = None


class EvalRunResponse(BaseModel):
    id: str
    repo_id: str
    top_k: int
    use_reranking: bool
    use_graph: bool
    precision_at_k: float
    recall_at_k: float
    mrr: float
    context_relevance: Optional[float] = None
    answer_relevance: Optional[float] = None
    faithfulness: Optional[float] = None
    ragas_used: bool = False
    baseline: Optional[Dict[str, Any]] = None
    per_case: List[Dict[str, Any]] = Field(default_factory=list)
    dataset_source: str = "auto_generated"
    created_at: str


# --- Settings Update ---

class RuntimeSettingsUpdate(BaseModel):
    top_k_final: Optional[int] = Field(default=None, ge=1, le=30)
    enable_reranking: Optional[bool] = None
    llm_provider: Optional[Literal["gemini", "openai_compatible", "none"]] = None
    gemini_model: Optional[str] = None
    openai_model: Optional[str] = None
    openai_base_url: Optional[str] = None
    reranker_provider: Optional[Literal["auto", "cross_encoder", "heuristic"]] = None
