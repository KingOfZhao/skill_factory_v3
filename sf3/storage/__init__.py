"""sf3.storage — L1 persistence + NAS sync (plan §2 / §7).

Single-source: every backend implements :class:`NASBackend` and the
:class:`NASRouter` orchestrates a 3-tier degradation (fnos → smb → local
buffer, plan §7.1.1).

Public API
----------
- :class:`NASBackend`     — Protocol every backend implements.
- :class:`NASRouter`      — fnos→smb→buffer router with replay (plan §7.1.1).
- :class:`LocalFSBackend` — default offline / dev backend.
- :class:`FnosBackend`    — Feiniu fnOS native (DSM-like API).
- :class:`SMBBackend`     — pure-SMB fallback (compatible with most NAS).
- :class:`SQLiteIndex`    — SkillNode index + FTS5 (plan §3).
- :class:`ShardManager`   — 1MB shards (Sprint 2 baseline; Sprint 7 dynamic).
"""

from sf3.storage.local import LocalFSBackend
from sf3.storage.nas_fnos import FnosBackend
from sf3.storage.nas_protocol import HealthReport, NASBackend, NASBackendName
from sf3.storage.nas_smb import SMBBackend
from sf3.storage.router import NASRouter
from sf3.storage.shard_manager import ShardManager
from sf3.storage.sqlite_index import SQLiteIndex

__all__ = [
    "HealthReport",
    "NASBackend",
    "NASBackendName",
    "NASRouter",
    "LocalFSBackend",
    "FnosBackend",
    "SMBBackend",
    "SQLiteIndex",
    "ShardManager",
]
