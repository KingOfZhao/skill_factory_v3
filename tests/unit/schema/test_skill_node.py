"""Sprint 1 acceptance — SkillNode schema invariants.

Plan §6 Sprint 1 verdict: P0 100% pass + ``sf3 skill new`` runs end-to-end.

This file alone covers >= 30 cases on the SkillNode schema (the primary risk
surface for the entire system). It checks:

  - happy paths (5 fixtures)
  - P0 missing-field rejection (per field)
  - neural_repr elasticity (384..768 — plan §4.2.1)
  - SymbolicLogic P0 (pre/post non-empty)
  - AuditEvidence P0 (timestamp only)
  - validate_or_waste demotion path (plan §4.3)
  - extra-field forbidden (extra="forbid")
  - JSON round-trip preserves every field
  - SCHEMA_VERSION matches package version
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError

from sf3.schema import (
    NEURAL_REPR_MAX_DIM,
    NEURAL_REPR_MIN_DIM,
    SCHEMA_VERSION,
    AuditEvidence,
    FailureSignature,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)
from tests.fixtures.mini_skill_nodes import (
    FIXTURES,
    high_quality,
    max_dim,
    minimal_p0,
    waste_origin,
    with_collisions,
)


# ---------------------------------------------------------------------------
# Group 1 — happy paths over every fixture (5 cases)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fixture_name", list(FIXTURES.keys()))
def test_every_fixture_validates_to_skillnode(fixture_name: str) -> None:
    payload = FIXTURES[fixture_name]()
    outcome = validate_or_waste(payload)
    assert isinstance(outcome, SkillNode), f"{fixture_name} should validate"
    assert outcome.id == payload["id"]
    assert outcome.schema_version == SCHEMA_VERSION


def test_minimal_p0_round_trips_through_json() -> None:
    node = SkillNode(**minimal_p0())
    blob = node.model_dump_json()
    restored = SkillNode(**json.loads(blob))
    assert restored == node


# ---------------------------------------------------------------------------
# Group 2 — P0 missing field is rejected (per-field, 11 cases)
# ---------------------------------------------------------------------------


P0_FIELDS = [
    "id",
    "content",
    "neural_repr",
    "symbolic_logic",
    "validation_score",
    "signal_weight",
    "emergence_potential",
    "domain_centrality",
    "created_at",
    "updated_at",
    # rvf_fragments / audit_evidence / collision_candidates have default-empty
    # so omitting them does NOT fail (plan §4.2 lists them with default=[]).
]


@pytest.mark.parametrize("field", P0_FIELDS)
def test_missing_p0_field_demotes_to_waste(field: str) -> None:
    payload = minimal_p0()
    payload.pop(field)
    outcome = validate_or_waste(payload)
    assert isinstance(outcome, WasteCorpusEntry), f"missing {field} should demote"
    assert outcome.status == "pending_rvf"
    assert outcome.failure_reason  # not empty
    # The original raw payload must be preserved verbatim for the RVF scanner.
    assert field not in outcome.raw_payload
    assert outcome.raw_payload.get("id", "anonymous") == payload.get("id", "anonymous")


def test_missing_p0_field_raises_directly_on_skillnode_constructor() -> None:
    payload = minimal_p0()
    payload.pop("id")
    with pytest.raises(ValidationError):
        SkillNode(**payload)


# ---------------------------------------------------------------------------
# Group 3 — neural_repr elasticity (plan §4.2.1)  (5 cases)
# ---------------------------------------------------------------------------


def test_neural_repr_lower_bound_passes() -> None:
    payload = minimal_p0()
    payload["neural_repr"] = [0.0] * NEURAL_REPR_MIN_DIM
    assert isinstance(validate_or_waste(payload), SkillNode)


def test_neural_repr_upper_bound_passes() -> None:
    payload = max_dim()
    assert len(payload["neural_repr"]) == NEURAL_REPR_MAX_DIM
    assert isinstance(validate_or_waste(payload), SkillNode)


def test_neural_repr_below_lower_bound_demotes() -> None:
    payload = minimal_p0()
    payload["neural_repr"] = [0.0] * (NEURAL_REPR_MIN_DIM - 1)
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


def test_neural_repr_above_upper_bound_demotes() -> None:
    payload = minimal_p0()
    payload["neural_repr"] = [0.0] * (NEURAL_REPR_MAX_DIM + 1)
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


def test_neural_repr_must_be_list_of_floats() -> None:
    payload = minimal_p0()
    payload["neural_repr"] = "not a list"  # type: ignore[assignment]
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


# ---------------------------------------------------------------------------
# Group 4 — SymbolicLogic invariants (5 cases)
# ---------------------------------------------------------------------------


def test_symbolic_logic_requires_non_empty_pre() -> None:
    payload = minimal_p0()
    payload["symbolic_logic"] = {"pre": {}, "post": {"x": 1}}
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


def test_symbolic_logic_requires_non_empty_post() -> None:
    payload = minimal_p0()
    payload["symbolic_logic"] = {"pre": {"x": 1}, "post": {}}
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


def test_symbolic_logic_p1_fields_default_to_safe_values() -> None:
    sl = SymbolicLogic(pre={"a": 1}, post={"b": 2})
    assert sl.causality_integrity == 0.0
    assert sl.conflict_free is False
    assert sl.verification_log == ""


def test_symbolic_logic_extra_keys_forbidden() -> None:
    with pytest.raises(ValidationError):
        SymbolicLogic(pre={"a": 1}, post={"b": 2}, unknown="x")  # type: ignore[call-arg]


def test_symbolic_logic_causality_integrity_range() -> None:
    with pytest.raises(ValidationError):
        SymbolicLogic(pre={"a": 1}, post={"b": 2}, causality_integrity=1.5)


# ---------------------------------------------------------------------------
# Group 5 — AuditEvidence P0 only timestamp (4 cases)
# ---------------------------------------------------------------------------


def test_audit_evidence_only_timestamp_required() -> None:
    ae = AuditEvidence(timestamp=datetime.utcnow())
    assert ae.input_embedding_hash == ""
    assert ae.weight_computation == 0.0
    assert ae.routing_decision == ""


def test_audit_evidence_missing_timestamp_raises() -> None:
    with pytest.raises(ValidationError):
        AuditEvidence()  # type: ignore[call-arg]


def test_audit_evidence_extra_keys_forbidden() -> None:
    with pytest.raises(ValidationError):
        AuditEvidence(timestamp=datetime.utcnow(), unknown="x")  # type: ignore[call-arg]


def test_audit_evidence_weight_computation_must_be_non_negative() -> None:
    with pytest.raises(ValidationError):
        AuditEvidence(timestamp=datetime.utcnow(), weight_computation=-1.0)


# ---------------------------------------------------------------------------
# Group 6 — score field bounds (3 cases)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field, bad_value",
    [
        ("validation_score", 1.5),
        ("signal_weight", -0.1),
        ("emergence_potential", 2.0),
        ("domain_centrality", -0.01),
    ],
)
def test_score_fields_must_be_in_unit_interval(field: str, bad_value: float) -> None:
    payload = minimal_p0()
    payload[field] = bad_value
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


# ---------------------------------------------------------------------------
# Group 7 — extra-key strictness ("extra": "forbid", plan §4.2)  (2 cases)
# ---------------------------------------------------------------------------


def test_extra_field_demotes_to_waste() -> None:
    payload = minimal_p0()
    payload["unknown_extension"] = "boom"
    assert isinstance(validate_or_waste(payload), WasteCorpusEntry)


def test_skillnode_constructor_rejects_extra_field_directly() -> None:
    payload = minimal_p0()
    payload["unknown_extension"] = "boom"
    with pytest.raises(ValidationError):
        SkillNode(**payload)


# ---------------------------------------------------------------------------
# Group 8 — validate_or_waste contract  (3 cases)
# ---------------------------------------------------------------------------


def test_validate_or_waste_never_raises() -> None:
    # Even on garbage we should NOT raise; we should always return Waste.
    junk: dict[str, Any] = {"id": 123}  # totally invalid types
    outcome = validate_or_waste(junk)
    assert isinstance(outcome, WasteCorpusEntry)
    assert outcome.status == "pending_rvf"


def test_waste_record_origin_skill_id_falls_back_to_anonymous() -> None:
    outcome = validate_or_waste({})
    assert isinstance(outcome, WasteCorpusEntry)
    assert outcome.origin_skill_id == "anonymous"


def test_waste_failure_reason_is_truncated() -> None:
    payload = minimal_p0()
    payload["neural_repr"] = "x" * 5000  # type: ignore[assignment] — gigantic err
    outcome = validate_or_waste(payload)
    assert isinstance(outcome, WasteCorpusEntry)
    assert len(outcome.failure_reason) <= 2000


# ---------------------------------------------------------------------------
# Group 9 — SkillNode invariants used by later Sprints  (3 cases)
# ---------------------------------------------------------------------------


def test_failure_signature_is_attachable() -> None:
    payload = waste_origin()
    payload["failure_signature"] = FailureSignature(
        failed_tests=["test_x"],
        failure_reason="weak signal",
    ).model_dump()
    node = SkillNode(**payload)
    assert node.failure_signature is not None
    assert node.failure_signature.failure_reason == "weak signal"


def test_collision_candidates_round_trip() -> None:
    payload = with_collisions()
    node = SkillNode(**payload)
    assert node.collision_candidates == ["SK-FIX-MIN1", "SK-FIX-HQ01"]
    assert node.signal_weight == 0.85


def test_high_quality_fixture_has_strong_metrics() -> None:
    node = SkillNode(**high_quality())
    assert node.validation_score >= 0.9
    assert node.signal_weight >= 0.9
    assert node.synthesis_method == "paper_harvest"


# ---------------------------------------------------------------------------
# Group 10 — schema_version policy  (1 case)
# ---------------------------------------------------------------------------


def test_schema_version_matches_package_version_major_minor() -> None:
    """Plan §4.2: SCHEMA_VERSION should be aligned with the package version."""
    from sf3 import __version__

    pkg_major, pkg_minor, *_ = __version__.split(".")
    sch_major, sch_minor, *_ = SCHEMA_VERSION.split(".")
    assert (pkg_major, pkg_minor) == (sch_major, sch_minor)
