#!/usr/bin/env python3
"""scripts/migrate_legacy_nodes.py — legacy → v3 SkillNode + ShardManager.

Plan §1 + §3: Sprint 7 ships a one-shot migration from the legacy on-disk
JSON nodes (`~/Desktop/skill_factory/nodes/`) into the v3 ShardManager +
SQLiteIndex. Every legacy node is mapped onto the SkillNode P0 surface; the
mapping is best-effort — anything missing is filled with conservative
defaults so validate_or_waste never raises.

Usage:
    python scripts/migrate_legacy_nodes.py --legacy-dir ~/Desktop/skill_factory/nodes
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

# Make the package importable when run directly.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.llm.mock import MockProvider  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)
from sf3.storage.shard_manager import ShardManager  # noqa: E402
from sf3.storage.sqlite_index import SQLiteIndex  # noqa: E402

LEGACY_DEFAULT = Path("~/Desktop/skill_factory/nodes").expanduser()


def _legacy_to_payload(legacy: dict, *, embed: list[float]) -> dict:
    now = datetime.utcnow()
    sid = legacy.get("id") or hashlib.sha256(
        json.dumps(legacy, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:8].upper()
    if not sid.startswith("SK-"):
        sid = f"SK-{sid}"
    content = legacy.get("content") or legacy.get("title") or "Migrated legacy node"
    pre = legacy.get("pre") or {"legacy_origin": True}
    post = legacy.get("post") or {"migrated": True}
    return {
        "id": sid,
        "content": content,
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": float(legacy.get("validation_score", 0.5)),
        "signal_weight": float(legacy.get("signal_weight", 0.5)),
        "emergence_potential": float(legacy.get("emergence_potential", 0.4)),
        "domain_centrality": float(legacy.get("domain_centrality", 0.0)),
        "rvf_fragments": [],
        "audit_evidence": [AuditEvidence(timestamp=now).model_dump()],
        "collision_candidates": list(legacy.get("collision_candidates", [])),
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "tags": list(legacy.get("tags", [])) + ["migrated"],
        "trigger_keywords": list(legacy.get("trigger_keywords", [])),
        "description": legacy.get("description", ""),
        "created_at": now,
        "updated_at": now,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy nodes to v3.")
    parser.add_argument("--legacy-dir", default=str(LEGACY_DEFAULT))
    parser.add_argument("--limit", type=int, default=0, help="0 = no limit.")
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate only, do not write."
    )
    args = parser.parse_args()

    legacy_dir = Path(args.legacy_dir).expanduser()
    if not legacy_dir.exists():
        print(f"[migrate] legacy dir not found: {legacy_dir}", file=sys.stderr)
        return 0  # exit 0 — nothing to migrate is a no-op success.

    provider = MockProvider()  # offline-safe embedding
    shards = ShardManager()
    index = SQLiteIndex()

    skills, wastes, scanned = 0, 0, 0
    for path in sorted(legacy_dir.rglob("*.json")):
        if args.limit and scanned >= args.limit:
            break
        try:
            legacy = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[migrate] skip {path}: {exc}", file=sys.stderr)
            continue
        scanned += 1
        embed = provider.embed(
            legacy.get("content") or path.stem, dim=384
        )
        payload = _legacy_to_payload(legacy, embed=embed)
        outcome = validate_or_waste(payload)
        if isinstance(outcome, SkillNode):
            if not args.dry_run:
                shards.write(outcome)
                index.upsert(outcome)
            skills += 1
        elif isinstance(outcome, WasteCorpusEntry):
            if not args.dry_run:
                index.upsert_waste(
                    waste_id=outcome.waste_id,
                    origin_skill_id=outcome.origin_skill_id,
                    failure_reason=outcome.failure_reason,
                    status=outcome.status,
                    payload=payload,
                    created_at_iso=outcome.created_at.isoformat(),
                )
            wastes += 1

    print(
        json.dumps(
            {
                "scanned": scanned,
                "skills_migrated": skills,
                "wastes_recorded": wastes,
                "dry_run": args.dry_run,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
