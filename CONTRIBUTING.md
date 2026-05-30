# Contributing to SKILL_FACTORY v3

Thank you for your interest in contributing! This project is open to external submissions, and all changes go through review before merging.

## How to Contribute

1. **Fork the repository** on GitHub.
2. **Clone your fork** locally:
   ```bash
   git clone git@github.com:<your-username>/skill_factory_v3.git
   ```
3. **Create a feature branch**:
   ```bash
   git checkout -b feature/your-change
   ```
4. **Make your changes** and ensure:
   - Python code passes `ruff check .` and `ruff format .`
   - Tests pass: `python -m pytest tests/`
   - Type hints are included for public APIs
5. **Commit** with a clear message:
   ```bash
   git commit -m "feat: add spectral analyzer threshold tuning"
   ```
6. **Push to your fork**:
   ```bash
   git push origin feature/your-change
   ```
7. **Open a Pull Request** against `KingOfZhao/skill_factory_v3:main`.

## Pull Request Requirements

- **All PRs require at least 1 approving review** before they can be merged.
- CI checks (if enabled) must pass.
- Large changes should include tests.
- Keep PRs focused: one logical change per PR.

## Code Style

- Python 3.10+
- Use type hints (`from __future__ import annotations`)
- Follow existing patterns in `sf3/`
- Docstrings: Google style or PEP 257

## Communication

- For questions, open a GitHub Issue with the `question` label.
- For bugs, include a minimal reproduction case.

## License

By contributing, you agree that your contributions will be licensed under the same license as the project (see `LICENSE`).
