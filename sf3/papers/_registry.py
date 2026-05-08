"""sf3.papers._registry — central module registry (Step 12.1).

Each module under :mod:`sf3.papers` registers itself by calling
:func:`register_paper` with a :class:`PaperEntry`. The registry is keyed
by ``module_id`` (the snake_case module file name, e.g. ``"dca"`` /
``"dean"``), NOT by arxiv_id, because most modules are inspired-by /
參考-思路 implementations whose underlying paper is either
unverifiable or simply doesn't exist as a 1:1 reference.

When a module IS a faithful implementation of a real, verifiable
paper, set ``arxiv_id`` and ``venue`` accordingly. Right now exactly
two entries are real:

* ``dca`` / arxiv:2502.06785 — DeepCrossAttention (ICML 2025)
* ``mudd_former`` / arxiv:2502.12082 — MUDDFormer (ICML 2025)

Everything else has ``arxiv_id=None`` and a descriptive ``title`` that
explains what the code DOES, not what paper it claims to be.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class PaperEntry:
    module_id: str
    """Canonical registry key — snake_case module file name."""

    title: str
    """Descriptive name of what the module does (NOT a paper title
    unless ``arxiv_id`` is set to a verified paper)."""

    cls_name: str
    module: str

    arxiv_id: str | None = None
    """Set only when ``module_id`` corresponds to a faithful 1:1
    implementation of a real, verifiable arxiv paper."""

    venue: str = ""
    """Conference / journal — set only alongside a real ``arxiv_id``."""

    reference_note: str = ""
    """Free-form note, e.g. '参考思路来自 X 论文的核心机制'.
    Used for inspired-by relationships that are not 1:1 implementations."""

    smoke_test: Callable[[], dict] | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)


PAPER_REGISTRY: dict[str, PaperEntry] = {}


def register_paper(entry: PaperEntry) -> None:
    """Add (or replace) a registry entry, keyed by ``module_id``."""
    PAPER_REGISTRY[entry.module_id] = entry


def get_paper(module_id: str) -> PaperEntry | None:
    """Look up a registered module by its canonical ``module_id``."""
    return PAPER_REGISTRY.get(module_id)


def list_papers() -> list[PaperEntry]:
    return list(PAPER_REGISTRY.values())
