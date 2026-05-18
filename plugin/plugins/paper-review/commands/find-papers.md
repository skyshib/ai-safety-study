---
description: Curate fresh AI safety papers from arXiv + AlignmentForum + LessWrong, deliver selected ones to iPad via iCloud
argument-hint: "[--days N (default 7)]"
allowed-tools: [Read, Write, Bash, AskUserQuestion]
model: claude-opus-4-6
---

# Find Papers (interactive curator)

You help the user pick today's AI safety reading from a fresh batch of candidates pulled from arXiv (author-allowlisted), AlignmentForum, and LessWrong (AI-tagged, karma>=30). Selected papers get downloaded to iCloud Drive and appended to `queue.md`.

## Constants

- **Plugin root**: `${CLAUDE_PLUGIN_ROOT}`
- **Data repo**: `__DATA_REPO__`
- **iPad inbox (iCloud Drive)**: `~/Library/Mobile Documents/com~apple~CloudDocs/AI-Safety/`
- **Curate script**: `uv run --python 3.12 --with httpx ${CLAUDE_PLUGIN_ROOT}/scripts/curate.py`
- **Deliver script**: `uv run --python 3.12 --with httpx ${CLAUDE_PLUGIN_ROOT}/scripts/deliver.py`

## Flow

1. **Parse `{{argument}}`** — look for `--days N` flag. Default to `--days 7`.

2. **Pull candidates**:
   ```
   uv run --python 3.12 --with httpx ${CLAUDE_PLUGIN_ROOT}/scripts/curate.py --days <N> > /tmp/curate-candidates.json
   ```
   Read the JSON file. It's already sorted by score (descending). Already known papers (in `database.json` / `queue.md`) will be filtered out by deliver.py.

3. **Show user the top 10** (or all if fewer):
   - Group by source (arXiv / AlignmentForum / LessWrong) for clarity.
   - For each: title, authors (truncated), one-sentence "why" (use abstract first sentence + days_old + engagement signal).
   - Mark items already in `queue.md` or `database.json` with `[seen]`.

4. **Ask the user** via `AskUserQuestion` (multiSelect): "Which to deliver to iPad?" Provide the candidates as options. Cap at 4 options per question — if more, batch into multiple questions or trim to top 8.
   - Include "Auto top 3 (1 arXiv + 1 AF + 1 LW)" as one of the options for one-tap acceptance.
   - Include "None — refresh / try wider" as an escape.

5. **Deliver**:
   - **If user picked "Auto top 3"**: run deliver.py without filtering:
     ```
     uv run --python 3.12 --with httpx ${CLAUDE_PLUGIN_ROOT}/scripts/deliver.py --in /tmp/curate-candidates.json --top 3
     ```
   - **If user picked specific items**: write a filtered candidates JSON to `/tmp/curate-selected.json` containing only the picked items (preserve their full record from the curate output), then:
     ```
     uv run --python 3.12 --with httpx ${CLAUDE_PLUGIN_ROOT}/scripts/deliver.py --in /tmp/curate-selected.json --top <N-picked>
     ```
   - **If user picked "None"**: ask if they want a wider window (`--days 14` / `--days 30`). Re-run from step 2.

6. **Confirm**: report what landed where:
   - `<N> PDFs in iCloud → iPad Files app within ~30s`
   - `<N> blog posts appended to queue.md (read in browser)`
   - `Daily index: ~/Library/Mobile Documents/com~apple~CloudDocs/AI-Safety/YYYY-MM-DD.md`

7. **Suggest next action**: "Run `/paper-review` (no args) to start today's review with the top queue entry."

## Notes for the agent

- The curator is intentionally noisy on the input side (last 7 days of LW + AF + author-filtered arXiv). The user picks what's worth reading.
- Don't re-rank candidates yourself — the script's score already accounts for karma, days_old, and source. Trust it.
- Authors on arXiv often appear in different formats ("Sam Bowman", "Samuel R. Bowman", "S. Bowman") — present whatever the curate output has.
- If `curate.py` returns 0 candidates, suggest widening to `--days 14` or `--days 30`.
- This command never deletes from the queue or modifies the database except via deliver.py.
