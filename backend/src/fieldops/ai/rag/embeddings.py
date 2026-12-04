"""Text embedding behind a small interface (ADR-0007).

`FastEmbedEmbedder` (provider `local`) runs a local ONNX model: no API key, no PyTorch.
`HashEmbedder` is a deterministic bag-of-words hashing embedder used by tests and offline
smoke runs: it has no semantic understanding and must never be used to report retrieval
quality.
"""

import hashlib
import math
import re
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

from fieldops.core.config import EmbeddingProvider, Settings

EMBEDDING_DIMENSION = 384  # schema-level constant: bge-small-en-v1.5 and HashEmbedder


class Embedder(Protocol):
    model_name: str
    dimension: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    dimension = EMBEDDING_DIMENSION
    model_name = "hash-bow-384"

    _token = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in self._token.findall(text.lower()):
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dimension
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FastEmbedEmbedder:
    dimension = EMBEDDING_DIMENSION

    def __init__(
        self,
        model_name: str,
        cache_dir: str | None = None,
        model_path: str | None = None,
        threads: int | None = None,
    ) -> None:
        from fastembed import TextEmbedding  # heavy import, deferred until first use

        self.model_name = model_name
        self._model = TextEmbedding(
            model_name=model_name,
            cache_dir=cache_dir,
            specific_model_path=model_path,
            threads=threads,
        )

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        vector: list[float] = next(iter(self._model.query_embed(text))).tolist()
        return vector


@lru_cache(maxsize=4)
def _fastembed(
    model_name: str, cache_dir: str | None, model_path: str | None, threads: int | None
) -> FastEmbedEmbedder:
    return FastEmbedEmbedder(model_name, cache_dir, model_path, threads)


def get_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider is EmbeddingProvider.HASH:
        return HashEmbedder()
    embedder = _fastembed(
        settings.embedding_model,
        settings.model_cache_dir,
        settings.embedding_model_path,
        settings.inference_threads,
    )
    if embedder.dimension != EMBEDDING_DIMENSION:
        raise RuntimeError("Embedding dimension does not match the database schema.")
    return embedder
