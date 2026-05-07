"""sf3.papers — 20 papers, 1:1 implementation (plan §3 / §5).

Every paper module ships:
  1. docstring with arxiv id + reference + smoke_test description
  2. a class implementing the paper's core algorithm
  3. ``def smoke_test()`` — minimal runnable demo
  4. registration via ``papers/_registry.py``
"""
from sf3.papers._registry import (
    PAPER_REGISTRY,
    PaperEntry,
    get_paper,
    list_papers,
    register_paper,
)

__all__ = ["PAPER_REGISTRY", "PaperEntry", "get_paper", "list_papers", "register_paper"]
