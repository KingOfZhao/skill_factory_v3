"""sf3.papers._registry — central paper registry.

Each paper module registers itself by calling ``register_paper`` with a
:class:`PaperEntry`. Sprint 1+ tests reference the registry to verify each
paper has the expected (arxiv_id, smoke_test, class) triple.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class PaperEntry:
    arxiv_id: str
    title: str
    venue: str
    module: str
    cls_name: str
    smoke_test: Callable[[], dict] | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)


PAPER_REGISTRY: dict[str, PaperEntry] = {}


def register_paper(entry: PaperEntry) -> None:
    """Add (or replace) a paper entry."""
    PAPER_REGISTRY[entry.arxiv_id] = entry


def get_paper(arxiv_id: str) -> PaperEntry | None:
    return PAPER_REGISTRY.get(arxiv_id)


def list_papers() -> list[PaperEntry]:
    return list(PAPER_REGISTRY.values())
