# Prompt: extract_skill_spec

> Used by `factory.neuro_symbolic_gen` (Sprint 3) to extract a structured skill
> spec from a free-form prompt. The output **must** be valid JSON; no prose.

## Input variables

- `{prompt}` — natural-language description of the skill to be created.

## Instruction

You are a SKILL-spec extraction expert. Given a natural-language prompt,
produce a JSON object with exactly this shape:

```json
{
  "id": "<8-hex-uppercase>",
  "content": "<single-sentence summary, ≤120 chars>",
  "neural_repr_seed": "<short token used for embedding seeding>",
  "pre":  { "<pre_condition_key>":  "<value>" },
  "post": { "<post_condition_key>": "<value>" }
}
```

Rules:
1. `pre` and `post` MUST each contain at least one key-value pair (P0
   requirement, plan §4.2.1).
2. Do NOT output anything outside the JSON object — no markdown, no comments.
3. If the prompt is ambiguous, choose the most general interpretation.

## Example

Input: "summarise a research paper into a 5-bullet TLDR"

Output:
```json
{
  "id": "5C9B0E12",
  "content": "Summarise a research paper into a 5-bullet TLDR",
  "neural_repr_seed": "paper-summary-tldr",
  "pre":  { "input_format": "raw_paper_pdf_or_markdown" },
  "post": { "output_format": "5_bullet_summary", "max_bullets": 5 }
}
```
