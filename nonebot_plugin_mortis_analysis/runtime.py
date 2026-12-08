"""Runtime dedupe, concurrency limiting, and platform registry helpers."""
import asyncio
from contextlib import asynccontextmanager
import time


class DedupeGuard:
    """Session-scoped TTL dedupe and in-flight coalescing guard."""

    def __init__(self):
        self._recent: dict[tuple[str, str], float] = {}
        self._in_flight: set[tuple[str, str]] = set()
        self._lock = asyncio.Lock()

    def _prune(self, now: float, ttl: float) -> None:
        if ttl <= 0:
            self._recent.clear()
            return
        expired = [k for k, ts in self._recent.items() if now - ts >= ttl]
        for key in expired:
            self._recent.pop(key, None)

    async def try_acquire(self, session_id, resource_key: str, ttl: float) -> bool:
        """Return True if this (session, resource) may proceed, False if duplicate."""
        if not resource_key:
            return True
        composite = (str(session_id), resource_key)
        now = time.monotonic()
        async with self._lock:
            self._prune(now, ttl)
            if composite in self._in_flight:
                return False
            if ttl > 0 and composite in self._recent and (now - self._recent[composite]) < ttl:
                return False
            self._in_flight.add(composite)
            return True

    async def release(self, session_id, resource_key: str, *, remember: bool = True) -> None:
        if not resource_key:
            return
        composite = (str(session_id), resource_key)
        async with self._lock:
            self._in_flight.discard(composite)
            if remember:
                self._recent[composite] = time.monotonic()

    def clear(self) -> None:
        self._recent.clear()
        self._in_flight.clear()


DEDUPE_GUARD = DedupeGuard()

_CONCURRENCY_VALUE = 3
_CONCURRENCY_SEMAPHORE = asyncio.Semaphore(_CONCURRENCY_VALUE)


def get_download_semaphore(limit: int = 3) -> asyncio.Semaphore:
    global _CONCURRENCY_VALUE, _CONCURRENCY_SEMAPHORE
    limit = max(1, int(limit or 3))
    if limit != _CONCURRENCY_VALUE:
        _CONCURRENCY_VALUE = limit
        _CONCURRENCY_SEMAPHORE = asyncio.Semaphore(limit)
    return _CONCURRENCY_SEMAPHORE


@asynccontextmanager
async def dedupe_context(session_id, resource_key: str, ttl: float):
    """Context manager that yields True when acquired, False when skipped as duplicate."""
    acquired = await DEDUPE_GUARD.try_acquire(session_id, resource_key, ttl)
    if not acquired:
        yield False
        return
    succeeded = False
    try:
        yield True
        succeeded = True
    finally:
        await DEDUPE_GUARD.release(session_id, resource_key, remember=succeeded)
