"""Sprint 9 Step 4 — unit tests for SK-SF3-META.

Covers both the pure payload builder (`sf3.factory.meta_skill.build_sk_sf3_meta`)
and the CLI wiring (`sf3 skill register-meta`). CLI tests redirect HOME to
``tmp_path`` so the live `~/.skill_factory/` state stays untouched.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sf3.cli.main import app
from sf3.factory.meta_skill import (
    META_CONTENT,
    META_POST,
    META_PRE,
    META_SKILL_ID,
    META_TAGS,
    build_sk_sf3_meta,
)
from sf3.papers.neuro_symbolic import validate_causality
from sf3.schema import NEURAL_REPR_MAX_DIM, NEURAL_REPR_MIN_DIM, SkillNode

runner = CliRunner()


# ===========================================================================
# Pure builder — build_sk_sf3_meta()
# ===========================================================================


def test_build_sk_sf3_meta_returns_valid_skillnode() -> None:
    """The builder must return a fully-P0 SkillNode instance."""
    node = build_sk_sf3_meta()
    assert isinstance(node, SkillNode)
    assert node.id == META_SKILL_ID
    assert node.content == META_CONTENT
    assert node.schema_version  # default from schema constant is fine


def test_build_sk_sf3_meta_passes_verify_with_score_ge_0_8() -> None:
    """The user's Step 4 target: SK-SF3-META must score >= 0.8 on verify."""
    node = build_sk_sf3_meta()
    result = validate_causality(
        {"pre": node.symbolic_logic.pre, "post": node.symbolic_logic.post}
    )
    assert result["score"] >= 0.8, result
    assert result["conflict_free"] is True
    # The verifier already ran inside build_sk_sf3_meta and stored the
    # score on the node — it must match.
    assert abs(node.validation_score - result["score"]) < 1e-9


def test_build_sk_sf3_meta_pre_post_have_zero_overlap() -> None:
    """Zero overlap is what the verifier needs to produce a clean 0.85 base.

    If a future contributor accidentally adds the same key to both `pre`
    and `post`, verify would ding SK-SF3-META by 0.2 per conflict and
    likely break the >= 0.8 guarantee above.
    """
    overlap = set(META_PRE) & set(META_POST)
    assert not overlap, f"pre/post must not share keys; got {overlap}"


def test_build_sk_sf3_meta_carries_domain_and_kind_tags() -> None:
    """domain + kind are declared via tags (no top-level SkillNode field)."""
    node = build_sk_sf3_meta()
    assert "domain:meta/self" in node.tags
    assert "kind:orchestrator" in node.tags
    # Tags are sorted by build_sk_sf3_meta for stability.
    assert node.tags == sorted(META_TAGS)


def test_build_sk_sf3_meta_preserves_user_spec_pre_post() -> None:
    """The pre/post dicts must match the user's Step 4 spec verbatim."""
    node = build_sk_sf3_meta()
    assert dict(node.symbolic_logic.pre) == META_PRE
    assert dict(node.symbolic_logic.post) == META_POST
    # All values are booleans — "no version numbers or paths".
    assert all(isinstance(v, bool) for v in node.symbolic_logic.pre.values())
    assert all(isinstance(v, bool) for v in node.symbolic_logic.post.values())


def test_build_sk_sf3_meta_neural_repr_within_schema_bounds() -> None:
    node = build_sk_sf3_meta()
    assert NEURAL_REPR_MIN_DIM <= len(node.neural_repr) <= NEURAL_REPR_MAX_DIM
    # Unit-norm-ish (small floating point tolerance).
    norm_sq = sum(x * x for x in node.neural_repr)
    assert 0.99 <= norm_sq <= 1.01, norm_sq


def test_build_sk_sf3_meta_is_deterministic_given_same_timestamp() -> None:
    """Same `now` → identical payload (modulo the verify_log string, which
    only changes with pre/post). Ensures registering twice on a clean
    SQLite is idempotent."""
    ts = datetime(2026, 5, 7, 14, 0, 0)
    a = build_sk_sf3_meta(now=ts).model_dump(mode="json")
    b = build_sk_sf3_meta(now=ts).model_dump(mode="json")
    assert a == b


# ===========================================================================
# CLI — `sf3 skill register-meta`
# ===========================================================================


def _isolate_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Redirect HOME so SQLiteIndex/ShardManager hit tmp_path.

    Returns the `.skill_factory` dir SQLiteIndex will create under it.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path / ".skill_factory"


def test_cli_register_meta_new_succeeds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = _isolate_home(monkeypatch, tmp_path)

    result = runner.invoke(app, ["skill", "register-meta"])
    assert result.exit_code == 0, result.output
    assert "registered" in result.output.lower()
    assert META_SKILL_ID in result.output

    # SQLite + shard persisted.
    assert (home / "index.sqlite").exists()

    # Re-load from the sandboxed SQLite and sanity-check the row.
    import sqlite3

    with sqlite3.connect(home / "index.sqlite") as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT payload_json FROM skill_nodes WHERE id = ?", (META_SKILL_ID,)
        ).fetchone()
    assert row is not None
    loaded = json.loads(row["payload_json"])
    assert loaded["id"] == META_SKILL_ID
    assert loaded["validation_score"] >= 0.8


def test_cli_register_meta_refuses_without_force_when_existing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_home(monkeypatch, tmp_path)

    first = runner.invoke(app, ["skill", "register-meta"])
    assert first.exit_code == 0, first.output

    second = runner.invoke(app, ["skill", "register-meta"])
    assert second.exit_code == 1
    assert "already" in second.output.lower()


def test_cli_register_meta_force_overwrites(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_home(monkeypatch, tmp_path)

    runner.invoke(app, ["skill", "register-meta"])
    result = runner.invoke(app, ["skill", "register-meta", "--force"])
    assert result.exit_code == 0, result.output
    assert "re-registered" in result.output.lower()


def test_cli_register_meta_dry_run_does_not_persist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = _isolate_home(monkeypatch, tmp_path)

    result = runner.invoke(app, ["skill", "register-meta", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "dry-run" in result.output.lower()
    # Nothing under ~/.skill_factory was materialised by the command.
    # SQLiteIndex.__init__ creates the parent dir even when no upsert
    # is called, so the *.sqlite file is what we assert against.
    assert not (home / "index.sqlite").exists() or (
        # If SQLiteIndex touched the db to query existence, it will
        # exist but hold no rows for META_SKILL_ID.
        _sqlite_has_meta(home / "index.sqlite") is False
    )


def test_cli_register_meta_json_emits_machine_readable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _isolate_home(monkeypatch, tmp_path)

    result = runner.invoke(app, ["skill", "register-meta", "--json"])
    assert result.exit_code == 0, result.output
    # The JSON payload must be parseable and carry the fields we promised.
    stripped = result.output.strip()
    start = stripped.index("{")
    end = stripped.rindex("}") + 1
    payload = json.loads(stripped[start:end])
    assert payload["id"] == META_SKILL_ID
    assert payload["validation_score"] >= 0.8
    assert payload["conflict_free"] is True
    assert payload["force"] is False
    assert payload["dry_run"] is False


# ---------------------------------------------------------------------------
# Small helper
# ---------------------------------------------------------------------------


def _sqlite_has_meta(path: Path) -> bool:
    import sqlite3

    if not path.exists():
        return False
    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT 1 FROM skill_nodes WHERE id = ?", (META_SKILL_ID,)
        ).fetchone()
    return row is not None
