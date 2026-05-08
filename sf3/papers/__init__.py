"""sf3.papers — algorithm modules grouped by where they plug into the
factory pipeline (CAF / RVF / Collision / Lifelong).

Most of these modules are *inspired-by* implementations: they take the
core mechanism of a paper (e.g. weighted-attention gating, time-decay
expiry) and ship a deterministic minimal version that the SkillFactory
can actually run. Only a couple are faithful 1:1 reproductions —
those carry an ``arxiv_id`` on their registry entry (see
:mod:`sf3.papers._registry` for the policy).

Every module ships:
  1. docstring describing **what the code does**, plus a
     ``参考思路`` note when the design was inspired by a paper
  2. a class implementing the algorithm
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
