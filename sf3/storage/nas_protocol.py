"""NASBackend Protocol — uniform surface for all 5 NAS backends.

Plan §3: every backend (LocalFS / fnOS / SMB / NFS / S3 / WebDAV) implements
the same Protocol so :class:`NASRouter` (plan §7.1.1) can degrade between them
transparently.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

NASBackendName = Literal["local", "fnos", "smb", "nfs", "s3", "webdav"]


class HealthReport(BaseModel):
    """Structured output from :meth:`NASBackend.health_check`."""

    backend: NASBackendName
    healthy: bool
    latency_ms: float = Field(default=0.0, ge=0.0)
    error: str = ""
    free_bytes: int = Field(default=0, ge=0)


@runtime_checkable
class NASBackend(Protocol):
    """Uniform NAS surface (plan §3 / §7.1.1)."""

    name: NASBackendName

    def write(self, path: str, data: bytes) -> None:
        ...  # pragma: no cover

    def read(self, path: str) -> bytes:
        ...  # pragma: no cover

    def exists(self, path: str) -> bool:
        ...  # pragma: no cover

    def delete(self, path: str) -> None:
        ...  # pragma: no cover

    def list(self, prefix: str = "") -> Iterator[str]:
        ...  # pragma: no cover

    def health_check(self) -> bool:
        """Quick yes/no round-trip (≤ 3s). Used by NASRouter._healthy()."""
        ...  # pragma: no cover

    def report(self) -> HealthReport:
        """Detailed status used by ``sf3 doctor --nas``."""
        ...  # pragma: no cover
