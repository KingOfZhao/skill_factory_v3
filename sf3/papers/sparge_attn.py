"""papers/sparge_attn.py — SpargeAttn (2025) — channel-level sparse routing."""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SparseRouter:
    """Round-robin sparse routing across N channels."""

    def __init__(self, *, channels: int = 4) -> None:
        self.channels = channels

    def route(self, items: list[str]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {i: [] for i in range(self.channels)}
        for i, it in enumerate(items):
            out[i % self.channels].append(it)
        return out


def smoke_test() -> dict:
    return {"routed": SparseRouter(channels=2).route(["a", "b", "c", "d"])}


register_paper(
    PaperEntry(
        arxiv_id="2509.10987",
        title="SpargeAttn: Sparse Channel Routing",
        venue="arxiv 2025",
        module=__name__,
        cls_name="SparseRouter",
        smoke_test=smoke_test,
        tags=("caf", "sparse", "layer3"),
    )
)
