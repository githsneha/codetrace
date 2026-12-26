"""Qdrant vector store supporting embedded local disk mode and remote server mode."""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any, Dict, List, Optional, Tuple

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _chunk_id_to_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"codetrace:{chunk_id}"))


class QdrantVectorStore:
    """Manages per-repo collections (or dimension-matched collections) in Qdrant."""

    def __init__(self) -> None:
        self._client: Optional[QdrantClient] = None
        self._mode: str = "uninitialized"
        self._lock = threading.Lock()

    def _get_client(self) -> QdrantClient:
        with self._lock:
            if self._client is not None:
                return self._client
            settings = get_settings()
            if settings.qdrant_url.strip():
                self._client = QdrantClient(
                    url=settings.qdrant_url.strip(),
                    api_key=settings.qdrant_api_key.strip() or None,
                    timeout=30,
                )
                self._mode = "server"
                logger.info("Connected to Qdrant server at %s", settings.qdrant_url)
            else:
                settings.qdrant_dir.mkdir(parents=True, exist_ok=True)
                self._client = QdrantClient(path=str(settings.qdrant_dir))
                self._mode = "embedded"
                logger.info("Initialized embedded Qdrant store at %s", settings.qdrant_dir)
            return self._client

    @property
    def mode(self) -> str:
        if self._client is None:
            return "server" if get_settings().qdrant_url.strip() else "embedded"
        return self._mode

    def health_check(self) -> Tuple[bool, str]:
        try:
            client = self._get_client()
            client.get_collections()
            return True, self.mode
        except Exception as exc:
            logger.warning("Qdrant health check failed: %s", exc)
            return False, self.mode

    def collection_name(self, repo_id: str) -> str:
        prefix = get_settings().qdrant_collection_prefix
        safe = "".join(c if c.isalnum() or c == "_" else "_" for c in repo_id)
        return f"{prefix}_{safe}"

    def delete_repo_collection(self, repo_id: str) -> None:
        client = self._get_client()
        cname = self.collection_name(repo_id)
        try:
            if client.collection_exists(cname):
                client.delete_collection(cname)
        except Exception as exc:
            logger.debug("Could not delete Qdrant collection %s: %s", cname, exc)

    def upsert_chunks(
        self,
        repo_id: str,
        session_id: str,
        chunks: List[Dict[str, Any]],
        vectors: List[List[float]],
        dimension: int,
    ) -> None:
        if not chunks or not vectors:
            return
        client = self._get_client()
        cname = self.collection_name(repo_id)

        if client.collection_exists(cname):
            client.delete_collection(cname)

        client.create_collection(
            collection_name=cname,
            vectors_config=VectorParams(size=dimension, distance=Distance.COSINE),
        )

        points: List[PointStruct] = []
        for chunk, vec in zip(chunks, vectors):
            points.append(
                PointStruct(
                    id=_chunk_id_to_uuid(chunk["chunk_id"]),
                    vector=vec,
                    payload={
                        "chunk_id": chunk["chunk_id"],
                        "repo_id": repo_id,
                        "session_id": session_id,
                        "file_path": chunk["file_path"],
                        "language": chunk["language"],
                        "symbol_name": chunk.get("symbol_name", ""),
                        "class_name": chunk.get("class_name", ""),
                        "chunk_type": chunk.get("chunk_type", "window"),
                        "start_line": int(chunk["start_line"]),
                        "end_line": int(chunk["end_line"]),
                    },
                )
            )

        batch_size = 128
        for i in range(0, len(points), batch_size):
            client.upsert(collection_name=cname, points=points[i : i + batch_size])

    def search(
        self,
        repo_id: str,
        session_id: str,
        query_vector: List[float],
        top_k: int = 25,
        language: Optional[str] = None,
    ) -> List[Tuple[str, float]]:
        client = self._get_client()
        cname = self.collection_name(repo_id)
        try:
            if not client.collection_exists(cname):
                return []
        except Exception:
            return []

        conditions = [
            FieldCondition(key="repo_id", match=MatchValue(value=repo_id)),
            FieldCondition(key="session_id", match=MatchValue(value=session_id)),
        ]
        if language:
            conditions.append(FieldCondition(key="language", match=MatchValue(value=language)))

        qfilter = Filter(must=conditions)

        # Support both qdrant-client query_points (>=1.10) and legacy search
        try:
            if hasattr(client, "query_points"):
                resp = client.query_points(
                    collection_name=cname,
                    query=query_vector,
                    query_filter=qfilter,
                    limit=top_k,
                    with_payload=True,
                )
                hits = resp.points
            else:
                hits = client.search(
                    collection_name=cname,
                    query_vector=query_vector,
                    query_filter=qfilter,
                    limit=top_k,
                    with_payload=True,
                )
        except Exception as exc:
            logger.warning("Qdrant search failed on %s: %s", cname, exc)
            return []

        results: List[Tuple[str, float]] = []
        for h in hits:
            payload = h.payload or {}
            cid = payload.get("chunk_id")
            if cid:
                results.append((str(cid), float(h.score)))
        return results


_qdrant_store: Optional[QdrantVectorStore] = None


def get_vector_store() -> QdrantVectorStore:
    global _qdrant_store
    if _qdrant_store is None:
        _qdrant_store = QdrantVectorStore()
    return _qdrant_store
