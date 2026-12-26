"""Code-aware BM25 keyword retrieval index with per-repository caching."""

from __future__ import annotations

import threading
from typing import Dict, List, Optional, Tuple

from rank_bm25 import BM25Okapi

from app.database.sqlite import get_db
from app.embeddings.provider import tokenize_code


class _RepoBM25:
    def __init__(self, chunk_ids: List[str], metadata: List[dict], corpus: List[List[str]]) -> None:
        self.chunk_ids = chunk_ids
        self.metadata = metadata
        self.bm25 = BM25Okapi(corpus) if corpus else None


class BM25IndexManager:
    def __init__(self) -> None:
        self._cache: Dict[str, _RepoBM25] = {}
        self._lock = threading.Lock()

    def invalidate(self, repo_id: str) -> None:
        with self._lock:
            self._cache.pop(repo_id, None)

    def _build(self, repo_id: str) -> _RepoBM25:
        db = get_db()
        rows = db.fetch_all(
            "SELECT id, file_path, language, symbol_name, class_name, enriched_text FROM chunks WHERE repo_id = ?",
            (repo_id,),
        )
        chunk_ids: List[str] = []
        metadata: List[dict] = []
        corpus: List[List[str]] = []
        for r in rows:
            tokens = tokenize_code(
                f"{r['file_path']} {r['symbol_name']} {r['class_name']} {r['enriched_text']}"
            )
            if not tokens:
                tokens = ["empty"]
            chunk_ids.append(r["id"])
            metadata.append({"language": r["language"], "file_path": r["file_path"]})
            corpus.append(tokens)
        return _RepoBM25(chunk_ids, metadata, corpus)

    def search(
        self,
        repo_id: str,
        query: str,
        top_k: int = 25,
        language: Optional[str] = None,
        file_prefix: Optional[str] = None,
    ) -> List[Tuple[str, float]]:
        with self._lock:
            entry = self._cache.get(repo_id)
        if entry is None:
            entry = self._build(repo_id)
            with self._lock:
                self._cache[repo_id] = entry

        if not entry.bm25 or not entry.chunk_ids:
            return []

        q_tokens = tokenize_code(query)
        if not q_tokens:
            return []

        scores = entry.bm25.get_scores(q_tokens)
        ranked: List[Tuple[str, float]] = []
        for idx, score in enumerate(scores):
            if score <= 0:
                continue
            meta = entry.metadata[idx]
            if language and meta["language"] != language:
                continue
            if file_prefix and not meta["file_path"].startswith(file_prefix):
                continue
            ranked.append((entry.chunk_ids[idx], float(score)))

        ranked.sort(key=lambda x: x[1], reverse=True)
        return ranked[:top_k]


_bm25_manager: Optional[BM25IndexManager] = None


def get_bm25_manager() -> BM25IndexManager:
    global _bm25_manager
    if _bm25_manager is None:
        _bm25_manager = BM25IndexManager()
    return _bm25_manager
