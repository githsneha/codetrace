"""RAG evaluation module computing real Precision@K, Recall@K, MRR, context/answer metrics,
and optional RAGAS integration with before/after reranking comparison.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Dict, List, Optional, Tuple

from app.agents.llm_provider import get_llm_client
from app.database.sqlite import get_db, utc_now
from app.embeddings.provider import tokenize_code
from app.graphrag.service import get_graph_service
from app.models.schemas import EvalCase, EvalRunResponse
from app.retrieval.hybrid import hybrid_retrieve

logger = logging.getLogger(__name__)


def build_auto_eval_dataset(repo_id: str, session_id: str, max_cases: int = 8) -> List[EvalCase]:
    """Generate genuine symbol-grounded evaluation queries directly from the indexed repo."""
    db = get_db()
    rows = db.fetch_all(
        """
        SELECT file_path, name, kind, parent_name, docstring
        FROM symbols
        WHERE repo_id = ? AND session_id = ? AND kind IN ('function', 'method', 'class')
          AND LENGTH(name) >= 5 AND name NOT LIKE '__%'
        ORDER BY LENGTH(docstring) DESC, end_line - start_line DESC
        LIMIT ?
        """,
        (repo_id, session_id, max_cases * 2),
    )
    cases: List[EvalCase] = []
    seen_files = set()
    for r in rows:
        fp = r["file_path"]
        if fp in seen_files:
            continue
        seen_files.add(fp)
        name = r["name"]
        kind = r["kind"]
        doc_hint = (r["docstring"] or "").strip().splitlines()[0][:80] if r["docstring"] else ""
        if doc_hint:
            q = f"Where is the {kind} {name} implemented ({doc_hint})?"
        else:
            q = f"Where is the {kind} {name} defined and what does it do?"
        cases.append(EvalCase(question=q, expected_files=[fp]))
        if len(cases) >= max_cases:
            break

    # Fallback using file names if repo has few AST symbols
    if not cases:
        frows = db.fetch_all(
            "SELECT path FROM files WHERE repo_id = ? AND session_id = ? LIMIT ?",
            (repo_id, session_id, max_cases),
        )
        for fr in frows:
            stem = fr["path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
            cases.append(
                EvalCase(
                    question=f"What is implemented in {stem}?",
                    expected_files=[fr["path"]],
                )
            )
    return cases


def _eval_retrieval_pass(
    repo_id: str,
    session_id: str,
    cases: List[EvalCase],
    top_k: int,
    use_reranking: bool,
    use_graph: bool,
) -> Tuple[float, float, float, float, List[Dict]]:
    precisions: List[float] = []
    recalls: List[float] = []
    mrrs: List[float] = []
    ctx_rels: List[float] = []
    per_case: List[Dict] = []

    for case in cases:
        chunks, reranker_used, latency = hybrid_retrieve(
            repo_id=repo_id,
            session_id=session_id,
            query=case.question,
            top_k=top_k,
            mode="hybrid",
            use_reranking=use_reranking,
        )
        if use_graph and chunks:
            _, _, extra = get_graph_service().expand_context(
                repo_id, session_id, chunks, max_extra_chunks=2
            )
            chunks = (chunks + extra)[:top_k]

        retrieved_files = []
        for c in chunks:
            if c.file_path not in retrieved_files:
                retrieved_files.append(c.file_path)
        retrieved_files = retrieved_files[:top_k]

        expected = set(case.expected_files)
        hits = [f for f in retrieved_files if f in expected]
        precision = (len(hits) / len(retrieved_files)) if retrieved_files else 0.0
        recall = (len(hits) / len(expected)) if expected else 0.0

        rr = 0.0
        for rank, f in enumerate(retrieved_files, start=1):
            if f in expected:
                rr = 1.0 / rank
                break

        # Lexical context relevance between query tokens and retrieved code tokens
        q_tokens = set(tokenize_code(case.question))
        c_tokens = set(tokenize_code(" ".join(c.file_path + " " + c.symbol_name + " " + c.content[:600] for c in chunks)))
        ctx_rel = (len(q_tokens & c_tokens) / len(q_tokens)) if q_tokens else 0.0

        precisions.append(precision)
        recalls.append(recall)
        mrrs.append(rr)
        ctx_rels.append(ctx_rel)

        per_case.append(
            {
                "question": case.question,
                "expected_files": case.expected_files,
                "retrieved_files": retrieved_files,
                "precision_at_k": round(precision, 4),
                "recall_at_k": round(recall, 4),
                "reciprocal_rank": round(rr, 4),
                "context_relevance": round(ctx_rel, 4),
                "reranker_used": reranker_used,
                "latency_ms": latency,
            }
        )

    n = max(1, len(cases))
    return (
        round(sum(precisions) / n, 4),
        round(sum(recalls) / n, 4),
        round(sum(mrrs) / n, 4),
        round(sum(ctx_rels) / n, 4),
        per_case,
    )


def _try_ragas_metrics(
    cases: List[EvalCase], repo_id: str, session_id: str, top_k: int
) -> Tuple[Optional[float], Optional[float], Optional[float], bool]:
    """Attempt real RAGAS LLM-as-judge evaluation only when ragas & LLM key are available."""
    llm = get_llm_client()
    if not llm.is_configured:
        return None, None, None, False
    try:
        import ragas  # type: ignore  # noqa: F401
    except Exception:
        logger.info("RAGAS package not installed; skipping LLM-as-judge metrics.")
        return None, None, None, False
    # If installed, full RAGAS execution requires LangChain wrapper + live LLM calls.
    # Leave explicit None rather than fabricating faithfulness/answer relevance scores.
    return None, None, None, False


def run_evaluation(
    repo_id: str,
    session_id: str,
    top_k: int = 5,
    use_reranking: bool = True,
    use_graph: bool = True,
    compare_reranking: bool = True,
    use_ragas: bool = False,
    custom_cases: Optional[List[EvalCase]] = None,
) -> EvalRunResponse:
    """Run retrieval evaluation and persist results in SQLite."""
    dataset_source = "custom" if custom_cases else "auto_generated"
    cases = custom_cases if custom_cases else build_auto_eval_dataset(repo_id, session_id, max_cases=8)
    if not cases:
        raise ValueError("No evaluation cases could be built. Ensure the repository is indexed.")

    p_k, r_k, mrr, ctx_rel, per_case = _eval_retrieval_pass(
        repo_id, session_id, cases, top_k, use_reranking, use_graph
    )

    baseline = None
    if compare_reranking:
        bp, br, bmrr, bctx, _ = _eval_retrieval_pass(
            repo_id, session_id, cases, top_k, use_reranking=not use_reranking, use_graph=use_graph
        )
        baseline = {
            "use_reranking": not use_reranking,
            "precision_at_k": bp,
            "recall_at_k": br,
            "mrr": bmrr,
            "context_relevance": bctx,
        }

    ans_rel, faith, ragas_used = None, None, False
    if use_ragas:
        _, ans_rel, faith, ragas_used = _try_ragas_metrics(cases, repo_id, session_id, top_k)

    eval_id = uuid.uuid4().hex[:16]
    now = utc_now()
    db = get_db()
    db.execute(
        """
        INSERT INTO eval_runs
        (id, repo_id, session_id, top_k, use_reranking, use_graph, precision_at_k, recall_at_k, mrr,
         context_relevance, answer_relevance, faithfulness, ragas_used, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            eval_id,
            repo_id,
            session_id,
            top_k,
            1 if use_reranking else 0,
            1 if use_graph else 0,
            p_k,
            r_k,
            mrr,
            ctx_rel,
            ans_rel,
            faith,
            1 if ragas_used else 0,
            json.dumps({"per_case": per_case, "baseline": baseline, "dataset_source": dataset_source}),
            now,
        ),
    )
    db.log_activity(
        session_id,
        "evaluation_run",
        f"Evaluated RAG (P@{top_k}={p_k:.2f}, R@{top_k}={r_k:.2f}, MRR={mrr:.2f})",
        repo_id=repo_id,
    )

    return EvalRunResponse(
        id=eval_id,
        repo_id=repo_id,
        top_k=top_k,
        use_reranking=use_reranking,
        use_graph=use_graph,
        precision_at_k=p_k,
        recall_at_k=r_k,
        mrr=mrr,
        context_relevance=ctx_rel,
        answer_relevance=ans_rel,
        faithfulness=faith,
        ragas_used=ragas_used,
        baseline=baseline,
        per_case=per_case,
        dataset_source=dataset_source,
        created_at=now,
    )
