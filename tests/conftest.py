"""Top-level conftest — sandbox file-system side effects across the suite.

Sprint 10.2 introduced ``EdgeIndex`` (sf3.storage.edge_index), a SQLite
table that the ARE pipeline writes to on every ``_upsert_edge``. The
default location ``~/.skill_factory/edges.sqlite`` would let the test
suite mutate the user's live edge state.

The autouse fixture below redirects the EdgeIndex to a per-session
temporary directory and clears the cached module-level handle so the
next ``_get_edge_index()`` call re-reads the env var. The override is
session-scoped because creating the SQLite DDL once per session is
cheaper than once per test.

Tests that explicitly need cross-test isolation (e.g. the cross-process
persistence tests) should set ``SF3_EDGES_PATH`` themselves via
``monkeypatch.setenv`` and call ``_reset_edge_index_for_tests()``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True, scope="session")
def _isolate_edge_index_sqlite(tmp_path_factory: pytest.TempPathFactory):
    """Redirect EdgeIndex to a session-scoped tmp file."""
    sandbox: Path = tmp_path_factory.mktemp("sf3_edges")
    target = sandbox / "edges.sqlite"
    prev = os.environ.get("SF3_EDGES_PATH")
    os.environ["SF3_EDGES_PATH"] = str(target)

    # Drop any cached handle from prior pytest plugins / autoload imports.
    try:
        from sf3.caf.are_pipeline import _reset_edge_index_for_tests

        _reset_edge_index_for_tests()
    except Exception:  # pragma: no cover — module not imported yet
        pass

    yield target

    # Restore for safety, even though the process is about to exit.
    if prev is None:
        os.environ.pop("SF3_EDGES_PATH", None)
    else:
        os.environ["SF3_EDGES_PATH"] = prev


@pytest.fixture(autouse=True)
def _reset_edge_store_between_tests(_isolate_edge_index_sqlite: Path):
    """Reset BOTH the in-memory ARE edge cache and the sandbox SQLite
    before every test.

    The session-scoped fixture redirects ``SF3_EDGES_PATH`` to a tmp
    file once. This per-test fixture wipes the table inside that file
    so test ordering can't cause edge leakage.
    """
    try:
        from sf3.caf.are_pipeline import reset_edge_store
        from sf3.storage.edge_index import EdgeIndex

        reset_edge_store()
        EdgeIndex(path=_isolate_edge_index_sqlite).clear()
    except Exception:  # pragma: no cover
        pass
    return None
