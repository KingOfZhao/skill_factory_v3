"""Sprint 2 — storage layer (LocalFS, NASRouter 3-tier, SQLiteIndex, Shards)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from sf3.schema import SkillNode
from sf3.storage import (
    LocalFSBackend,
    NASRouter,
    ShardManager,
    SQLiteIndex,
)
from sf3.storage.nas_fnos import FnosBackend
from sf3.storage.nas_smb import SMBBackend
from tests.fixtures.mini_skill_nodes import minimal_p0, with_collisions

# ---------------------------------------------------------------------------
# LocalFS backend
# ---------------------------------------------------------------------------


def test_local_round_trip(tmp_path: Path) -> None:
    fs = LocalFSBackend(tmp_path)
    fs.write("a/b/c.bin", b"hello")
    assert fs.exists("a/b/c.bin")
    assert fs.read("a/b/c.bin") == b"hello"
    assert "a/b/c.bin" in list(fs.list())
    fs.delete("a/b/c.bin")
    assert not fs.exists("a/b/c.bin")


def test_local_blocks_path_escape(tmp_path: Path) -> None:
    fs = LocalFSBackend(tmp_path)
    with pytest.raises(ValueError):
        fs.write("../../../etc/passwd", b"x")


def test_local_health(tmp_path: Path) -> None:
    fs = LocalFSBackend(tmp_path)
    assert fs.health_check() is True
    rep = fs.report()
    assert rep.backend == "local" and rep.healthy is True


# ---------------------------------------------------------------------------
# NASRouter 3-tier degradation (plan §7.1.1)
# ---------------------------------------------------------------------------


def test_router_writes_to_primary_when_healthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SF3_NAS_FNOS_MOCK", "1")
    monkeypatch.setenv("SF3_NAS_SMB_MOCK", "1")
    router = NASRouter(
        primary=FnosBackend(),
        fallback=SMBBackend(),
        local_buffer=tmp_path / "buf",
    )
    tier = router.write("k.json", b"v")
    assert tier == "fnos"
    assert router.read("k.json") == b"v"


def test_router_falls_back_to_smb_when_fnos_unhealthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SF3_NAS_FNOS_MOCK", "1")
    monkeypatch.setenv("SF3_NAS_SMB_MOCK", "1")
    router = NASRouter(
        primary=FnosBackend(),
        fallback=SMBBackend(),
        local_buffer=tmp_path / "buf",
    )
    # Force primary unhealthy (use monotonic now so the TTL doesn't expire)
    now = time.monotonic()
    router._health_cache["fnos"] = (False, now)  # noqa: SLF001
    tier = router.write("k.json", b"v")
    assert tier == "smb"


def test_router_writes_to_buffer_when_both_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SF3_NAS_FNOS_MOCK", "1")
    monkeypatch.setenv("SF3_NAS_SMB_MOCK", "1")
    router = NASRouter(
        primary=FnosBackend(),
        fallback=SMBBackend(),
        local_buffer=tmp_path / "buf",
    )
    # Force both unhealthy (monotonic-now stamps so TTL holds)
    now = time.monotonic()
    router._health_cache["fnos"] = (False, now)  # noqa: SLF001
    router._health_cache["smb"] = (False, now)  # noqa: SLF001
    tier = router.write("k.json", b"v")
    assert tier == "local"
    assert (tmp_path / "buf" / "k.json").exists()


def test_router_replay_buffer_when_primary_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SF3_NAS_FNOS_MOCK", "1")
    monkeypatch.setenv("SF3_NAS_SMB_MOCK", "1")
    router = NASRouter(
        primary=FnosBackend(),
        fallback=SMBBackend(),
        local_buffer=tmp_path / "buf",
    )
    # Stage buffered writes (both primary + fallback marked unhealthy)
    now = time.monotonic()
    router._health_cache["fnos"] = (False, now)  # noqa: SLF001
    router._health_cache["smb"] = (False, now)  # noqa: SLF001
    router.write("a.json", b"x")
    router.write("b.json", b"y")
    # Now restore primary and replay
    router.invalidate_health_cache()
    replayed = router.replay_buffer()
    assert replayed == 2


# ---------------------------------------------------------------------------
# SQLiteIndex + FTS5
# ---------------------------------------------------------------------------


def test_sqlite_index_upsert_and_search(tmp_path: Path) -> None:
    idx = SQLiteIndex(tmp_path / "idx.sqlite")
    payload = minimal_p0()
    payload["content"] = "Quantum-flavoured attention residual planner"
    payload["tags"] = ["sprint-test", "attention"]
    node = SkillNode(**payload)
    idx.upsert(node)
    assert idx.count() == 1
    assert node.id in idx.search("attention")
    fetched = idx.get(node.id)
    assert fetched is not None and fetched.id == node.id


def test_sqlite_index_searches_trigger_keywords(tmp_path: Path) -> None:
    """trigger_keywords are the primary recall signal an agent uses to pick a
    skill, so they must be indexed by the FTS5 layer alongside content / tags.

    Regression for the bug surfaced by the figma-to-flutter v3 register
    pipeline (2026-05-07): a search for an exact trigger keyword like
    ``"sms-login-dialog"`` returned 0 hits even when an indexed skill
    declared that exact trigger keyword.
    """
    idx = SQLiteIndex(tmp_path / "idx.sqlite")
    payload = minimal_p0()
    payload["content"] = "Pixel-perfect Figma popup recipe."
    payload["tags"] = ["codegen"]
    payload["trigger_keywords"] = [
        "sms-login-dialog",
        "alpha-hex-color",
        "focus-border",
    ]
    node = SkillNode(**payload)
    idx.upsert(node)

    # FTS5's default tokenizer splits on `-`, so the user can search for any
    # of the three sub-tokens of a kebab-case trigger keyword.
    for tok in ("sms", "alpha", "focus", "border"):
        assert node.id in idx.search(tok), (
            f"trigger keyword token {tok!r} should match the indexed skill"
        )


def test_sqlite_index_waste_storage(tmp_path: Path) -> None:
    idx = SQLiteIndex(tmp_path / "idx.sqlite")
    idx.upsert_waste(
        waste_id="WASTE-XX",
        origin_skill_id="SK-Q",
        failure_reason="missing P0",
        status="pending_rvf",
        payload={"id": "SK-Q"},
        created_at_iso="2026-05-07T00:00:00",
    )
    assert idx.waste_count() == 1


# ---------------------------------------------------------------------------
# ShardManager
# ---------------------------------------------------------------------------


def test_shard_manager_routes_consistent(tmp_path: Path) -> None:
    ShardManager(tmp_path)  # construct to ensure no side-effects on shard_id_for
    sid_a = ShardManager.shard_id_for("SK-X")
    sid_b = ShardManager.shard_id_for("SK-X")
    assert sid_a == sid_b


def test_shard_manager_round_trip(tmp_path: Path) -> None:
    sm = ShardManager(tmp_path)
    payload = with_collisions()
    node = SkillNode(**payload)
    sm.write(node)
    fetched = sm.read(node.id)
    assert fetched is not None and fetched.id == node.id


def test_shard_manager_stats_reports_compliance(tmp_path: Path) -> None:
    sm = ShardManager(tmp_path)
    for i in range(5):
        p = minimal_p0()
        p["id"] = f"SK-S{i:04d}"
        sm.write(SkillNode(**p))
    stats = sm.stats()
    assert stats["shard_count"] >= 1
    assert 0.0 <= stats["single_file_compliance"] <= 1.0
