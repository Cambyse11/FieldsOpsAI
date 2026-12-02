"""Event-loop selection.

psycopg's async mode cannot run on Windows' default `ProactorEventLoop`; it needs a
`SelectorEventLoop`. Linux/macOS (and therefore Docker and CI) are unaffected. Every entry
point that starts a loop (CLI scripts, Alembic, tests, local uvicorn) uses this factory.
"""

import asyncio
import sys
from collections.abc import Callable, Coroutine
from typing import Any


def loop_factory() -> Callable[[], asyncio.AbstractEventLoop] | None:
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop
    return None


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro, loop_factory=loop_factory())


def selector_loop() -> asyncio.AbstractEventLoop:
    """Loop factory usable by uvicorn: `--loop fieldops.core.event_loop:selector_loop`."""
    factory = loop_factory() or asyncio.new_event_loop
    return factory()
