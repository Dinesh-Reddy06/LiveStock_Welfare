"""
Run independent, blocking Supabase reads at the same time.

Why this exists
---------------
The Supabase Python SDK is synchronous, so a service function that needs
three unrelated tables issues three sequential HTTP round trips. Against
this project's Supabase instance (`ap-southeast-2`, ~150-250 ms from India)
that is the single biggest remaining cost in the Official dashboard, the
trends view and the geospatial rollup — not the work Postgres does, which is
milliseconds at this data scale.

Those reads do not depend on each other, so there is no reason to pay for
them one after another. `gather` runs each in its own thread and returns the
results in order, turning three sequential round trips into roughly one.

Scope notes:
  - READS ONLY. Do not use this for writes: ordering matters there, and
    PostgREST gives us no cross-statement transaction to make a parallel
    write safe.
  - Every call must be genuinely independent. If one query's result feeds
    the next (e.g. fetch reports, then fetch that set's symptoms), those two
    stay sequential and only the independent pairs go through here.
  - The endpoints that use this are already running in Starlette's
    threadpool (their dependencies and handlers are plain `def`), so these
    extra threads are short-lived and never touch the event loop.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, TypeVar

T = TypeVar("T")

# Small ceiling: these are network-bound waits, not CPU work, and no caller
# here needs more than a handful at once.
_MAX_WORKERS = 4


def gather(*calls: Callable[[], T]) -> List[T]:
    """Run each zero-argument callable concurrently; return results in order.

    Exceptions propagate exactly as they would from a sequential call — the
    first failure raised when its result is read. Callers that want a
    best-effort read should wrap their own callable in a try/except and
    return a default, rather than having this helper swallow errors.
    """
    if not calls:
        return []
    if len(calls) == 1:
        return [calls[0]()]

    with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(calls))) as pool:
        futures = [pool.submit(call) for call in calls]
        return [future.result() for future in futures]
