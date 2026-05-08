"""SQLite index + FTS5 over SkillNodes (plan §3 / §6 Sprint 4 dep).

Sprint 2 ships the index that the harvester writes to and that ``sf3 status``
+ Sprint 8 metrics read from. FTS5 is used so ``sf3 skill find`` (later
sprint) can do full-text search across `content` + `description`.

Step 12.2 (split skill god object)
----------------------------------

The physical schema now has **three** SkillNode tables wired by
``skill_id`` foreign keys:

* ``skills``           — core content + verification (P0). Keeps
                         ``payload_json`` so legacy code paths that
                         reconstruct via ``SkillNode(**json.loads(...))``
                         keep working with zero churn.
* ``skill_metadata``   — runtime state (P1). FK
                         ``REFERENCES skills(skill_id) ON DELETE CASCADE``.
* ``skill_graph_data`` — graph relations + history. Same FK rule.

The legacy ``skill_nodes`` table is kept as a **shadow** so we have a
rollback path during the 1-week soak. ``upsert`` dual-writes into both.
``get`` / ``list_all`` read from the new ``skills`` table; falls back
to ``skill_nodes`` only when no row exists in the new table
(belt-and-braces so a hypothetical mid-migration crash doesn't blind
the reader).
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sf3.schema import SkillNode

DEFAULT_INDEX_PATH = "~/.skill_factory/index.sqlite"


def _resolve_default_path() -> str:
    """Return the SQLite path SQLiteIndex() defaults to.

    Step 12.2 — mirrors edge_index's late-resolution pattern so the
    test conftest can sandbox SkillNode storage with a single env
    var. Read order: explicit ctor arg > ``SF3_INDEX_PATH`` > default.
    """
    env = os.environ.get("SF3_INDEX_PATH", "").strip()
    return env or DEFAULT_INDEX_PATH

# ---------------------------------------------------------------------------
# DDL — kept short to be re-runnable
# ---------------------------------------------------------------------------

DDL = """
-- Legacy table kept as a shadow for the step-12.2 1-week soak (rollback path).
CREATE TABLE IF NOT EXISTS skill_nodes (
    id                  TEXT PRIMARY KEY,
    schema_version      TEXT NOT NULL,
    content             TEXT NOT NULL,
    validation_score    REAL NOT NULL,
    signal_weight       REAL NOT NULL,
    emergence_potential REAL NOT NULL,
    domain_centrality   REAL NOT NULL,
    forgetting_state    TEXT NOT NULL,
    synthesis_method    TEXT NOT NULL,
    source_data_type    TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    payload_json        TEXT NOT NULL  -- full SkillNode JSON
);

CREATE INDEX IF NOT EXISTS idx_skill_nodes_state ON skill_nodes(forgetting_state);
CREATE INDEX IF NOT EXISTS idx_skill_nodes_signal ON skill_nodes(signal_weight);
CREATE INDEX IF NOT EXISTS idx_skill_nodes_method ON skill_nodes(synthesis_method);

CREATE VIRTUAL TABLE IF NOT EXISTS skill_nodes_fts USING fts5(
    id UNINDEXED,
    content,
    description,
    tags
);

CREATE TABLE IF NOT EXISTS waste_corpus (
    waste_id        TEXT PRIMARY KEY,
    origin_skill_id TEXT NOT NULL,
    failure_reason  TEXT NOT NULL,
    status          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    payload_json    TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- Step 12.2: split SkillNode "god row" into 3 physical tables.
-- New writes go through these. The legacy `skill_nodes` table above
-- is kept as a rollback shadow (also dual-written by `upsert`).
-- ---------------------------------------------------------------------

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
    payload_json        TEXT NOT NULL          -- canonical full SkillNode JSON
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
    last_signal_reinforcement TEXT,
    auto_expire_at            TEXT,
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
    rvf_fragments_json    TEXT NOT NULL,
    audit_evidence_json   TEXT NOT NULL
);
"""


class SQLiteIndex:
    """Thin SQLite wrapper for SkillNode + WasteCorpus indexing."""

    def __init__(self, path: Path | str | None = None) -> None:
        # Step 12.2 — late-resolve so the test conftest's session-scoped
        # ``SF3_INDEX_PATH`` redirect actually wires through every caller.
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
        # Step 12.2 — enforce FK so ON DELETE CASCADE on skill_metadata
        # / skill_graph_data actually fires. SQLite ships with FK
        # disabled by default for legacy compatibility; we always want
        # them on for our schemas.
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    # ── upsert + read ──────────────────────────────────────────

    def upsert(self, node: SkillNode) -> None:
        """Persist a SkillNode (dual-write: legacy + 3 new tables).

        Step 12.2 — every write fans out into the legacy
        ``skill_nodes`` row + the new ``skills`` /
        ``skill_metadata`` / ``skill_graph_data`` triple. The legacy
        write is kept during the 1-week rollback soak; reads prefer
        the new tables (see :meth:`get` / :meth:`list_all`).

        Step 12.3 — additionally rewrites ``payload_json.domain``
        in lock-step with the structured ``skills.domain`` column
        whenever the two would disagree (e.g. a caller passed a node
        whose ``domain`` field is ``None`` but whose ``tags`` carry
        ``domain:foo``). This closes the soft drift recorded in step
        12.2's close log: payload_json was previously serialised from
        ``node.domain`` directly, and the column / blob could fall
        out of sync on every reflect cycle.
        """
        with self._conn() as conn:
            payload = json.loads(node.model_dump_json())
            # `cleaned` is intentionally unused on the write path:
            # ``payload_json`` keeps tags verbatim, and the structured
            # ``skills.domain`` / ``skill_metadata.lock_tags`` columns
            # are denormalised query views that live alongside the
            # canonical blob.
            _, domain, lock_tags = _split_tags(list(node.tags))
            # Step 12.3 — sync the canonical blob's `domain` field with
            # whatever effective_domain we are about to write to the
            # structured column. We do not touch other payload keys.
            effective_domain = node.domain if node.domain is not None else domain
            if payload.get("domain") != effective_domain:
                payload["domain"] = effective_domain
            payload_json = json.dumps(payload, default=str, ensure_ascii=False)

            # ---- Legacy `skill_nodes` (rollback shadow) ----------
            conn.execute(
                """
                INSERT INTO skill_nodes
                  (id, schema_version, content, validation_score, signal_weight,
                   emergence_potential, domain_centrality, forgetting_state,
                   synthesis_method, source_data_type, created_at, updated_at,
                   payload_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  schema_version=excluded.schema_version,
                  content=excluded.content,
                  validation_score=excluded.validation_score,
                  signal_weight=excluded.signal_weight,
                  emergence_potential=excluded.emergence_potential,
                  domain_centrality=excluded.domain_centrality,
                  forgetting_state=excluded.forgetting_state,
                  synthesis_method=excluded.synthesis_method,
                  source_data_type=excluded.source_data_type,
                  updated_at=excluded.updated_at,
                  payload_json=excluded.payload_json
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
                    payload_json,
                ),
            )

            # ---- New `skills` (canonical) ------------------------
            # ``effective_domain`` was computed at the top of upsert
            # so the structured column and ``payload_json.domain``
            # are written from the same source of truth.
            conn.execute(
                """
                INSERT INTO skills
                  (skill_id, schema_version, content, validation_score,
                   status, domain, synthesis_method, source_data_type,
                   created_at, updated_at, payload_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(skill_id) DO UPDATE SET
                  schema_version=excluded.schema_version,
                  content=excluded.content,
                  validation_score=excluded.validation_score,
                  status=excluded.status,
                  domain=excluded.domain,
                  synthesis_method=excluded.synthesis_method,
                  source_data_type=excluded.source_data_type,
                  updated_at=excluded.updated_at,
                  payload_json=excluded.payload_json
                """,
                (
                    node.id,
                    node.schema_version,
                    node.content,
                    node.validation_score,
                    node.status,
                    effective_domain,
                    node.synthesis_method,
                    node.source_data_type,
                    node.created_at.isoformat(),
                    node.updated_at.isoformat(),
                    payload_json,
                ),
            )

            # ---- New `skill_metadata` ----------------------------
            conn.execute(
                """
                INSERT INTO skill_metadata
                  (skill_id, signal_weight, emergence_potential,
                   domain_centrality, forgetting_state, time_decay_tau,
                   recall_cycle, boost_factor, layer_rank_ratio,
                   last_signal_reinforcement, auto_expire_at, lock_tags,
                   created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(skill_id) DO UPDATE SET
                  signal_weight=excluded.signal_weight,
                  emergence_potential=excluded.emergence_potential,
                  domain_centrality=excluded.domain_centrality,
                  forgetting_state=excluded.forgetting_state,
                  time_decay_tau=excluded.time_decay_tau,
                  recall_cycle=excluded.recall_cycle,
                  boost_factor=excluded.boost_factor,
                  layer_rank_ratio=excluded.layer_rank_ratio,
                  last_signal_reinforcement=excluded.last_signal_reinforcement,
                  auto_expire_at=excluded.auto_expire_at,
                  lock_tags=excluded.lock_tags,
                  updated_at=excluded.updated_at
                """,
                (
                    node.id,
                    node.signal_weight,
                    node.emergence_potential,
                    node.domain_centrality,
                    node.forgetting_state,
                    node.time_decay_tau,
                    node.recall_cycle,
                    node.boost_factor,
                    node.layer_rank_ratio,
                    node.last_signal_reinforcement.isoformat()
                    if node.last_signal_reinforcement is not None
                    else None,
                    node.auto_expire_at.isoformat()
                    if node.auto_expire_at is not None
                    else None,
                    json.dumps(lock_tags),
                    node.created_at.isoformat(),
                    node.updated_at.isoformat(),
                ),
            )

            # ---- New `skill_graph_data` --------------------------
            conn.execute(
                """
                INSERT INTO skill_graph_data
                  (skill_id, rvf_fragments_json, audit_evidence_json)
                VALUES (?,?,?)
                ON CONFLICT(skill_id) DO UPDATE SET
                  rvf_fragments_json=excluded.rvf_fragments_json,
                  audit_evidence_json=excluded.audit_evidence_json
                """,
                (
                    node.id,
                    json.dumps(payload.get("rvf_fragments", []), default=str),
                    json.dumps(payload.get("audit_evidence", []), default=str),
                ),
            )

            # ---- FTS upsert (unchanged) --------------------------
            conn.execute("DELETE FROM skill_nodes_fts WHERE id = ?", (node.id,))
            tag_blob = " ".join(node.tags) + " " + " ".join(node.trigger_keywords)
            conn.execute(
                "INSERT INTO skill_nodes_fts (id, content, description, tags) VALUES (?,?,?,?)",
                (node.id, node.content, node.description, tag_blob.strip()),
            )

    def get(self, skill_id: str) -> SkillNode | None:
        """Read a SkillNode by id.

        Step 12.2 — prefers the new ``skills`` table; falls back to
        the legacy ``skill_nodes`` shadow only if the new row is
        missing (e.g. a hypothetical mid-migration crash). Either
        path returns an identical Pydantic object because both store
        the same ``payload_json``.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload_json FROM skills WHERE skill_id = ?", (skill_id,)
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT payload_json FROM skill_nodes WHERE id = ?",
                    (skill_id,),
                ).fetchone()
        if row is None:
            return None
        return SkillNode(**json.loads(row["payload_json"]))

    def search(self, query: str, *, limit: int = 20) -> list[str]:
        # Wrap user input in a double-quoted FTS5 phrase so '.' / '-' / '/' etc.
        # don't trip the FTS5 grammar (e.g. 'arxiv id 2509.12345').
        safe = '"' + query.replace('"', '""') + '"'
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id FROM skill_nodes_fts WHERE skill_nodes_fts MATCH ? LIMIT ?",
                (safe, limit),
            ).fetchall()
        return [r["id"] for r in rows]

    def count(self) -> int:
        """Count of persisted SkillNodes.

        Step 12.2 — prefers the new ``skills`` table; falls back to
        the legacy shadow when ``skills`` is empty (covers the
        zero-skill bootstrap case where neither table has rows).
        """
        with self._conn() as conn:
            (n_new,) = conn.execute("SELECT COUNT(*) FROM skills").fetchone()
            if n_new > 0:
                return int(n_new)
            (n_old,) = conn.execute("SELECT COUNT(*) FROM skill_nodes").fetchone()
        return int(n_old)

    def list_all(self) -> list[SkillNode]:
        """Return every persisted SkillNode (Sprint 10.3).

        Step 12.2 — reads from the new ``skills`` table, falling
        back to the legacy shadow only when ``skills`` is empty.
        Used by ``sf3 doctor --edges`` to enrich the DOT label with
        per-node ``validation_score`` and ``lock:*`` tags. Sorted by
        id for deterministic output.
        """
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM skills ORDER BY skill_id"
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    "SELECT payload_json FROM skill_nodes ORDER BY id"
                ).fetchall()
        return [SkillNode(**json.loads(r["payload_json"])) for r in rows]

    # ── waste-corpus convenience ───────────────────────────────

    def upsert_waste(
        self,
        *,
        waste_id: str,
        origin_skill_id: str,
        failure_reason: str,
        status: str,
        payload: dict,
        created_at_iso: str,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO waste_corpus
                  (waste_id, origin_skill_id, failure_reason, status, created_at, payload_json)
                VALUES (?,?,?,?,?,?)
                """,
                (
                    waste_id,
                    origin_skill_id,
                    failure_reason,
                    status,
                    created_at_iso,
                    json.dumps(payload, default=str),
                ),
            )

    def waste_count(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM waste_corpus").fetchone()
        return int(row["c"])


# ---------------------------------------------------------------------------
# Step 12.2 helpers
# ---------------------------------------------------------------------------

_DOMAIN_TAG_PREFIX = "domain:"
_LOCK_TAG_PREFIX = "lock:"


def _split_tags(tags: list[str]) -> tuple[list[str], str | None, list[str]]:
    """Split a tag list into ``(cleaned, domain, lock_tags)``.

    Behaviour matches
    :func:`sf3.storage.migrations.step12_2_split_skill_god_object._split_tags`
    so live writes and the one-shot migrator agree.

    * The first ``domain:*`` tag wins; anything after is treated as
    a regular tag (we don't silently drop user data).
    * Every ``lock:*`` tag is moved verbatim (with prefix) into
    ``lock_tags`` and stripped from the cleaned list.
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
        if tag.startswith(_LOCK_TAG_PREFIX):
            lock_tags.append(tag)
            continue
        if tag.startswith(_DOMAIN_TAG_PREFIX) and not domain_seen:
            domain = tag[len(_DOMAIN_TAG_PREFIX):] or None
            domain_seen = True
            continue
        cleaned.append(tag)
    return cleaned, domain, lock_tags
