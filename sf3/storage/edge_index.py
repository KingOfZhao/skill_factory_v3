"""Sprint 10.2 — SQLite-backed persistence for `NetworkEdge`.

Until this sprint the ARE pipeline kept the edge store in a module-level
``dict`` (``sf3.caf.weighted_filter._EDGE_STORE``) that died with the Python
process. ``sf3 are run`` from one shell could not see the
``attention_residual_weight`` writes from ``sf3 skill reflect`` in
another. The Sprint 9 step-3 smoke worked only because everything
stayed in-process.

This module ships a thin ``EdgeIndex`` wrapper over a ``network_edges``
table. The schema mirrors :class:`sf3.schema.network_edge.NetworkEdge`
1:1 with one extra index on ``kind`` so ``doctor --edges`` (Sprint 10.3)
and any future per-kind queries don't have to full-table scan.

Conventions
-----------

* Default DB path: ``~/.skill_factory/edges.sqlite``. Kept in a sibling
  file rather than the SkillNode index so that a) wiping the edge cache
  doesn't risk SkillNode corruption, and b) the file size doesn't bloat
  the SkillNode-shaped backups we already take per sprint.

* `(source_id, target_id, kind)` is the natural unique key, matching
  the in-memory ``_EDGE_STORE`` dict's ``(source_id, target_id)`` key
  with `kind` reserving room for future multi-kind edges between the
  same pair of nodes.

* On every upsert we set ``updated_at`` to the supplied edge's
  timestamp (the ARE pipeline bumps it before flushing). On creation
  ``updated_at == created_at`` by virtue of the schema's model
  validator.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from sf3.schema.network_edge import EdgeKind, NetworkEdge

DEFAULT_EDGES_PATH = "~/.skill_factory/edges.sqlite"


def _resolve_default_path() -> str:
    """Return the SQLite path EdgeIndex() defaults to.

    Reads ``SF3_EDGES_PATH`` first so the test conftest's session-scoped
    redirect actually wires through every caller — including lifecycle's
    ``EdgeIndex().list_by_kind("depends_on")``. Falls back to the public
    default when the env var is unset / blank.
    """
    env = os.environ.get("SF3_EDGES_PATH", "").strip()
    return env or DEFAULT_EDGES_PATH

# ---------------------------------------------------------------------------
# DDL — re-runnable
# ---------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS network_edges (
    edge_id                    TEXT PRIMARY KEY,
    source_id                  TEXT NOT NULL,
    target_id                  TEXT NOT NULL,
    kind                       TEXT NOT NULL,
    weight                     REAL NOT NULL,
    attention_residual_weight  REAL NOT NULL,
    created_at                 TEXT NOT NULL,
    updated_at                 TEXT NOT NULL,
    UNIQUE (source_id, target_id, kind)
);

-- Sprint 10.2: per-kind queries are the hot path for the upcoming
-- doctor --edges visualisation and any per-edge-type analytics.
CREATE INDEX IF NOT EXISTS idx_network_edges_kind ON network_edges(kind);

-- Useful for "all edges out of node X" / "all edges into node X" lookups.
CREATE INDEX IF NOT EXISTS idx_network_edges_source ON network_edges(source_id);
CREATE INDEX IF NOT EXISTS idx_network_edges_target ON network_edges(target_id);
"""


class EdgeIndex:
    """Thin SQLite wrapper for NetworkEdge persistence.

    The class is intentionally minimal — just enough to back the ARE
    pipeline's read-through cache. Heavier query patterns (joins with
    SkillNode, aggregate ARW reports) should grow as separate modules
    rather than balloon this one.
    """

    def __init__(self, path: Path | str | None = None) -> None:
        # Sprint 11.1: when no explicit path is given, fall back to
        # ``SF3_EDGES_PATH`` (env), then to the public default. This
        # lets the conftest's session-scoped redirect actually wire
        # through every caller, including lifecycle's
        # ``EdgeIndex().list_by_kind("depends_on")`` in topo mode.
        if path is None:
            path = _resolve_default_path()
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(DDL)
            conn.commit()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    # ── upsert + read ──────────────────────────────────────────

    def upsert(self, edge: NetworkEdge) -> None:
        """Insert or replace an edge, preserving created_at on update.

        ``updated_at`` is taken verbatim from ``edge.updated_at`` so the
        caller (typically ``_upsert_edge`` in :mod:`sf3.caf.weighted_filter`) controls
        whether the timestamp moves. SQLite ON CONFLICT keeps the
        original ``created_at`` row to make "when was this edge first
        seen?" answerable later.
        """
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO network_edges
                  (edge_id, source_id, target_id, kind, weight,
                   attention_residual_weight, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(edge_id) DO UPDATE SET
                  source_id=excluded.source_id,
                  target_id=excluded.target_id,
                  kind=excluded.kind,
                  weight=excluded.weight,
                  attention_residual_weight=excluded.attention_residual_weight,
                  updated_at=excluded.updated_at
                """,
                (
                    edge.edge_id,
                    edge.source_id,
                    edge.target_id,
                    edge.kind,
                    edge.weight,
                    edge.attention_residual_weight,
                    edge.created_at.isoformat(),
                    edge.updated_at.isoformat(),
                ),
            )
            conn.commit()

    def get(
        self, source_id: str, target_id: str, kind: EdgeKind
    ) -> NetworkEdge | None:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT * FROM network_edges
                WHERE source_id = ? AND target_id = ? AND kind = ?
                """,
                (source_id, target_id, kind),
            ).fetchone()
        return _row_to_edge(row) if row else None

    def get_by_id(self, edge_id: str) -> NetworkEdge | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM network_edges WHERE edge_id = ?", (edge_id,)
            ).fetchone()
        return _row_to_edge(row) if row else None

    def list_all(self) -> list[NetworkEdge]:
        """Return every persisted edge (used by ARE for read-through warm-up)."""
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM network_edges").fetchall()
        return [_row_to_edge(r) for r in rows]

    def list_by_kind(self, kind: EdgeKind) -> list[NetworkEdge]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM network_edges WHERE kind = ?", (kind,)
            ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def count(self) -> int:
        with self._conn() as conn:
            (n,) = conn.execute("SELECT COUNT(*) FROM network_edges").fetchone()
        return int(n)

    def clear(self) -> None:
        """Wipe the table — used by tests and `sf3 doctor --reset-edges`."""
        with self._conn() as conn:
            conn.execute("DELETE FROM network_edges")
            conn.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _row_to_edge(row: sqlite3.Row) -> NetworkEdge:
    return NetworkEdge(
        edge_id=row["edge_id"],
        source_id=row["source_id"],
        target_id=row["target_id"],
        kind=row["kind"],
        weight=row["weight"],
        attention_residual_weight=row["attention_residual_weight"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )
