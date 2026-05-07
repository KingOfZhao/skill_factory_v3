"""NASRouter — 3-tier degradation (plan §7.1.1, integrated remediation).

Plan §7.1.1 explicit requirement: writes auto-degrade
    fnOS → SMB → local offline buffer (~/.skill_factory/offline_buffer/)

When the primary recovers, ``replay_buffer()`` (cron'd in plan §8.0.1) replays
every buffered file back to fnOS and clears the local buffer.

Sprint 7 will further harden this with health-check caching + per-write
retries. Sprint 2 ships the core 3-tier path + replay so the rest of the
pipeline can rely on it from day one.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from pathlib import Path

from sf3.storage.local import LocalFSBackend
from sf3.storage.nas_protocol import HealthReport, NASBackend

log = logging.getLogger(__name__)


class NASRouter:
    """fnos → smb → local-buffer router with replay."""

    def __init__(
        self,
        *,
        primary: NASBackend,
        fallback: NASBackend,
        local_buffer: Path | str | None = None,
        health_cache_s: float = 30.0,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.buffer = LocalFSBackend(
            Path(local_buffer or "~/.skill_factory/offline_buffer").expanduser()
        )
        self.health_cache_s = health_cache_s
        self._health_cache: dict[str, tuple[bool, float]] = {}

    # ── health caching ─────────────────────────────────────────

    def _healthy(self, backend: NASBackend) -> bool:
        now = time.monotonic()
        cached = self._health_cache.get(backend.name)
        if cached is not None:
            healthy, ts = cached
            if now - ts < self.health_cache_s:
                return healthy
        try:
            healthy = bool(backend.health_check())
        except Exception:  # noqa: BLE001
            healthy = False
        self._health_cache[backend.name] = (healthy, now)
        return healthy

    def invalidate_health_cache(self) -> None:
        self._health_cache.clear()

    # ── public NAS surface (3-tier) ────────────────────────────

    def write(self, path: str, data: bytes) -> str:
        """Write to the highest-tier healthy backend; return tier name used."""
        if self._healthy(self.primary):
            try:
                self.primary.write(path, data)
                return self.primary.name
            except Exception as exc:  # noqa: BLE001
                log.warning("[NAS] primary %s write failed: %s", self.primary.name, exc)
        if self._healthy(self.fallback):
            try:
                self.fallback.write(path, data)
                log.warning("[NAS] degraded → %s for path=%s", self.fallback.name, path)
                return self.fallback.name
            except Exception as exc:  # noqa: BLE001
                log.error("[NAS] fallback %s write failed: %s", self.fallback.name, exc)
        # Final tier: local offline buffer
        self.buffer.write(path, data)
        log.error("[NAS] both backends down → buffered locally: %s", path)
        return self.buffer.name

    def read(self, path: str) -> bytes:
        """Read from primary first, then fallback, then offline buffer."""
        for backend in (self.primary, self.fallback, self.buffer):
            if not self._healthy(backend) and backend is not self.buffer:
                continue
            try:
                return backend.read(path)
            except Exception:
                continue
        raise FileNotFoundError(f"NASRouter: not found in any tier: {path!r}")

    def list(self, prefix: str = "") -> Iterator[str]:
        if self._healthy(self.primary):
            try:
                return self.primary.list(prefix)
            except Exception:
                pass
        if self._healthy(self.fallback):
            try:
                return self.fallback.list(prefix)
            except Exception:
                pass
        return self.buffer.list(prefix)

    # ── replay (cron'd, plan §8.0.1) ───────────────────────────

    def replay_buffer(self) -> int:
        """Replay every file in the offline buffer to the primary backend.

        Returns the number of files successfully replayed. Failed files stay
        buffered for the next cron tick.
        """
        if not self._healthy(self.primary):
            log.info("[NAS] replay_buffer: primary unhealthy, skipping")
            return 0
        replayed = 0
        for rel in self.buffer.list():
            try:
                blob = self.buffer.read(rel)
                self.primary.write(rel, blob)
                self.buffer.delete(rel)
                replayed += 1
            except Exception as exc:  # noqa: BLE001
                log.warning("[NAS] replay failed for %s: %s", rel, exc)
                continue
        return replayed

    # ── reporting (used by `sf3 doctor --nas`) ─────────────────

    def report(self) -> dict[str, HealthReport]:
        return {
            self.primary.name: self.primary.report(),
            self.fallback.name: self.fallback.report(),
            self.buffer.name: self.buffer.report(),
        }
