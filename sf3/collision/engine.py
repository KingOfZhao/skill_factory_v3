"""collision/engine.py — async sharded collision engine (plan §6.5.4).

Plan §6.5.4 (Sprint 6 acceptance, integrated remediation):
  - Shard candidates by hash(collision_candidates) % SHARD_COUNT
  - Each shard runs in its own asyncio task (no SQL global lock)
  - Schedule shards in priority order (high signal_weight first)
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

from sf3.collision.subgraph_collide import SubgraphCollider
from sf3.schema import CollisionRecord, SkillNode

SHARD_COUNT = 10


def _shard_id(skill: SkillNode) -> int:
    """Deterministic shard id from collision_candidates."""
    key = tuple(sorted(skill.collision_candidates))
    return hash(key) % SHARD_COUNT


def _pair_up(nodes: list[SkillNode]) -> list[tuple[SkillNode, SkillNode]]:
    """Pair every node with one collision_candidate (if any)."""
    by_id = {n.id: n for n in nodes}
    pairs: list[tuple[SkillNode, SkillNode]] = []
    seen: set[tuple[str, str]] = set()
    for n in nodes:
        for cand in n.collision_candidates:
            partner = by_id.get(cand)
            if partner is None or partner.id == n.id:
                continue
            key = tuple(sorted((n.id, partner.id)))
            if key in seen:
                continue
            seen.add(key)
            pairs.append((n, partner))
    return pairs


async def _process_shard(
    shard_id: int, pairs: list[tuple[SkillNode, SkillNode]]
) -> list[CollisionRecord]:
    """Process one shard's pre-computed pairs (no global lock contention)."""
    collider = SubgraphCollider()
    return [collider.collide(a, b) for a, b in pairs]


def _pair_shard_id(pair: tuple[SkillNode, SkillNode], shard_count: int) -> int:
    """Deterministic shard id for a pair, derived from sorted (id_a, id_b)."""
    a, b = pair
    key = tuple(sorted((a.id, b.id)))
    return hash(key) % shard_count


async def run_batch(
    nodes: Iterable[SkillNode],
    *,
    shard_count: int = SHARD_COUNT,
) -> list[CollisionRecord]:
    """Run one collision pass over ``nodes`` (plan §6.5.4).

    Pipeline:
      1. Pair every node with each ``collision_candidate`` (deduplicated).
      2. Bucket pairs into ``shard_count`` shards (consistent hash).
      3. Schedule shards by priority (highest signal_weight first).
      4. Each shard runs concurrently via ``asyncio.gather`` — no global lock.
    """
    nodes = list(nodes)
    if not nodes:
        return []

    # 1. Pair every node with its collision_candidates (top-level — pairs
    #    cross node-shards happily because we shard *pairs*, not nodes).
    pairs = _pair_up(nodes)
    if not pairs:
        return []

    # 2. Bucket pairs by stable hash of the sorted pair-key.
    shards: dict[int, list[tuple[SkillNode, SkillNode]]] = {}
    for pair in pairs:
        sid = _pair_shard_id(pair, shard_count)
        shards.setdefault(sid, []).append(pair)

    # 3. Schedule shards by max-signal priority (high signal first).
    sorted_shards = sorted(
        shards.items(),
        key=lambda kv: -max(
            (max(a.signal_weight, b.signal_weight) for a, b in kv[1]),
            default=0.0,
        ),
    )

    # 4. Run shards concurrently.
    tasks = [
        asyncio.create_task(_process_shard(sid, ps)) for sid, ps in sorted_shards
    ]
    out_lists = await asyncio.gather(*tasks)
    return [rec for shard in out_lists for rec in shard]
