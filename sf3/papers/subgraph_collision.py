"""papers/subgraph_collision.py — 子图碰撞检测器.

Given two SkillNodes, decides collision action →
{merge, split, rewrite, reject} based on Jaccard overlap and
conflict thresholds (plan §6.5.4 + ``llm/prompts/collision_judge.md``).

参考思路: 子图重叠分析是知识图谱领域的标准手法, 本实现采用
轻量阈值决策而不是某一篇论文的复现.

Thresholds (plan §6.5.4):
  overlap > 0.6  AND conflict > 0.3  → rewrite (surgical_rewrite)
  overlap > 0.6  AND conflict ≤ 0.3  → merge
  0.3 < overlap ≤ 0.6 AND conflict > 0.5 → split
  else                                  → reject

Smoke test
----------
>>> r = smoke_test()
>>> r["action"] in {"merge", "split", "rewrite", "reject"}
True
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from sf3.papers._registry import PaperEntry, register_paper

CollisionAction = Literal["merge", "split", "rewrite", "reject"]


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / max(1, len(sa | sb))


class SubgraphCollisionDetector:
    """Decide an action for two SkillNodes that share collision_candidates."""

    def __init__(
        self,
        *,
        rewrite_overlap: float = 0.6,
        rewrite_conflict: float = 0.3,
        split_overlap_low: float = 0.3,
        split_conflict: float = 0.5,
    ) -> None:
        self.rewrite_overlap = rewrite_overlap
        self.rewrite_conflict = rewrite_conflict
        self.split_overlap_low = split_overlap_low
        self.split_conflict = split_conflict

    def decide(
        self,
        *,
        overlap: float,
        conflict: float,
    ) -> CollisionAction:
        if overlap > self.rewrite_overlap and conflict > self.rewrite_conflict:
            return "rewrite"
        if overlap > self.rewrite_overlap and conflict <= self.rewrite_conflict:
            return "merge"
        if self.split_overlap_low < overlap <= self.rewrite_overlap and conflict > self.split_conflict:
            return "split"
        return "reject"

    def detect(
        self,
        *,
        a_candidates: Iterable[str],
        b_candidates: Iterable[str],
        a_post: dict,
        b_post: dict,
    ) -> dict:
        """Return {overlap, conflict, action} for two SkillNodes."""
        ov = jaccard(a_candidates, b_candidates)
        # Conflict = fraction of overlapping post keys whose values differ.
        shared = set(a_post) & set(b_post)
        if shared:
            differing = sum(1 for k in shared if a_post[k] != b_post[k])
            cf = differing / len(shared)
        else:
            cf = 0.0
        return {"overlap": ov, "conflict": cf, "action": self.decide(overlap=ov, conflict=cf)}


def smoke_test() -> dict:
    det = SubgraphCollisionDetector()
    return det.detect(
        a_candidates=["SK-X", "SK-Y", "SK-Z"],
        b_candidates=["SK-X", "SK-Y", "SK-W"],
        a_post={"out": "v1"},
        b_post={"out": "v2"},
    )


register_paper(
    PaperEntry(
        module_id="subgraph_collision",
        title="子图碰撞检测器 (Jaccard 重叠 + 冲突阈值决策)",
        cls_name="SubgraphCollisionDetector",
        module=__name__,
        reference_note="参考 KG 子图重叠分析的标准手法",
        smoke_test=smoke_test,
        tags=("phase-0", "collision"),
    )
)
