"""FastAPI route definitions for all CodeTrace endpoints."""

from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from app.agents.llm_provider import get_llm_client
from app.agents.orchestrator import route_query, run_investigation_query
from app.core.config import get_settings
from app.core.security import normalize_session_id, resolve_safe_path
from app.database.sqlite import get_db, utc_now
from app.embeddings.provider import get_embedder
from app.evaluation.service import run_evaluation
from app.graphrag.service import get_graph_service
from app.ingestion.pipeline import (
    create_repo_from_github,
    create_repo_from_zip,
    index_repository_sync,
)
from app.investigation.service import run_bug_investigation, run_impact_analysis
from app.models.schemas import (
    AssistantQueryRequest,
    AssistantQueryResponse,
    BugInvestigationRequest,
    BugInvestigationResponse,
    DashboardStats,
    EvalRunRequest,
    EvalRunResponse,
    FileContentResponse,
    FileEntry,
    GitHubIngestRequest,
    GraphEdge,
    GraphNode,
    GraphResponse,
    HealthResponse,
    ImpactRequest,
    ImpactResponse,
    RepositoryResponse,
    RuntimeSettingsUpdate,
    SearchRequest,
    SearchResponse,
)
from app.parsing.ast_parser import get_available_parsers
from app.retrieval.bm25_index import get_bm25_manager
from app.retrieval.hybrid import hybrid_retrieve
from app.retrieval.qdrant_store import get_vector_store

router = APIRouter()


def get_session_id(request: Request) -> str:
    settings = get_settings()
    return normalize_session_id(
        request.headers.get("x-session-id"),
        isolation_enabled=settings.enable_session_isolation,
    )


def _row_to_repo(r: Dict[str, Any]) -> RepositoryResponse:
    return RepositoryResponse(
        id=r["id"],
        name=r["name"],
        source_type=r["source_type"],
        source_url=r.get("source_url") or "",
        default_branch=r.get("default_branch") or "",
        description=r.get("description") or "",
        status=r["status"],
        progress=int(r.get("progress") or 0),
        stage=r.get("stage") or "",
        error_message=r.get("error_message") or "",
        total_files=int(r.get("total_files") or 0),
        total_lines=int(r.get("total_lines") or 0),
        total_chunks=int(r.get("total_chunks") or 0),
        total_functions=int(r.get("total_functions") or 0),
        total_classes=int(r.get("total_classes") or 0),
        graph_nodes=int(r.get("graph_nodes") or 0),
        graph_edges=int(r.get("graph_edges") or 0),
        languages=json.loads(r.get("languages_json") or "{}"),
        github_meta=json.loads(r.get("github_meta_json") or "{}"),
        embedding_model=r.get("embedding_model") or "",
        graph_backend=r.get("graph_backend") or "",
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        indexed_at=r.get("indexed_at"),
    )


def _ensure_repo(repo_id: str, session_id: str) -> Dict[str, Any]:
    row = get_db().fetch_one(
        "SELECT * FROM repositories WHERE id = ? AND session_id = ?",
        (repo_id, session_id),
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    return row


# ---------------------------------------------------------------------------
# Health & Dashboard
# ---------------------------------------------------------------------------

@router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check() -> HealthResponse:
    settings = get_settings()
    q_ok, q_mode = get_vector_store().health_check()
    g_backend = get_graph_service().active_backend()
    embedder = get_embedder()
    llm = get_llm_client()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version="1.0.0",
        qdrant_mode=q_mode,
        qdrant_healthy=q_ok,
        graph_backend=g_backend,
        neo4j_configured=settings.neo4j_enabled and bool(settings.neo4j_uri),
        neo4j_connected=(g_backend == "neo4j"),
        llm_provider=llm.provider,
        llm_model=llm.model,
        llm_configured=llm.is_configured,
        embedding_provider=embedder.provider_name,
        embedding_model=embedder.model_name,
        reranker_provider=settings.reranker_provider,
        github_token_configured=bool(settings.github_token.strip()),
    )


@router.get("/dashboard", response_model=DashboardStats, tags=["system"])
def get_dashboard(session_id: str = Depends(get_session_id)) -> DashboardStats:
    db = get_db()
    repos = db.fetch_all(
        "SELECT * FROM repositories WHERE session_id = ? ORDER BY updated_at DESC",
        (session_id,),
    )
    langs: Dict[str, int] = {}
    for r in repos:
        for k, v in json.loads(r.get("languages_json") or "{}").items():
            langs[k] = langs.get(k, 0) + int(v)

    inv_rows = db.fetch_all(
        "SELECT id, repo_id, kind, query, summary, created_at FROM investigations "
        "WHERE session_id = ? ORDER BY created_at DESC LIMIT 8",
        (session_id,),
    )
    act_rows = db.fetch_all(
        "SELECT id, repo_id, action, detail, created_at FROM activity_logs "
        "WHERE session_id = ? ORDER BY created_at DESC LIMIT 12",
        (session_id,),
    )

    return DashboardStats(
        total_repositories=len(repos),
        indexed_repositories=sum(1 for r in repos if r["status"] == "completed"),
        total_files=sum(int(r.get("total_files") or 0) for r in repos),
        total_lines=sum(int(r.get("total_lines") or 0) for r in repos),
        total_chunks=sum(int(r.get("total_chunks") or 0) for r in repos),
        total_functions=sum(int(r.get("total_functions") or 0) for r in repos),
        total_classes=sum(int(r.get("total_classes") or 0) for r in repos),
        graph_nodes=sum(int(r.get("graph_nodes") or 0) for r in repos),
        graph_edges=sum(int(r.get("graph_edges") or 0) for r in repos),
        recent_investigations=inv_rows,
        recent_activity=act_rows,
        languages=dict(sorted(langs.items(), key=lambda x: x[1], reverse=True)),
        graph_backend=get_graph_service().active_backend(),
        llm_configured=get_llm_client().is_configured,
    )


# ---------------------------------------------------------------------------
# Repositories & Ingestion
# ---------------------------------------------------------------------------

@router.get("/repositories", response_model=List[RepositoryResponse], tags=["repositories"])
def list_repositories(session_id: str = Depends(get_session_id)) -> List[RepositoryResponse]:
    rows = get_db().fetch_all(
        "SELECT * FROM repositories WHERE session_id = ? ORDER BY created_at DESC",
        (session_id,),
    )
    return [_row_to_repo(r) for r in rows]


@router.post("/repositories/upload", response_model=RepositoryResponse, status_code=201, tags=["repositories"])
async def upload_repository_zip(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    description: str = Form(default=""),
    session_id: str = Depends(get_session_id),
) -> RepositoryResponse:
    settings = get_settings()
    filename = file.filename or "repository.zip"
    if not filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip files are supported.")

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    tmp_dir = settings.data_path / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(tempfile.mktemp(suffix=".zip", dir=str(tmp_dir)))

    try:
        written = 0
        with open(tmp_path, "wb") as out:
            while True:
                chunk = await file.read(65536)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"ZIP exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
                    )
                out.write(chunk)

        if written == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        display_name = (name or "").strip() or Path(filename).stem
        repo_id = create_repo_from_zip(session_id, tmp_path, display_name, description.strip())
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid ZIP archive: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    background_tasks.add_task(index_repository_sync, repo_id, session_id)
    row = _ensure_repo(repo_id, session_id)
    return _row_to_repo(row)


@router.post("/repositories/github", response_model=RepositoryResponse, status_code=201, tags=["repositories"])
async def ingest_github_repository(
    payload: GitHubIngestRequest,
    background_tasks: BackgroundTasks,
    session_id: str = Depends(get_session_id),
) -> RepositoryResponse:
    try:
        repo_id = await create_repo_from_github(
            session_id=session_id,
            url=payload.url,
            branch=payload.branch,
            include_context=payload.include_github_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"GitHub ingestion failed: {exc}") from exc

    background_tasks.add_task(index_repository_sync, repo_id, session_id)
    row = _ensure_repo(repo_id, session_id)
    return _row_to_repo(row)


@router.get("/repositories/{repo_id}", response_model=RepositoryResponse, tags=["repositories"])
def get_repository(repo_id: str, session_id: str = Depends(get_session_id)) -> RepositoryResponse:
    return _row_to_repo(_ensure_repo(repo_id, session_id))


@router.post("/repositories/{repo_id}/reindex", response_model=RepositoryResponse, tags=["repositories"])
def reindex_repository(
    repo_id: str,
    background_tasks: BackgroundTasks,
    session_id: str = Depends(get_session_id),
) -> RepositoryResponse:
    _ensure_repo(repo_id, session_id)
    get_db().execute(
        "UPDATE repositories SET status = 'queued', progress = 0, stage = 'Queued for re-indexing', error_message = '', updated_at = ? WHERE id = ?",
        (utc_now(), repo_id),
    )
    background_tasks.add_task(index_repository_sync, repo_id, session_id)
    return _row_to_repo(_ensure_repo(repo_id, session_id))


@router.delete("/repositories/{repo_id}", tags=["repositories"])
def delete_repository(repo_id: str, session_id: str = Depends(get_session_id)) -> Dict[str, Any]:
    repo = _ensure_repo(repo_id, session_id)
    get_vector_store().delete_repo_collection(repo_id)
    get_graph_service().delete_repo_graph(repo_id)
    get_bm25_manager().invalidate(repo_id)
    get_db().execute("DELETE FROM repositories WHERE id = ? AND session_id = ?", (repo_id, session_id))
    shutil.rmtree(Path(repo["local_path"]), ignore_errors=True)
    get_db().log_activity(session_id, "repo_deleted", f"Deleted repository '{repo['name']}'")
    return {"deleted": True, "repo_id": repo_id}


@router.get("/repositories/{repo_id}/files", response_model=List[FileEntry], tags=["repositories"])
def list_repo_files(
    repo_id: str,
    q: Optional[str] = Query(default=None),
    language: Optional[str] = Query(default=None),
    session_id: str = Depends(get_session_id),
) -> List[FileEntry]:
    _ensure_repo(repo_id, session_id)
    clauses = ["repo_id = ?", "session_id = ?"]
    params: List[Any] = [repo_id, session_id]
    if q:
        clauses.append("LOWER(path) LIKE ?")
        params.append(f"%{q.lower()}%")
    if language:
        clauses.append("language = ?")
        params.append(language)
    rows = get_db().fetch_all(
        f"SELECT id, path, language, size_bytes, line_count, imports_json FROM files WHERE {' AND '.join(clauses)} ORDER BY path",
        tuple(params),
    )
    return [
        FileEntry(
            id=r["id"],
            path=r["path"],
            language=r["language"],
            size_bytes=int(r["size_bytes"]),
            line_count=int(r["line_count"]),
            imports=json.loads(r.get("imports_json") or "[]"),
        )
        for r in rows
    ]


@router.get("/repositories/{repo_id}/file", response_model=FileContentResponse, tags=["repositories"])
def get_repo_file_content(
    repo_id: str,
    path: str = Query(..., min_length=1),
    session_id: str = Depends(get_session_id),
) -> FileContentResponse:
    repo = _ensure_repo(repo_id, session_id)
    try:
        full_path = resolve_safe_path(Path(repo["local_path"]), path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="File not found.")

    fmeta = get_db().fetch_one(
        "SELECT language, line_count FROM files WHERE repo_id = ? AND path = ?",
        (repo_id, path),
    )
    content = full_path.read_text(encoding="utf-8", errors="replace")
    symbols = get_db().fetch_all(
        "SELECT name, kind, parent_name, start_line, end_line, signature FROM symbols "
        "WHERE repo_id = ? AND file_path = ? ORDER BY start_line",
        (repo_id, path),
    )
    return FileContentResponse(
        repo_id=repo_id,
        path=path,
        language=(fmeta["language"] if fmeta else "text"),
        line_count=int(fmeta["line_count"]) if fmeta else content.count("\n") + 1,
        content=content,
        symbols=symbols,
    )


@router.get("/repositories/{repo_id}/symbols", tags=["repositories"])
def list_repo_symbols(
    repo_id: str,
    q: Optional[str] = Query(default=None),
    kind: Optional[str] = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
    session_id: str = Depends(get_session_id),
) -> List[Dict[str, Any]]:
    _ensure_repo(repo_id, session_id)
    clauses = ["repo_id = ?", "session_id = ?"]
    params: List[Any] = [repo_id, session_id]
    if q:
        clauses.append("(LOWER(name) LIKE ? OR LOWER(file_path) LIKE ?)")
        like = f"%{q.lower()}%"
        params.extend([like, like])
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    params.append(limit)
    return get_db().fetch_all(
        f"SELECT id, name, qualified_name, kind, parent_name, file_path, language, start_line, end_line, signature "
        f"FROM symbols WHERE {' AND '.join(clauses)} ORDER BY name LIMIT ?",
        tuple(params),
    )


# ---------------------------------------------------------------------------
# Hybrid Search
# ---------------------------------------------------------------------------

@router.post("/repositories/{repo_id}/search", response_model=SearchResponse, tags=["retrieval"])
def search_repository(
    repo_id: str,
    payload: SearchRequest,
    session_id: str = Depends(get_session_id),
) -> SearchResponse:
    _ensure_repo(repo_id, session_id)
    chunks, reranker_used, latency_ms = hybrid_retrieve(
        repo_id=repo_id,
        session_id=session_id,
        query=payload.query,
        top_k=payload.top_k,
        mode=payload.mode,
        use_reranking=payload.use_reranking,
        language=payload.language,
        file_prefix=payload.file_prefix,
    )
    graph_ctx: List[Dict[str, Any]] = []
    if payload.use_graph_expansion and chunks:
        _, graph_ctx, _ = get_graph_service().expand_context(
            repo_id=repo_id, session_id=session_id, chunks=chunks, max_extra_chunks=0
        )
    return SearchResponse(
        repo_id=repo_id,
        query=payload.query,
        mode=payload.mode,
        reranked=payload.use_reranking,
        graph_expanded=payload.use_graph_expansion,
        reranker_used=reranker_used,
        latency_ms=latency_ms,
        results=chunks,
        graph_context=graph_ctx,
    )


# ---------------------------------------------------------------------------
# AI Investigation Assistant
# ---------------------------------------------------------------------------

@router.post("/assistant/query", response_model=AssistantQueryResponse, tags=["assistant"])
def query_assistant(
    payload: AssistantQueryRequest,
    session_id: str = Depends(get_session_id),
) -> AssistantQueryResponse:
    repo = _ensure_repo(payload.repo_id, session_id)
    if repo["status"] != "completed":
        raise HTTPException(
            status_code=409,
            detail=f"Repository is not ready for queries (status={repo['status']}, stage='{repo['stage']}').",
        )
    return run_investigation_query(
        repo_id=payload.repo_id,
        session_id=session_id,
        question=payload.question,
        conversation_id=payload.conversation_id,
        top_k=payload.top_k,
        use_reranking=payload.use_reranking,
        use_graph=payload.use_graph,
    )


@router.post("/assistant/stream", tags=["assistant"])
async def stream_assistant(
    payload: AssistantQueryRequest,
    session_id: str = Depends(get_session_id),
) -> StreamingResponse:
    """SSE endpoint emitting routing, retrieved citations, and structured answer."""
    repo = _ensure_repo(payload.repo_id, session_id)
    if repo["status"] != "completed":
        raise HTTPException(status_code=409, detail="Repository is not indexed yet.")

    async def event_gen():
        strategy = route_query(payload.question)
        yield f"data: {json.dumps({'type': 'status', 'stage': f'Routing query ({strategy}) & retrieving code...'})}\n\n"
        result = run_investigation_query(
            repo_id=payload.repo_id,
            session_id=session_id,
            question=payload.question,
            conversation_id=payload.conversation_id,
            top_k=payload.top_k,
            use_reranking=payload.use_reranking,
            use_graph=payload.use_graph,
        )
        yield f"data: {json.dumps({'type': 'complete', 'data': result.model_dump()})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/assistant/conversations", tags=["assistant"])
def list_conversations(
    repo_id: Optional[str] = Query(default=None),
    session_id: str = Depends(get_session_id),
) -> List[Dict[str, Any]]:
    if repo_id:
        return get_db().fetch_all(
            "SELECT * FROM conversations WHERE repo_id = ? AND session_id = ? ORDER BY updated_at DESC",
            (repo_id, session_id),
        )
    return get_db().fetch_all(
        "SELECT * FROM conversations WHERE session_id = ? ORDER BY updated_at DESC LIMIT 50",
        (session_id,),
    )


@router.get("/assistant/conversations/{conversation_id}/messages", tags=["assistant"])
def get_conversation_messages(
    conversation_id: str,
    session_id: str = Depends(get_session_id),
) -> List[Dict[str, Any]]:
    conv = get_db().fetch_one(
        "SELECT id FROM conversations WHERE id = ? AND session_id = ?",
        (conversation_id, session_id),
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    rows = get_db().fetch_all(
        "SELECT id, role, content, structured_json, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at",
        (conversation_id,),
    )
    for r in rows:
        r["structured"] = json.loads(r.pop("structured_json") or "{}")
    return rows


@router.delete("/assistant/conversations/{conversation_id}", tags=["assistant"])
def delete_conversation(
    conversation_id: str,
    session_id: str = Depends(get_session_id),
) -> Dict[str, Any]:
    get_db().execute(
        "DELETE FROM conversations WHERE id = ? AND session_id = ?",
        (conversation_id, session_id),
    )
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Bug Investigation
# ---------------------------------------------------------------------------

@router.post("/bug-investigation", response_model=BugInvestigationResponse, tags=["investigation"])
def investigate_bug(
    payload: BugInvestigationRequest,
    session_id: str = Depends(get_session_id),
) -> BugInvestigationResponse:
    repo = _ensure_repo(payload.repo_id, session_id)
    if repo["status"] != "completed":
        raise HTTPException(status_code=409, detail="Repository must finish indexing before bug investigation.")
    return run_bug_investigation(
        repo_id=payload.repo_id,
        session_id=session_id,
        error_text=payload.error_text,
        description=payload.description,
        top_k=payload.top_k,
        include_github_context=payload.include_github_context,
    )


# ---------------------------------------------------------------------------
# Knowledge Graph & Impact Analysis
# ---------------------------------------------------------------------------

@router.get("/repositories/{repo_id}/graph", response_model=GraphResponse, tags=["graph"])
def get_repo_graph(
    repo_id: str,
    rel_types: Optional[str] = Query(default=None, description="Comma-separated rel types"),
    node_types: Optional[str] = Query(default=None, description="Comma-separated node types"),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=160, ge=10, le=500),
    session_id: str = Depends(get_session_id),
) -> GraphResponse:
    _ensure_repo(repo_id, session_id)
    rels = [x.strip().upper() for x in rel_types.split(",") if x.strip()] if rel_types else None
    ntypes = [x.strip() for x in node_types.split(",") if x.strip()] if node_types else None
    nodes, edges, tn, te, backend = get_graph_service().get_graph(
        repo_id=repo_id,
        session_id=session_id,
        rel_types=rels,
        node_types=ntypes,
        search=search,
        limit=limit,
    )
    return GraphResponse(
        repo_id=repo_id,
        backend=backend,
        total_nodes=tn,
        total_edges=te,
        nodes=[GraphNode(**n) for n in nodes],
        edges=[GraphEdge(**e) for e in edges],
    )


@router.get("/repositories/{repo_id}/graph/neighbors/{node_id}", response_model=GraphResponse, tags=["graph"])
def get_node_neighbors(
    repo_id: str,
    node_id: str,
    depth: int = Query(default=2, ge=1, le=4),
    session_id: str = Depends(get_session_id),
) -> GraphResponse:
    _ensure_repo(repo_id, session_id)
    nodes, edges, backend = get_graph_service().get_neighbors(
        repo_id=repo_id, session_id=session_id, seed_ids=[node_id], depth=depth, limit=80
    )
    return GraphResponse(
        repo_id=repo_id,
        backend=backend,
        total_nodes=len(nodes),
        total_edges=len(edges),
        nodes=[GraphNode(**n) for n in nodes],
        edges=[GraphEdge(**e) for e in edges],
    )


@router.post("/repositories/{repo_id}/impact", response_model=ImpactResponse, tags=["graph"])
def analyze_repo_impact(
    repo_id: str,
    payload: ImpactRequest,
    session_id: str = Depends(get_session_id),
) -> ImpactResponse:
    _ensure_repo(repo_id, session_id)
    if not payload.node_id and not payload.symbol_name:
        raise HTTPException(status_code=400, detail="Provide either node_id or symbol_name.")
    res = run_impact_analysis(
        repo_id=repo_id,
        session_id=session_id,
        node_id=payload.node_id,
        symbol_name=payload.symbol_name,
        max_depth=payload.max_depth,
    )
    if not res:
        raise HTTPException(status_code=404, detail="Symbol or node not found in knowledge graph.")
    return res


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

@router.post("/evaluation/run", response_model=EvalRunResponse, tags=["evaluation"])
def trigger_evaluation(
    payload: EvalRunRequest,
    session_id: str = Depends(get_session_id),
) -> EvalRunResponse:
    repo = _ensure_repo(payload.repo_id, session_id)
    if repo["status"] != "completed":
        raise HTTPException(status_code=409, detail="Repository must finish indexing before evaluation.")
    try:
        return run_evaluation(
            repo_id=payload.repo_id,
            session_id=session_id,
            top_k=payload.top_k,
            use_reranking=payload.use_reranking,
            use_graph=payload.use_graph,
            compare_reranking=payload.compare_reranking,
            use_ragas=payload.use_ragas,
            custom_cases=payload.cases,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/evaluation/runs/{repo_id}", response_model=List[EvalRunResponse], tags=["evaluation"])
def list_eval_runs(repo_id: str, session_id: str = Depends(get_session_id)) -> List[EvalRunResponse]:
    _ensure_repo(repo_id, session_id)
    rows = get_db().fetch_all(
        "SELECT * FROM eval_runs WHERE repo_id = ? AND session_id = ? ORDER BY created_at DESC LIMIT 30",
        (repo_id, session_id),
    )
    out: List[EvalRunResponse] = []
    for r in rows:
        details = json.loads(r.get("details_json") or "{}")
        out.append(
            EvalRunResponse(
                id=r["id"],
                repo_id=r["repo_id"],
                top_k=int(r["top_k"]),
                use_reranking=bool(r["use_reranking"]),
                use_graph=bool(r["use_graph"]),
                precision_at_k=float(r["precision_at_k"]),
                recall_at_k=float(r["recall_at_k"]),
                mrr=float(r["mrr"]),
                context_relevance=r.get("context_relevance"),
                answer_relevance=r.get("answer_relevance"),
                faithfulness=r.get("faithfulness"),
                ragas_used=bool(r["ragas_used"]),
                baseline=details.get("baseline"),
                per_case=details.get("per_case") or [],
                dataset_source=details.get("dataset_source") or "auto_generated",
                created_at=r["created_at"],
            )
        )
    return out


# ---------------------------------------------------------------------------
# Settings (non-secret view + runtime updates)
# ---------------------------------------------------------------------------

@router.get("/settings", tags=["settings"])
def get_settings_view() -> Dict[str, Any]:
    s = get_settings()
    embedder = get_embedder()
    q_ok, q_mode = get_vector_store().health_check()
    g_backend = get_graph_service().active_backend()
    return {
        "llm_provider": s.llm_provider,
        "llm_configured": s.llm_configured,
        "gemini_model": s.gemini_model,
        "gemini_key_configured": bool(s.gemini_api_key.strip()),
        "openai_model": s.openai_model,
        "openai_base_url": s.openai_base_url,
        "openai_key_configured": bool(s.openai_api_key.strip()),
        "embedding_provider_setting": s.embedding_provider,
        "active_embedding_provider": embedder.provider_name,
        "active_embedding_model": embedder.model_name,
        "embedding_dimension": embedder.dimension,
        "qdrant_mode": q_mode,
        "qdrant_healthy": q_ok,
        "qdrant_url": s.qdrant_url or "(embedded local disk)",
        "neo4j_enabled": s.neo4j_enabled,
        "neo4j_uri": s.neo4j_uri,
        "active_graph_backend": g_backend,
        "top_k_final": s.top_k_final,
        "enable_reranking": s.enable_reranking,
        "reranker_provider": s.reranker_provider,
        "github_token_configured": bool(s.github_token.strip()),
        "max_upload_size_mb": s.max_upload_size_mb,
        "max_files_per_repo": s.max_files_per_repo,
        "session_isolation": s.enable_session_isolation,
        "available_parsers": get_available_parsers(),
    }


@router.patch("/settings", tags=["settings"])
def update_runtime_settings(payload: RuntimeSettingsUpdate) -> Dict[str, Any]:
    s = get_settings()
    if payload.top_k_final is not None:
        s.top_k_final = payload.top_k_final
    if payload.enable_reranking is not None:
        s.enable_reranking = payload.enable_reranking
    if payload.llm_provider is not None:
        s.llm_provider = payload.llm_provider
    if payload.gemini_model is not None:
        s.gemini_model = payload.gemini_model.strip() or s.gemini_model
    if payload.openai_model is not None:
        s.openai_model = payload.openai_model.strip() or s.openai_model
    if payload.openai_base_url is not None:
        s.openai_base_url = payload.openai_base_url.strip() or s.openai_base_url
    if payload.reranker_provider is not None:
        s.reranker_provider = payload.reranker_provider
    get_db().set_runtime_setting("overrides", payload.model_dump(exclude_none=True))
    return get_settings_view()
