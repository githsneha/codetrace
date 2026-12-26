"""Hybrid retrieval combining Qdrant vector search, BM25 keyword search, RRF fusion,
and optional reranking.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings
from app.database.sqlite import get_db
from app.embeddings.provider import get_embedder
from app.models.schemas import RetrievedChunk
from app.retrieval.bm25_index import get_bm25_manager
from app.retrieval.qdrant_store import get_vector_store
from app.retrieval.reranker import rerank_chunks


def _load_chunks_by_ids(repo_id: str, session_id: str, chunk_ids: List[str]) -> Dict[str, dict]:
    if not chunk_ids:
        return {}
    db = get_db()
    placeholders = ",".join("?" for _ in chunk_ids)
    rows = db.fetch_all(
        f"SELECT id, file_path, language, symbol_name, class_name, chunk_type, start_line, end_line, content "
        f"FROM chunks WHERE repo_id = ? AND session_id = ? AND id IN ({placeholders})",
        (repo_id, session_id, *chunk_ids),
    )
    return {r["id"]: r for r in rows}


def hybrid_retrieve(
    repo_id: str,
    session_id: str,
    query: str,
    top_k: int = 8,
    mode: str = "hybrid",
    use_reranking: bool = True,
    language: Optional[str] = None,
    file_prefix: Optional[str] = None,
) -> Tuple[List[RetrievedChunk], str, float]:
    """Execute hybrid retrieval (Qdrant vector + BM25 + RRF + reranking).

    Returns (chunks, reranker_used, latency_ms).
    """
    t0 = time.perf_counter()
    settings = get_settings()
    rrf_k = settings.rrf_k

    vector_hits: List[Tuple[str, float]] = []
    bm25_hits: List[Tuple[str, float]] = []

    if mode in {"hybrid", "vector"}:
        embedder = get_embedder()
        qvec = embedder.embed_query(query)
        vector_hits = get_vector_store().search(
            repo_id=repo_id,
            session_id=session_id,
            query_vector=qvec,
            top_k=max(settings.top_k_vector, top_k * 3),
            language=language,
        )

    if mode in {"hybrid", "bm25"}:
        bm25_hits = get_bm25_manager().search(
            repo_id=repo_id,
            query=query,
            top_k=max(settings.top_k_bm25, top_k * 3),
            language=language,
            file_prefix=file_prefix,
        )

    vec_scores: Dict[str, float] = {}
    bm25_scores: Dict[str, float] = {}
    rrf_scores: Dict[str, float] = {}

    for rank, (cid, score) in enumerate(vector_hits, start=1):
        vec_scores[cid] = score
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))

    for rank, (cid, score) in enumerate(bm25_hits, start=1):
        bm25_scores[cid] = score
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (rrf_k + rank))

    # Order candidates by RRF (or raw single-mode score)
    if mode == "vector":
        ordered_ids = [cid for cid, _ in vector_hits]
    elif mode == "bm25":
        ordered_ids = [cid for cid, _ in bm25_hits]
    else:
        ordered_ids = [cid for cid, _ in sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)]

    candidate_limit = max(top_k * 3, 24)
    ordered_ids = ordered_ids[:candidate_limit]

    chunk_map = _load_chunks_by_ids(repo_id, session_id, ordered_ids)
    candidates: List[RetrievedChunk] = []

    for cid in ordered_ids:
        row = chunk_map.get(cid)
        if not row:
            continue
        if file_prefix and not row["file_path"].startswith(file_prefix):
            continue
        in_v = cid in vec_scores
        in_b = cid in bm25_scores
        src = "hybrid" if (in_v and in_b) else ("vector" if in_v else "bm25")
        base_score = (
            rrf_scores.get(cid, 0.0)
            if mode == "hybrid"
            else (vec_scores.get(cid, 0.0) if mode == "vector" else bm25_scores.get(cid, 0.0))
        )
        candidates.append(
            RetrievedChunk(
                chunk_id=cid,
                file_path=row["file_path"],
                language=row["language"],
                symbol_name=row["symbol_name"] or "",
                class_name=row["class_name"] or "",
                chunk_type=row["chunk_type"],
                start_line=int(row["start_line"]),
                end_line=int(row["end_line"]),
                content=row["content"],
                vector_score=round(vec_scores.get(cid, 0.0), 5),
                bm25_score=round(bm25_scores.get(cid, 0.0), 5),
                rrf_score=round(rrf_scores.get(cid, 0.0), 6),
                final_score=round(base_score, 6),
                source=src,
            )
        )

    reranker_used = "none"
    if use_reranking and candidates:
        candidates, reranker_used = rerank_chunks(query, candidates, top_k=top_k)
    else:
        candidates = candidates[:top_k]

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return candidates, reranker_used, latency_ms
