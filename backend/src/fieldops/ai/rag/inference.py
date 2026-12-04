"""Bounded execution of local model inference (embeddings, reranking).

ONNX Runtime already spreads one inference over every CPU core. Running many of them at
once (one per concurrent search) oversubscribes the CPU: each gets slower and every other
request waits for a core. The load test showed it (docs/deployment.md, "Load test"), so
inference runs in worker threads, at most `INFERENCE_CONCURRENCY` at a time (set once at
start-up by `configure`). A threading semaphore (not an asyncio one) keeps this
independent of the event loop.
"""

import asyncio
import functools
import threading
from collections.abc import Callable

_slots = threading.BoundedSemaphore(2)


def configure(concurrency: int) -> None:
    """Set how many model calls may run at once (call before serving requests)."""
    global _slots
    _slots = threading.BoundedSemaphore(concurrency)


def _bounded[T](call: Callable[[], T]) -> T:
    with _slots:
        return call()


async def run_inference[**P, T](fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Run a blocking model call off the event loop, within the concurrency bound."""
    return await asyncio.to_thread(_bounded, functools.partial(fn, *args, **kwargs))
