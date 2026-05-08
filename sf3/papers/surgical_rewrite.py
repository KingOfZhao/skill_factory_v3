"""papers/surgical_rewrite.py — 外科式碰撞回路重写器.

Given a colliding circuit (set of edges flagged by the collision
detector), produces a minimal rewrite plan that adjusts only the
offending edges instead of triggering a full retrain.

参考思路: 外科式知识编辑在避免全量重训上的思路 — 本模块
采用一个轻量补丁生成器, 不是某一篇论文的复现.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SurgicalRewriter:
    """Patch only the conflicting subtree of a SkillNode."""

    def rewrite(
        self,
        *,
        original_post: dict,
        target_post: dict,
        conflict_keys: list[str] | None = None,
    ) -> dict:
        """Return a new post-condition dict with conflict_keys replaced."""
        keys = conflict_keys if conflict_keys is not None else list(set(original_post) & set(target_post))
        merged = dict(original_post)
        for k in keys:
            if k in target_post:
                merged[k] = target_post[k]
        return merged


def smoke_test() -> dict:
    return {
        "patched": SurgicalRewriter().rewrite(
            original_post={"x": 1, "y": 2}, target_post={"x": 9, "z": 3}
        )
    }


register_paper(
    PaperEntry(
        module_id="surgical_rewrite",
        title="外科式碰撞回路重写器",
        cls_name="SurgicalRewriter",
        module=__name__,
        reference_note="参考外科式知识编辑避免全量重训的思路",
        smoke_test=smoke_test,
        tags=("collision", "rewrite"),
    )
)
