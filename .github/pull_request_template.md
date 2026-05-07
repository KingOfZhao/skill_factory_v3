<!-- Thanks for the PR! Tick the applicable boxes; delete sections that don't apply. -->

## Summary

<!-- 2-3 sentences. What does this PR change and why? -->

## Type

- [ ] Bug fix
- [ ] Feature (new module / paper / CLI verb / schema field)
- [ ] Refactor (behaviour preserved)
- [ ] Docs / chore (no code change)
- [ ] CI / tooling
- [ ] Breaking (requires `SCHEMA_VERSION` bump + migration)

## Plan / paper reference

<!-- Link to a section of `~/.windsurf/plans/are-os-v3-implementation-25a40c.md`
     or the paper this PR implements / fixes. -->

## Verification

```bash
ruff check sf3 tests          # must be: All checks passed
pytest -q                     # must end with: <N> passed
```

If you added a new paper, also paste the smoke output:

```bash
python -c "from sf3.papers.<your_module> import smoke_test; print(smoke_test())"
```

## Backwards-compatibility

- [ ] No existing tests modified to "fix" them — added new tests instead.
- [ ] `SkillNode` schema either unchanged, or `SCHEMA_VERSION` bumped + migration in `scripts/`.
- [ ] CLI flag changes documented in README + `--help` output.

## Screenshots / paste-from-terminal (if relevant)

<!-- e.g., before/after `sf3 doctor --go-no-go` 14-metric table. -->
