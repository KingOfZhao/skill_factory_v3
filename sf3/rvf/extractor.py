"""rvf/extractor.py — async RVF extractor with retry + waste-pool degrade.

Plan §6.5.3 (Sprint 5 acceptance, integrated remediation):
  - 3 attempts with exponential backoff (1s → 2s → 4s, max 10s)
  - on final failure ⇒ tag waste.status = "rvf_extract_failed" (DEAN takes over)
  - main flow **never raises** — extract_rvf returns [] on exhaustion

The retry decorator uses :mod:`tenacity` when installed (it ships with the
``[llm]`` extra) and gracefully falls through to a hand-rolled retry loop
when not (Sprint 1 [dev]-only install path).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from sf3.rvf.contrastive import scan_contrastive
from sf3.rvf.metaphor import scan_metaphor
from sf3.rvf.structural import scan_structural
from sf3.schema import RVFFragment, WasteCorpusEntry

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Retry helper — tenacity if available, else hand-rolled exponential backoff
# ---------------------------------------------------------------------------


def _make_retry_call() -> Callable[[Callable[[], Awaitable[list[RVFFragment]]]], Awaitable[list[RVFFragment]]]:
    try:
        from tenacity import (  # type: ignore[import-untyped]
            AsyncRetrying,
            retry_if_exception_type,
            stop_after_attempt,
            wait_exponential,
        )
    except ImportError:
        AsyncRetrying = None  # type: ignore[assignment]

    async def _call(coro_fn: Callable[[], Awaitable[list[RVFFragment]]]) -> list[RVFFragment]:
        if AsyncRetrying is not None:
            async for attempt in AsyncRetrying(  # type: ignore[misc]
                stop=stop_after_attempt(3),
                wait=wait_exponential(multiplier=1, max=10),
                retry=retry_if_exception_type((Exception, asyncio.TimeoutError)),
                reraise=True,
            ):
                with attempt:
                    return await coro_fn()
            return []  # unreachable

        # Hand-rolled fallback — 3 attempts, 1s/2s/4s backoff capped at 10s.
        delay = 1.0
        for attempt in range(3):
            try:
                return await coro_fn()
            except Exception as exc:  # noqa: BLE001
                if attempt >= 2:
                    raise
                log.warning("[rvf] retry %d/3 after %.1fs: %s", attempt + 1, delay, exc)
                await asyncio.sleep(min(delay, 10.0))
                delay *= 2
        return []

    return _call


_retry_call = _make_retry_call()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def _extract_once(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """Run all three scanners in parallel; aggregate the fragments."""
    structural, contrastive, metaphor = await asyncio.gather(
        asyncio.to_thread(scan_structural, waste),
        asyncio.to_thread(scan_contrastive, waste),
        asyncio.to_thread(scan_metaphor, waste),
    )
    return structural + contrastive + metaphor


async def extract_rvf_async(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """Public async entry point — never raises (failure → waste pool)."""
    try:
        return await _retry_call(lambda: _extract_once(waste))
    except Exception as exc:  # noqa: BLE001
        log.error("[rvf] retries exhausted for %s: %s", waste.waste_id, exc)
        # Plan §6.5.3 graceful failure path: tag the waste; let DEAN expire it.
        try:
            waste.status = "rvf_extract_failed"
            if waste.failure_reason:
                waste.failure_reason = (
                    waste.failure_reason
                    + f"\n[rvf] retries exhausted at {time.time():.0f}"
                )
        except Exception:
            pass
        return []


def extract_rvf(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """Synchronous wrapper for callers outside an event loop."""
    return asyncio.run(extract_rvf_async(waste))
