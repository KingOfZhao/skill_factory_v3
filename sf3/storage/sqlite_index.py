"""SQLite index + FTS5 over SkillNodes (plan §3 / §6 Sprint 4 dep).

Sprint 2 ships the index that the harvester writes to and that ``sf3 status``
+ Sprint 8 metrics read from. FTS5 is used so ``sf3 skill find`` (later
sprint) can do full-text search across `content` + `description`.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sf3.schema import SkillNode

# ---------------------------------------------------------------------------
# DDL — kept short to be re-runnable
# ---------------------------------------------------------------------------

DDL = """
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
"""


class SQLiteIndex:
    """Thin SQLite wrapper for SkillNode + WasteCorpus indexing."""

    def __init__(self, path: Path | str = "~/.skill_factory/index.sqlite") -> None:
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

    def upsert(self, node: SkillNode) -> None:
        with self._conn() as conn:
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
                    node.model_dump_json(),
                ),
            )
            # FTS upsert: delete then re-insert (FTS5 has no UPSERT yet).
            conn.execute("DELETE FROM skill_nodes_fts WHERE id = ?", (node.id,))
            # Index tags + trigger_keywords together in the `tags` FTS column.
            # trigger_keywords are the primary recall signal (an agent looking
            # for a "sms-login-dialog" skill won't necessarily put that phrase
            # in the free-form content), so they belong in the search index.
            tag_blob = " ".join(node.tags) + " " + " ".join(node.trigger_keywords)
            conn.execute(
                "INSERT INTO skill_nodes_fts (id, content, description, tags) VALUES (?,?,?,?)",
                (node.id, node.content, node.description, tag_blob.strip()),
            )

    def get(self, skill_id: str) -> SkillNode | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload_json FROM skill_nodes WHERE id = ?", (skill_id,)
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
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM skill_nodes").fetchone()
        return int(row["c"])

    def list_all(self) -> list[SkillNode]:
        """Return every persisted SkillNode (Sprint 10.3).

        Used by ``sf3 doctor --edges`` to enrich the DOT label with
        per-node ``validation_score`` and ``lock:*`` tags. Sorted by
        id for deterministic output.
        """
        with self._conn() as conn:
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
