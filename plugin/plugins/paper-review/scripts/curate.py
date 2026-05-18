#!/usr/bin/env python3
"""Curate AI safety paper candidates from arXiv and LessWrong/AlignmentForum.

Outputs a JSON array of candidates sorted by score.

Usage:
    uv run --python 3.12 --with httpx curate.py [--days 7]

Pipe to deliver.py to download PDFs and append to queue.md.
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

# ----------------------------------------------------------------------
# Author allowlist — strong signal for AI safety relevance on arXiv.
# Used for both query and client-side scoring/verification.
# Last names that are unambiguous enough for arXiv `au:` query.
# ----------------------------------------------------------------------
# Canonical AI safety researchers: last_name -> set of acceptable first names
# / initials. Used both for the arXiv `au:` query (last names only — fuzzy)
# AND the post-fetch verification (first+last match — strict). This avoids
# common-surname collisions (e.g. "Aaron Chan" on a crypto paper vs the
# "Lawrence Chan" we want).
RESEARCHERS = {
    # Anthropic alignment / interp
    "hubinger":     {"evan", "e"},
    "greenblatt":   {"ryan", "r"},
    "denison":      {"carson", "c"},
    "bricken":      {"trenton", "t"},
    "treutlein":    {"johannes", "j"},
    "perez":        {"ethan", "e"},
    "marks":        {"sam", "s", "samuel"},
    "bowman":       {"sam", "s", "samuel"},
    "lindsey":      {"jack", "j"},
    "macdiarmid":   {"monte", "m"},
    "price":        {"sara", "s"},
    "kutasov":      {"jon", "j"},
    "wright":       {"benjamin", "b"},
    "benton":       {"joe", "j"},
    "bouscal":      {"naia", "n"},
    "mikulik":      {"vladimir", "v", "vlad"},
    "thomas":       {"drake", "d"},
    "webson":       {"albert", "a"},
    "roger":        {"fabien", "f"},
    "ziegler":      {"daniel", "d"},
    "khan":         {"akbir", "a"},
    "petrini":      {"linda", "l"},
    "kaplan":       {"jared", "j"},
    "leike":        {"jan", "j"},
    # Redwood / METR / control
    "shlegeris":    {"buck", "b"},
    "barnes":       {"beth", "b"},
    "chan":         {"lawrence", "l"},
    # Apollo Research
    "hobbhahn":     {"marius", "m"},
    "balesni":      {"mikita", "m"},
    "scheurer":     {"jeremy", "j", "jérémy"},
    "schoen":       {"bronson", "b"},
    "meinke":       {"alexander", "a"},
    "shah":         {"rusheb", "r", "rohin"},
    "bloom":        {"joseph", "j"},
    "sharkey":      {"lee", "l"},
    # DeepMind safety
    "phuong":       {"mary", "m"},
    "krakovna":     {"victoria", "v"},
    "kenton":       {"zac", "z", "zachary"},
    "varma":        {"vikrant", "v"},
    "everitt":      {"tom", "t", "thomas"},
    "kumar":        {"ramana", "r"},
    # Independent / academic
    "casper":       {"stephen", "s"},
    "hendrycks":    {"dan", "d", "daniel"},
    "conmy":        {"arthur", "a"},
    "cotra":        {"ajeya", "a"},
    "steinhardt":   {"jacob", "j"},
    "berglund":     {"lukas", "l"},
    "brauner":      {"jan", "j"},
    "christiano":   {"paul", "p"},
    "mcgrath":      {"tom", "t", "thomas"},
    "krueger":      {"david", "d"},
    "anwar":        {"usman", "u"},
    "nanda":        {"neel", "n"},
    "evans":        {"owain", "o"},
    "kokotajlo":    {"daniel", "d"},
    "hilton":       {"jacob", "j"},
}
ALLOWLIST = sorted(RESEARCHERS.keys())

# High-precision AI safety keywords. Avoid generic ML terms (interpretable,
# evaluation, probe, feature, circuit) — they trigger false positives on
# robotics/vision/NLP papers that share an author surname.
SAFETY_KEYWORDS = [
    "alignment", "misalign", "deceptive", "deception", "scheming",
    "mechanistic interpret", "monosemantic", "sparse autoencoder",
    "rlhf", "reward hack", "reward model", "constitutional ai",
    "mesa-optim", "mesa optim", "inner alignment", "outer alignment",
    "sleeper agent", "sycophan", "model organism",
    "ai safety", "ai risk", "frontier model", "ai control",
    "ai governance", "responsible scaling", "preparedness framework",
    "red team", "jailbreak", "adversarial robust",
    "situational awareness", "gradient hack", "goal misgeneraliz",
    "activation steering", "activation patching", "linear probe",
    "safety case", "model welfare", "specification gaming",
    "value alignment", "reward tampering", "weak-to-strong",
    "honest", "lying", "ai control evaluation",
]

# LessWrong tag names that signal AI safety relevance
LW_AI_TAGS = {
    "AI", "AI Risk", "AI Alignment", "Interpretability (ML & AI)",
    "Mesa-Optimization", "AI Governance", "AI Evaluations", "ML Safety",
    "Mechanistic Interpretability", "Inner Alignment", "Outer Alignment",
    "Eliciting Latent Knowledge", "AI Control", "Reinforcement Learning from Human Feedback",
    "Deceptive Alignment", "Sleeper Agents", "Sycophancy", "Reward Hacking",
    "Scaling Laws", "Compute Governance", "Model Organisms of Misalignment",
    "AI Persuasion", "AI Capabilities Evaluations", "Interpretability",
    "Singular Learning Theory", "Activation Engineering",
}

LW_GRAPHQL = "https://www.lesswrong.com/graphql"
ARXIV_API = "https://export.arxiv.org/api/query"


def fetch_lw_posts(after_date, min_karma=30):
    """Fetch LessWrong posts since `after_date` with karma >= min_karma.

    Returns list of normalized candidate dicts.
    """
    query = """
    query($after: String, $limit: Int) {
      posts(input: {terms: {view: "top", after: $after, limit: $limit}}) {
        results {
          _id
          title
          pageUrl
          baseScore
          postedAt
          af
          user { displayName }
          tags { name }
          contents { plaintextDescription }
        }
      }
    }
    """
    variables = {"after": after_date.strftime("%Y-%m-%d"), "limit": 200}
    try:
        r = httpx.post(
            LW_GRAPHQL,
            json={"query": query, "variables": variables},
            timeout=30,
            headers={"User-Agent": "ai-safety-study-curator/0.1"},
        )
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"[curate] LW fetch failed: {e}", file=sys.stderr)
        return []

    results = data.get("data", {}).get("posts", {}).get("results", []) or []
    candidates = []
    for p in results:
        if p.get("baseScore", 0) < min_karma:
            continue
        tag_names = {t["name"] for t in (p.get("tags") or [])}
        is_af = bool(p.get("af"))
        # Filter: AF post OR has any AI safety tag
        if not is_af and not (tag_names & LW_AI_TAGS):
            continue
        posted = parse_iso(p.get("postedAt"))
        if posted is None or posted.date() < after_date.date():
            continue
        days_old = (datetime.now(timezone.utc) - posted).days
        # sqrt-compress LW karma so a 470-karma viral post doesn't dominate
        # over a fresh frontier-lab arXiv release. Karma 30 -> 94, karma 100
        # -> 130, karma 470 -> 223.
        import math
        score = 50 + math.sqrt(p["baseScore"]) * 8 + (50 if is_af else 0) - 3 * days_old
        abstract = (p.get("contents") or {}).get("plaintextDescription") or ""
        candidates.append({
            "id": p["_id"],
            "source": "alignmentforum" if is_af else "lesswrong",
            "title": p["title"],
            "url": p["pageUrl"],
            "authors": [(p.get("user") or {}).get("displayName") or "Unknown"],
            "posted_at": posted.isoformat(),
            "days_old": days_old,
            "abstract": abstract[:400],
            "tags": sorted(tag_names),
            "engagement": p["baseScore"],
            "score": round(score, 2),
        })
    return candidates


def author_matches_allowlist(author_name):
    """Return last-name key if author matches an allowlist entry, else None.

    arXiv author names: "Stephen Casper", "S. Casper", "Samuel R. Bowman",
    "Owain Evans". Tokenize, treat last token as surname, earlier tokens
    as given names / initials. Match if surname is in RESEARCHERS AND any
    earlier token is in the allowed set for that surname.
    """
    tokens = re.findall(r"[A-Za-z]+", author_name.lower())
    if len(tokens) < 2:
        return None
    surname = tokens[-1]
    given = set(tokens[:-1])
    if surname not in RESEARCHERS:
        return None
    if RESEARCHERS[surname] & given:
        return surname
    return None


def fetch_arxiv_papers(after_date):
    """Fetch arXiv papers from allowlist authors, last week.

    arXiv `au:` matches are fuzzy by last name (server-side recall). We
    verify each match client-side using full first+last name to drop
    surname collisions (e.g. "Aaron Chan" vs the wanted "Lawrence Chan").
    Retries on 429 (the API rate-limits to ~1 req/3s).
    """
    import time
    or_clauses = " OR ".join(f"au:{name}" for name in ALLOWLIST)
    params = {
        "search_query": or_clauses,
        "max_results": "200",
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    last_err = None
    for attempt, backoff in enumerate([0, 5, 15], start=1):
        if backoff:
            time.sleep(backoff)
        try:
            r = httpx.get(
                ARXIV_API,
                params=params,
                timeout=60,
                headers={"User-Agent": "ai-safety-study-curator/0.1"},
            )
            if r.status_code == 429:
                last_err = "429 rate-limited"
                continue
            r.raise_for_status()
            break
        except httpx.HTTPError as e:
            last_err = str(e)
            continue
    else:
        print(f"[curate] arXiv fetch failed after retries: {last_err}", file=sys.stderr)
        return []

    ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    try:
        root = ET.fromstring(r.text)
    except ET.ParseError as e:
        print(f"[curate] arXiv parse failed: {e}", file=sys.stderr)
        return []

    candidates = []
    for entry in root.findall("a:entry", ns):
        published = parse_iso(entry.findtext("a:published", default="", namespaces=ns))
        if published is None or published.date() < after_date.date():
            continue
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        title = re.sub(r"\s+", " ", title)
        summary = (entry.findtext("a:summary", default="", namespaces=ns) or "").strip()
        summary = re.sub(r"\s+", " ", summary)
        # arXiv ID: the abs URL has the ID
        id_url = entry.findtext("a:id", default="", namespaces=ns)
        m = re.search(r"abs/([^v\s]+)", id_url)
        arxiv_id = m.group(1) if m else None
        # Authors
        authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
        authors = [a for a in authors if a]
        # Verify allowlist authors using full first+last match.
        matched_researchers = {a: author_matches_allowlist(a) for a in authors}
        matches = sum(1 for v in matched_researchers.values() if v)
        if matches == 0:
            continue
        # Belt-and-suspenders: also require a safety keyword. Cheap insurance
        # against authors who happen to publish in unrelated areas too.
        content_blob = (title + " " + summary).lower()
        if not any(kw in content_blob for kw in SAFETY_KEYWORDS):
            continue
        days_old = (datetime.now(timezone.utc) - published).days
        # arXiv base bumped so safety papers compete with high-karma LW posts.
        # LW scores get sqrt-compressed below; arXiv stays linear here so
        # multi-author papers from the safety community pop.
        score = 150 + 30 * matches - 4 * days_old
        # PDF link
        pdf_url = None
        for link in entry.findall("a:link", ns):
            if link.attrib.get("title") == "pdf":
                pdf_url = link.attrib.get("href")
                break
        if pdf_url is None and arxiv_id:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
        candidates.append({
            "id": arxiv_id or id_url,
            "source": "arxiv",
            "title": title,
            "url": f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else id_url,
            "pdf_url": pdf_url,
            "arxiv_id": arxiv_id,
            "authors": authors,
            "posted_at": published.isoformat(),
            "days_old": days_old,
            "abstract": summary[:600],
            "engagement": matches,  # number of allowlist authors on the paper
            "score": round(score, 2),
        })
    return candidates


def parse_iso(s):
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def load_seminal(seminal_path):
    """Pick a random seminal paper not yet in the database (best-effort).

    The candidate is given a high score so deliver.py's balanced selection
    will pick it up alongside fresh AF/LW picks. Returns a list with 0 or 1
    candidate.
    """
    import random
    p = Path(seminal_path) if not isinstance(seminal_path, Path) else seminal_path
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError:
        return []
    papers = data.get("papers", [])
    if not papers:
        return []
    # The full pool is shuffled; deliver.py's dedup will skip any already-known
    # ones, so there's no point checking known-state here.
    random.shuffle(papers)
    chosen = papers[0]
    today = datetime.now(timezone.utc)
    return [{
        "id": chosen.get("arxiv_id") or chosen["url"],
        "source": "seminal",
        "title": chosen["title"],
        "url": chosen["url"],
        "pdf_url": chosen.get("pdf_url"),
        "arxiv_id": chosen.get("arxiv_id"),
        "authors": chosen.get("authors", []),
        "posted_at": today.isoformat(),
        "days_old": 0,
        "abstract": chosen.get("abstract", ""),
        "tags": chosen.get("tags", []),
        "engagement": 999,
        "score": 200.0,  # outranks most fresh items so it gets picked when present
    }]


def main():
    from pathlib import Path
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="lookback window in days")
    ap.add_argument("--min-karma", type=int, default=60, help="LW karma threshold")
    ap.add_argument(
        "--seminal", default=str(Path(__file__).parent.parent.parent.parent.parent / "seminal.json"),
        help="path to seminal.json (default: ../../../../../seminal.json relative to this script)"
    )
    ap.add_argument("--no-seminal", action="store_true", help="skip seminal-paper injection")
    args = ap.parse_args()

    after = datetime.now(timezone.utc) - timedelta(days=args.days)

    lw = fetch_lw_posts(after, min_karma=args.min_karma)
    arxiv = fetch_arxiv_papers(after)
    seminal = [] if args.no_seminal else load_seminal(args.seminal)

    all_candidates = lw + arxiv + seminal
    # Dedup by URL
    seen = set()
    deduped = []
    for c in all_candidates:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        deduped.append(c)

    deduped.sort(key=lambda x: x["score"], reverse=True)

    print(json.dumps(deduped, indent=2))


if __name__ == "__main__":
    main()
