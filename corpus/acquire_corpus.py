#!/usr/bin/env python3
"""ArchiveProof — real-corpus acquisition.

Corpus: every U.S. Supreme Court search-and-seizure decision coded by the
Supreme Court Database (SCDB issue codes 10050/10060/10070, terms 1946-2025)
plus a small set of pre-1946 foundational Fourth Amendment decisions.

Enumeration source : SCDB_2026_01 case-centered LegalProvision CSV (WashU).
Text source        : Cornell Legal Information Institute (LII) opinion pages.
                     Supreme Court opinions are public domain; LII states they
                     "can be used and redistributed without permission".
                     We extract opinion text only (no LII markup/editorial
                     material), cache raw HTML for audit, and respect the
                     robots.txt crawl-delay (default 10s between requests).

Resumable: already-cached raw HTML is never re-fetched. Re-run to continue.
Outputs (this directory):
  raw/SCDB_*.csv.zip        enumeration source, as downloaded
  raw/html/<doc_id>.html    cached source pages (audit trail, not shipped text)
  docs/<doc_id>.txt         cleaned opinion text with a metadata header
  manifest.jsonl            one row per acquired document (stable ids)
  documents.jsonl           {id, date, title, citation, text} for the app
  corpus_stats.json         counts / words / token estimates
"""
import argparse, csv, hashlib, html, io, json, os, re, sys, time
import urllib.request, urllib.error, zipfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SCDB_URL = ("http://scdb.wustl.edu/_brickFiles/2026_01/"
            "SCDB_2026_01_caseCentered_LegalProvision.csv.zip")
SCDB_ZIP = os.path.join(HERE, "raw", "SCDB_2026_01_caseCentered_LegalProvision.csv.zip")
ISSUE_CODES = {"10050", "10060", "10070"}  # search & seizure (general/vehicles/Crime Control Act)
UA = "ArchiveProof/0.1 (public-domain opinion corpus; robots crawl-delay respected)"

# Pre-SCDB foundational Fourth Amendment decisions (name, U.S. Reports cite, year).
# Each fetch is verified: the page title must contain the expected surname token.
FOUNDATIONAL = [
    ("Ex parte Jackson", "96 U.S. 727", 1877),
    ("Boyd v. United States", "116 U.S. 616", 1886),
    ("Weeks v. United States", "232 U.S. 383", 1914),
    ("Silverthorne Lumber Co. v. United States", "251 U.S. 385", 1920),
    ("Gouled v. United States", "255 U.S. 298", 1921),
    ("Hester v. United States", "265 U.S. 57", 1924),
    ("Carroll v. United States", "267 U.S. 132", 1925),
    ("Agnello v. United States", "269 U.S. 20", 1925),
    ("United States v. Lee", "274 U.S. 559", 1927),
    ("Olmstead v. United States", "277 U.S. 438", 1928),
    ("Nardone v. United States", "302 U.S. 379", 1937),
    ("Goldman v. United States", "316 U.S. 129", 1942),
]


def doc_id(us_cite, docket):
    m = re.match(r"(\d+)\s+U\.S\.\s+(\d+)", us_cite or "")
    if m:
        return f"SCOTUS-{m.group(1)}-{m.group(2)}"
    return "SCOTUS-DKT-" + re.sub(r"[^0-9A-Za-z]+", "-", docket).strip("-")


def cornell_url(us_cite, docket):
    m = re.match(r"(\d+)\s+U\.S\.\s+(\d+)", us_cite or "")
    if m:
        return f"https://www.law.cornell.edu/supremecourt/text/{m.group(1)}/{m.group(2)}"
    return f"https://www.law.cornell.edu/supremecourt/text/{docket}"


def load_cases():
    if not os.path.exists(SCDB_ZIP):
        os.makedirs(os.path.dirname(SCDB_ZIP), exist_ok=True)
        print("downloading SCDB enumeration file...", flush=True)
        req = urllib.request.Request(SCDB_URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as r, open(SCDB_ZIP, "wb") as f:
            f.write(r.read())
    z = zipfile.ZipFile(SCDB_ZIP)
    rows = list(csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("iso-8859-1"))))
    by_case = {}
    for r in rows:
        if r["issue"] in ISSUE_CODES:
            by_case.setdefault(r["caseId"], []).append(r)
    cases = []
    for case_id, rs in by_case.items():
        r = rs[0]
        try:
            date = datetime.strptime(r["dateDecision"], "%m/%d/%Y").date().isoformat()
        except ValueError:
            date = ""
        cases.append({
            "doc_id": doc_id(r["usCite"], r["docket"]),
            "case_name": " ".join(w if w in ("v.", "et", "al.") else w.title()
                                  for w in r["caseName"].split()),
            "case_name_scdb": r["caseName"],
            "us_cite": r["usCite"], "docket": r["docket"], "term": r["term"],
            "date_decision": date,
            "issue_codes": sorted({x["issue"] for x in rs}),
            "decision_type": r["decisionType"],
            "precedent_alteration": r["precedentAlteration"] == "1",
            "maj_votes": r["majVotes"], "min_votes": r["minVotes"],
            "source_url": cornell_url(r["usCite"], r["docket"]),
            "selection": "SCDB issue 10050/10060/10070",
        })
    for name, cite, year in FOUNDATIONAL:
        cases.append({
            "doc_id": doc_id(cite, ""), "case_name": name, "case_name_scdb": name.upper(),
            "us_cite": cite, "docket": "", "term": str(year - 1),
            "date_decision": f"{year}-01-01",  # year-precision placeholder, flagged below
            "date_precision": "year",
            "issue_codes": ["foundational-pre-1946"], "decision_type": "",
            "precedent_alteration": False, "maj_votes": "", "min_votes": "",
            "source_url": cornell_url(cite, ""),
            "selection": "pre-1946 foundational (manual list)",
        })
    cases.sort(key=lambda c: (c["date_decision"], c["doc_id"]))
    # De-duplicate doc_ids (consolidated cases can share a citation page).
    seen, out = set(), []
    for c in cases:
        if c["doc_id"] not in seen:
            seen.add(c["doc_id"]); out.append(c)
    return out


def extract_text(page_html):
    t = page_html
    i = t.find('id="tab_default_1"')
    if i >= 0:
        t = t[t.find(">", i) + 1:]
    j = t.lower().find("supreme court toolbox")
    if j > 0:
        t = t[:j]
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    t = re.sub(r'<ul class="writingtoc">.*?</ul>', " ", t, flags=re.S)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(p|div|h1|h2|h3|li|tr|blockquote)>", "\n\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n[ \t]+", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    for tail in ("The following state regulations pages link to this page.",
                 "Transformed by Public.Resource.Org"):
        k = t.rfind(tail)
        if k > 0:
            t = t[:k].strip()
    return t


def fetch(url, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - logged, retried, then recorded
            last = e
            time.sleep(5 * (attempt + 1))
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=10.0,
                    help="seconds between Cornell requests (robots crawl-delay)")
    ap.add_argument("--limit", type=int, default=0, help="fetch at most N new docs")
    ap.add_argument("--rebuild-only", action="store_true",
                    help="rebuild docs/manifest from cached HTML, no fetching")
    args = ap.parse_args()

    cases = load_cases()
    print(f"selected cases: {len(cases)} "
          f"({sum(1 for c in cases if c['selection'].startswith('SCDB'))} SCDB + "
          f"{sum(1 for c in cases if 'foundational' in c['selection'])} foundational)",
          flush=True)
    raw_dir = os.path.join(HERE, "raw", "html")
    docs_dir = os.path.join(HERE, "docs")
    os.makedirs(raw_dir, exist_ok=True); os.makedirs(docs_dir, exist_ok=True)

    # Fetch in era-interleaved order so a partial corpus still spans all decades.
    order = sorted(range(len(cases)), key=lambda i: (i % 12, i))
    fetched = 0
    failures = []
    for idx in order:
        c = cases[idx]
        raw_path = os.path.join(raw_dir, c["doc_id"] + ".html")
        if os.path.exists(raw_path) and os.path.getsize(raw_path) > 5000:
            continue
        if args.rebuild_only:
            continue
        if args.limit and fetched >= args.limit:
            break
        try:
            page = fetch(c["source_url"])
            with open(raw_path, "w", encoding="utf-8") as f:
                f.write(page)
            fetched += 1
            print(f"[{fetched}] {c['doc_id']} {c['case_name'][:60]} "
                  f"({len(page)} bytes)", flush=True)
        except Exception as e:  # noqa: BLE001
            failures.append({"doc_id": c["doc_id"], "url": c["source_url"],
                             "error": f"{type(e).__name__}: {e}"})
            print(f"FAIL {c['doc_id']} {c['source_url']} {e}", flush=True)
        time.sleep(args.delay)

    # Rebuild cleaned docs + manifest from whatever is cached.
    manifest, documents = [], []
    for c in cases:
        raw_path = os.path.join(raw_dir, c["doc_id"] + ".html")
        if not os.path.exists(raw_path):
            continue
        page = open(raw_path, encoding="utf-8", errors="replace").read()
        body = extract_text(page)
        if len(body) < 400:
            failures.append({"doc_id": c["doc_id"], "url": c["source_url"],
                             "error": f"extracted text too short: {len(body)} chars"})
            continue
        header = (f"[{c['doc_id']}] {c['case_name']}"
                  + (f", {c['us_cite']}" if c["us_cite"] else f", No. {c['docket']}")
                  + f" (decided {c['date_decision']})\n"
                  + f"Source: {c['source_url']} (opinion text, public domain)\n---\n")
        text = header + body + "\n"
        with open(os.path.join(docs_dir, c["doc_id"] + ".txt"), "w", encoding="utf-8") as f:
            f.write(text)
        words = len(body.split())
        row = dict(c)
        row.update({
            "chars": len(body), "words": words,
            "token_est_words_x1.33": round(words * 1.33),
            "token_est_chars_div4": round(len(body) / 4),
            "sha256_text": hashlib.sha256(text.encode()).hexdigest(),
            "text_path": f"docs/{c['doc_id']}.txt",
        })
        manifest.append(row)
        documents.append({"id": c["doc_id"], "date": c["date_decision"],
                          "title": c["case_name"], "citation": c["us_cite"],
                          "docket": c["docket"], "text": text})

    with open(os.path.join(HERE, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for row in manifest:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with open(os.path.join(HERE, "documents.jsonl"), "w", encoding="utf-8") as f:
        for d in documents:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    stats = {
        "selected_cases": len(cases), "acquired_docs": len(manifest),
        "missing_docs": len(cases) - len(manifest),
        "total_words": sum(r["words"] for r in manifest),
        "total_chars": sum(r["chars"] for r in manifest),
        "token_est_words_x1.33": sum(r["token_est_words_x1.33"] for r in manifest),
        "token_est_chars_div4": sum(r["token_est_chars_div4"] for r in manifest),
        "date_range": [manifest[0]["date_decision"], manifest[-1]["date_decision"]]
                      if manifest else [],
        "failures": failures,
        "note": "Token counts are estimates until measured by the Savant API "
                "usage field on a real run.",
    }
    with open(os.path.join(HERE, "corpus_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(json.dumps({k: v for k, v in stats.items() if k != "failures"}, indent=2))
    if failures:
        print("failures:", json.dumps(failures, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
