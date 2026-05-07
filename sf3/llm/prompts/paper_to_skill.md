# Prompt: paper_to_skill

> Used by `harvester.paper_to_skill` (Sprint 2, plan §7) to convert a
> harvested arxiv paper into a SkillNode payload.

## Input variables

- `{title}`       — paper title
- `{arxiv_id}`    — e.g. 2509.12345
- `{venue}`       — arxiv | ICML | NeurIPS | ICLR | …
- `{abstract}`    — paper abstract
- `{method}`      — extracted methods section (≤2000 chars)

## Instruction

You are a SKILL extraction expert. From the paper above, produce a JSON
object with the SkillNode P0 surface (plan §4.2). Output ONLY this JSON:

```json
{
  "id": "SK-<8-hex>",
  "content": "<one-sentence reusable skill, ≤140 chars>",
  "neural_repr_seed": "<short token for embedding>",
  "pre":  { "context_required": "<...>" },
  "post": { "produced_artifact": "<...>" },
  "validation_score": <float in [0,1]>,
  "signal_weight": <float in [0,1]>,
  "emergence_potential": <float in [0,1]>,
  "domain_centrality": <float in [0,1]>,
  "trigger_keywords": ["<kw1>", "<kw2>", "<kw3>"],
  "synthesis_method": "paper_harvest",
  "source_data_type": "paper_harvest",
  "rationale": "<≤200 chars why this skill is worth keeping>"
}
```

Rules
-----
1. `pre` and `post` must each have ≥ 1 key (P0 requirement).
2. `validation_score` reflects the paper's experimental rigor.
3. `signal_weight` reflects how broadly applicable the skill is.
4. `emergence_potential` reflects whether the skill enables compositional novel
   behavior (high = composable; low = domain-specific).
5. `domain_centrality` is your best estimate of the skill's PageRank centrality
   in the existing SkillGraph (0 if you don't know).
6. Output JSON only — no surrounding markdown.

## Paper

Title:    {title}
Arxiv ID: {arxiv_id}
Venue:    {venue}
Abstract: {abstract}
Method:   {method}
