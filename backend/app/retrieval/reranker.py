"""Reranking stage: supports optional HuggingFace Cross-Encoder with a deterministic
code-aware lexical + symbol + structural reranker fallback.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings
from app.embeddings.provider import tokenize_code
from app.models.schemas import RetrievedChunk

logger = logging.getLogger(__name__)

_cross_encoder = None
_ce_attempted = False


def _load_cross_encoder(model_name: str):
    global _cross_encoder, _ce_attempted
    if _ce_attempted:
        return _cross_encoder
    _ce_attempted = True
    try:
        from sentence_transformers import CrossEncoder  # type: ignore

        _cross_encoder = CrossEncoder(model_name)
        logger.info("Loaded CrossEncoder reranker: %s", model_name)
    except Exception as exc:
        logger.info("CrossEncoder unavailable (%s); using code_structural_reranker.", exc)
        _cross_encoder = None
    return _cross_encoder


def _heuristic_score(query: str, chunk: RetrievedChunk) -> float:
    """Transparent code-aware reranker emphasizing exact symbols, file paths, and coverage."""
    q_lower = query.lower()
    q_tokens = set(tokenize_code(query))
    if not q_tokens:
        return chunk.rrf_score

    path_lower = chunk.file_path.lower()
    sym_lower = chunk.symbol_name.lower()
    cls_lower = chunk.class_name.lower()
    content_lower = chunk.content.lower()

    path_tokens = set(tokenize_code(chunk.file_path))
    sym_tokens = set(tokenize_code(f"{chunk.symbol_name} {chunk.class_name}"))
    content_tokens = set(tokenize_code(chunk.content[:3000]))

    # Coverage metrics
    content_cov = len(q_tokens & content_tokens) / len(q_tokens)
    sym_cov = len(q_tokens & sym_tokens) / len(q_tokens)
    path_cov = len(q_tokens & path_tokens) / len(q_tokens)

    # Exact identifier bonus (CamelCase/snake_case symbols appearing verbatim in query)
    exact_bonus = 0.0
    if sym_lower and len(sym_lower) >= 3 and sym_lower in q_lower:
        exact_bonus += 0.45
    if cls_lower and len(cls_lower) >= 3 and cls_lower in q_lower:
        exact_bonus += 0.25

    # Exact filename mentioned in query
    fname = path_lower.rsplit("/", 1)[-1]
    if fname and len(fname) >= 4 and fname in q_lower:
        exact_bonus += 0.50

    # Raw phrase / substring density for error messages & API routes
    quoted_phrases = re.findall(r"['\"`]([^'\"`]{3,60})['\"`]", q_lower)
    for phrase in quoted_phrases:
        if phrase in content_lower or phrase in path_lower:
            exact_bonus += 0.35

    # Prefer focused function/method chunks slightly over raw module windows
    type_boost = {
        "method": 0.08,
        "function": 0.08,
        "class": 0.05,
        "module": 0.0,
        "window": -0.02,
    }.get(chunk.chunk_type, 0.0)

    # Normalize RRF prior into [0, ~1]
    rrf_prior = math.tanh(chunk.rrf_score * 25.0)

    score = (
        0.30 * rrf_prior
        + 0.28 * content_cov
        + 0.20 * sym_cov
        + 0.14 * path_cov
        + exact_bonus
        + type_boost
    )
    # Mild penalty for test files unless user asks about tests
    if ("test" in path_lower or "spec." in path_lower) and "test" not in q_lower:
        score *= 0.78

    return round(score, 6)


def rerank_chunks(
    query: str,
    candidates: List[RetrievedChunk],
    top_k: int,
    provider_override: Optional[str] = None,
) -> Tuple[List[RetrievedChunk], str]:
    """Rerank candidate chunks and return (sorted_top_k, reranker_name)."""
    if not candidates:
        return [], "none"

    settings = get_settings()
    pref = (provider_override or settings.reranker_provider).lower().strip()

    if pref in {"cross_encoder", "auto"}:
        ce = _load_cross_encoder(settings.cross_encoder_model)
        if ce is not None:
            pairs = [
                (query, f"File: {c.file_path}\nSymbol: {c.symbol_name}\n{c.content[:1500]}")
                for c in candidates
            ]
            try:
                raw_scores = ce.predict(pairs)
                for chunk, rs in zip(candidates, raw_scores):
                    chunk.rerank_score = float(rs)
                    chunk.final_score = float(rs)
                ranked = sorted(candidates, key=lambda c: c.final_score, reverse=True)
                return ranked[:top_k], f"cross_encoder:{settings.cross_encoder_model}"
            except Exception as exc:
                logger.warning("CrossEncoder prediction failed (%s); falling back.", exc)

    # Deterministic code-aware structural reranker
    for chunk in candidates:
        rs = _heuristic_score(query, chunk)
        chunk.rerank_score = rs
        chunk.final_score = rs

    ranked = sorted(candidates, key=lambda c: c.final_score, reverse=True)
    return ranked[:top_k], "code_structural_reranker"
