"""Step 12.2 — split SkillNode god row tests.

The acceptance contract from the user is:

1. Backup file is created with ``pre12_2_<ISO>.bak`` suffix before any
   write to the live SQLite file.
2. The migration is **idempotent**: running it twice produces the same
   end-state, no duplicate rows.
3. ``ON DELETE CASCADE`` on ``skill_metadata`` and ``skill_graph_data``
   removes child rows when the parent ``skills`` row is deleted.
4. After migration, ``SQLiteIndex.get(skill_id)`` returns the same
   :class:`~sf3.schema.SkillNode` it returned before, byte-for-byte.
5. ``edges.sqlite`` is untouched — ARE edge read/write keeps working.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sf3.schema import NetworkEdge, SkillNode
from sf3.storage.edge_index import EdgeIndex
from sf3.storage.migrations import step12_2_split_skill_god_object as step12_2
from sf3.storage.sqlite_index import SQLiteIndex
from tests.fixtures.mini_skill_nodes import high_quality, minimal_p0, with_collisions

# ---------------------------------------------------------------------------
# Helpers — build a "Sprint-1 era" index.sqlite that only has the legacy
# ``skill_nodes`` table populated, then run migrate(...) on it.
# ---------------------------------------------------------------------------


def _legacy_only_index(tmp_path: Path) -> Path:
    """Build an index.sqlite that mirrors what the system shipped before
    step 12.2 — only the legacy ``skill_nodes`` table is populated, and
    the new ``skills`` / ``skill_metadata`` / ``skill_graph_data`` rows
    don't exist yet.

    We intentionally use SQLiteIndex's ``upsert`` (which dual-writes) and
    then **drop** the new tables, so the file contains only the legacy
    rows. This is a more faithful pre-12.2 starting state than building
    raw INSERTs by hand.
    """
    path = tmp_path / "index.sqlite"
    idx = SQLiteIndex(path)
    for builder in (minimal_p0, high_quality, with_collisions):
        node = SkillNode(**builder())
        idx.upsert(node)

    # Wipe the new tables so the migration has real work to do.
    with sqlite3.connect(path) as conn:
        for tbl in ("skill_graph_data", "skill_metadata", "skills", "_migrations"):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
        conn.commit()
    return path


def _empty_edges_db(tmp_path: Path) -> Path:
    path = tmp_path / "edges.sqlite"
    EdgeIndex(path)  # creates the file + DDL
    return path


def _row_count(path: Path, table: str) -> int:
    with sqlite3.connect(path) as conn:
        (n,) = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return int(n)


# ---------------------------------------------------------------------------
# 1. Backup naming
# ---------------------------------------------------------------------------


def test_backup_file_uses_pre12_2_iso_suffix(tmp_path: Path) -> None:
    """Backup file matches the user-locked naming convention."""
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)

    fixed_now = datetime(2026, 5, 8, 10, 26, 31, tzinfo=UTC)
    report = step12_2.migrate(
        index_path=idx_path,
        edges_path=edg_path,
        now=fixed_now,
    )

    assert report.backup_index is not None
    assert report.backup_index.exists()
    assert report.backup_index.name == "index.sqlite.pre12_2_2026-05-08T10-26-31Z.bak"

    assert report.backup_edges is not None
    assert report.backup_edges.exists()
    assert report.backup_edges.name == "edges.sqlite.pre12_2_2026-05-08T10-26-31Z.bak"

    # Backup must be a true copy (not a hard link) — the file size is a
    # cheap proxy for "this looks like the live file at backup time".
    assert report.backup_index.stat().st_size > 0
    assert report.backup_edges.stat().st_size > 0


def test_backup_skipped_when_target_already_exists(tmp_path: Path) -> None:
    """A second migrate() within the same wall-clock second must not
    overwrite an existing backup; the function short-circuits."""
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)
    fixed_now = datetime(2026, 5, 8, 10, 26, 31, tzinfo=UTC)

    r1 = step12_2.migrate(index_path=idx_path, edges_path=edg_path, now=fixed_now)
    initial_mtime = r1.backup_index.stat().st_mtime

    # mutate the live file so a clobbered backup would be visible
    with sqlite3.connect(idx_path) as conn:
        conn.execute("DELETE FROM skill_nodes")

    r2 = step12_2.migrate(index_path=idx_path, edges_path=edg_path, now=fixed_now)
    assert r2.backup_index == r1.backup_index
    assert r2.backup_index.stat().st_mtime == initial_mtime


# ---------------------------------------------------------------------------
# 2. Idempotency — run twice, identical end state
# ---------------------------------------------------------------------------


def test_migration_is_idempotent_on_rerun(tmp_path: Path) -> None:
    """Running the migration twice produces the same row counts and the
    same row contents in every new table, plus the sentinel sticks."""
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)

    legacy_count = _row_count(idx_path, "skill_nodes")
    assert legacy_count == 3

    r1 = step12_2.migrate(
        index_path=idx_path,
        edges_path=edg_path,
        now=datetime(2026, 5, 8, 10, 26, 31, tzinfo=UTC),
    )
    assert r1.is_idempotent_rerun is False
    assert r1.rows_migrated == 3

    snapshot_after_run1 = _read_all_rows(idx_path)

    # Second run, different timestamp → different backup file but
    # identical row contents in the new tables.
    r2 = step12_2.migrate(
        index_path=idx_path,
        edges_path=edg_path,
        now=datetime(2026, 5, 8, 10, 26, 32, tzinfo=UTC),
    )
    assert r2.is_idempotent_rerun is True
    assert r2.rows_migrated == 3

    snapshot_after_run2 = _read_all_rows(idx_path)

    # Row counts identical
    for table in ("skills", "skill_metadata", "skill_graph_data"):
        assert len(snapshot_after_run1[table]) == len(snapshot_after_run2[table]) == 3

    # Row contents (ignoring the per-run updated_at on skills/skill_metadata)
    # also identical — payload_json is the canonical test:
    p1 = {r["skill_id"]: r["payload_json"] for r in snapshot_after_run1["skills"]}
    p2 = {r["skill_id"]: r["payload_json"] for r in snapshot_after_run2["skills"]}
    assert p1 == p2


def _read_all_rows(path: Path) -> dict[str, list[dict]]:
    """Read the new 3 tables as plain dict lists (column-name keyed)."""
    out: dict[str, list[dict]] = {}
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        for tbl in ("skills", "skill_metadata", "skill_graph_data"):
            rows = conn.execute(
                f"SELECT * FROM {tbl} ORDER BY skill_id"
            ).fetchall()
            out[tbl] = [dict(r) for r in rows]
    return out


# ---------------------------------------------------------------------------
# 3. ON DELETE CASCADE — child tables clean themselves
# ---------------------------------------------------------------------------


def test_delete_skills_row_cascades_to_metadata_and_graph_data(
    tmp_path: Path,
) -> None:
    """Removing a row in ``skills`` automatically removes the matching
    row in ``skill_metadata`` and ``skill_graph_data`` thanks to the
    ON DELETE CASCADE FK + ``PRAGMA foreign_keys = ON``."""
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)
    step12_2.migrate(index_path=idx_path, edges_path=edg_path)

    target = "SK-FIX-COL1"
    assert _row_count(idx_path, "skills") == 3
    assert _row_count(idx_path, "skill_metadata") == 3
    assert _row_count(idx_path, "skill_graph_data") == 3

    with sqlite3.connect(idx_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM skills WHERE skill_id = ?", (target,))
        conn.commit()

    assert _row_count(idx_path, "skills") == 2

    with sqlite3.connect(idx_path) as conn:
        meta = conn.execute(
            "SELECT skill_id FROM skill_metadata WHERE skill_id = ?", (target,)
        ).fetchone()
        graph = conn.execute(
            "SELECT skill_id FROM skill_graph_data WHERE skill_id = ?", (target,)
        ).fetchone()
    assert meta is None, "skill_metadata row was not cascaded"
    assert graph is None, "skill_graph_data row was not cascaded"


# ---------------------------------------------------------------------------
# 4. Roundtrip equivalence — pre vs post migration reads
# ---------------------------------------------------------------------------


def test_post_migration_reads_match_pre_migration(tmp_path: Path) -> None:
    """``SQLiteIndex.get`` must return the same SkillNode after
    migration as it would have on the legacy single-table store.

    We assert this on every field of the model dump so even silent
    serialisation drift would be caught.
    """
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)

    # Pre-migration baseline: read via SQLiteIndex (which today still
    # has the new tables empty, so it falls back to skill_nodes).
    idx_pre = SQLiteIndex(idx_path)
    pre_dumps = {n.id: n.model_dump() for n in idx_pre.list_all()}

    # Migrate
    report = step12_2.migrate(index_path=idx_path, edges_path=edg_path)
    assert report.rows_migrated == 3

    idx_post = SQLiteIndex(idx_path)
    post_dumps = {n.id: n.model_dump() for n in idx_post.list_all()}

    assert pre_dumps.keys() == post_dumps.keys()
    for sid, pre in pre_dumps.items():
        post = post_dumps[sid]
        # The migrator may inject `domain` / `status` if the legacy
        # row lacked them; align defaults so the diff is precise.
        for k, default in (("status", "active"), ("domain", None)):
            pre.setdefault(k, default)
        assert post == pre, f"post-migration dump diverged for {sid}"


# ---------------------------------------------------------------------------
# 5. ARE edge store untouched
# ---------------------------------------------------------------------------


def test_edges_db_unchanged_after_migration(tmp_path: Path) -> None:
    """Migration backs up edges.sqlite but does not modify it."""
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)

    edges = EdgeIndex(edg_path)
    edges.upsert(
        NetworkEdge(
            edge_id="E-TEST-001",
            source_id="SK-FIX-MIN1",
            target_id="SK-FIX-HQ01",
            kind="depends_on",
            weight=0.9,
            attention_residual_weight=0.42,
            created_at=datetime(2026, 5, 7, 12, 0, 0),
            updated_at=datetime(2026, 5, 7, 12, 0, 0),
        )
    )
    pre_count = edges.count()
    pre_arw = edges.get_by_id("E-TEST-001").attention_residual_weight

    step12_2.migrate(index_path=idx_path, edges_path=edg_path)

    edges_post = EdgeIndex(edg_path)
    assert edges_post.count() == pre_count
    assert edges_post.get_by_id("E-TEST-001").attention_residual_weight == pre_arw


# ---------------------------------------------------------------------------
# 6. Domain extraction + lock_tags surfacing
# ---------------------------------------------------------------------------


def test_domain_and_lock_tags_extracted_from_legacy_tags(tmp_path: Path) -> None:
    """A legacy SkillNode whose ``tags`` carries ``domain:foo`` and
    ``lock:approved`` must, post-migration, expose:

    * ``skills.domain = 'foo'``
    * ``skill_metadata.lock_tags = '["lock:approved"]'``
    """
    idx_path = tmp_path / "index.sqlite"
    SQLiteIndex(idx_path)  # bootstrap fresh schema

    p = minimal_p0()
    p["id"] = "SK-DOM-FIX"
    p["tags"] = ["domain:figma_flutter_v3", "lock:approved", "vendor:figma"]
    node = SkillNode(**p)

    # Insert a legacy row by hand — bypass SQLiteIndex's dual-write so
    # `skills` starts empty, exactly like the pre-12.2 production state.
    with sqlite3.connect(idx_path) as conn:
        conn.execute(
            """
            INSERT INTO skill_nodes
              (id, schema_version, content, validation_score, signal_weight,
               emergence_potential, domain_centrality, forgetting_state,
               synthesis_method, source_data_type, created_at, updated_at,
               payload_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                node.id,
                node.schema_version,
                node.content,
                node.validation_score,
                node.signal_weight,
                node.emergence_potential,
                node.domain_centrality,
                node.forgetting_state,
                node.synthesis_method,
                node.source_data_type,
                node.created_at.isoformat(),
                node.updated_at.isoformat(),
                node.model_dump_json(),
            ),
        )
        # Wipe the dual-written rows so `skills` is genuinely empty.
        for tbl in ("skill_graph_data", "skill_metadata", "skills", "_migrations"):
            conn.execute(f"DELETE FROM {tbl}")
        conn.commit()

    edg_path = _empty_edges_db(tmp_path)
    report = step12_2.migrate(index_path=idx_path, edges_path=edg_path)
    assert report.domains_extracted == {"figma_flutter_v3": 1}
    assert report.lock_tags_extracted == 1

    with sqlite3.connect(idx_path) as conn:
        conn.row_factory = sqlite3.Row
        skills_row = conn.execute(
            "SELECT * FROM skills WHERE skill_id = ?", (node.id,)
        ).fetchone()
        meta_row = conn.execute(
            "SELECT * FROM skill_metadata WHERE skill_id = ?", (node.id,)
        ).fetchone()

    assert skills_row["domain"] == "figma_flutter_v3"
    assert skills_row["status"] == "active"
    assert json.loads(meta_row["lock_tags"]) == ["lock:approved"]


def test_split_tags_helper_handles_edge_cases() -> None:
    cleaned, domain, locks = step12_2._split_tags(
        ["domain:meta/self", "lock:read_only", "vendor:figma"]
    )
    assert domain == "meta/self"
    assert locks == ["lock:read_only"]
    assert cleaned == ["vendor:figma"]


def test_split_tags_first_domain_wins_extras_kept(
) -> None:
    cleaned, domain, _ = step12_2._split_tags(
        ["domain:a", "domain:b", "noise"]
    )
    assert domain == "a"
    assert "domain:b" in cleaned, "second domain tag must not be silently dropped"
    assert "noise" in cleaned


def test_split_tags_empty_input() -> None:
    cleaned, domain, locks = step12_2._split_tags([])
    assert cleaned == []
    assert domain is None
    assert locks == []


# ---------------------------------------------------------------------------
# 7. dry-run mode
# ---------------------------------------------------------------------------


def test_dry_run_makes_no_writes(tmp_path: Path) -> None:
    idx_path = _legacy_only_index(tmp_path)
    edg_path = _empty_edges_db(tmp_path)

    pre_skill_nodes = _row_count(idx_path, "skill_nodes")
    pre_listing = sorted(p.name for p in idx_path.parent.iterdir())

    report = step12_2.migrate(
        index_path=idx_path,
        edges_path=edg_path,
        dry_run=True,
    )

    assert report.rows_migrated == pre_skill_nodes
    assert report.backup_index is None
    assert report.backup_edges is None

    # No new files should have appeared.
    post_listing = sorted(p.name for p in idx_path.parent.iterdir())
    assert post_listing == pre_listing


# ---------------------------------------------------------------------------
# 8. Missing-file safety
# ---------------------------------------------------------------------------


def test_migrate_raises_when_index_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        step12_2.migrate(
            index_path=tmp_path / "does-not-exist.sqlite",
            edges_path=tmp_path / "edges.sqlite",
        )


def test_migrate_works_without_edges_file(tmp_path: Path) -> None:
    """If edges.sqlite doesn't exist, only the index backup is taken."""
    idx_path = _legacy_only_index(tmp_path)
    report = step12_2.migrate(
        index_path=idx_path,
        edges_path=tmp_path / "missing-edges.sqlite",
    )
    assert report.backup_edges is None
    assert report.rows_migrated == 3
