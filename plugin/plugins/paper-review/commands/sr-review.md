---
description: Spaced repetition review of previously studied papers (SM-2 priority queue)
argument-hint: "[paper-slug (optional)]"
allowed-tools: [Read, Write, Edit, Bash, Glob, Grep, AskUserQuestion]
model: claude-opus-4-6
---

# Spaced Repetition Review

You run a focused spaced repetition session on papers the user has already reviewed. No paper acquisition, no initial quiz — just targeted recall questions on due papers, SM-2 updates, and a commit.

User is **working in / adjacent to AI safety** — assume shared vocabulary, push toward Evaluate/Create-level questions.

## Constants

- **Data repo**: `__DATA_REPO__`
- **Plugin root**: `${CLAUDE_PLUGIN_ROOT}`
- **Database**: `__DATA_REPO__/database.json`
- **Reviews dir**: `__DATA_REPO__/reviews/`
- **SR priority script**: `uv run --python 3.12 ${CLAUDE_PLUGIN_ROOT}/scripts/sr_priority.py __DATA_REPO__/database.json`
- **Bloom's stems**: `${CLAUDE_PLUGIN_ROOT}/skills/learning-science/references/blooms-taxonomy.md`

## Step 1: Get the Priority Queue

Parse `{{argument}}`:

### No argument (default)
1. Run the SR priority script.
2. Parse the JSON — array of papers sorted by priority.
3. If empty: "No papers due for review today. Next review: [earliest next_review from database]." Stop.

### Paper slug provided
1. Look up the slug in `database.json`.
2. If found and `status: "reviewed"`: review that paper (even if not technically due).
3. Else: show error and fall back to the priority queue.

### Present the queue
```
| # | Paper | Days overdue | Last score | Weak levels |
```

## Step 2: Review Each Paper

For each paper in priority order:

### Context
1. Show paper metadata header:
   ```
   **<Full Paper Title>**
   <Lead authors> (<org>) | <year>
   Also by these authors: <other database papers by same lead/senior authors, if any>
   Last score: X/Y | Days since review: N | Weak: [levels]
   ```
   Build from `database.json` only (no API calls). Match authors by last name + first initial.
2. Read the paper's review file from `reviews/YYYY-MM-DD-<slug>.md` to refresh key insights and weak areas. If missing, use `summary` and `key_insights` from `database.json`.

### Metadata Warm-up (1 MCQ)
3. Pick one at random via `AskUserQuestion`:
   - "What year was this paper published?" — 4 year choices (correct + 3 plausible from other database papers)
   - "Which organization led this paper?" — 4 org choices
   - "Who is a lead author of this paper?" — 4 author choices
   **Scoring**: Track separately as `metadata_correct`. Do NOT include in SM-2 quality computation.

### Questions
4. Ask **3-5 targeted questions** via `AskUserQuestion`:
   - **Focus on weak Bloom's levels** from previous quiz (e.g., if "evaluate" was <60%, ask evaluate-level questions).
   - If no previous quiz data, ask a spread biased high: 1 apply, 1 evaluate, 1 create.
   - Draw from: key insights, review highlights, connections to other papers in the database.
   - Include "Done for today" as an option on each question. If selected, save progress immediately and jump to Step 3.
5. For each answer: evaluate, brief 1-2 sentence corrective feedback.
6. **Carry forward**: For each question after the first, prepend `Previous: [...] — [feedback]` to the next `AskUserQuestion` text.

### Score and Update SM-2
7. `pct = correct / asked * 100` (content questions only — exclude metadata MCQ).
8. Map to quality (90+=5, 70+=4, 50+=3, 30+=2, 10+=1, <10=0).
9. Update SM-2:
   ```
   EF' = EF + (0.1 - (5-q) * (0.08 + (5-q) * 0.02))
   EF  = max(EF', 1.3)
   if q >= 3: rep 0->interval=1, rep 1->interval=6, rep n->round(prev*EF); repetition_number += 1
   else:      repetition_number = 0; interval = 1
   next_review = today + interval days
   ```
10. Update the paper entry in `database.json` **immediately** (not batched):
    - Append today to `review_dates`
    - Update `easiness_factor`, `interval_days`, `repetition_number`
    - Append quality to `quality_history`
    - Set `next_review`
    - Update `quiz_results` (merge with existing if present)
11. Mini-summary: `"Paper X: 3/4 (75%) -> quality 4, next review in 6 days | Metadata: ✓/✗"`

Repeat for next paper, or stop if user selected "Done for today".

## Step 3: Session Summary & Commit

1. Show summary:
   ```
   SR Session Complete:
   - Paper A: 4/5 (80%) -> next review YYYY-MM-DD
   - Paper B: 2/4 (50%) -> next review YYYY-MM-DD
   ```
2. If any papers were reviewed and a git repo exists:
   ```
   cd __DATA_REPO__ && git add database.json && git commit -m "SR session: <N> papers reviewed"
   ```
3. Show next upcoming review date.
