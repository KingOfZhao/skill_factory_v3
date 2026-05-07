"""Sprint 10.2 — `EdgeIndex` storage tests.

Round-trip, per-kind query, updated_at semantics, and idempotent re-runs.
A separate test file keeps the existing storage suite (`test_storage.py`)
focused on the SkillNode index.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sf3.schema.network_edge import NetworkEdge
from sf3.storage.edge_index import EdgeIndex


def _edge(
    *,
    edge_id: str = "E-TEST0001",
    source_id: str = "SK-A",
    target_id: str = "SK-B",
    kind: str = "depends_on",
    weight: float = 1.0,
    arw: float = 0.5,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
) -> NetworkEdge:
    ca = created_at or datetime(2026, 5, 8, 0, 0, 0)
    return NetworkEdge(
        edge_id=edge_id,
        source_id=source_id,
        target_id=target_id,
        kind=kind,  # type: ignore[arg-type]
        weight=weight,
        attention_residual_weight=arw,
        created_at=ca,
        updated_at=updated_at or ca,
    )


def _index(tmp_path: Path) -> EdgeIndex:
    return EdgeIndex(path=tmp_path / "edges.sqlite")


# ---------------------------------------------------------------------------
# DDL + round-trip
# ---------------------------------------------------------------------------


def test_init_creates_sqlite_file_and_table(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    assert (tmp_path / "edges.sqlite").exists()
    assert idx.count() == 0


def test_round_trip_preserves_every_field(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    e = _edge(edge_id="E-RT01", arw=0.42)
    idx.upsert(e)
    out = idx.get_by_id("E-RT01")
    assert out is not None
    assert out.model_dump() == e.model_dump()


def test_get_by_triple_matches_round_trip(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    e = _edge(edge_id="E-RT02")
    idx.upsert(e)
    out = idx.get(e.source_id, e.target_id, e.kind)
    assert out is not None
    assert out.edge_id == e.edge_id


def test_list_all_returns_every_persisted_edge(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    edges = [
        _edge(edge_id="E-A", source_id="SK-1", target_id="SK-2"),
        _edge(edge_id="E-B", source_id="SK-2", target_id="SK-3"),
        _edge(edge_id="E-C", source_id="SK-3", target_id="SK-1"),
    ]
    for e in edges:
        idx.upsert(e)
    listed = sorted(idx.list_all(), key=lambda x: x.edge_id)
    assert [e.edge_id for e in listed] == ["E-A", "E-B", "E-C"]
    assert idx.count() == 3


# ---------------------------------------------------------------------------
# kind index
# ---------------------------------------------------------------------------


def test_list_by_kind_filters_correctly(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    idx.upsert(_edge(edge_id="E-DEP-1", kind="depends_on"))
    idx.upsert(
        _edge(
            edge_id="E-EXT-1",
            source_id="SK-X",
            target_id="SK-Y",
            kind="extends",
        )
    )
    idx.upsert(
        _edge(
            edge_id="E-EXT-2",
            source_id="SK-Y",
            target_id="SK-Z",
            kind="extends",
        )
    )

    deps = idx.list_by_kind("depends_on")
    assert [e.edge_id for e in deps] == ["E-DEP-1"]

    exts = sorted(idx.list_by_kind("extends"), key=lambda e: e.edge_id)
    assert [e.edge_id for e in exts] == ["E-EXT-1", "E-EXT-2"]


# ---------------------------------------------------------------------------
# updated_at semantics
# ---------------------------------------------------------------------------


def test_fresh_edge_has_updated_at_equal_to_created_at(tmp_path: Path) -> None:
    """Sprint 10.2 schema: NetworkEdge.updated_at defaults to created_at."""
    idx = _index(tmp_path)
    ca = datetime(2026, 5, 8, 12, 34, 56)
    e = _edge(edge_id="E-FRESH", created_at=ca, updated_at=ca)
    idx.upsert(e)
    out = idx.get_by_id("E-FRESH")
    assert out is not None
    assert out.created_at == ca
    assert out.updated_at == ca


def test_upsert_with_newer_updated_at_overrides(tmp_path: Path) -> None:
    """Same edge_id, newer updated_at → row reflects the newer timestamp.

    created_at is preserved (the edge's first-seen moment), updated_at
    is bumped (the last time ARE touched it).
    """
    idx = _index(tmp_path)
    ca = datetime(2026, 5, 8, 0, 0, 0)
    e1 = _edge(edge_id="E-BUMP", created_at=ca, updated_at=ca, arw=0.5)
    idx.upsert(e1)

    later = ca + timedelta(seconds=30)
    e2 = NetworkEdge(
        edge_id="E-BUMP",
        source_id=e1.source_id,
        target_id=e1.target_id,
        kind=e1.kind,
        weight=e1.weight,
        attention_residual_weight=0.7,  # mutated
        created_at=ca,  # unchanged
        updated_at=later,  # bumped
    )
    idx.upsert(e2)

    out = idx.get_by_id("E-BUMP")
    assert out is not None
    assert out.attention_residual_weight == pytest.approx(0.7)
    assert out.created_at == ca
    assert out.updated_at == later


def test_upsert_is_idempotent_on_identical_payload(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    e = _edge(edge_id="E-IDEM")
    idx.upsert(e)
    idx.upsert(e)
    idx.upsert(e)
    assert idx.count() == 1
    out = idx.get_by_id("E-IDEM")
    assert out is not None
    assert out.model_dump() == e.model_dump()


# ---------------------------------------------------------------------------
# clear()
# ---------------------------------------------------------------------------


def test_clear_wipes_table(tmp_path: Path) -> None:
    idx = _index(tmp_path)
    for i in range(3):
        idx.upsert(
            _edge(
                edge_id=f"E-CLR-{i}",
                source_id=f"SK-{i}",
                target_id=f"SK-{i + 1}",
            )
        )
    assert idx.count() == 3
    idx.clear()
    assert idx.count() == 0
    assert idx.list_all() == []
