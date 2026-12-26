"""Configurable embedding providers: FastEmbed (HF ONNX), HuggingFace SentenceTransformers,
Google Gemini embeddings, and a deterministic local hashed TF-IDF vector fallback so
the Qdrant pipeline remains runnable offline without crashing.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import List, Optional, Tuple

import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[A-Za-z][a-z]+|[A-Z]+(?=[A-Z][a-z]|$)|[a-z0-9_]+")


def tokenize_code(text: str) -> List[str]:
    """Code-aware tokenizer splitting camelCase, PascalCase, and snake_case identifiers."""
    tokens: List[str] = []
    for raw in _TOKEN_RE.findall(text or ""):
        low = raw.lower()
        if "_" in low:
            parts = [p for p in low.split("_") if len(p) > 1]
            tokens.extend(parts)
            if len(parts) > 1:
                tokens.append(low)
        elif len(low) > 1:
            tokens.append(low)
    return tokens


class BaseEmbedder:
    provider_name: str = "base"
    model_name: str = "base"
    dimension: int = 384

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        raise NotImplementedError

    def embed_query(self, query: str) -> List[float]:
        return self.embed_texts([query])[0]


class FastEmbedProvider(BaseEmbedder):
    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding  # type: ignore

        self.provider_name = "fastembed"
        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name)
        sample = list(self._model.embed(["dimension check"]))[0]
        self.dimension = len(sample)

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        vecs = list(self._model.embed(texts))
        return [v.tolist() for v in vecs]


class HuggingFaceSTProvider(BaseEmbedder):
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # type: ignore

        self.provider_name = "huggingface"
        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        self.dimension = int(self._model.get_sentence_embedding_dimension())

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        vecs = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32).tolist()


class GeminiEmbeddingProvider(BaseEmbedder):
    def __init__(self, api_key: str, model_name: str) -> None:
        from google import genai  # type: ignore

        self.provider_name = "gemini"
        self.model_name = model_name
        self._client = genai.Client(api_key=api_key)
        sample = self.embed_texts(["dimension probe"])[0]
        self.dimension = len(sample)

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        out: List[List[float]] = []
        batch_size = get_settings().embedding_batch_size
        for i in range(0, len(texts), batch_size):
            batch = [t[:8000] for t in texts[i : i + batch_size]]
            resp = self._client.models.embed_content(model=self.model_name, contents=batch)
            for emb in resp.embeddings:
                vec = list(emb.values)
                norm = math.sqrt(sum(x * x for x in vec)) or 1.0
                out.append([x / norm for x in vec])
        return out


class LocalHashedCodeEmbedder(BaseEmbedder):
    """Lightweight deterministic signed-hash n-gram embedder for offline zero-dependency runs.

    Not a neural model — clearly labeled as 'local_hashed_tfidf' in health/settings so users
    can upgrade to FastEmbed, HuggingFace sentence-transformers, or Gemini embeddings.
    """

    def __init__(self, dimension: int = 384) -> None:
        self.provider_name = "local_hashed_tfidf"
        self.model_name = f"hashed-code-ngrams-{dimension}d"
        self.dimension = dimension

    def _encode_one(self, text: str) -> List[float]:
        vec = np.zeros(self.dimension, dtype=np.float32)
        tokens = tokenize_code(text)
        if not tokens:
            return vec.tolist()
        counts: dict[str, int] = {}
        for tok in tokens:
            counts[tok] = counts.get(tok, 0) + 1
        # Add token bigrams for phrase/context sensitivity
        for i in range(len(tokens) - 1):
            bg = f"{tokens[i]}_{tokens[i+1]}"
            counts[bg] = counts.get(bg, 0) + 1

        for feat, cnt in counts.items():
            weight = 1.0 + math.log(cnt)
            h = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dimension
            sign = 1.0 if (h[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight
            # Character 3-grams for partial symbol matching (e.g. authenticate / auth)
            if len(feat) >= 4:
                for j in range(min(len(feat) - 2, 12)):
                    tg = feat[j : j + 3]
                    th = hashlib.blake2b(tg.encode("utf-8"), digest_size=8).digest()
                    tidx = int.from_bytes(th[:4], "little") % self.dimension
                    tsign = 1.0 if (th[4] & 1) == 0 else -1.0
                    vec[tidx] += tsign * 0.25

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        return [self._encode_one(t) for t in texts]


_cached_embedder: Optional[BaseEmbedder] = None


def get_embedder(force_refresh: bool = False) -> BaseEmbedder:
    global _cached_embedder
    if _cached_embedder is not None and not force_refresh:
        return _cached_embedder

    settings = get_settings()
    pref = settings.embedding_provider.lower().strip()

    attempts: List[Tuple[str, object]] = []
    if pref == "gemini":
        attempts.append(("gemini", lambda: GeminiEmbeddingProvider(settings.gemini_api_key, settings.gemini_embedding_model)))
    elif pref == "huggingface":
        attempts.append(("huggingface", lambda: HuggingFaceSTProvider(settings.hf_embedding_model)))
    elif pref == "fastembed":
        attempts.append(("fastembed", lambda: FastEmbedProvider(settings.embedding_model)))
    elif pref == "auto":
        if settings.gemini_api_key.strip():
            attempts.append(("gemini", lambda: GeminiEmbeddingProvider(settings.gemini_api_key, settings.gemini_embedding_model)))
        attempts.append(("fastembed", lambda: FastEmbedProvider(settings.embedding_model)))
        attempts.append(("huggingface", lambda: HuggingFaceSTProvider(settings.hf_embedding_model)))

    for name, factory in attempts:
        try:
            if name == "gemini" and not settings.gemini_api_key.strip():
                continue
            embedder = factory()  # type: ignore[operator]
            logger.info("Initialized embedding provider: %s (%s, %dd)", embedder.provider_name, embedder.model_name, embedder.dimension)
            _cached_embedder = embedder
            return embedder
        except Exception as exc:
            logger.info("Embedding provider '%s' unavailable: %s", name, exc)

    logger.warning(
        "No neural embedding provider available (install fastembed/sentence-transformers or set GEMINI_API_KEY). "
        "Using deterministic local_hashed_tfidf embeddings."
    )
    _cached_embedder = LocalHashedCodeEmbedder(384)
    return _cached_embedder
