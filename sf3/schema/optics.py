"""Lens-based field accessors for SkillNode.

Step 13.1 — formalises the domain-consistency invariant from step 12.3
as a **lens** with three provable laws.  Callers that need to read or
write a SkillNode's domain should go through :class:`DomainLens` so the
structured ``skills.domain`` column and the ``payload_json`` blob can
never drift.

Lens laws (tested by hypothesis in ``tests/unit/schema/test_optics.py``):

1. **set-get**:  ``get(set(n, v)) == v``
2. **set-set**:  ``set(set(n, v₁), v₂) == set(n, v₂)``
3. **get-set**:  ``set(n, get(n)) == n``  (no-op round-trip)

Additionally, :meth:`DomainLens.sync_payload` guarantees that after the
call, ``payload["domain"] == effective_domain`` — this is the single
point of truth that prevents the soft drift fixed in step 12.3.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sf3.schema.skill_node import SkillNode

_DOMAIN_TAG_PREFIX = "domain:"


class DomainLens:
    """Lens focusing on ``SkillNode.domain``.

    ``get`` / ``set`` operate on the ``domain`` *field* directly
    (Pydantic attribute), and satisfy the three classical lens laws.

    ``effective`` is a **derived getter** that falls back to the first
    ``domain:*`` tag when the field is ``None``.  ``sync_payload`` uses
    it to patch a serialised payload dict so the blob matches the
    structured column — call it once before DB write.
    """

    # ── Core lens pair (field-level) ────────────────────────────

    @staticmethod
    def get(node: SkillNode) -> str | None:
        """Read ``node.domain``."""
        return node.domain

    @staticmethod
    def set(node: SkillNode, value: str | None) -> SkillNode:
        """Write ``node.domain`` and return the *same* (mutated) node."""
        node.domain = value
        return node

    # ── Derived helpers ─────────────────────────────────────────

    @staticmethod
    def effective(node: SkillNode) -> str | None:
        """Compute the effective domain: explicit field > first ``domain:*`` tag.

        This mirrors the tag-extraction logic in
        :func:`sf3.storage.sqlite_index._split_tags` so live writes and
        the one-shot migrator agree on what "domain" means.
        """
        if node.domain is not None:
            return node.domain
        for tag in node.tags:
            if isinstance(tag, str) and tag.startswith(_DOMAIN_TAG_PREFIX):
                val = tag[len(_DOMAIN_TAG_PREFIX) :]
                return val or None
        return None

    @staticmethod
    def sync_payload(node: SkillNode, payload: dict) -> str | None:
        """Ensure ``payload["domain"]`` matches the effective domain.

        Returns the effective domain.  Call this **after**
        ``json.loads(node.model_dump_json())`` but **before** writing
        to DB.  This is the single-point-of-truth operation that makes
        the 12.3 soft-drift invariant hold by construction.

        Invariant (tested):
            ``payload["domain"] == DomainLens.effective(node)``
        """
        eff = DomainLens.effective(node)
        payload["domain"] = eff
        return eff
