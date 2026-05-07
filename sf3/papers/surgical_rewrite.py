"""papers/surgical_rewrite.py — Surgical Knowledge Rewrite (2025).

arxiv: 2503.11203
purpose: surgically rewrite a colliding circuit instead of full retraining.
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
        arxiv_id="2503.11203",
        title="Surgical Knowledge Rewrite",
        venue="arxiv 2025",
        module=__name__,
        cls_name="SurgicalRewriter",
        smoke_test=smoke_test,
        tags=("collision", "rewrite"),
    )
)
