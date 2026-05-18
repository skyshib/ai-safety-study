#!/usr/bin/env python3
"""Deliver curated AI safety papers to the iPad via iCloud Drive.

Reads candidate JSON (from curate.py) on stdin or --in <path>. For each:
  * Dedups against database.json and queue.md (by url / arxiv_id)
  * Downloads arXiv PDFs to ICLOUD_DIR with title-based filenames
  * Writes a mobile-friendly HTML digest to ICLOUD_DIR (open in Safari from Files)
  * Appends entries to queue.md under a "Delivered YYYY-MM-DD" section

Usage:
    uv run --python 3.12 --with httpx deliver.py --in /tmp/candidates.json --top 3
    cat /tmp/candidates.json | uv run --python 3.12 --with httpx deliver.py --top 3
"""

import argparse
import html
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import httpx

DATA_REPO = Path(os.environ.get("AI_SAFETY_STUDY_HOME", str(Path.home() / "ai-safety-study")))
ICLOUD_DIR = Path(
    os.environ.get(
        "AI_SAFETY_ICLOUD_DIR",
        str(Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "AI-Safety"),
    )
)
QUEUE_PATH = DATA_REPO / "queue.md"
DATABASE_PATH = DATA_REPO / "database.json"

ALSO_SURFACED_LIMIT = 10


def slugify(s, max_len=50):
    s = re.sub(r"[^\w\s-]", "", s.lower())
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return s[:max_len]


def pdf_filename(title, max_len=140):
    """Filesystem-safe filename derived from paper title.

    Replaces :/\\*?\"<>| with ' - ', collapses whitespace, trims, truncates.
    """
    cleaned = re.sub(r'[:/\\*?"<>|]', " - ", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .-") + "…"
    return cleaned + ".pdf"


def already_known(candidate, db, queue_text):
    url = candidate.get("url", "")
    arxiv_id = candidate.get("arxiv_id")
    for paper in db.get("papers", []):
        if paper.get("url") == url:
            return True
        if arxiv_id and paper.get("arxiv_id") == arxiv_id:
            return True
    if url and url in queue_text:
        return True
    return False


def download_pdf(pdf_url, dest_path):
    try:
        with httpx.stream(
            "GET", pdf_url, follow_redirects=True, timeout=120,
            headers={"User-Agent": "ai-safety-study-curator/0.1"},
        ) as r:
            r.raise_for_status()
            ct = r.headers.get("content-type", "")
            if "pdf" not in ct.lower() and not pdf_url.endswith(".pdf"):
                print(f"[deliver] not a PDF (content-type={ct}): {pdf_url}", file=sys.stderr)
                return False
            with open(dest_path, "wb") as f:
                for chunk in r.iter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"[deliver] PDF download failed for {pdf_url}: {e}", file=sys.stderr)
        return False


def short_reason(c):
    src = c["source"]
    days = c.get("days_old", 0)
    eng = c.get("engagement", 0)
    if src == "seminal":
        tags = ", ".join(c.get("tags", [])[:3])
        return f"Seminal pick · {tags}"
    if src == "arxiv":
        return f"arXiv · {eng} allowlist author(s) · {days}d old"
    if src == "alignmentforum":
        return f"AlignmentForum · karma {eng} · {days}d old"
    return f"LessWrong · karma {eng} · {days}d old"


def source_badge_html(source):
    color = {
        "arxiv": "#b31b1b", "alignmentforum": "#1f7a1f",
        "lesswrong": "#5a5a8a", "seminal": "#8b5cf6",
    }.get(source, "#666")
    label = {
        "arxiv": "arXiv", "alignmentforum": "Alignment Forum",
        "lesswrong": "LessWrong", "seminal": "★ Seminal",
    }.get(source, source)
    return f'<span class="badge" style="background:{color}">{html.escape(label)}</span>'


def render_card(c, *, status_html="", show_save_button=True):
    """Render a single candidate as an HTML card."""
    from urllib.parse import quote
    title = html.escape(c["title"])
    url = html.escape(c["url"])
    authors_list = c.get("authors", [])
    authors_disp = ", ".join(authors_list[:3])
    if len(authors_list) > 3:
        authors_disp += f" et al ({len(authors_list)} total)"
    authors = html.escape(authors_disp) or "&mdash;"
    abstract = html.escape((c.get("abstract") or "").strip())
    score = c.get("score", "")
    badge = source_badge_html(c.get("source", ""))
    abstract_html = (
        f'<details><summary>Abstract</summary><p class="abs">{abstract}</p></details>'
        if abstract else ""
    )
    # Apple Shortcut URL: triggers "AI-Safety Queue" shortcut on iPad with the
    # paper URL as text input. The shortcut appends to _pending.txt in iCloud.
    save_url = f"shortcuts://run-shortcut?name=AI-Safety%20Queue&input=text&text={quote(c['url'])}"
    save_btn = (
        f'<a class="btn btn-secondary" href="{save_url}">📥 Save to inbox</a>'
        if show_save_button else ""
    )
    return f'''
    <article class="card">
      <h2><a href="{url}">{title}</a></h2>
      <div class="meta">
        {badge}
        <span class="muted">{html.escape(authors)}</span>
      </div>
      <div class="meta muted small">
        {html.escape(short_reason(c))} · score {score}
      </div>
      {status_html}
      {abstract_html}
      <p class="actions">
        <a class="btn" href="{url}">Open in browser →</a>
        {save_btn}
      </p>
    </article>
    '''


def render_html_digest(today, delivered_pdfs, delivered_urls, also_surfaced):
    n_pdf = len(delivered_pdfs)
    n_url = len(delivered_urls)
    n_other = len(also_surfaced)
    # Already-delivered cards don't need the Save button (PDF already here).
    pdf_cards = "\n".join(
        render_card(
            c,
            status_html=f'<div class="ok">📄 PDF in this folder: <code>{html.escape(fname)}</code></div>',
            show_save_button=False,
        )
        for c, fname in delivered_pdfs
    )
    url_cards = "\n".join(
        render_card(c, status_html='<div class="ok">🔗 Tap to read</div>', show_save_button=False)
        for c in delivered_urls
    )
    # Also-surfaced cards get the Save button.
    other_cards = "\n".join(render_card(c, show_save_button=True) for c in also_surfaced)

    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Safety Daily — {today}</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f7f7f8;
      --fg: #1a1a1a;
      --card: #ffffff;
      --muted: #6b6b6b;
      --accent: #2a4365;
      --border: #e5e5e7;
      --ok-bg: #ecfdf5;
      --ok-fg: #065f46;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f0f10;
        --fg: #e5e5e7;
        --card: #1c1c1e;
        --muted: #9b9b9d;
        --accent: #7c9bd1;
        --border: #2c2c2e;
        --ok-bg: #042f1f;
        --ok-fg: #6ee7b7;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font: 17px/1.5 -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif;
      background: var(--bg);
      color: var(--fg);
      margin: 0;
      padding: 0;
    }}
    .wrap {{
      max-width: 720px;
      margin: 0 auto;
      padding: 18px 16px 64px;
    }}
    header {{
      padding: 8px 0 16px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 16px;
    }}
    header h1 {{
      font-size: 22px;
      margin: 0 0 4px;
    }}
    header .summary {{
      color: var(--muted);
      font-size: 14px;
    }}
    h2 {{
      font-size: 19px;
      margin: 0 0 6px;
      line-height: 1.3;
    }}
    h2 a {{
      color: var(--fg);
      text-decoration: none;
    }}
    h2 a:hover {{ text-decoration: underline; }}
    h3.section {{
      font-size: 13px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin: 28px 0 8px;
      font-weight: 600;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      margin: 10px 0;
    }}
    .meta {{
      font-size: 14px;
      margin: 4px 0;
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
    }}
    .muted {{ color: var(--muted); }}
    .small {{ font-size: 12.5px; }}
    .badge {{
      color: white;
      font-size: 11px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      letter-spacing: 0.02em;
    }}
    .ok {{
      background: var(--ok-bg);
      color: var(--ok-fg);
      padding: 6px 10px;
      border-radius: 8px;
      font-size: 13px;
      margin: 8px 0;
    }}
    code {{
      font: 13px ui-monospace, "SF Mono", Menlo, monospace;
      background: rgba(127,127,127,0.12);
      padding: 1px 6px;
      border-radius: 4px;
    }}
    details {{ margin: 8px 0; }}
    details summary {{
      cursor: pointer;
      color: var(--accent);
      font-size: 14px;
      user-select: none;
    }}
    .abs {{
      font-size: 14.5px;
      color: var(--muted);
      margin: 8px 0 0;
    }}
    .actions {{ margin: 12px 0 0; }}
    .btn {{
      display: inline-block;
      padding: 8px 14px;
      background: var(--accent);
      color: white;
      text-decoration: none;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 500;
      margin-right: 6px;
    }}
    .btn-secondary {{
      background: transparent;
      color: var(--accent);
      border: 1px solid var(--accent);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>AI Safety Daily — {today}</h1>
      <div class="summary">{n_pdf} PDF{'s' if n_pdf != 1 else ''} delivered · {n_url} URL-only · {n_other} also surfaced</div>
    </header>

    {f'<h3 class="section">📄 Delivered PDFs (in this folder)</h3>{pdf_cards}' if pdf_cards else ''}
    {f'<h3 class="section">🔗 Delivered (read in browser)</h3>{url_cards}' if url_cards else ''}
    {f'<h3 class="section">Also surfaced today (not delivered)</h3>{other_cards}' if other_cards else ''}
  </div>
</body>
</html>
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="infile", help="candidate JSON (default: stdin)")
    ap.add_argument("--top", type=int, default=3, help="how many candidates to deliver")
    ap.add_argument("--dry-run", action="store_true", help="report only, no writes")
    args = ap.parse_args()

    raw = open(args.infile).read() if args.infile else sys.stdin.read()
    candidates = json.loads(raw)

    db = json.loads(DATABASE_PATH.read_text()) if DATABASE_PATH.exists() else {"papers": []}
    queue_text = QUEUE_PATH.read_text() if QUEUE_PATH.exists() else ""

    fresh = [c for c in candidates if not already_known(c, db, queue_text)]

    # Balance: 1 seminal + 2 arXiv + 1 AF + 1 LW, then fill by score.
    # arXiv listed twice so we pull the top two safety-paper hits, not just one.
    selected = []
    seen_urls = set()
    for src in ("seminal", "arxiv", "arxiv", "alignmentforum", "lesswrong"):
        for c in fresh:
            if c["source"] == src and c["url"] not in seen_urls:
                selected.append(c)
                seen_urls.add(c["url"])
                break
        if len(selected) >= args.top:
            break
    for c in fresh:
        if len(selected) >= args.top:
            break
        if c["url"] not in seen_urls:
            selected.append(c)
            seen_urls.add(c["url"])
    selected = selected[: args.top]

    also_surfaced = [c for c in fresh if c["url"] not in seen_urls][:ALSO_SURFACED_LIMIT]

    if not selected and not also_surfaced:
        print("[deliver] nothing fresh to surface today.")
        return

    today = date.today().isoformat()

    if args.dry_run:
        print(f"[deliver] DRY RUN — would deliver {len(selected)} + surface {len(also_surfaced)}:")
        for c in selected:
            print(f"  [DELIVER] [{c['source']}] {c['title']}")
        for c in also_surfaced:
            print(f"  [also  ] [{c['source']}] {c['title']}")
        return

    ICLOUD_DIR.mkdir(parents=True, exist_ok=True)

    delivered_pdfs = []
    delivered_urls = []
    for c in selected:
        # Any candidate with a pdf_url gets downloaded — covers arxiv and
        # seminal arxiv-backed entries equally.
        if c.get("pdf_url"):
            fname = pdf_filename(c["title"])
            dest = ICLOUD_DIR / fname
            if not dest.exists():
                ok = download_pdf(c["pdf_url"], dest)
                if not ok:
                    delivered_urls.append(c)
                    continue
            delivered_pdfs.append((c, fname))
        else:
            delivered_urls.append(c)

    # HTML digest in iCloud — open in Safari from Files app
    html_path = ICLOUD_DIR / f"{today}.html"
    html_path.write_text(render_html_digest(today, delivered_pdfs, delivered_urls, also_surfaced))

    # Append to queue.md
    queue_section = [f"\n## Delivered {today}", ""]
    for c, fname in delivered_pdfs:
        queue_section.append(f"- [{c['title']}]({c['url']}) — {short_reason(c)}; PDF on iPad: `{fname}`")
    for c in delivered_urls:
        queue_section.append(f"- [{c['title']}]({c['url']}) — {short_reason(c)}")
    queue_section.append("")
    with open(QUEUE_PATH, "a") as f:
        f.write("\n".join(queue_section))

    # Write to database.json with status: to_read
    for c, _ in delivered_pdfs + [(c, None) for c in delivered_urls]:
        slug = slugify(c["title"])
        entry = {
            "id": slug,
            "title": c["title"],
            "authors": c.get("authors", []),
            "url": c["url"],
            "type": "paper" if c["source"] == "arxiv" else "post",
            "status": "to_read",
            "date_added": today,
            "source": c["source"],
        }
        if c.get("arxiv_id"):
            entry["arxiv_id"] = c["arxiv_id"]
        db.setdefault("papers", []).append(entry)
    DATABASE_PATH.write_text(json.dumps(db, indent=2))

    print(f"[deliver] delivered {len(selected)} ({len(delivered_pdfs)} PDFs + {len(delivered_urls)} URL-only) + {len(also_surfaced)} surfaced")
    print(f"[deliver] iPad inbox: {ICLOUD_DIR}")
    print(f"[deliver] digest: {html_path}")


if __name__ == "__main__":
    main()
