# Paper Review Plugin (AI Safety Study)

Interactive 4-stage workflow: **Understand -> Quiz -> Wrap Up -> Spaced Repetition** (Stage 5 "Plan Tomorrow" rolled into Wrap Up).

Adapted from tbuckworth/claude-remote-setup paper-review for: URL paper sources (arXiv, LessWrong, Alignment Forum), iPad-read PDFs, and **handwritten paper notes captured as photos** dropped into `~/ai-safety-study/inbox/`. No reMarkable, no rmapi.

## Architecture

- **Plugin root**: `${CLAUDE_PLUGIN_ROOT}` (this directory)
- **Data repo**: `__DATA_REPO__/`
- **Inbox**: `__DATA_REPO__/inbox/` — drop photos of handwritten notes here (jpg/png/heic). Processed photos are moved to `inbox/processed/`.
- **Reviews**: `__DATA_REPO__/reviews/` — markdown summaries (`YYYY-MM-DD-<slug>.md`)
- **Database**: `__DATA_REPO__/database.json` — paper metadata + SM-2 state (source of truth)
- **Reading queue**: `__DATA_REPO__/queue.md` — manually curated next-up papers
- **Scripts**: `uv run --python 3.12 --with <deps> ${CLAUDE_PLUGIN_ROOT}/scripts/<script>.py`

## Calibration

User is **working in / adjacent to AI safety**. Quiz distribution biases toward Evaluate/Create over rote recall:
- 1 Remember/Understand
- 2 Apply/Analyze
- 3 Evaluate/Create

Feedback is terse and assumes shared vocabulary (no need to re-explain RLHF, scaling laws, mesa-optimization, etc).

## Scripts (kept)

- `scripts/extract_citations.py <pdf-path>` — Extract URLs, DOIs, arXiv IDs from PDF text. Deps: `PyMuPDF`.
- `scripts/resolve_citation.py <identifier>` — Look up citation metadata via Semantic Scholar / CrossRef. Deps: `httpx`.
- `scripts/sr_priority.py <database.json>` — SM-2 priority queue. Pure stdlib.

## Photo notes (replaces reMarkable annotation extraction)

Workflow:
1. User reads paper on iPad, writes notes/questions on physical paper.
2. Photographs notes with phone, AirDrops to Mac.
3. User (or `/paper-review`) moves photos into `~/ai-safety-study/inbox/`.
4. Stage 1 of the command: glob `inbox/*.{jpg,jpeg,png,heic,HEIC}`, Read each (Claude is multimodal — transcribe directly), incorporate into Understanding stage.
5. End of Stage 3: move processed photos to `inbox/processed/<slug>/` so they don't get re-picked-up next time.

If `inbox/` is empty (e.g., user didn't take notes), Stage 1 falls back to a paper summary + Feynman on 2 concepts derived from the URL/PDF text.

## Spaced Repetition (SM-2)

Per-paper state in `database.json`:
- `easiness_factor` (default 2.5, min 1.3)
- `interval_days` — current interval between reviews
- `repetition_number` — consecutive successful reviews
- `quality_history` — array of quality scores (0-5)

Quiz % -> quality: 90+=5, 70+=4, 50+=3, 30+=2, 10+=1, <10=0. Pass (q>=3): interval grows by EF. Fail: reset to 1 day.

## GitHub Issues integration (optional)

If the user has a personal task-tracker repo, set `tasks_repo` in `~/ai-safety-study/CLAUDE.md`. If unset, action items are appended to `~/ai-safety-study/action-items.md` instead of being posted as issues.
