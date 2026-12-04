"""Rank fusion and reranking.

Reciprocal Rank Fusion combines dense and keyword result lists by rank only, so the
incomparable raw scores (cosine distance vs ts_rank) never need normalising.
"""

from collections.abc import Hashable, Sequence
from functools import lru_cache
from typing import Final, Protocol

from fieldops.core.config import Settings

RRF_K: Final = 60  # standard constant from Cormack et al. (2009)


def reciprocal_rank_fusion[T: Hashable](
    rankings: Sequence[Sequence[T]], *, k: int = RRF_K
) -> list[tuple[T, float]]:
    """Fuse ranked lists (best first). Returns (item, score) sorted by score, then first seen."""
    scores: dict[T, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    order = {item: i for i, item in enumerate(scores)}
    return sorted(scores.items(), key=lambda pair: (-pair[1], order[pair[0]]))


class Reranker(Protocol):
    model_name: str

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class FastEmbedReranker:
    def __init__(
        self,
        model_name: str,
        cache_dir: str | None = None,
        model_path: str | None = None,
        threads: int | None = None,
    ) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model_name = model_name
        self._model = TextCrossEncoder(
            model_name=model_name,
            cache_dir=cache_dir,
            specific_model_path=model_path,
            threads=threads,
        )

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, list(passages))]


@lru_cache(maxsize=2)
def _fastembed_reranker(
    model_name: str, cache_dir: str | None, model_path: str | None, threads: int | None
) -> FastEmbedReranker:
    return FastEmbedReranker(model_name, cache_dir, model_path, threads)


def get_reranker(settings: Settings) -> Reranker | None:
    if not settings.reranker_enabled:
        return None
    return _fastembed_reranker(
        settings.reranker_model,
        settings.model_cache_dir,
        settings.reranker_model_path,
        settings.inference_threads,
    )
