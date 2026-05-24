"""Property tests for DomainLens (step 13.1).

Three classical lens laws plus the sync_payload consistency guarantee.
"""

from __future__ import annotations

import copy
import json

from hypothesis import given, settings
from hypothesis import strategies as st

from sf3.schema import SkillNode
from sf3.schema.optics import DomainLens
from tests.fixtures.mini_skill_nodes import minimal_p0

# ---------------------------------------------------------------------------
# Strategy: lightweight SkillNode with randomised domain / tags
# ---------------------------------------------------------------------------

_DOMAIN_VALUES = st.one_of(
    st.none(),
    st.text(
        alphabet=st.characters(whitelist_categories=("L", "N", "P")),
        min_size=1,
        max_size=40,
    ),
)

_TAG = st.one_of(
    st.text(min_size=1, max_size=30),
    st.builds(lambda s: f"domain:{s}", st.text(min_size=1, max_size=20)),
    st.builds(lambda s: f"lock:{s}", st.text(min_size=1, max_size=20)),
)


@st.composite
def skill_nodes(draw: st.DrawFn) -> SkillNode:
    """Generate a SkillNode with randomised domain and tags."""
    base = minimal_p0()
    base["domain"] = draw(_DOMAIN_VALUES)
    base["tags"] = draw(st.lists(_TAG, max_size=6))
    return SkillNode(**base)


# ---------------------------------------------------------------------------
# Lens law 1 — set-get:  get(set(n, v)) == v
# ---------------------------------------------------------------------------


@given(node=skill_nodes(), value=_DOMAIN_VALUES)
@settings(max_examples=200)
def test_lens_set_get(node: SkillNode, value: str | None) -> None:
    """Setting a value then getting it back yields the original value."""
    DomainLens.set(node, value)
    assert DomainLens.get(node) == value


# ---------------------------------------------------------------------------
# Lens law 2 — set-set:  set(set(n, v1), v2) == set(n, v2)
# ---------------------------------------------------------------------------


@given(node=skill_nodes(), v1=_DOMAIN_VALUES, v2=_DOMAIN_VALUES)
@settings(max_examples=200)
def test_lens_set_set(node: SkillNode, v1: str | None, v2: str | None) -> None:
    """A second set overwrites the first — last writer wins."""
    DomainLens.set(DomainLens.set(node, v1), v2)
    assert DomainLens.get(node) == v2


# ---------------------------------------------------------------------------
# Lens law 3 — get-set (no-op round-trip):  set(n, get(n)) == n
# ---------------------------------------------------------------------------


@given(node=skill_nodes())
@settings(max_examples=200)
def test_lens_get_set(node: SkillNode) -> None:
    """Putting back what you got is a no-op."""
    before = copy.deepcopy(node)
    DomainLens.set(node, DomainLens.get(node))
    assert node.model_dump() == before.model_dump()


# ---------------------------------------------------------------------------
# sync_payload guarantee
# ---------------------------------------------------------------------------


@given(node=skill_nodes())
@settings(max_examples=200)
def test_sync_payload_matches_effective(node: SkillNode) -> None:
    """After sync_payload, payload['domain'] == effective(node)."""
    payload = json.loads(node.model_dump_json())
    DomainLens.sync_payload(node, payload)
    assert payload["domain"] == DomainLens.effective(node)


@given(node=skill_nodes())
@settings(max_examples=200)
def test_sync_payload_idempotent(node: SkillNode) -> None:
    """Calling sync_payload twice produces the same result."""
    payload = json.loads(node.model_dump_json())
    d1 = DomainLens.sync_payload(node, payload)
    d2 = DomainLens.sync_payload(node, payload)
    assert d1 == d2
    assert payload["domain"] == d1


# ---------------------------------------------------------------------------
# effective() semantics
# ---------------------------------------------------------------------------


def test_effective_prefers_field_over_tag() -> None:
    """When both field and tag exist, the field wins."""
    base = minimal_p0()
    base["domain"] = "from_field"
    base["tags"] = ["domain:from_tag"]
    node = SkillNode(**base)
    assert DomainLens.effective(node) == "from_field"


def test_effective_falls_back_to_tag() -> None:
    """When the field is None, effective reads the first domain tag."""
    base = minimal_p0()
    base["domain"] = None
    base["tags"] = ["misc", "domain:from_tag", "domain:ignored"]
    node = SkillNode(**base)
    assert DomainLens.effective(node) == "from_tag"


def test_effective_returns_none_when_no_source() -> None:
    """When neither field nor tag provides a domain, return None."""
    base = minimal_p0()
    base["domain"] = None
    base["tags"] = ["misc", "lock:approved"]
    node = SkillNode(**base)
    assert DomainLens.effective(node) is None
