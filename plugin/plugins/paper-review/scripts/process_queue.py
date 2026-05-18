#!/usr/bin/env python3
"""Process URLs from _pending.txt (written by the iPad Shortcut).

Triggered by a launchd WatchPaths agent whenever the iCloud sync touches
the file. Reads each URL, fetches metadata, downloads PDF if arXiv,
appends to queue.md + database.json, then truncates _pending.txt.

Usage (also runnable manually):
    uv run --python 3.12 --with httpx process_queue.py
"""

import json
import re
import sys
import os
import xml.etree.ElementTree as ET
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
PENDING = ICLOUD_DIR / "_pending.txt"
QUEUE_PATH = DATA_REPO / "queue.md"
DATABASE_PATH = DATA_REPO / "database.json"

ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_ID_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})", re.I)
LW_URL_RE = re.compile(r"(lesswrong\.com|alignmentforum\.org)/posts/([A-Za-z0-9]+)", re.I)


def pdf_filename(title, max_len=140):
    cleaned = re.sub(r'[:/\\*?"<>|]', " - ", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .-") + "…"
    return cleaned + ".pdf"


def slugify(s, max_len=50):
    s = re.sub(r"[^\w\s-]", "", s.lower())
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return s[:max_len]


def already_known(url, arxiv_id, db, queue_text):
    if url and url in queue_text:
        return True
    for paper in db.get("papers", []):
        if paper.get("url") == url:
            return True
        if arxiv_id and paper.get("arxiv_id") == arxiv_id:
            return True
    return False


def fetch_arxiv_metadata(arxiv_id):
    """Return (title, authors, abstract, pdf_url) or None."""
    try:
        r = httpx.get(
            ARXIV_API, params={"id_list": arxiv_id}, timeout=30,
            headers={"User-Agent": "ai-safety-study-watcher/0.1"},
        )
        r.raise_for_status()
    except Exception as e:
        log(f"arxiv api failed for {arxiv_id}: {e}")
        return None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    try:
        root = ET.fromstring(r.text)
    except ET.ParseError:
        return None
    entry = root.find("a:entry", ns)
    if entry is None:
        return None
    title = re.sub(r"\s+", " ", (entry.findtext("a:title", default="", namespaces=ns) or "").strip())
    summary = re.sub(r"\s+", " ", (entry.findtext("a:summary", default="", namespaces=ns) or "").strip())
    authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
    authors = [a for a in authors if a]
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
    return title, authors, summary, pdf_url


def fetch_html_title(url):
    try:
        r = httpx.get(
            url, follow_redirects=True, timeout=30,
            headers={"User-Agent": "Mozilla/5.0 ai-safety-study-watcher/0.1"},
        )
        r.raise_for_status()
        m = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.I | re.S)
        if m:
            title = re.sub(r"\s+", " ", m.group(1)).strip()
            # Strip common site suffixes
            title = re.sub(r"\s*[-—|]\s*(LessWrong|Alignment Forum|arXiv).*$", "", title)
            return title or None
    except Exception as e:
        log(f"title fetch failed for {url}: {e}")
    return None


def download_pdf(pdf_url, dest_path):
    try:
        with httpx.stream(
            "GET", pdf_url, follow_redirects=True, timeout=180,
            headers={"User-Agent": "ai-safety-study-watcher/0.1"},
        ) as r:
            r.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in r.iter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)
        return True
    except Exception as e:
        log(f"pdf download failed: {e}")
        return False


def process_url(url, db, queue_text):
    """Process one URL. Mutates db. Returns dict of what happened."""
    url = url.strip()
    if not url or not url.startswith("http"):
        return {"url": url, "status": "skipped", "reason": "not a URL"}

    arxiv_id = None
    m = ARXIV_ID_RE.search(url)
    if m:
        arxiv_id = m.group(1)

    if already_known(url, arxiv_id, db, queue_text):
        return {"url": url, "status": "duplicate"}

    today = date.today().isoformat()
    title = None
    authors = []
    source = "url"
    pdf_filename_local = None

    if arxiv_id:
        meta = fetch_arxiv_metadata(arxiv_id)
        if meta:
            title, authors, _abstract, pdf_url = meta
            source = "arxiv"
            fname = pdf_filename(title)
            dest = ICLOUD_DIR / fname
            if dest.exists() or download_pdf(pdf_url, dest):
                pdf_filename_local = fname
        else:
            title = f"arXiv:{arxiv_id}"
    elif LW_URL_RE.search(url):
        host = LW_URL_RE.search(url).group(1).lower()
        source = "alignmentforum" if "alignmentforum" in host else "lesswrong"
        title = fetch_html_title(url) or url
    else:
        title = fetch_html_title(url) or url

    # Append to queue.md
    line = f"- [{title}]({url}) — added from iPad on {today}"
    if pdf_filename_local:
        line += f"; PDF on iPad: `{pdf_filename_local}`"
    section_header = f"## Added from iPad {today}"
    if section_header in queue_text:
        # Append under existing section (insert before next blank line after header)
        with open(QUEUE_PATH, "a") as f:
            f.write(line + "\n")
    else:
        with open(QUEUE_PATH, "a") as f:
            f.write(f"\n{section_header}\n\n{line}\n")

    entry = {
        "id": slugify(title),
        "title": title,
        "authors": authors,
        "url": url,
        "type": "paper" if source == "arxiv" else "post",
        "status": "to_read",
        "date_added": today,
        "source": source,
    }
    if arxiv_id:
        entry["arxiv_id"] = arxiv_id
    db.setdefault("papers", []).append(entry)
    return {"url": url, "status": "added", "title": title, "pdf": pdf_filename_local}


def log(msg):
    print(f"[process_queue] {msg}", flush=True)


def main():
    if not PENDING.exists():
        log("no _pending.txt — nothing to do")
        return
    raw = PENDING.read_text()
    urls = [line.strip() for line in raw.splitlines() if line.strip()]
    if not urls:
        log("empty _pending.txt — nothing to do")
        return

    db = json.loads(DATABASE_PATH.read_text()) if DATABASE_PATH.exists() else {"papers": []}
    queue_text = QUEUE_PATH.read_text() if QUEUE_PATH.exists() else ""

    results = []
    for url in urls:
        try:
            result = process_url(url, db, queue_text)
            log(f"{result['status']}: {url} — {result.get('title', '')[:60]}")
            results.append(result)
            # Re-read queue_text for subsequent dedup checks within same run
            queue_text = QUEUE_PATH.read_text() if QUEUE_PATH.exists() else ""
        except Exception as e:
            log(f"error processing {url}: {e}")

    DATABASE_PATH.write_text(json.dumps(db, indent=2))

    # Truncate pending file (only after writes succeeded)
    PENDING.write_text("")
    log(f"done — processed {len(urls)}, added {sum(1 for r in results if r['status'] == 'added')}")


if __name__ == "__main__":
    sys.exit(main())
