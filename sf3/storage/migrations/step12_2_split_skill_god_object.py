"""Step 12.2 — split the SkillNode "god row" into 3 physical tables.

Before: every SkillNode lived as one row in ``skill_nodes`` with a JSON
``payload_json`` blob holding the full Pydantic model.

After: the same SkillNode is sharded across 3 tables connected by
``skill_id``:

* ``skills``            — core content + verification (P0). Keeps
                          ``payload_json`` as the canonical roundtrip
                          source so the read-side stays
                          backward-compatible.
* ``skill_metadata``    — runtime state (signal / decay / lock / time
                          stamps). FK ``skill_id`` references
                          ``skills.skill_id`` ``ON DELETE CASCADE``.
* ``skill_graph_data``  — graph relations + history
                          (rvf_fragments / audit_evidence). Same FK +
                          cascade rule.

Plus two new search-first columns surfaced on ``skills``:

* ``status``  ∈ {active, draft, quarantined} — orthogonal to
  ``forgetting_state``; legacy rows migrate as ``active``.
* ``domain``  — extracted from ``tags['domain:*']`` (prefix stripped).
  e.g. tag ``domain:meta/self`` → domain ``meta/self``.

And one derived column on ``skill_metadata``:

* ``lock_tags`` — JSON list of tags with the ``lock:`` prefix
  preserved, so ARE / lifecycle can keep filtering by lock without
  re-parsing the full tag list.

Idempotency
-----------

This script is **safe to rerun**. Specifically:

* Backup is only made once per run, with a timestamped filename. If
  the timestamped name already exists (sub-second rerun in the same
  process), the backup step short-circuits.
* DDL uses ``CREATE TABLE IF NOT EXISTS`` and ``CREATE INDEX IF NOT
  EXISTS``.
* Backfill uses ``INSERT OR REPLACE`` keyed on ``skill_id``, so a
  second run produces an identical end state.
* The sentinel row in ``_migrations`` uses
  ``INSERT OR REPLACE`` keyed on the migration name — the
  ``applied_at`` timestamp is updated on each run, but no duplicates
  are produced.

Cascade
-------

``skill_metadata`` and ``skill_graph_data`` declare
``REFERENCES skills(skill_id) ON DELETE CASCADE``. ``PRAGMA
foreign_keys = ON`` is set on every connection opened via the new
:class:`~sf3.storage.sqlite_index.SQLiteIndex`. Deleting a row in
``skills`` cleans both child tables automatically.

Acceptance
----------

After the migration, ``sf3 skill reflect --all --order topo_asc``
must produce the same node-by-node trace as before, and the ARE
``edges.sqlite`` store must remain readable. See
``analysis_runs/step12_2_close_log.md`` for the verified run.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MIGRATION_NAME = "step12_2_split_skill_god_object"
"""Sentinel key in the ``_migrations`` table."""

DOMAIN_TAG_PREFIX = "domain:"
LOCK_TAG_PREFIX = "lock:"

# DDL — every statement is idempotent (IF NOT EXISTS).
DDL_NEW_TABLES = """
CREATE TABLE IF NOT EXISTS _migrations (
    name        TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skills (
    skill_id            TEXT PRIMARY KEY,
    schema_version      TEXT NOT NULL,
    content             TEXT NOT NULL,
    validation_score    REAL NOT NULL,
    status              TEXT NOT NULL,        -- active / draft / quarantined
    domain              TEXT,                  -- nullable
    synthesis_method    TEXT NOT NULL,
    source_data_type    TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    payload_json        TEXT NOT NULL          -- full SkillNode JSON (canonical)
);

CREATE INDEX IF NOT EXISTS idx_skills_status ON skills(status);
CREATE INDEX IF NOT EXISTS idx_skills_domain ON skills(domain);
CREATE INDEX IF NOT EXISTS idx_skills_method ON skills(synthesis_method);
CREATE INDEX IF NOT EXISTS idx_skills_score  ON skills(validation_score);

CREATE TABLE IF NOT EXISTS skill_metadata (
    skill_id                  TEXT PRIMARY KEY
        REFERENCES skills(skill_id) ON DELETE CASCADE,
    signal_weight             REAL NOT NULL,
    emergence_potential       REAL NOT NULL,
    domain_centrality         REAL NOT NULL,
    forgetting_state          TEXT NOT NULL,
    time_decay_tau            INTEGER NOT NULL,
    recall_cycle              INTEGER NOT NULL,
    boost_factor              REAL NOT NULL,
    layer_rank_ratio          REAL NOT NULL,
    last_signal_reinforcement TEXT,            -- ISO timestamp or NULL
    auto_expire_at            TEXT,            -- ISO timestamp or NULL
    lock_tags                 TEXT NOT NULL,   -- JSON list
    created_at                TEXT NOT NULL,
    updated_at                TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_skill_metadata_signal
    ON skill_metadata(signal_weight);
CREATE INDEX IF NOT EXISTS idx_skill_metadata_forgetting
    ON skill_metadata(forgetting_state);

CREATE TABLE IF NOT EXISTS skill_graph_data (
    skill_id              TEXT PRIMARY KEY
        REFERENCES skills(skill_id) ON DELETE CASCADE,
    rvf_fragments_json    TEXT NOT NULL,       -- JSON list (may be [])
    audit_evidence_json   TEXT NOT NULL        -- JSON list (may be [])
);
"""


# ---------------------------------------------------------------------------
# Report dataclass
# ---------------------------------------------------------------------------


@dataclass
class MigrationReport:
    """What ``migrate(...)`` did.

    Returned by :func:`migrate` so the CLI / tests can assert
    invariants without re-querying SQLite.
    """

    index_path: Path
    edges_path: Path
    backup_index: Path | None
    backup_edges: Path | None
    timestamp: str
    rows_migrated: int
    is_idempotent_rerun: bool
    """True if the migration sentinel was already present before this run."""

    domains_extracted: dict[str, int] = field(default_factory=dict)
    """Histogram of ``domain`` values produced from ``tags['domain:*']``."""

    lock_tags_extracted: int = 0
    """Total count of ``lock:*`` tags moved into ``skill_metadata.lock_tags``."""

    def as_dict(self) -> dict:
        return {
            "index_path": str(self.index_path),
            "edges_path": str(self.edges_path),
            "backup_index": str(self.backup_index) if self.backup_index else None,
            "backup_edges": str(self.backup_edges) if self.backup_edges else None,
            "timestamp": self.timestamp,
            "rows_migrated": self.rows_migrated,
            "is_idempotent_rerun": self.is_idempotent_rerun,
            "domains_extracted": dict(self.domains_extracted),
            "lock_tags_extracted": self.lock_tags_extracted,
        }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def migrate(
    *,
    index_path: Path,
    edges_path: Path,
    dry_run: bool = False,
    now: datetime | None = None,
) -> MigrationReport:
    """Run the step-12.2 migration on the given SQLite files.

    Parameters
    ----------
    index_path:
        Path to ``index.sqlite``. Must exist (this is a migration of
        existing data, not a bootstrap).
    edges_path:
        Path to ``edges.sqlite``. Backup-only — schema is untouched.
    dry_run:
        If True, run every read-only step and report what would
        happen, but make no writes (no backup, no DDL, no rows).
    now:
        Override "current time" for deterministic tests.

    Returns
    -------
    MigrationReport
        Counts + paths so the caller can verify and surface to the user.

    Raises
    ------
    FileNotFoundError
        If ``index_path`` doesn't exist.
    sqlite3.OperationalError
        If the ``skill_nodes`` table is missing — this migration
        assumes a Sprint-1+ index file.
    """
    index_path = Path(index_path).expanduser().resolve()
    edges_path = Path(edges_path).expanduser().resolve()
    now = now or datetime.now(UTC)
    timestamp = _iso_filename_safe(now)

    if not index_path.exists():
        raise FileNotFoundError(f"index.sqlite not found at {index_path}")

    # ── 1. Backup phase ─────────────────────────────────────────────
    if dry_run:
        backup_index = backup_edges = None
    else:
        backup_index = _make_backup(
            source=index_path,
            suffix=f".pre12_2_{timestamp}.bak",
        )
        backup_edges = (
            _make_backup(
                source=edges_path,
                suffix=f".pre12_2_{timestamp}.bak",
            )
            if edges_path.exists()
            else None
        )

    # ── 2. Probe sentinel: was this migration already applied? ─────
    is_rerun = _sentinel_present(index_path)

    # ── 3. Schema + backfill phase ─────────────────────────────────
    domains_extracted: dict[str, int] = {}
    lock_tags_extracted = 0
    rows_migrated = 0

    if dry_run:
        # Read-only probe so the caller can preview the work.
        rows_migrated, domains_extracted, lock_tags_extracted = _probe_legacy_rows(
            index_path
        )
    else:
        with _open(index_path) as conn:
            conn.executescript(DDL_NEW_TABLES)
            conn.commit()

            for row in _iter_legacy_rows(conn):
                rows_migrated += 1
                payload = row["payload"]
                cleaned, domain, lock_tags = _split_tags(
                    list(payload.get("tags", []) or [])
                )
                if domain is not None:
                    domains_extracted[domain] = domains_extracted.get(domain, 0) + 1
                lock_tags_extracted += len(lock_tags)

                # Make the splitting visible inside the JSON payload
                # too, so a `SkillNode(**json.loads(payload_json))`
                # roundtrip yields a node with the new fields populated.
                payload["status"] = payload.get("status", "active")
                payload["domain"] = domain
                payload["tags"] = cleaned

                _upsert_skills_row(conn, payload, now=now)
                _upsert_skill_metadata(conn, payload, lock_tags=lock_tags, now=now)
                _upsert_skill_graph_data(conn, payload)

            # ── 4. Sentinel write (idempotent INSERT OR REPLACE) ────
            conn.execute(
                "INSERT OR REPLACE INTO _migrations (name, applied_at) VALUES (?, ?)",
                (MIGRATION_NAME, now.isoformat()),
            )
            conn.commit()

    return MigrationReport(
        index_path=index_path,
        edges_path=edges_path,
        backup_index=backup_index,
        backup_edges=backup_edges,
        timestamp=timestamp,
        rows_migrated=rows_migrated,
        is_idempotent_rerun=is_rerun,
        domains_extracted=domains_extracted,
        lock_tags_extracted=lock_tags_extracted,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _iso_filename_safe(dt: datetime) -> str:
    """Return a sortable, filesystem-safe timestamp.

    SQLite paths must avoid ``:`` on some filesystems, and the user
    asked for ``index.sqlite.pre12_2_<ISO>.bak`` so we use
    ``%Y-%m-%dT%H-%M-%SZ`` (UTC, dashes instead of colons).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")


def _make_backup(*, source: Path, suffix: str) -> Path:
    """Copy ``source`` to ``source + suffix``. Idempotent: if the
    target already exists this is a no-op so reruns are safe."""
    target = source.with_name(source.name + suffix)
    if not target.exists():
        shutil.copyfile(source, target)
    return target


def _open(path: Path) -> sqlite3.Connection:
    """Open the SQLite file with FK enforcement on."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _sentinel_present(index_path: Path) -> bool:
    """Return True if a prior run of this migration left a sentinel row."""
    with _open(index_path) as conn:
        # The _migrations table itself may not exist yet on a virgin file.
        row = conn.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type='table' AND name='_migrations'
            """
        ).fetchone()
        if row is None:
            return False
        sentinel = conn.execute(
            "SELECT 1 FROM _migrations WHERE name = ?", (MIGRATION_NAME,)
        ).fetchone()
        return sentinel is not None


def _iter_legacy_rows(conn: sqlite3.Connection) -> Iterable[dict]:
    """Yield ``{"id": ..., "payload": dict}`` for every legacy row."""
    rows = conn.execute(
        "SELECT id, payload_json FROM skill_nodes ORDER BY id"
    ).fetchall()
    for r in rows:
        try:
            payload = json.loads(r["payload_json"])
        except json.JSONDecodeError as exc:
            raise sqlite3.OperationalError(
                f"corrupt payload_json on skill_nodes.id={r['id']}: {exc}"
            ) from exc
        # Safety net — every legacy row must have its own id field.
        payload.setdefault("id", r["id"])
        yield {"id": r["id"], "payload": payload}


def _probe_legacy_rows(
    index_path: Path,
) -> tuple[int, dict[str, int], int]:
    """Read-only counterpart used by ``--dry-run``."""
    rows_migrated = 0
    domains: dict[str, int] = {}
    lock_count = 0
    with _open(index_path) as conn:
        for row in _iter_legacy_rows(conn):
            rows_migrated += 1
            tags = list(row["payload"].get("tags", []) or [])
            _cleaned, domain, locks = _split_tags(tags)
            if domain is not None:
                domains[domain] = domains.get(domain, 0) + 1
            lock_count += len(locks)
    return rows_migrated, domains, lock_count


def _split_tags(tags: list[str]) -> tuple[list[str], str | None, list[str]]:
    """Split a tag list into ``(cleaned, domain, lock_tags)``.

    * The first ``domain:*`` tag wins; rest are kept on the cleaned
      list so we don't silently drop user data.
    * Every ``lock:*`` tag is moved verbatim (with prefix) into
      ``lock_tags`` and stripped from cleaned.
    * Everything else stays on ``cleaned`` in original order.
    """
    cleaned: list[str] = []
    lock_tags: list[str] = []
    domain: str | None = None
    domain_seen = False
    for tag in tags:
        if not isinstance(tag, str):
            cleaned.append(tag)
            continue
        if tag.startswith(LOCK_TAG_PREFIX):
            lock_tags.append(tag)
            continue
        if tag.startswith(DOMAIN_TAG_PREFIX) and not domain_seen:
            domain = tag[len(DOMAIN_TAG_PREFIX):] or None
            domain_seen = True
            continue
        cleaned.append(tag)
    return cleaned, domain, lock_tags


def _upsert_skills_row(
    conn: sqlite3.Connection, payload: dict, *, now: datetime
) -> None:
    """Idempotent write into ``skills``."""
    conn.execute(
        """
        INSERT INTO skills (
            skill_id, schema_version, content, validation_score,
            status, domain, synthesis_method, source_data_type,
            created_at, updated_at, payload_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(skill_id) DO UPDATE SET
            schema_version = excluded.schema_version,
            content = excluded.content,
            validation_score = excluded.validation_score,
            status = excluded.status,
            domain = excluded.domain,
            synthesis_method = excluded.synthesis_method,
            source_data_type = excluded.source_data_type,
            updated_at = excluded.updated_at,
            payload_json = excluded.payload_json
        """,
        (
            payload["id"],
            payload.get("schema_version", "3.2.0"),
            payload["content"],
            float(payload["validation_score"]),
            payload.get("status", "active"),
            payload.get("domain"),
            payload.get("synthesis_method", "manual"),
            payload.get("source_data_type", "user_instruction"),
            payload.get("created_at") or now.isoformat(),
            now.isoformat(),
            json.dumps(payload, default=str),
        ),
    )


def _upsert_skill_metadata(
    conn: sqlite3.Connection,
    payload: dict,
    *,
    lock_tags: list[str],
    now: datetime,
) -> None:
    """Idempotent write into ``skill_metadata``."""
    conn.execute(
        """
        INSERT INTO skill_metadata (
            skill_id, signal_weight, emergence_potential, domain_centrality,
            forgetting_state, time_decay_tau, recall_cycle, boost_factor,
            layer_rank_ratio, last_signal_reinforcement, auto_expire_at,
            lock_tags, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(skill_id) DO UPDATE SET
            signal_weight = excluded.signal_weight,
            emergence_potential = excluded.emergence_potential,
            domain_centrality = excluded.domain_centrality,
            forgetting_state = excluded.forgetting_state,
            time_decay_tau = excluded.time_decay_tau,
            recall_cycle = excluded.recall_cycle,
            boost_factor = excluded.boost_factor,
            layer_rank_ratio = excluded.layer_rank_ratio,
            last_signal_reinforcement = excluded.last_signal_reinforcement,
            auto_expire_at = excluded.auto_expire_at,
            lock_tags = excluded.lock_tags,
            updated_at = excluded.updated_at
        """,
        (
            payload["id"],
            float(payload.get("signal_weight", 0.0)),
            float(payload.get("emergence_potential", 0.0)),
            float(payload.get("domain_centrality", 0.0)),
            payload.get("forgetting_state", "active"),
            int(payload.get("time_decay_tau", 100)),
            int(payload.get("recall_cycle", 100)),
            float(payload.get("boost_factor", 1.0)),
            float(payload.get("layer_rank_ratio", 0.8)),
            payload.get("last_signal_reinforcement"),
            payload.get("auto_expire_at"),
            json.dumps(lock_tags),
            payload.get("created_at") or now.isoformat(),
            now.isoformat(),
        ),
    )


def _upsert_skill_graph_data(conn: sqlite3.Connection, payload: dict) -> None:
    """Idempotent write into ``skill_graph_data``."""
    rvf = payload.get("rvf_fragments", []) or []
    audit = payload.get("audit_evidence", []) or []
    conn.execute(
        """
        INSERT INTO skill_graph_data (
            skill_id, rvf_fragments_json, audit_evidence_json
        )
        VALUES (?, ?, ?)
        ON CONFLICT(skill_id) DO UPDATE SET
            rvf_fragments_json = excluded.rvf_fragments_json,
            audit_evidence_json = excluded.audit_evidence_json
        """,
        (
            payload["id"],
            json.dumps(rvf, default=str),
            json.dumps(audit, default=str),
        ),
    )
