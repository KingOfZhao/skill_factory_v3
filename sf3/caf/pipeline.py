"""caf/pipeline.py — async 4-layer CAF pipeline (plan §6.5.2).

Plan §6.5.2 (Sprint 4 acceptance: 100 SkillNodes < 2s parallel):
Layer 1-3 run in parallel via :func:`asyncio.gather` (the original report had
a missing-await bug — fixed here per the v3.2 plan); Layer 4 is serial post.

Default batch_size=100, queue_depth=1000 (plan §6.5.2).
"""

from __future__ import annotations

import asyncio

from sf3.caf.layer1_sparse import Layer1Sparse
from sf3.caf.layer2_gate import Layer2Gate
from sf3.caf.layer3_router import Layer3Router
from sf3.caf.layer4_curriculum import Layer4Curriculum
from sf3.schema import SkillNode


async def process_batch(
    nodes: list[SkillNode],
    *,
    t: int = 0,
    top_k: int = 8,
    threshold: float = 0.5,
    channels: int = 4,
    recall_cycle: int = 100,
) -> list[SkillNode]:
    """Run the 4-layer pipeline on a single batch (plan §6.5.2)."""
    if not nodes:
        return []
    l1 = Layer1Sparse(top_k=top_k)
    l2 = Layer2Gate(threshold=threshold)
    l3 = Layer3Router(channels=channels)
    l4 = Layer4Curriculum(recall_cycle=recall_cycle)

    # Layer 1-3 truly parallel (asyncio.gather + to_thread).
    layer1, layer2, layer3 = await asyncio.gather(
        asyncio.to_thread(l1.select, nodes),
        asyncio.to_thread(l2.filter, nodes),
        asyncio.to_thread(l3.route, nodes),
    )
    # Layer 4 serial post (depends on all three).
    return l4.curriculum_adjust(layer1, layer2, layer3, t)


async def process_pipeline(
    all_nodes: list[SkillNode],
    *,
    batch_size: int = 100,
    queue_depth: int = 1000,
    **kwargs,
) -> list[SkillNode]:
    """Stream-process a large list of nodes through the 4-layer pipeline."""
    if not all_nodes:
        return []
    sem = asyncio.Semaphore(max(1, queue_depth // batch_size))
    batches = [all_nodes[i : i + batch_size] for i in range(0, len(all_nodes), batch_size)]

    async def _worker(batch: list[SkillNode], t: int) -> list[SkillNode]:
        async with sem:
            return await process_batch(batch, t=t, **kwargs)

    tasks = [_worker(b, t) for t, b in enumerate(batches)]
    out_lists = await asyncio.gather(*tasks)
    return [n for batch in out_lists for n in batch]
