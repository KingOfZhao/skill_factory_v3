"""factory/bridge.py — bridge to legacy ~/Desktop/skill_factory/.claude/skills/元/.

Plan §3 explicitly preserves the legacy meta-skills (生成器 / 检查器 / 优化器
/ chain). This module locates those meta-skills on disk and exposes a tiny
helper so Sprint 3+ can call them without coupling the v3 schema to the
legacy nodes.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

LEGACY_META_DIR = Path("~/Desktop/skill_factory/.claude/skills/元").expanduser()


def list_legacy_meta_skills() -> list[Path]:
    """Return the (possibly-empty) list of legacy meta-skill directories."""
    if not LEGACY_META_DIR.exists():
        return []
    return [p for p in LEGACY_META_DIR.iterdir() if p.is_dir()]


def bridge_to_legacy_meta(skill_id: str, *, action: str = "check") -> dict:
    """Lightweight 'bridge' marker — Sprint 8 wires real subprocess calls.

    For Sprint 3 we just return a dict describing what *would* be invoked,
    keeping the v3 pipeline decoupled from the legacy on-disk shell scripts.
    """
    metas = list_legacy_meta_skills()
    return {
        "skill_id": skill_id,
        "action": action,
        "legacy_dir": str(LEGACY_META_DIR),
        "available_meta_skills": [p.name for p in metas],
        "note": "Sprint 8 will subprocess-call the matching meta-skill.",
    }


def filter_legacy_meta_by_keyword(keyword: str) -> Iterable[Path]:
    needle = keyword.lower()
    for p in list_legacy_meta_skills():
        if needle in p.name.lower():
            yield p
