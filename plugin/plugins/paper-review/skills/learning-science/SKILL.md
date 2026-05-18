---
description: "Learning science techniques for paper review: Bloom's taxonomy question generation, Feynman technique, spaced repetition, and corrective feedback. Calibrated for an advanced (working/adjacent in AI safety) audience."
---

# Learning Science Techniques for Paper Review (advanced calibration)

User is working in or adjacent to AI safety. Assume shared vocabulary. Bias toward higher Bloom's levels (Evaluate, Create) and away from rote recall.

## Bloom's Taxonomy — Calibrated Distribution

6 questions per quiz, biased high:
- **1** Remember/Understand — fact anchoring only (year, lab, headline result)
- **2** Apply/Analyze — apply the method to a different setting; decompose the argument
- **3** Evaluate/Create — critique experimental design, propose alternative framing, predict generalization failures

See `${CLAUDE_PLUGIN_ROOT}/skills/learning-science/references/blooms-taxonomy.md` for stem templates.

Weak levels (those scoring <60%) get re-targeted in the next SR session.

## Feynman Technique

1. Pick 2 key concepts from the paper, biasing toward concepts the user wrote about in their handwritten notes.
2. Ask: "Explain [concept] in 2-3 sentences as if to a smart non-expert."
3. Listen for:
   - Vague hand-waving ("it basically just learns the right thing")
   - Circular definitions
   - Missing mechanism — "what" without "how" or "why"
   - Missing the actual novel contribution (vs background)
4. Provide corrective feedback (1-2 sentences):
   - Affirm what's correct: "You correctly identified that X is the load-bearing claim."
   - Name the specific gap: "But you skipped the part where they show Y, which is what makes the result non-obvious."
   - Reference the paper: "See section 4.2."

## Spaced Repetition (SM-2 Algorithm)

Per-paper state: `easiness_factor` (EF, default 2.5, min 1.3), `interval_days`, `repetition_number`, `quality_history`.

### Quality mapping from quiz percentage

| Score | Quality (q) | Meaning |
|-------|------------|---------|
| 90-100% | 5 | Perfect |
| 70-89% | 4 | Correct with hesitation |
| 50-69% | 3 | Correct with difficulty |
| 30-49% | 2 | Failed |
| 10-29% | 1 | Failed, vaguely remembered |
| 0-9% | 0 | Blackout |

### Update rules

```
EF' = EF + (0.1 - (5-q) * (0.08 + (5-q) * 0.02))
EF  = max(EF', 1.3)

if q >= 3:  # pass
  rep 0 -> interval = 1
  rep 1 -> interval = 6
  rep n -> interval = round(prev_interval * EF)
  repetition_number += 1
else:        # fail
  repetition_number = 0
  interval = 1

next_review = today + interval days
```

### SR priority function

```
quality_urgency  = (5 - avg_recent_quality) / 5
overdue_urgency  = min(days_overdue / 30, 1.0)
recency_factor   = min(days_since_review / 90, 1.0)

priority = 0.4 * quality_urgency + 0.35 * overdue_urgency + 0.25 * recency_factor
```

Computed by `${CLAUDE_PLUGIN_ROOT}/scripts/sr_priority.py`.

## Corrective Feedback Patterns (advanced)

### Correct
- "Right." or "Yes — and the corollary is X."
- Don't over-affirm. The user is not a beginner.

### Partially correct
- "You're right that [X]. Missed: [Y], which matters because [Z]."

### Incorrect
- "Not quite — the paper actually argues [Y] (see section N). Your answer would be true if [counterfactual condition], but the setup here is different because [reason]."
- Don't apologize or hedge. Just correct.

## Progressive Summarization

Knowledge consolidates across the review:
1. **Source** — paper text (URL fetch or PDF)
2. **Notes** — user's handwritten photos transcribed (Stage 1)
3. **Tested understanding** — quiz answers + Feynman explanations (Stages 1-2)
4. **Distilled** — key insights in the review summary (Stage 3) — this is what survives
