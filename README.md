# ai-safety-study

**A daily-reading and spaced-repetition workflow for becoming AI-safety literate, on top of [Claude Code](https://claude.com/claude-code).**

> **Built on top of [Titus Buckworth's `paper-review` plugin](https://github.com/tbuckworth/claude-remote-setup/tree/main/plugins/paper-review).** All the load-bearing pieces of the review workflow — the 5-stage interactive review, Bloom's-taxonomy quizzing, SM-2 spaced-repetition scheduling, citation extraction & resolution — are Titus's design. This repo is a fork that swaps the reMarkable dependency for iPad-via-iCloud, adds a daily auto-curator, and adds Apple Pencil / iOS Markup annotation extraction. See [`NOTICE`](./NOTICE) for the full attribution.

## What it does

1. **7am every morning**, a Mac LaunchAgent pulls fresh candidates from arXiv (allowlisted authors only), AlignmentForum, LessWrong (AI-tagged, karma>=60), plus a seminal-paper rotation, and delivers the top 5 to iCloud Drive. PDFs land in `~/Library/Mobile Documents/com~apple~CloudDocs/AI-Safety/` named by title; a mobile-friendly `YYYY-MM-DD.html` digest summarizes everything you didn't get delivered too.
2. **On your iPad**, open the digest in Safari (from Files app → iCloud → AI-Safety). Read papers in PDF Expert or Books. Annotate with finger or any stylus. Tap "📥 Save to inbox" on any "also-surfaced" candidate to deliver it; an Apple Shortcut writes to `_pending.txt`, a Mac launchd watcher fires within ~10s to download the PDF.
3. **On Mac after reading**, run `/paper-review <url>` in Claude Code. A 4-stage interactive workflow:
   - **Understand** — extract highlights + sticky-notes from your annotated PDF (or photos of paper notes), group by theme, do Feynman on 2 key concepts
   - **Quiz** — 6 free-response questions across Bloom's taxonomy (calibrated for advanced level: 1 Remember + 2 Apply/Analyze + 3 Evaluate/Create), with corrective feedback
   - **Wrap Up** — resolve top 5 cited papers, log action items (optionally as GitHub issues), write `reviews/YYYY-MM-DD-<slug>.md`, compute SM-2 quality score, commit
   - **SR** — offer to drill any past papers due today via the spaced-repetition priority queue
4. **`/sr-review`** runs a focused spaced repetition session on previously-reviewed papers (SM-2 algorithm: pass → interval grows, fail → reset to 1 day).

## Why the design

- **Reading on iPad, reviewing on Mac** is the natural split — iPad for focused PDF reading + annotating, Mac for the interactive quiz and the persistent knowledge artifact (`reviews/*.md`)
- **Bloom's taxonomy biased to high levels** (Evaluate/Create > Recall) — appropriate when you already work in/near AI safety; the goal is synthesis, not facts
- **SM-2 scheduling** ensures you re-encounter papers as you start to forget them, at exponentially-growing intervals; after a month of use you'll have a self-updating long-term memory of the field
- **iCloud Drive as the delivery channel** is the only zero-friction iPad inbox that doesn't require running a server
- **Curation by author allowlist + safety keywords** for arXiv kills the false-positive rate that pure keyword search produces — when an arXiv hit shows up it's almost always a real safety paper

## Quick start (~5 min)

Requires macOS, [Claude Code CLI](https://claude.com/claude-code) installed, and an iPad signed into the same iCloud account.

```bash
# Install uv (Python runner for the scripts)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone and bootstrap
git clone https://github.com/YOUR_USERNAME/ai-safety-study.git ~/ai-safety-study
cd ~/ai-safety-study
./setup.sh
```

`setup.sh` is idempotent. It will:
- Configure paths in the plugin command files (sed substitution)
- Initialize the data repo at `~/ai-safety-study/` (override with `AI_SAFETY_STUDY_HOME`)
- Create the iCloud `AI-Safety` folder if it doesn't exist
- Register the local plugin marketplace and install the `paper-review` plugin
- Generate user-specific `com.<your-username>.ai-safety-{curator,queue-watcher}.plist` files from templates and load them

Restart Claude Code (`cd ~/ai-safety-study && claude`) so the plugin's slash commands register. You'll have:

| Command | Purpose |
|---|---|
| `/paper-review <url \| pdf-path \| slug>` | Full 4-stage review |
| `/sr-review [slug]` | Spaced repetition session for due papers |
| `/find-papers [--days N]` | Interactive curator — pull candidates, pick which to deliver |

## iPad: optional Shortcut for 1-tap save

To enable the **📥 Save to inbox** buttons in the daily HTML digest:

1. Open **Shortcuts** app on iPad → tap **+**
2. Rename to `AI-Safety Queue` (exact spelling matters)
3. Add action: **Text** → insert "Shortcut Input" variable, then press return for a newline
4. Add action: **Append to File** → file = iCloud Drive → AI-Safety → `_pending.txt`; text = output of step 3
5. Done. Tapping the button on the digest now bounces to Shortcuts, appends the URL to `_pending.txt`, and the Mac watcher downloads the paper within ~10s.

## Repo layout

```
ai-safety-study/
├── setup.sh                                  # idempotent bootstrap
├── README.md                                 # this file
├── CLAUDE.md                                 # data-repo conventions (read by Claude Code in this dir)
├── seminal.json                              # ~25 curated foundational AI safety papers; rotated into daily delivery
├── queue.md                                  # human-curated reading list (auto-extended by deliveries)
├── action-items.md                           # fallback action item log when no GitHub repo configured
├── database.json                             # paper metadata + SM-2 state (source of truth)
├── reviews/                                  # generated review markdown files
├── papers/                                   # downloaded PDFs (gitignored)
├── inbox/                                    # photo notes from paper-and-pen workflow (gitignored)
│   └── processed/                            # reviewed photos archived here
└── plugin/                                   # local Claude Code plugin marketplace
    ├── .claude-plugin/marketplace.json
    └── plugins/paper-review/
        ├── .claude-plugin/plugin.json
        ├── CLAUDE.md                         # plugin architecture (read by Claude)
        ├── commands/
        │   ├── paper-review.md               # /paper-review — full 4-stage review
        │   ├── sr-review.md                  # /sr-review — spaced repetition
        │   └── find-papers.md                # /find-papers — interactive curator
        ├── scripts/
        │   ├── curate.py                     # arXiv + AF + LW + seminal candidate pull
        │   ├── deliver.py                    # download PDFs to iCloud, write HTML digest
        │   ├── process_queue.py              # watcher fires on _pending.txt changes
        │   ├── extract_pdf_annotations.py    # highlights/underlines/notes/ink from PDF
        │   ├── extract_citations.py          # citation refs from PDF text
        │   ├── resolve_citation.py           # Semantic Scholar / CrossRef metadata lookup
        │   ├── sr_priority.py                # SM-2 priority queue computation
        │   ├── com.USER.ai-safety-curator.plist.template
        │   └── com.USER.ai-safety-queue-watcher.plist.template
        └── skills/learning-science/
            ├── SKILL.md
            └── references/blooms-taxonomy.md # question stem templates per Bloom's level
```

## Tuning

| What | Where |
|---|---|
| Add/remove allowlist researchers | `plugin/plugins/paper-review/scripts/curate.py` — `RESEARCHERS` dict (last-name → acceptable first names/initials, full-name match enforced) |
| Add/remove safety keywords for arXiv filter | `curate.py` — `SAFETY_KEYWORDS` list |
| LW karma minimum | `curate.py` — `--min-karma` flag (default 60); or edit the LaunchAgent plist |
| Source balance (1 seminal + 2 arXiv + 1 AF + 1 LW) | `deliver.py` — the source list in the balance loop |
| Seminal paper rotation pool | `seminal.json` — edit/curate freely |
| Daily delivery time | LaunchAgent plist `StartCalendarInterval` (default 7:00) |
| Quiz difficulty distribution | `plugin/plugins/paper-review/commands/paper-review.md` — Stage 2 |

## SM-2 algorithm (per paper, stored in `database.json`)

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

Quiz percentage → quality: 90+ = 5, 70+ = 4, 50+ = 3, 30+ = 2, 10+ = 1, <10 = 0.

## Costs

**The scripts make zero Anthropic API calls.** Everything they hit (arXiv, LessWrong GraphQL, Semantic Scholar, CrossRef) is a free public API. The Mac LaunchAgents, curator, queue watcher, and PDF annotation extractor have no per-use cost.

**Only the slash commands** (`/paper-review`, `/sr-review`, `/find-papers`) use Claude, via whatever Claude Code is authenticated as:

| Your Claude Code auth | Cost per slash command |
|---|---|
| **Claude Pro / Max subscription** | $0 — covered by your subscription; counts toward your usage quota |
| **`ANTHROPIC_API_KEY`** (pay-per-token) | See table below |

To check which one you're using: `echo $ANTHROPIC_API_KEY` — empty means you're on subscription.

### Pay-per-token estimates (API-key users only)

| Command | Opus | Sonnet |
|---|---|---|
| `/paper-review` (full 4-stage) | ~$1-2 | ~$0.20-0.40 |
| `/sr-review` (3 papers) | ~$0.60-1.20 | ~$0.10-0.20 |
| `/find-papers` | ~$0.10 | ~$0.02 |

The plugin defaults to Opus (better quiz quality + corrective feedback). To switch to Sonnet, edit the `model:` field in `plugin/plugins/paper-review/commands/*.md`.

## Uninstall

```bash
launchctl unload ~/Library/LaunchAgents/com.${USER}.ai-safety-curator.plist
launchctl unload ~/Library/LaunchAgents/com.${USER}.ai-safety-queue-watcher.plist
rm ~/Library/LaunchAgents/com.${USER}.ai-safety-*.plist
claude plugin uninstall paper-review@ai-safety-study
rm -rf ~/ai-safety-study  # only if you want to delete all your reviews/data!
```

## Credits

- **[Titus Buckworth](https://github.com/tbuckworth)** — original `paper-review` plugin in [claude-remote-setup](https://github.com/tbuckworth/claude-remote-setup). The whole review/quiz/SR loop is his.
- This repo's adaptations: dropped reMarkable dependency, added iPad-friendly delivery via iCloud + mobile HTML digest, added arXiv author-allowlist curator with seminal-paper rotation, added Mac launchd queue-watcher for 1-tap iPad save, added Apple Pencil / iOS Markup annotation extraction.

See [`NOTICE`](./NOTICE) for the full attribution detail.

## License

MIT — see [`LICENSE`](./LICENSE). Dual-copyrighted to Titus Buckworth (original work) and Skylar Shibayama (adaptations).
