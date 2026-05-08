"""SQLite migrations.

Each migration is a self-contained module exposing ``migrate(...)`` and
typically a ``MigrationReport`` dataclass. Migrations are run via
``sf3 admin migrate <name>`` (see :mod:`sf3.cli.admin`).

Conventions
-----------

* Every migration is **idempotent** — rerunning it after a partial
  failure yields the same end-state, no duplicate rows.
* Every migration takes a **timestamped backup** before touching live
  data. Naming: ``<file>.pre<step>_<ISO>.bak`` (e.g.
  ``index.sqlite.pre12_2_2026-05-08T10-26-31Z.bak``).
* Every migration writes a sentinel row to the ``_migrations`` table
  on completion so future migrations can detect prior runs.
"""

from __future__ import annotations
