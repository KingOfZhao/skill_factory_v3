"""Sprint 4 — 7 CAF-system papers smoke + algorithm checks."""

from __future__ import annotations

import pytest

from sf3.papers import PAPER_REGISTRY  # noqa: F401
from sf3.papers.dca import DeepCrossAttention
from sf3.papers.dca import smoke_test as dca_smoke
from sf3.papers.deepseek_mhc import MHCConstraint
from sf3.papers.deepseek_mhc import smoke_test as mhc_smoke
from sf3.papers.mosa import MoSARouter
from sf3.papers.mosa import smoke_test as mosa_smoke
from sf3.papers.mudd_former import MUDDFormer
from sf3.papers.mudd_former import smoke_test as mudd_smoke
from sf3.papers.seer_attention import SeerGate
from sf3.papers.seer_attention import smoke_test as seer_smoke
from sf3.papers.sparge_attn import SparseRouter
from sf3.papers.sparge_attn import smoke_test as sparge_smoke
from sf3.papers.spc_net import SPCNet
from sf3.papers.spc_net import smoke_test as spc_smoke


@pytest.mark.parametrize(
    "module_id",
    ["dca", "mudd_former", "deepseek_mhc", "mosa",
     "seer_attention", "sparge_attn", "spc_net"],
)
def test_caf_paper_registered(module_id: str) -> None:
    # Touching modules above triggered the registration side effects.
    from sf3.papers import (  # noqa: F401  # noqa: F401
        dca,
        deepseek_mhc,
        mosa,
        mudd_former,
        seer_attention,
        sparge_attn,
        spc_net,
    )

    assert module_id in PAPER_REGISTRY


def test_caf_verified_papers_have_real_arxiv() -> None:
    """Step 12.1 invariant: only DCA + MUDDFormer carry a real
    ``arxiv_id``; the other 5 CAF modules are inspired-by and must
    not claim a paper."""
    assert PAPER_REGISTRY["dca"].arxiv_id == "2502.06785"
    assert PAPER_REGISTRY["mudd_former"].arxiv_id == "2502.12082"
    for inspired_by in (
        "deepseek_mhc",
        "mosa",
        "seer_attention",
        "sparge_attn",
        "spc_net",
    ):
        assert PAPER_REGISTRY[inspired_by].arxiv_id is None


# ---------------------------------------------------------------------------
# DCA
# ---------------------------------------------------------------------------


def test_dca_attend_zeros_below_rank_threshold() -> None:
    out = DeepCrossAttention(ratio=0.5).attend([1.0, 2.0, 0.5, 3.0])
    # Half of 4 = 2 keep -> 2 zeros expected
    zeros = [w for w in out if w == 0.0]
    assert len(zeros) == 2


def test_dca_smoke() -> None:
    assert "weights" in dca_smoke()


# ---------------------------------------------------------------------------
# MUDDFormer
# ---------------------------------------------------------------------------


def test_mudd_route_dimishing_weights() -> None:
    ch = MUDDFormer(channels=4).route(1.0)
    assert len(ch) == 4 and ch[0] > ch[1] > ch[2] > ch[3]


def test_mudd_smoke() -> None:
    assert "channels" in mudd_smoke()


# ---------------------------------------------------------------------------
# MHCConstraint (Sinkhorn)
# ---------------------------------------------------------------------------


def test_mhc_normalize_doubly_stochastic() -> None:
    out = MHCConstraint(n_iter=20).normalize([[1.0, 2.0], [3.0, 4.0]])
    # Row sums close to 1
    for row in out:
        assert abs(sum(row) - 1.0) < 0.05
    # Col sums close to 1
    for j in range(2):
        assert abs(sum(out[i][j] for i in range(2)) - 1.0) < 0.05


def test_mhc_smoke() -> None:
    assert "normalized" in mhc_smoke()


# ---------------------------------------------------------------------------
# MoSA
# ---------------------------------------------------------------------------


def test_mosa_select_top_k() -> None:
    idx = MoSARouter(k_values={"top_k": 3}).select([0.1, 0.9, 0.5, 0.3, 0.7])
    assert idx == [1, 4, 2]  # sorted descending: 0.9, 0.7, 0.5


def test_mosa_smoke() -> None:
    assert "selected" in mosa_smoke()


# ---------------------------------------------------------------------------
# SeerGate
# ---------------------------------------------------------------------------


def test_seer_filter_threshold() -> None:
    kept = SeerGate(threshold=0.4).filter([("a", 0.1), ("b", 0.6)])
    assert kept == [("b", 0.6)]


def test_seer_smoke() -> None:
    assert "kept" in seer_smoke()


# ---------------------------------------------------------------------------
# SparseRouter
# ---------------------------------------------------------------------------


def test_sparge_round_robin() -> None:
    routed = SparseRouter(channels=2).route(["a", "b", "c", "d"])
    assert routed == {0: ["a", "c"], 1: ["b", "d"]}


def test_sparge_smoke() -> None:
    assert "routed" in sparge_smoke()


# ---------------------------------------------------------------------------
# SPCNet
# ---------------------------------------------------------------------------


def test_spcnet_progress_in_unit_interval() -> None:
    out = SPCNet(recall_cycle=10).curriculum_adjust([0], [], {0: ["x"]}, t=3)
    assert 0.0 <= out["curriculum_progress"] <= 1.0


def test_spcnet_smoke() -> None:
    assert "out" in spc_smoke()
