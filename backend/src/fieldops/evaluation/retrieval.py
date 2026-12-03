"""Retrieval evaluation against hand-written gold labels (docs/evaluation.md).

    uv run python -m fieldops.evaluation.retrieval [--out ../evals/reports]

Runs every gold query through each retrieval mode (dense, keyword, hybrid, hybrid+rerank)
on the seeded database and writes a JSON + Markdown report. Metrics are deterministic: no
LLM judge. Numbers in the report come only from the run that wrote it.

Relevance: a retrieved chunk matches a gold target when it comes from the target document
and, if the target names a section, the chunk's section path contains that text.
"""

import argparse
import json
import statistics
import subprocess
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from fieldops.ai.rag.chunking import DEFAULT_MAX_WORDS, DEFAULT_OVERLAP_WORDS
from fieldops.ai.rag.embeddings import get_embedder
from fieldops.ai.rag.ranking import RRF_K, get_reranker
from fieldops.auth.permissions import Clearance
from fieldops.core.config import Settings, get_settings
from fieldops.core.db import Database
from fieldops.core.event_loop import run
from fieldops.modules.documents.enums import SearchMode
from fieldops.modules.documents.schemas import SearchHit
from fieldops.modules.documents.search import CANDIDATES, SearchFilters, search

REPO_ROOT: Final = Path(__file__).resolve().parents[4]
GOLD_PATH: Final = REPO_ROOT / "evals" / "datasets" / "retrieval_gold.json"
K: Final = 5


@dataclass(frozen=True, slots=True)
class Target:
    doc: str
    section: str | None = None


@dataclass(frozen=True, slots=True)
class GoldQuery:
    id: str
    query: str
    targets: tuple[Target, ...]
    restricted: bool = False


def load_gold(path: Path = GOLD_PATH) -> list[GoldQuery]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        GoldQuery(
            id=q["id"],
            query=q["query"],
            targets=tuple(Target(t["doc"], t.get("section")) for t in q["targets"]),
            restricted=q.get("restricted", False),
        )
        for q in raw["queries"]
    ]


def matches(hit_doc: str, hit_section: str, target: Target) -> bool:
    if hit_doc != target.doc:
        return False
    return target.section is None or target.section.lower() in hit_section.lower()


@dataclass(frozen=True, slots=True)
class QueryScore:
    hit_at_1: float
    hit_at_k: float
    recall_at_k: float  # share of gold targets found in the top k
    precision_at_k: float  # share of the top k that match some target
    reciprocal_rank: float  # 1 / rank of the first relevant hit (0 if none in the list)


def score(results: list[tuple[str, str]], targets: tuple[Target, ...], k: int = K) -> QueryScore:
    """`results` = ranked (document reference, section) pairs."""
    relevant = [any(matches(d, s, t) for t in targets) for d, s in results]
    top = results[:k]
    found = sum(any(matches(d, s, t) for d, s in top) for t in targets)
    first = next((rank for rank, ok in enumerate(relevant, start=1) if ok), None)
    return QueryScore(
        hit_at_1=float(bool(relevant[:1] and relevant[0])),
        hit_at_k=float(any(relevant[:k])),
        recall_at_k=found / len(targets),
        precision_at_k=sum(relevant[:k]) / k,
        reciprocal_rank=1.0 / first if first else 0.0,
    )


@dataclass(slots=True)
class ModeReport:
    mode: str
    queries: int = 0
    hit_at_1: float = 0.0
    hit_at_k: float = 0.0
    recall_at_k: float = 0.0
    precision_at_k: float = 0.0
    mrr: float = 0.0
    latency_ms_p50: float = 0.0
    latency_ms_p95: float = 0.0
    misses: list[str] = field(default_factory=list)  # query ids with no relevant hit in top k


def aggregate(mode: str, scores: dict[str, QueryScore], latencies: list[float]) -> ModeReport:
    n = len(scores)
    ordered = sorted(latencies)
    return ModeReport(
        mode=mode,
        queries=n,
        hit_at_1=sum(s.hit_at_1 for s in scores.values()) / n,
        hit_at_k=sum(s.hit_at_k for s in scores.values()) / n,
        recall_at_k=sum(s.recall_at_k for s in scores.values()) / n,
        precision_at_k=sum(s.precision_at_k for s in scores.values()) / n,
        mrr=sum(s.reciprocal_rank for s in scores.values()) / n,
        latency_ms_p50=statistics.median(ordered),
        latency_ms_p95=ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))],
        misses=sorted(q for q, s in scores.items() if not s.hit_at_k),
    )


def _pairs(hits: list[SearchHit]) -> list[tuple[str, str]]:
    return [(h.citation.document_reference, h.citation.section) for h in hits]


def _git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=REPO_ROOT,
        )
    except OSError, subprocess.CalledProcessError:
        return "unknown"
    return out.stdout.strip()


async def evaluate(settings: Settings, gold: list[GoldQuery]) -> dict[str, Any]:
    embedder = get_embedder(settings)
    reranker = get_reranker(settings)
    db = Database(settings)
    reports: list[ModeReport] = []
    leaks: list[str] = []
    try:
        async with db.session_factory() as session:
            # Warm-up: model loading must not count as query latency.
            await search(
                session,
                "warm up",
                SearchFilters(Clearance.RESTRICTED),
                embedder=embedder,
                reranker=reranker,
            )
            for mode in SearchMode:
                scores: dict[str, QueryScore] = {}
                latencies: list[float] = []
                for item in gold:
                    started = time.perf_counter()
                    hits = await search(
                        session,
                        item.query,
                        SearchFilters(Clearance.RESTRICTED),
                        embedder=embedder,
                        reranker=reranker,
                        mode=mode,
                        top_k=10,
                    )
                    latencies.append((time.perf_counter() - started) * 1000)
                    scores[item.id] = score(_pairs(hits), item.targets)
                reports.append(aggregate(mode.value, scores, latencies))

            # Permission check: an INTERNAL-clearance user must never get restricted targets.
            for item in (q for q in gold if q.restricted):
                hits = await search(
                    session,
                    item.query,
                    SearchFilters(Clearance.INTERNAL),
                    embedder=embedder,
                    reranker=reranker,
                    top_k=20,
                )
                if score(_pairs(hits), item.targets, k=20).hit_at_k:
                    leaks.append(item.id)
    finally:
        await db.dispose()

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "config": {
            "embedding_provider": settings.embedding_provider.value,
            "embedding_model": embedder.model_name,
            "reranker_model": reranker.model_name if reranker else None,
            "chunk_max_words": DEFAULT_MAX_WORDS,
            "chunk_overlap_words": DEFAULT_OVERLAP_WORDS,
            "candidates_per_retriever": CANDIDATES,
            "rrf_k": RRF_K,
            "k": K,
            "gold_queries": len(gold),
            "clearance": Clearance.RESTRICTED.value,
        },
        "modes": [asdict(r) for r in reports],
        "permission_leaks": leaks,
    }


def to_markdown(report: dict[str, Any]) -> str:
    cfg = report["config"]
    k = cfg["k"]
    lines = [
        "# Retrieval evaluation",
        "",
        f"Generated {report['generated_at']} at commit `{report['git_sha']}` by "
        "`python -m fieldops.evaluation.retrieval`. Synthetic corpus, hand-written gold "
        f"labels ({cfg['gold_queries']} queries). Latencies measured on the machine that ran "
        "the evaluation (CPU, local models); they are indicative only.",
        "",
        f"Embedding: `{cfg['embedding_model']}` ({cfg['embedding_provider']}). "
        f"Reranker: `{cfg['reranker_model']}`. Chunks <= {cfg['chunk_max_words']} words, "
        f"overlap {cfg['chunk_overlap_words']}. {cfg['candidates_per_retriever']} candidates "
        f"per retriever, RRF k={cfg['rrf_k']}.",
        "",
        f"| Mode | Hit@1 | Hit@{k} | Recall@{k} | Precision@{k} | MRR@10 | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for m in report["modes"]:
        lines.append(
            f"| {m['mode']} | {m['hit_at_1']:.2f} | {m['hit_at_k']:.2f} | {m['recall_at_k']:.2f} "
            f"| {m['precision_at_k']:.2f} | {m['mrr']:.2f} | {m['latency_ms_p50']:.0f} "
            f"| {m['latency_ms_p95']:.0f} |"
        )
    lines += ["", f"Queries without a relevant hit in the top {k}:", ""]
    lines += [f"- {m['mode']}: {', '.join(m['misses']) or 'none'}" for m in report["modes"]]
    leaks = report["permission_leaks"]
    lines += [
        "",
        "Permission check (restricted targets returned to an INTERNAL-clearance user): "
        + (f"**LEAK** in {', '.join(leaks)}" if leaks else "none."),
        "",
        "Precision@k is bounded by the number of relevant chunks per query (often 1-3), so "
        "it cannot reach 1.0; compare it between modes, not against 1.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval against gold labels.")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "evals" / "reports")
    args = parser.parse_args()
    report = run(evaluate(get_settings(), load_gold()))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "retrieval.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    markdown = to_markdown(report)
    (args.out / "retrieval.md").write_text(markdown, "utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
