"""sf3.factory.llm_rewriter — DeepSeek-V4 content / pre / post rewriter.

Sprint 9 Step 2 — the LLM-driven half of :class:`sf3.factory.ContentOptimizer`.
The deterministic R1-R8 lint rules can only re-arrange existing strings; R9
is allowed to ask DeepSeek-V4 (or whichever provider :func:`sf3.llm.get_provider`
returns) to **rewrite** the ``SkillNode.content`` body and the
``SkillNode.symbolic_logic.pre`` / ``.post`` JSON when those fields look
underdeveloped.

Two safety layers cover the rewrite, see Sprint-9-step-1 review §Q4:

* **Type / format safety** — this module's responsibility. Every public
  helper validates the LLM output, drops obviously broken patches before
  returning, and never mutates the SkillNode itself. ``None`` means
  "no usable rewrite this round".
* **Causal score regression** — the ContentOptimizer outer loop's existing
  hill-climb (``if post_score < pre_score - 1e-9: rollback``) is reused
  unmodified. R9 only emits PatchProposals; the loop applies + scores +
  rolls back as needed.

Activation
----------
The rewriter is **off by default**. Call sites must opt in either via:

* ``SF3_LLM_REWRITE=1`` environment variable (turns it on globally), or
* explicitly passing ``enable=True`` to :func:`propose_content_rewrite`.

If activation is on but no provider is reachable / parses correctly, the
helpers swallow the failure and return ``None`` so the rest of the
optimizer round still progresses.
"""

from __future__ import annotations

import json
import os
from typing import Any

from sf3.llm import LLMError, Message, get_provider
from sf3.schema import SkillNode

# ---------------------------------------------------------------------------
# Activation gates
# ---------------------------------------------------------------------------

ENV_FLAG = "SF3_LLM_REWRITE"

# Hard caps so a runaway LLM cannot blow up the on-disk SkillNode.
MAX_CONTENT_LEN = 4000
MIN_CONTENT_LEN = 40

# Bounded JSON dict size for pre / post rewrites — anything larger is the
# LLM hallucinating extra structure.
MAX_PREPOST_KEYS = 20


def is_enabled(*, enable: bool | None = None) -> bool:
    """Return True iff R9 should call the LLM this round."""
    if enable is True:
        return True
    if enable is False:
        return False
    return os.environ.get(ENV_FLAG, "").strip() in ("1", "true", "yes")


# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

_CONTENT_SYSTEM = (
    "You are a senior skill-engineer auditor. You receive a SkillNode "
    "describing a reusable LLM/agent workflow. Your job: rewrite ONLY the "
    "`content` body so it is clearer, more actionable, and preserves every "
    "fact + every step that was already present. NEVER drop trigger keywords, "
    "tags, or numeric facts. NEVER invent new facts. Output exactly one JSON "
    'object with a single key "content" whose value is the rewritten body. '
    "No prose, no markdown fences, no commentary."
)

_PREPOST_SYSTEM = (
    "You are a formal-logic editor. You receive a SkillNode's symbolic_logic "
    "(`pre` and `post` JSON dicts). Your job: tighten the predicates so they "
    "are minimal, unambiguous, and consistent with the SkillNode body. "
    "\n\nHARD RULES (do NOT violate even when you think it improves clarity):\n"
    "1. NEVER REMOVE A KEY. Every key present in the original `pre` MUST appear "
    "in your output `pre`; same for `post`. You may add new keys, change values, "
    "or rename to clearer aliases by KEEPING the original key AND adding the new "
    "alias \u2014 but you may not delete.\n"
    "2. PRESERVE environment-precondition keys (`context_required`, *_required, "
    "*_token_*, *_path*, *_url*, *_sdk*, etc.) verbatim. If you want to add a "
    "specialisation predicate, add it as a NEW key alongside the existing one.\n"
    "3. PRESERVE post artefact paths and side-effect markers (anything ending in "
    "`_path`, `_dir`, `_json`, `side_effects`, `exit_code`). Downstream skills "
    "consume them.\n"
    "\nExample (correct vs incorrect):\n"
    "  before: {\"pre\": {\"context_required\": \"ai_agent_pipeline\"}, "
    "\"post\": {\"produced_artifact\": \"x\"}}\n"
    "  CORRECT  : {\"pre\": {\"context_required\": \"ai_agent_pipeline\", "
    "\"skillgraph_has_conflicts\": true}, \"post\": {\"produced_artifact\": \"x\", "
    "\"conflicts_resolved\": true}}\n"
    "  INCORRECT: {\"pre\": {\"skillgraph_has_conflicts\": true}, "
    "\"post\": {\"conflicts_resolved\": true}}   \u2190 deletes existing keys\n"
    "\nOutput exactly one JSON object with the shape "
    '{"pre": {...}, "post": {...}}. No prose, no markdown fences.'
)


def _content_user_prompt(node: SkillNode) -> str:
    return (
        f"id: {node.id}\n"
        f"validation_score: {node.validation_score}\n"
        f"signal_weight: {node.signal_weight}\n"
        f"trigger_keywords: {node.trigger_keywords}\n"
        f"tags: {node.tags}\n"
        f"---\n"
        f"current content (rewrite this body, JSON-only output):\n"
        f"{node.content}"
    )


def _prepost_user_prompt(node: SkillNode) -> str:
    return (
        f"id: {node.id}\n"
        f"validation_score: {node.validation_score}\n"
        f"---\n"
        f"current content (for context, do not edit):\n"
        f"{node.content[:1200]}\n"
        f"---\n"
        f"current pre  (rewrite, JSON-only output):\n"
        f"{json.dumps(node.symbolic_logic.pre, ensure_ascii=False)}\n"
        f"current post (rewrite, JSON-only output):\n"
        f"{json.dumps(node.symbolic_logic.post, ensure_ascii=False)}"
    )


# ---------------------------------------------------------------------------
# JSON sanitisers
# ---------------------------------------------------------------------------


def _strip_code_fences(text: str) -> str:
    """LLMs love to wrap JSON in ```json ... ``` even when told not to."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        # Drop the opening fence (with or without language tag).
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[: -3]
    return cleaned.strip()


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    """Best-effort JSON object parse — None if anything looks off."""
    try:
        out = json.loads(_strip_code_fences(raw))
    except json.JSONDecodeError:
        return None
    if not isinstance(out, dict):
        return None
    return out


def _sanitise_content(raw_text: str, *, original_content: str) -> str | None:
    """Return a usable content rewrite or None if the LLM output is unusable."""
    obj = _parse_json_object(raw_text)
    if obj is None or "content" not in obj:
        return None
    new_content = obj["content"]
    if not isinstance(new_content, str):
        return None
    new_content = new_content.strip()
    # Reject empty, too-short, or absurdly long bodies.
    if len(new_content) < MIN_CONTENT_LEN or len(new_content) > MAX_CONTENT_LEN:
        return None
    # Reject no-op rewrites (saves an LLM round-trip in the audit log too).
    if new_content == original_content.strip():
        return None
    return new_content


def _sanitise_prepost(
    raw_text: str,
    *,
    original_pre: dict[str, Any],
    original_post: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return ``(pre, post)`` or None if the LLM output is unusable.

    Hard guarantees enforced here (NOT relying on prompt compliance):

    * ``set(new_pre.keys())  ⊇ set(original_pre.keys())``
    * ``set(new_post.keys()) ⊇ set(original_post.keys())``

    The LLM may add keys or rewrite values; it may NOT drop keys. The
    Sprint 9 Step 2 dry-run found GPT-style models silently dropping
    artefact-path keys (``screenshot_2x_png``, ``side_effects`` etc.)
    that downstream SkillNodes still consume — prompt-only mitigation
    proved insufficient, so this rule is enforced in code.
    """
    obj = _parse_json_object(raw_text)
    if obj is None or "pre" not in obj or "post" not in obj:
        return None
    new_pre = obj["pre"]
    new_post = obj["post"]
    if not isinstance(new_pre, dict) or not isinstance(new_post, dict):
        return None
    if not new_pre or not new_post:
        # P0 invariant: pre/post must be non-empty. SymbolicLogic enforces it
        # too — we just bail early so the optimizer doesn't churn.
        return None
    if len(new_pre) > MAX_PREPOST_KEYS or len(new_post) > MAX_PREPOST_KEYS:
        return None
    # HARD GATE: rewriting is strictly additive on keys. A patch that drops
    # any original key is rejected outright — the value may change but the
    # key must remain so downstream consumers are not silently severed.
    if not set(new_pre.keys()).issuperset(original_pre.keys()):
        return None
    if not set(new_post.keys()).issuperset(original_post.keys()):
        return None
    if new_pre == original_pre and new_post == original_post:
        return None  # no-op
    return new_pre, new_post


# ---------------------------------------------------------------------------
# Lock convention (Sprint 10.1)
# ---------------------------------------------------------------------------
#
# A SkillNode whose ``tags`` carries any of the strings below opts the
# corresponding field out of every R9 rewrite. The lock is checked first,
# BEFORE any provider work, so a locked node never causes a network call.
#
#   ``lock:content``   → propose_content_rewrite returns None outright.
#   ``lock:pre``       → propose_pre_post_rewrite returns None outright.
#   ``lock:post``      → propose_pre_post_rewrite returns None outright.
#
# The pre/post rewrite is a single LLM round that produces both halves at
# once, so EITHER half being locked short-circuits the whole call. Locking
# only one of the two is therefore equivalent to locking both — by design.
# Sprint 10 SK-SF3-META carries ``lock:content`` by default to retire the
# Sprint 9 R9-translated-meta-content incident at the source.
LOCK_CONTENT = "lock:content"
LOCK_PRE = "lock:pre"
LOCK_POST = "lock:post"


def is_locked(node: SkillNode, kind: str) -> bool:
    """Return True iff ``node.tags`` contains the matching ``lock:<kind>`` tag.

    ``kind`` must be one of ``content`` / ``pre`` / ``post`` — anything
    else raises ``ValueError`` so a typo in caller code surfaces fast.
    """
    if kind == "content":
        target = LOCK_CONTENT
    elif kind == "pre":
        target = LOCK_PRE
    elif kind == "post":
        target = LOCK_POST
    else:
        raise ValueError(
            f"is_locked kind must be 'content' / 'pre' / 'post', got {kind!r}"
        )
    return target in node.tags


# ---------------------------------------------------------------------------
# Public API used by R9 rules
# ---------------------------------------------------------------------------


def propose_content_rewrite(
    node: SkillNode,
    *,
    enable: bool | None = None,
    timeout_s: float = 30.0,
) -> str | None:
    """Ask the active LLM provider to rewrite ``node.content``.

    Returns the rewritten content body or ``None`` if R9 is disabled, the
    node is locked (``lock:content`` tag), the provider is unreachable, or
    the LLM output failed sanitisation.
    """
    if is_locked(node, "content"):
        return None
    if not is_enabled(enable=enable):
        return None
    try:
        provider = get_provider()
        response = provider.chat(
            [
                Message(role="system", content=_CONTENT_SYSTEM),
                Message(role="user", content=_content_user_prompt(node)),
            ],
            timeout_s=timeout_s,
        )
    except (LLMError, Exception):  # noqa: BLE001 — never break optimizer
        return None
    return _sanitise_content(response.text, original_content=node.content)


def propose_pre_post_rewrite(
    node: SkillNode,
    *,
    enable: bool | None = None,
    timeout_s: float = 30.0,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Ask the active LLM provider to rewrite ``symbolic_logic.pre / .post``.

    Returns a ``(pre, post)`` tuple or ``None`` when R9 is disabled, the
    node is locked (either ``lock:pre`` or ``lock:post`` short-circuits
    the whole call — they share one LLM round), the provider is
    unreachable, or the LLM output failed sanitisation.
    """
    if is_locked(node, "pre") or is_locked(node, "post"):
        return None
    if not is_enabled(enable=enable):
        return None
    try:
        provider = get_provider()
        response = provider.chat(
            [
                Message(role="system", content=_PREPOST_SYSTEM),
                Message(role="user", content=_prepost_user_prompt(node)),
            ],
            timeout_s=timeout_s,
        )
    except (LLMError, Exception):  # noqa: BLE001
        return None
    return _sanitise_prepost(
        response.text,
        original_pre=dict(node.symbolic_logic.pre),
        original_post=dict(node.symbolic_logic.post),
    )
