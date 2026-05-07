"""sf3.storage.nas_smb — SMB fallback backend (any NAS speaks SMB).

Plan §7: SMB is the **fallback** to fnOS. Every consumer NAS speaks SMB, so
this branch always works when fnOS is unreachable. Sprint 2 ships a working
client built on `smbprotocol` (lazy-imported); when smbprotocol or the host
is missing we degrade to a LocalFS mock under ``~/.skill_factory/_smb_mock``.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

from sf3.storage.local import LocalFSBackend
from sf3.storage.nas_protocol import HealthReport


def _is_mock_forced() -> bool:
    return os.environ.get("SF3_NAS_SMB_MOCK", "").strip() in ("1", "true", "yes")


class SMBBackend:
    """SMB backend with mock fallback."""

    name = "smb"

    def __init__(
        self,
        *,
        host: str | None = None,
        share: str | None = None,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        self.host = host or os.environ.get("SMB_HOST", "")
        self.share = share or os.environ.get("SMB_SHARE", "skillbase")
        self.user = user or os.environ.get("SMB_USER", "")
        self.password = password or os.environ.get("SMB_PASSWORD", "")
        self._mock: LocalFSBackend | None = None
        if _is_mock_forced() or not self.host:
            self._mock = LocalFSBackend(Path("~/.skill_factory/_smb_mock").expanduser())

    # ── lazy smbprotocol loader ────────────────────────────────

    def _open_session(self):  # noqa: ANN001
        try:
            import smbclient  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "smbprotocol not installed. Run: uv pip install -e .[nas]"
            ) from exc
        smbclient.register_session(self.host, username=self.user, password=self.password)
        return smbclient

    def _full(self, path: str) -> str:
        bs = "\\"
        cleaned = path.lstrip("/").replace("/", bs)
        return f"{bs}{bs}{self.host}{bs}{self.share}{bs}{cleaned}"

    # ── NASBackend surface ─────────────────────────────────────

    def write(self, path: str, data: bytes) -> None:
        if self._mock is not None:
            return self._mock.write(path, data)
        smb = self._open_session()
        full = self._full(path)
        # Ensure parent dirs exist
        parent = full.rsplit("\\", 1)[0]
        try:
            smb.makedirs(parent, exist_ok=True)
        except Exception:  # noqa: BLE001
            pass
        with smb.open_file(full, mode="wb") as f:
            f.write(data)

    def read(self, path: str) -> bytes:
        if self._mock is not None:
            return self._mock.read(path)
        smb = self._open_session()
        with smb.open_file(self._full(path), mode="rb") as f:
            return f.read()

    def exists(self, path: str) -> bool:
        if self._mock is not None:
            return self._mock.exists(path)
        smb = self._open_session()
        try:
            return smb.path.exists(self._full(path))
        except Exception:
            return False

    def delete(self, path: str) -> None:
        if self._mock is not None:
            return self._mock.delete(path)
        smb = self._open_session()
        try:
            smb.remove(self._full(path))
        except Exception:
            pass

    def list(self, prefix: str = "") -> Iterator[str]:
        if self._mock is not None:
            return self._mock.list(prefix)
        smb = self._open_session()
        try:
            full = self._full(prefix) if prefix else f"\\\\{self.host}\\{self.share}"
            return iter(sorted(smb.listdir(full)))
        except Exception:
            return iter(())

    def health_check(self) -> bool:
        if self._mock is not None:
            return self._mock.health_check()
        try:
            smb = self._open_session()
            smb.path.exists(f"\\\\{self.host}\\{self.share}")
            return True
        except Exception:
            return False

    def report(self) -> HealthReport:
        start = time.perf_counter()
        ok = self.health_check()
        latency = (time.perf_counter() - start) * 1000.0
        return HealthReport(
            backend=self.name,
            healthy=ok,
            latency_ms=latency,
            error="" if ok else "smb session/probe failed",
        )
