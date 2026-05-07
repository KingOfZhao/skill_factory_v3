---
name: Feature request
about: Propose a new capability — algorithm, paper, schema field, CLI verb, or backend
title: "feat: <short summary>"
labels: ["enhancement"]
assignees:
  - KingOfZhao
---

## Motivation

Why does the existing pipeline not handle this?
Cite any concrete demo (preferably under `analysis_runs/`) or paper that triggered it.

## Proposed surface

- **Module**: `sf3/<area>/<file>.py`
- **Public API**:
  ```python
  def new_function(...) -> ...:
      ...
  ```
- **Schema impact**:
  - [ ] No `SkillNode` field changes
  - [ ] New P1 / P2 fields (back-compat)
  - [ ] Breaking — needs `SCHEMA_VERSION` bump + migration script

## Acceptance criteria

How will we know this is done?

- [ ] Tests under `tests/unit/<area>/` (target ≥ 95% line coverage on new code)
- [ ] `pytest -q` stays green
- [ ] `ruff check sf3 tests` stays clean
- [ ] If a new paper: `register_paper(...)` + `smoke_test()` + entry in README's papers table

## Sprint slot

Suggest a Sprint (S9 / S10 / out-of-roadmap) and an estimated effort (S/M/L).

## Plan reference

Section in `~/.windsurf/plans/are-os-v3-implementation-25a40c.md` this aligns with, if any.
