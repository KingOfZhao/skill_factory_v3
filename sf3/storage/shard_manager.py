"""sf3.storage.shard_manager — 1MB sharded storage (plan §4.4 + §6.5.5).

Plan §6.5.5 (Sprint 7): writes are routed to shard-{NNN}.json files where
NNN = ``hash(skill.id) % SHARD_COUNT``. Each shard is kept under
``SHARD_BUDGET=1MB``; when a shard exceeds ``REBALANCE_THRESHOLD=1.5MB`` the
manager splits it into two halves (sprint 7 dynamic rebalance).

Sprint 2 ships the baseline routing + read/write API; the
``_check_and_balance`` async path lands fully wired in Sprint 7.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path

from sf3.schema import SkillNode

SHARD_COUNT = 1000
SHARD_BUDGET = 1_000_000           # 1MB target
REBALANCE_THRESHOLD = 1_500_000    # 1.5MB triggers split (Sprint 7)
REBALANCE_CHECK_EVERY = 100        # writes between balance checks


class ShardManager:
    """Hash-routed JSON shards under ``root/shards/``."""

    def __init__(self, root: Path | str = "~/.skill_factory") -> None:
        self.root = Path(root).expanduser().resolve()
        self.shards_dir = self.root / "shards"
        self.shards_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "storage_index.json"
        self.write_count = 0

    # ── routing ────────────────────────────────────────────────

    @staticmethod
    def shard_id_for(skill_id: str) -> int:
        digest = hashlib.sha256(skill_id.encode("utf-8")).digest()
        return int.from_bytes(digest[:4], "big") % SHARD_COUNT

    def shard_path(self, shard_id: int) -> Path:
        return self.shards_dir / f"shard-{shard_id:03d}.json"

    # ── read / write ───────────────────────────────────────────

    def _load_shard(self, shard_id: int) -> list[dict]:
        path = self.shard_path(shard_id)
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def _save_shard(self, shard_id: int, payloads: list[dict]) -> None:
        path = self.shard_path(shard_id)
        path.write_text(json.dumps(payloads, default=str), encoding="utf-8")

    def write(self, node: SkillNode) -> int:
        """Insert / replace ``node`` in its shard. Returns the shard id."""
        shard_id = self.shard_id_for(node.id)
        payloads = self._load_shard(shard_id)
        # Replace if already present
        for i, p in enumerate(payloads):
            if p.get("id") == node.id:
                payloads[i] = json.loads(node.model_dump_json())
                break
        else:
            payloads.append(json.loads(node.model_dump_json()))
        self._save_shard(shard_id, payloads)
        self.write_count += 1
        # Sprint 7 hooks rebalance here; Sprint 2 ships the trigger but no-op.
        if self.write_count % REBALANCE_CHECK_EVERY == 0:
            self._maybe_rebalance(shard_id)
        return shard_id

    def read(self, skill_id: str) -> SkillNode | None:
        shard_id = self.shard_id_for(skill_id)
        for p in self._load_shard(shard_id):
            if p.get("id") == skill_id:
                return SkillNode(**p)
        return None

    def list_skill_ids(self) -> Iterator[str]:
        for path in sorted(self.shards_dir.glob("shard-*.json")):
            try:
                payloads = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            for p in payloads:
                if "id" in p:
                    yield p["id"]

    # ── Sprint 7 — dynamic rebalance (plan §6.5.5) ─────────────

    def _maybe_rebalance(self, shard_id: int) -> None:
        """Split a shard if it exceeds ``REBALANCE_THRESHOLD``."""
        path = self.shard_path(shard_id)
        if not path.exists():
            return
        size = os.path.getsize(path)
        if size > REBALANCE_THRESHOLD:
            self._split_shard(shard_id)

    def _split_shard(self, shard_id: int) -> tuple[Path, Path]:
        """Split a single shard JSON into two halves (a + b).

        Plan §6.5.5: keep every shard under 1.5MB. The split is by payload
        index — half goes to ``shard-NNN.a.json``, half to ``shard-NNN.b.json``;
        the original ``shard-NNN.json`` is removed and the index file is
        updated to track the rebalance.
        """
        path = self.shard_path(shard_id)
        payloads = self._load_shard(shard_id)
        if len(payloads) <= 1:
            return path, path  # nothing to split
        mid = len(payloads) // 2
        a_path = self.shards_dir / f"shard-{shard_id:03d}.a.json"
        b_path = self.shards_dir / f"shard-{shard_id:03d}.b.json"
        a_path.write_text(json.dumps(payloads[:mid], default=str), encoding="utf-8")
        b_path.write_text(json.dumps(payloads[mid:], default=str), encoding="utf-8")
        path.unlink(missing_ok=True)
        self._record_split(shard_id, a_path, b_path, parts=(len(payloads[:mid]), len(payloads[mid:])))
        return a_path, b_path

    def _record_split(
        self,
        shard_id: int,
        a_path: Path,
        b_path: Path,
        *,
        parts: tuple[int, int],
    ) -> None:
        """Append a split record to ``storage_index.json`` (audit trail)."""
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            data = {"splits": []}
        data.setdefault("splits", []).append(
            {
                "shard_id": shard_id,
                "a": str(a_path.relative_to(self.root)),
                "b": str(b_path.relative_to(self.root)),
                "a_count": parts[0],
                "b_count": parts[1],
            }
        )
        self.index_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # ── reporting ──────────────────────────────────────────────

    def stats(self) -> dict:
        sizes = []
        for path in self.shards_dir.glob("shard-*.json"):
            sizes.append(os.path.getsize(path))
        if not sizes:
            return {"shard_count": 0, "max_bytes": 0, "single_file_compliance": 1.0}
        compliant = sum(1 for s in sizes if s <= SHARD_BUDGET)
        return {
            "shard_count": len(sizes),
            "max_bytes": max(sizes),
            "mean_bytes": sum(sizes) / len(sizes),
            "single_file_compliance": compliant / len(sizes),
        }
