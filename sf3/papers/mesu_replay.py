"""papers/mesu_replay.py — 回放缓冲区 (RVF fragment 队列采样).

A bounded FIFO buffer of RVF fragments with random sampling. Used
by the RVF re-injection pipeline.

参考思路: MESU 的内存高效采样思路 — 本模块是一个轻量环形缓
冲区, 不是论文实现的 1:1 复现.
"""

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
        module_id="mesu_replay",
        title="回放缓冲区 (RVF fragment 队列采样)",
        cls_name="MESUReplayBuffer",
        module=__name__,
        reference_note="参考 MESU 的内存高效采样思路",
        smoke_test=smoke_test,
        tags=("rvf", "structural", "replay"),
    )
)
