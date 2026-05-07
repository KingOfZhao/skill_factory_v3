"""sf3.storage.local — LocalFS backend (default).

Plan §2 + §3: the default backend writes under ``~/.skill_factory/`` so the
v3 pipeline runs out-of-the-box without any NAS configured. It also serves as
the offline buffer for :class:`NASRouter` when both fnos and smb are down
(plan §7.1.1).
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

from sf3.storage.nas_protocol import HealthReport


class LocalFSBackend:
    """Local-disk implementation of :class:`NASBackend`."""

    name = "local"

    def __init__(self, root: Path | str | None = None) -> None:
        self.root: Path = Path(root or _default_root()).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    # ── helpers ────────────────────────────────────────────────

    def _resolve(self, path: str) -> Path:
        # Always treat `path` as relative; never let callers escape `self.root`.
        rel = Path(path)
        if rel.is_absolute():
            rel = Path(*rel.parts[1:])
        target = (self.root / rel).resolve()
        # Defensive: ensure the resolved path is still under root.
        if not str(target).startswith(str(self.root)):
            raise ValueError(f"refusing path escape: {path!r}")
        return target

    # ── NASBackend surface ─────────────────────────────────────

    def write(self, path: str, data: bytes) -> None:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, path: str) -> bytes:
        return self._resolve(path).read_bytes()

    def exists(self, path: str) -> bool:
        return self._resolve(path).exists()

    def delete(self, path: str) -> None:
        target = self._resolve(path)
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    def list(self, prefix: str = "") -> Iterator[str]:
        base = self._resolve(prefix) if prefix else self.root
        if not base.exists():
            return iter(())
        # Walk relative paths so the caller doesn't see absolute roots.
        results: list[str] = []
        for p in base.rglob("*"):
            if p.is_file():
                results.append(str(p.relative_to(self.root)))
        return iter(sorted(results))

    def health_check(self) -> bool:
        try:
            return self.root.exists() and os.access(self.root, os.W_OK)
        except OSError:
            return False

    def report(self) -> HealthReport:
        start = time.perf_counter()
        ok = self.health_check()
        latency = (time.perf_counter() - start) * 1000.0
        free_bytes = 0
        try:
            free_bytes = shutil.disk_usage(self.root).free
        except OSError:
            pass
        return HealthReport(
            backend=self.name,
            healthy=ok,
            latency_ms=latency,
            free_bytes=free_bytes,
            error="" if ok else "root not writable",
        )


def _default_root() -> Path:
    return Path(os.environ.get("SF3_LOCAL_ROOT", "~/.skill_factory")).expanduser()
