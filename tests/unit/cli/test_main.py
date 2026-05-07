"""Sprint 1 acceptance — top-level CLI surface.

Covers:
  - `sf3 --help` lists every subcommand registered in plan §8.
  - `sf3 --version` prints the package version cleanly.
  - `sf3 --full-run` returns 0 with the Sprint-8 stub message.
  - Every subapp's `--help` exits 0 (Sprint 1 ships every stub wired).
"""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from sf3 import __version__
from sf3.cli.main import app

runner = CliRunner()


def test_top_level_help_lists_all_subcommands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0, result.output
    out = result.output
    # Every subcommand registered by plan §8 must appear in --help.
    for sub in ("skill", "paper", "caf", "rvf", "collide", "nas", "doctor", "status", "bench"):
        assert sub in out, f"top-level --help is missing subcommand: {sub}"


def test_version_flag_prints_version_and_exits_zero() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0, result.output
    assert __version__ in result.output


def test_full_run_flag_returns_zero_with_sprint8_stub() -> None:
    result = runner.invoke(app, ["--full-run"])
    assert result.exit_code == 0, result.output
    # The Sprint-8 stub message banner appears.
    assert "full-run" in result.output.lower()


@pytest.mark.parametrize(
    "sub",
    ["skill", "paper", "caf", "rvf", "collide", "nas", "doctor", "status", "bench"],
)
def test_each_subapp_help_exits_zero(sub: str) -> None:
    result = runner.invoke(app, [sub, "--help"])
    assert result.exit_code == 0, result.output
    # Help output must mention the subcommand name.
    assert sub in result.output.lower()
