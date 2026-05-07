"""sf3.storage.nas_fnos — Feiniu fnOS native backend.

Plan §7: Feiniu fnOS is the **primary** NAS backend (user has fnOS at
``192.168.1.100``). The fnOS API is similar to Synology DSM:

  POST /webapi/auth.cgi          — login → SID
  POST /webapi/entry.cgi         — file ops (FileStation/Upload | Download | List | Delete)

Sprint 2 ships a working HTTPX-based client (mounted SMB share is also
acceptable when the API is unreachable — see :class:`SMBBackend`). When the
host is unreachable we degrade gracefully so the :class:`NASRouter` can fall
through to SMB and finally to LocalFS buffer (plan §7.1.1).

To keep tests offline, set ``SF3_NAS_FNOS_MOCK=1`` (or omit the host); the
backend then behaves like :class:`LocalFSBackend` rooted under
``~/.skill_factory/_fnos_mock``.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

from sf3.storage.local import LocalFSBackend
from sf3.storage.nas_protocol import HealthReport


def _is_mock_forced() -> bool:
    return os.environ.get("SF3_NAS_FNOS_MOCK", "").strip() in ("1", "true", "yes")


class FnosBackend:
    """Feiniu fnOS backend (DSM-like API + mock fallback)."""

    name = "fnos"

    def __init__(
        self,
        *,
        host: str | None = None,
        port: int = 5666,
        user: str | None = None,
        password: str | None = None,
        share: str = "skillbase",
        base_path: str = "/skill_factory",
        timeout_s: float = 5.0,
    ) -> None:
        self.host = host or os.environ.get("FNOS_HOST", "")
        self.port = port
        self.user = user or os.environ.get("FNOS_USER", "")
        self.password = password or os.environ.get("FNOS_PASSWORD", "")
        self.share = share
        self.base_path = base_path
        self.timeout_s = timeout_s
        self._mock: LocalFSBackend | None = None
        if _is_mock_forced() or not self.host:
            self._mock = LocalFSBackend(Path("~/.skill_factory/_fnos_mock").expanduser())
        self._sid: str | None = None

    # ── helpers ────────────────────────────────────────────────

    def _client(self):  # noqa: ANN001
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "httpx not installed. Run: uv pip install -e .[llm]"
            ) from exc
        return httpx.Client(
            base_url=f"http://{self.host}:{self.port}",
            timeout=self.timeout_s,
        )

    def _login(self) -> str:
        if self._sid:
            return self._sid
        with self._client() as cli:
            resp = cli.post(
                "/webapi/auth.cgi",
                params={
                    "api": "FNOS.API.Auth",
                    "version": "3",
                    "method": "login",
                    "account": self.user,
                    "passwd": self.password,
                    "session": "FileStation",
                    "format": "sid",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        if not data.get("success"):
            raise RuntimeError(f"fnos login failed: {data.get('error')}")
        self._sid = data["data"]["sid"]
        return self._sid

    def _full(self, path: str) -> str:
        return f"/{self.share.strip('/')}{self.base_path.rstrip('/')}/{path.lstrip('/')}"

    # ── NASBackend surface (mock branch + real branch) ─────────

    def write(self, path: str, data: bytes) -> None:
        if self._mock is not None:
            return self._mock.write(path, data)
        sid = self._login()
        with self._client() as cli:
            resp = cli.post(
                "/webapi/entry.cgi",
                params={
                    "api": "FNOS.FileStation.Upload",
                    "version": "2",
                    "method": "upload",
                    "_sid": sid,
                    "path": str(Path(self._full(path)).parent),
                    "create_parents": "true",
                    "overwrite": "true",
                },
                files={"file": (Path(path).name, data)},
            )
            resp.raise_for_status()
        return None

    def read(self, path: str) -> bytes:
        if self._mock is not None:
            return self._mock.read(path)
        sid = self._login()
        with self._client() as cli:
            resp = cli.get(
                "/webapi/entry.cgi",
                params={
                    "api": "FNOS.FileStation.Download",
                    "version": "2",
                    "method": "download",
                    "_sid": sid,
                    "path": self._full(path),
                    "mode": "open",
                },
            )
            resp.raise_for_status()
            return resp.content

    def exists(self, path: str) -> bool:
        if self._mock is not None:
            return self._mock.exists(path)
        try:
            self.read(path)
            return True
        except Exception:
            return False

    def delete(self, path: str) -> None:
        if self._mock is not None:
            return self._mock.delete(path)
        sid = self._login()
        with self._client() as cli:
            resp = cli.post(
                "/webapi/entry.cgi",
                params={
                    "api": "FNOS.FileStation.Delete",
                    "version": "2",
                    "method": "start",
                    "_sid": sid,
                    "path": self._full(path),
                },
            )
            resp.raise_for_status()

    def list(self, prefix: str = "") -> Iterator[str]:
        if self._mock is not None:
            return self._mock.list(prefix)
        sid = self._login()
        with self._client() as cli:
            resp = cli.get(
                "/webapi/entry.cgi",
                params={
                    "api": "FNOS.FileStation.List",
                    "version": "2",
                    "method": "list",
                    "_sid": sid,
                    "folder_path": self._full(prefix),
                },
            )
            resp.raise_for_status()
            data = resp.json().get("data", {})
        return iter(sorted(item.get("path", "") for item in data.get("files", [])))

    def health_check(self) -> bool:
        if self._mock is not None:
            return self._mock.health_check()
        try:
            self._login()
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
            error="" if ok else "fnos auth/probe failed",
        )
