---
name: Bug report
about: Report a reproducible failure in skill_factory_v3
title: "bug: <short summary>"
labels: ["bug"]
assignees:
  - KingOfZhao
---

## Reproduction

```bash
# Smallest possible script. Pin versions if relevant.
sf3 ...
```

## Observed

```
<paste the error / stack trace / unexpected output>
```

## Expected

What did you expect instead?

## Environment

- `sf3 --version`:
- `python --version`:
- OS:
- Install method (`uv pip install -e .` / `pip install` / git clone):

## Failing test (if any)

```bash
pytest path/to/test_file.py::test_name -v
```

## Plan reference

Plan section that this seems to deviate from (e.g. `§4.2 P1 SymbolicLogic backfill`).
Leave empty if it's not in the plan.
