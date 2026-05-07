"""Sprint 7 — dynamic shard rebalance + legacy migration."""

from __future__ import annotations

import json
import os
from pathlib import Path

from sf3.schema import SkillNode
from sf3.storage.shard_manager import ShardManager
from tests.fixtures.mini_skill_nodes import minimal_p0


def _force_shard(sm: ShardManager, shard_id: int, payloads: list[dict]) -> Path:
    """Write payloads directly into a shard file (bypass routing for tests)."""
    path = sm.shard_path(shard_id)
    path.write_text(json.dumps(payloads, default=str), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Dynamic rebalance (plan §6.5.5)
# ---------------------------------------------------------------------------


def test_split_shard_creates_a_b_files(tmp_path: Path) -> None:
    sm = ShardManager(tmp_path)
    payloads: list[dict] = []
    for i in range(20):
        p = minimal_p0()
        p["id"] = f"SK-PAYLOAD-{i:04d}"
        payloads.append(json.loads(SkillNode(**p).model_dump_json()))
    _force_shard(sm, 7, payloads)
    a, b = sm._split_shard(7)  # noqa: SLF001
    assert a.exists() and b.exists()
    assert a.name == "shard-007.a.json" and b.name == "shard-007.b.json"
    assert not sm.shard_path(7).exists()
    # Both halves carry roughly half the payload each.
    a_payloads = json.loads(a.read_text(encoding="utf-8"))
    b_payloads = json.loads(b.read_text(encoding="utf-8"))
    assert 9 <= len(a_payloads) <= 11 and 9 <= len(b_payloads) <= 11


def test_storage_index_records_split(tmp_path: Path) -> None:
    sm = ShardManager(tmp_path)
    payloads: list[dict] = []
    for i in range(5):
        p = minimal_p0()
        p["id"] = f"SK-IDX-{i}"
        payloads.append(json.loads(SkillNode(**p).model_dump_json()))
    _force_shard(sm, 3, payloads)
    sm._split_shard(3)  # noqa: SLF001
    idx = json.loads(sm.index_path.read_text(encoding="utf-8"))
    assert idx["splits"][0]["shard_id"] == 3
    assert idx["splits"][0]["a_count"] + idx["splits"][0]["b_count"] == 5


def test_maybe_rebalance_only_fires_above_threshold(tmp_path: Path) -> None:
    """Tiny shard ⇒ no split."""
    sm = ShardManager(tmp_path)
    payloads = [json.loads(SkillNode(**minimal_p0()).model_dump_json())]
    _force_shard(sm, 1, payloads)
    pre_size = os.path.getsize(sm.shard_path(1))
    sm._maybe_rebalance(1)  # noqa: SLF001
    assert os.path.getsize(sm.shard_path(1)) == pre_size


def test_stats_compliance_after_writes(tmp_path: Path) -> None:
    sm = ShardManager(tmp_path)
    for i in range(10):
        p = minimal_p0()
        p["id"] = f"SK-S{i:03d}"
        sm.write(SkillNode(**p))
    stats = sm.stats()
    assert stats["shard_count"] >= 1
    # Every shard < 1MB → 100 % compliant.
    assert stats["single_file_compliance"] == 1.0


# ---------------------------------------------------------------------------
# migrate_legacy_nodes — integration smoke
# ---------------------------------------------------------------------------


def test_migrate_legacy_nodes_dry_run(tmp_path: Path, monkeypatch) -> None:
    """Place a couple of legacy JSON files and run migrate in --dry-run mode."""
    legacy = tmp_path / "legacy_nodes"
    legacy.mkdir()
    (legacy / "node1.json").write_text(
        json.dumps(
            {
                "id": "legacy-1",
                "content": "old skill 1",
                "tags": ["v2"],
            }
        )
    )
    (legacy / "node2.json").write_text(
        json.dumps({"id": "legacy-2", "title": "old skill 2"})
    )

    # Force a clean SF3_LOCAL_ROOT so the test doesn't pollute ~/.skill_factory.
    monkeypatch.setenv("SF3_LOCAL_ROOT", str(tmp_path / "sf3_root"))

    from scripts.migrate_legacy_nodes import main as migrate_main

    rc = migrate_main_wrapper(["--legacy-dir", str(legacy), "--dry-run"])
    assert rc == 0


def migrate_main_wrapper(argv: list[str]) -> int:
    """Run the migrate script's main() with a custom argv."""
    import sys

    saved = sys.argv[:]
    try:
        sys.argv = ["migrate"] + argv
        from scripts.migrate_legacy_nodes import main as m

        return m()
    finally:
        sys.argv = saved
