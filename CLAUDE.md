# AI Safety Study — Data Repo

This repo stores paper reviews, the SM-2 spaced-repetition database, and a curated reading queue. The `/paper-review` and `/sr-review` slash commands (from the local `paper-review` plugin in `plugin/`) read and write here.

## Config

- `tasks_repo`: (unset) — set to e.g. `yourname/tasks` to file action items as GitHub issues. If unset, action items go to `action-items.md`.

## Structure

- `reviews/` — markdown reviews (`YYYY-MM-DD-<slug>.md`), one per paper. Git-tracked.
- `papers/` — downloaded PDFs and extracted data. Gitignored.
- `inbox/` — drop photos of handwritten notes here (jpg/png/heic). Stage 1 of `/paper-review` picks them up. Gitignored.
  - `inbox/processed/<slug>/` — photos moved here after a review consumes them. Gitignored.
- `database.json` — paper metadata + SM-2 state. Source of truth for spaced repetition. Git-tracked.
- `queue.md` — human-curated next-up reading list. Git-tracked.
- `action-items.md` — fallback action items list when `tasks_repo` is unset. Git-tracked.
- `plugin/` — the local plugin marketplace. Git-tracked.

## Conventions

- **Slugs** are lowercase-hyphenated, max 50 chars, derived from the paper title.
- **Reviews** contain: summary, key insights, transcribed handwritten notes (if any), quiz results, weak Bloom's levels, follow-up reading, action items.
- **`database.json`** is the source of truth for SR scheduling.

## Quiz calibration

Default calibration assumes you are working in / adjacent to AI safety. Distribution biases toward Evaluate/Create:
- 1 Remember/Understand
- 2 Apply/Analyze
- 3 Evaluate/Create

To recalibrate for a newcomer audience (more recall, less synthesis), edit `plugin/plugins/paper-review/commands/paper-review.md` Stage 2 and `plugin/plugins/paper-review/skills/learning-science/SKILL.md`.

## Adding to the queue

Three ways:
1. **Manually**: edit `queue.md` directly.
2. **Interactive curator** (`/find-papers`): pulls last 7d of candidates from arXiv (author allowlist) + AlignmentForum + LessWrong, shows them, lets you pick which to deliver.
3. **Daily auto-delivery**: a launchd LaunchAgent runs at 7am, delivers top 5 to iCloud Drive.

## iPad inbox (iCloud Drive)

`~/Library/Mobile Documents/com~apple~CloudDocs/AI-Safety/` contains:
- arXiv PDFs (named `<paper-title>.pdf`)
- A daily index `YYYY-MM-DD.html` listing both PDFs and URL-only items, with abstracts/karma/why and a "📥 Save to inbox" button on the also-surfaced cards
- `_pending.txt` — written by the iPad Shortcut, watched by the Mac queue-watcher LaunchAgent

## Apple Pencil / annotation workflow

When the iCloud-delivered PDF is annotated on iPad (PDF Expert recommended), Stage 1 of `/paper-review` extracts those annotations directly via PyMuPDF — highlights, underlines, typed notes, and handwritten ink (rendered as PNGs for Claude multimodal transcription).

Falls back to paper-and-pen photo flow if `inbox/` has photos.

Falls back to no-notes (paper summary only) if neither.

## Tuning the curator

- **Researchers**: edit `RESEARCHERS` dict in `plugin/plugins/paper-review/scripts/curate.py`.
- **Safety keywords**: edit `SAFETY_KEYWORDS` list.
- **LW tags**: edit `LW_AI_TAGS` set.
- **Min karma**: `--min-karma N` (default 60).
- **Window size**: `--days N` (default 7).
- **Seminal pool**: edit `seminal.json`.
