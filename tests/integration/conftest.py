"""Integration-test conftest — sandbox both SQLite stores per test.

The session-scoped fixture in ``tests/conftest.py`` already redirects
``SF3_EDGES_PATH`` to a tmp file. Integration tests need the same
treatment for ``SF3_INDEX_PATH`` (the SkillNode store) and want a
**per-test** wipe of both files so each scenario starts from a known
empty state.

We also pin ``SF3_LLM_REWRITE=0`` and ``SF3_ARE_AUTO_RUN=0`` here so
the integration tests are explicit about every gated env knob, even
if a previous test polluted the environment.
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def sandboxed_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Per-test fresh ``index.sqlite`` + ``edges.sqlite`` under ``tmp_path``.

    Returns a dict ``{'index': Path, 'edges': Path}`` for tests that
    want to read the files directly. Both env vars are restored at
    teardown by ``monkeypatch``.
    """
    index_path = tmp_path / "index.sqlite"
    edges_path = tmp_path / "edges.sqlite"

    monkeypatch.setenv("SF3_INDEX_PATH", str(index_path))
    monkeypatch.setenv("SF3_EDGES_PATH", str(edges_path))
    monkeypatch.setenv("SF3_LLM_REWRITE", "0")
    monkeypatch.setenv("SF3_ARE_AUTO_RUN", "0")

    # Drop any module-level cache that pinned the old path.
    try:
        from sf3.caf import reset_edge_store
        from sf3.caf.weighted_filter import _reset_edge_index_for_tests

        _reset_edge_index_for_tests()
        reset_edge_store()
    except Exception:  # pragma: no cover — defensive, modules may not be loaded
        pass

    # Eagerly create the SQLite files so the test sees the post-12.2
    # schema (skills + skill_metadata + skill_graph_data + _migrations)
    # even before the first upsert.
    from sf3.storage.edge_index import EdgeIndex
    from sf3.storage.sqlite_index import SQLiteIndex

    SQLiteIndex(index_path)
    EdgeIndex(edges_path)

    return {"index": index_path, "edges": edges_path}


