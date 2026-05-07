"""papers/mesu_replay.py — MESU 2025 — replay buffer for RVF fragments."""

from __future__ import annotations

from collections import deque

from sf3.papers._registry import PaperEntry, register_paper


class MESUReplayBuffer:
    """A bounded ring buffer for RVF fragments (FIFO eviction)."""

    def __init__(self, *, capacity: int = 1024) -> None:
        self.capacity = capacity
        self._buf: deque = deque(maxlen=capacity)

    def push(self, fragment: dict) -> int:
        slot = len(self._buf) % self.capacity
        self._buf.append((slot, fragment))
        return slot

    def sample(self, n: int = 1) -> list[dict]:
        items = list(self._buf)
        if not items:
            return []
        # Simple deterministic sample: take the last n items.
        return [it[1] for it in items[-n:]]

    def __len__(self) -> int:
        return len(self._buf)


def smoke_test() -> dict:
    buf = MESUReplayBuffer(capacity=4)
    for i in range(6):
        buf.push({"i": i})
    return {"len": len(buf), "tail": buf.sample(3)}


register_paper(
    PaperEntry(
        arxiv_id="2503.05544",
        title="MESU — Memory-Efficient Sampling Update",
        venue="arxiv 2025",
        module=__name__,
        cls_name="MESUReplayBuffer",
        smoke_test=smoke_test,
        tags=("rvf", "structural", "replay"),
    )
)
