"""Sprint 1 acceptance — `sf3 skill new` end-to-end.

Plan §6 Sprint 1 verdict: this command must produce a valid SkillNode and the
P0 failure path must demote to a WasteCorpusEntry.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sf3.cli.main import app
from sf3.schema import (
    NEURAL_REPR_MAX_DIM,
    NEURAL_REPR_MIN_DIM,
    SkillNode,
)

runner = CliRunner()


# ---------------------------------------------------------------------------
# Happy-path: `sf3 skill new --topic`
# ---------------------------------------------------------------------------


def test_skill_new_minimum_args_succeeds() -> None:
    result = runner.invoke(app, ["skill", "new", "--topic", "attention residuals"])
    assert result.exit_code == 0, result.output
    assert "created" in result.output.lower()
    assert "SK-" in result.output


def test_skill_new_dry_run_does_not_write_file(tmp_path: Path) -> None:
    out_path = tmp_path / "skill.json"
    result = runner.invoke(
        app,
        [
            "skill",
            "new",
            "--topic",
            "neuro symbolic",
            "--output",
            str(out_path),
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert not out_path.exists(), "--dry-run must not write to disk"
    assert "dry-run" in result.output.lower()


def test_skill_new_writes_valid_json_when_output_given(tmp_path: Path) -> None:
    out_path = tmp_path / "out.json"
    result = runner.invoke(
        app,
        ["skill", "new", "--topic", "ARE pipeline", "--output", str(out_path)],
    )
    assert result.exit_code == 0, result.output
    assert out_path.exists(), "expected output file to exist"

    raw = json.loads(out_path.read_text(encoding="utf-8"))
    node = SkillNode(**raw)  # round-trip
    assert node.id.startswith("SK-")
    assert len(node.neural_repr) == NEURAL_REPR_MIN_DIM
    assert "are pipeline" in node.content.lower() or "ARE pipeline" == node.content


def test_skill_new_json_flag_emits_machine_readable() -> None:
    result = runner.invoke(
        app,
        ["skill", "new", "--topic", "json mode", "--dry-run", "--json"],
    )
    assert result.exit_code == 0, result.output
    # The output begins with a JSON object (rich's print_json formats it).
    stripped = result.output.strip()
    # Find the first `{` — rich may insert ANSI/spaces.
    brace_idx = stripped.find("{")
    assert brace_idx >= 0, f"no JSON object in output: {stripped!r}"
    # Best-effort parse: take from first { to last }.
    parsed = json.loads(stripped[brace_idx : stripped.rfind("}") + 1])
    assert "id" in parsed and parsed["id"].startswith("SK-")


# ---------------------------------------------------------------------------
# neural_repr elasticity (plan §4.2.1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dim", [NEURAL_REPR_MIN_DIM, 512, NEURAL_REPR_MAX_DIM])
def test_skill_new_accepts_every_valid_dim(dim: int) -> None:
    result = runner.invoke(
        app,
        ["skill", "new", "--topic", "elastic", "--dim", str(dim), "--dry-run"],
    )
    assert result.exit_code == 0, result.output


def test_skill_new_rejects_dim_below_lower_bound() -> None:
    result = runner.invoke(
        app,
        ["skill", "new", "--topic", "tiny", "--dim", "100", "--dry-run"],
    )
    # typer emits a non-zero exit with usage error when --dim is out of range.
    assert result.exit_code != 0, result.output


def test_skill_new_rejects_dim_above_upper_bound() -> None:
    result = runner.invoke(
        app,
        ["skill", "new", "--topic", "huge", "--dim", "2048", "--dry-run"],
    )
    assert result.exit_code != 0, result.output


# ---------------------------------------------------------------------------
# Determinism: same topic → same embedding (Sprint 1 placeholder property)
# ---------------------------------------------------------------------------


def test_same_topic_produces_same_embedding(tmp_path: Path) -> None:
    out1 = tmp_path / "a.json"
    out2 = tmp_path / "b.json"
    runner.invoke(app, ["skill", "new", "--topic", "deterministic", "--output", str(out1)])
    runner.invoke(app, ["skill", "new", "--topic", "deterministic", "--output", str(out2)])
    n1 = json.loads(out1.read_text(encoding="utf-8"))
    n2 = json.loads(out2.read_text(encoding="utf-8"))
    assert n1["neural_repr"] == n2["neural_repr"]
    # `id` and timestamps differ between runs — that's expected.


# ---------------------------------------------------------------------------
# `sf3 skill check` happy path + missing-file path
# ---------------------------------------------------------------------------


def test_skill_check_validates_a_freshly_created_node(tmp_path: Path) -> None:
    out_path = tmp_path / "node.json"
    runner.invoke(app, ["skill", "new", "--topic", "check me", "--output", str(out_path)])
    result = runner.invoke(app, ["skill", "check", str(out_path)])
    assert result.exit_code == 0, result.output
    assert "valid" in result.output.lower()


def test_skill_check_reports_missing_file() -> None:
    result = runner.invoke(app, ["skill", "check", "/tmp/__definitely_not_here__.json"])
    assert result.exit_code != 0, result.output
    assert "not_found" in result.output.lower() or "not found" in result.output.lower()


def test_skill_check_demotes_invalid_payload(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"id": "SK-BAD"}), encoding="utf-8")  # missing P0 fields
    result = runner.invoke(app, ["skill", "check", str(bad)])
    assert result.exit_code != 0, result.output
    assert "validation" in result.output.lower() or "demoted" in result.output.lower()


# ---------------------------------------------------------------------------
# `sf3 skill opt` / `sf3 skill verify` (Sprint 3+ — real implementations)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("verb", ["opt", "verify"])
def test_skill_opt_or_verify_unknown_id_exits_one(verb: str) -> None:
    """An unknown SkillNode id (and no --file) should yield exit_code=1."""
    result = runner.invoke(app, ["skill", verb, "SK-DOES-NOT-EXIST"])
    assert result.exit_code == 1, result.output
    assert "skill_not_found" in result.output


def test_skill_opt_deep_against_file_dry_run_zero_exit(tmp_path) -> None:
    """`sf3 skill opt --deep --file ... --dry-run` succeeds + prints summary."""
    # First synthesize a SkillNode JSON via `skill new --output ...`.
    out = tmp_path / "node.json"
    res_new = runner.invoke(
        app,
        ["skill", "new", "--topic", "cli-opt-test", "--output", str(out)],
    )
    assert res_new.exit_code == 0, res_new.output
    assert out.exists()

    res_opt = runner.invoke(
        app,
        ["skill", "opt", "--file", str(out), "--deep", "--dry-run", "SK-IGNORED"],
    )
    assert res_opt.exit_code == 0, res_opt.output
    assert "deep=True" in res_opt.output


def test_skill_verify_against_file_zero_exit(tmp_path) -> None:
    out = tmp_path / "node.json"
    runner.invoke(
        app, ["skill", "new", "--topic", "verify-target", "--output", str(out)]
    )
    res = runner.invoke(app, ["skill", "verify", "--file", str(out), "SK-IGNORED"])
    assert res.exit_code == 0, res.output
    assert "causality_score" in res.output
