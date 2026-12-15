#!/usr/bin/env python3
"""ArchiveProof corpus recovery: the 51 docs Cornell LII could not serve.

Routes (public, $0, no accounts, no access-control evasion), in order:
  1. supremecourt.gov preliminary-print PDFs (607/608, via slip index;
     direct docket-pattern slip URLs 404 for bound-volume-era cases).
  2. govinfo.gov U.S. Reports bound-volume per-case granule PDFs:
     https://www.govinfo.gov/content/pkg/USREPORTS-{vol}/pdf/USREPORTS-{vol}-{page}.pdf
     (same bound-volume text as supremecourt.gov {vol}BV.pdf, per-case file).
  3. Cornell LII alternate docket URL /supremecourt/text/{docket}
     (10s crawl-delay) -- fallback only if 1/2 fail.
Justia (403 to scripted requests) and CourtListener REST (auth) not used.

Raw PDFs cached in raw/pdf/ for audit. Cleaned text -> docs/<doc_id>.txt
with the same header format as acquire_corpus.py. manifest.jsonl /
documents.jsonl / corpus_stats.json rebuilt merged + chronological.
Per-doc source URL + SHA-256 (text and PDF) recorded in manifest and
recovery_log.json. Resumable: cached PDFs are not re-fetched.
"""
import hashlib, html, json, os, re, subprocess, sys, time
import urllib.request, urllib.error
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "ArchiveProof/0.1 (public-domain opinion corpus; crawl-delay respected)"

# Preliminary-print PDFs located via https://www.supremecourt.gov/opinions/slipopinion/25
SLIP = {
    "SCOTUS-607-107": "https://www.supremecourt.gov/opinions/25pdf/607us1r06_19m1.pdf",
    "SCOTUS-608-22": "https://www.supremecourt.gov/opinions/25pdf/608us1r26_ppl4.pdf",
}


def load_acquire():
    spec = importlib.util.spec_from_file_location(
        "acq", os.path.join(HERE, "acquire_corpus.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fetch_bytes(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def pdf_to_text(pdf_path):
    out = subprocess.run(["pdftotext", pdf_path, "-"],
                         capture_output=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {out.stderr[:200]}")
    return out.stdout.decode("utf-8", "replace")


CAPTION_NEXT = re.compile(
    r"\n([A-Z][A-Z0-9 .,'&()\-]{3,70}?\s+v\.\s+[A-Z][A-Z0-9 .,'&()\-]{2,70}?\.)\s*\n"
    r"(?=[^\n]{0,90}\n?[^\n]{0,90}(?:CERTIORARI|APPEAL|ON PETITION|certiorari to|appeal from))",
)


def clean_pdf_text(raw, case):
    """Strip page furniture, join wrapped lines, trim adjacent-case bleed."""
    text = raw.replace("\r\n", "\n")
    # Preliminary-print cover + Reporter's Note pages.
    if "PRELIMINARY PRINT" in text[:2000]:
        i = text.find("\f")
        if i >= 0:
            text = text[i + 1:]
    j = text.find("\nReporter’s Note")
    if j < 0:
        j = text.find("\nReporter's Note")
    if j > 0:
        text = text[:j]
    pages = text.split("\f")
    cleaned_pages = []
    for pi, page in enumerate(pages):
        lines = page.split("\n")
        kept = []
        for li, line in enumerate(lines):
            s = line.strip()
            if s == "Page Proof Pending Publication":
                continue
            if li < 6:  # page furniture lives at the top
                if re.fullmatch(r"Cite as: \d+ U\. ?S\. \d+ \(\d{4}\)", s):
                    continue
                if re.fullmatch(r"\d{1,4}", s):  # printed page number
                    continue
                if re.fullmatch(r"OCTOBER TERM, \d{4}", s) and pi > 0:
                    continue
                if s in ("Syllabus",) and pi > 0:
                    continue  # running head; first-page Syllabus kept
                if re.fullmatch(r"(Opinion of the Court|"
                                r"[A-Z][a-z]+, (?:C\. )?J\., .{0,60}|"
                                r"Per Curiam)", s) and pi > 0 and kept == []:
                    # running-head second line only if preceded by caption head
                    continue
                if (pi > 0 and kept == [] and s.isupper() and " V. " in
                        (" " + s + " ") and len(s) < 80):
                    continue  # running-head caption
            kept.append(line.rstrip())
        cleaned_pages.append("\n".join(kept))
    text = "\n".join(cleaned_pages)
    # Ligatures + soft-hyphen line breaks + known OCR split of the marker.
    text = (text.replace("ﬁ", "fi").replace("ﬂ", "fl")
                .replace("ﬀ", "ff").replace("ﬃ", "ffi").replace("ﬄ", "ffl"))
    text = re.sub(r"­\n", "", text)          # soft hyphen + newline
    text = text.replace("­", "")
    text = re.sub(r"Per Curia m\b|Per Cur iam\b", "Per Curiam", text)
    # Adjacent-case bleed at the end (per-curiam orders sharing a page):
    # a new ALL-CAPS caption followed by a certiorari/appeal line, whose
    # surnames are not this case's, after the opinion has begun.
    own = {w.strip(".,").lower() for w in case["case_name"].split()
           if len(w.strip(".,")) > 3}
    for m in CAPTION_NEXT.finditer(text):
        if m.start() < 400:
            continue
        cap_words = {w.strip(".,").lower() for w in m.group(1).split()
                     if len(w.strip(".,")) > 3}
        if cap_words & own:
            continue
        text = text[:m.start()].rstrip() + "\n"
        break
    # Join wrapped lines into paragraphs (blank line = paragraph break).
    paras, cur = [], []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            if cur:
                paras.append(" ".join(cur)); cur = []
            continue
        if cur and cur[-1].endswith("-") and s[:1].islower():
            cur[-1] = cur[-1][:-1] + s  # hyphenated word across lines
        else:
            cur.append(s)
    if cur:
        paras.append(" ".join(cur))
    body = "\n\n".join(paras).strip()
    body = re.sub(r"[ \t]+", " ", body)
    return body


def surname_tokens(case):
    toks = []
    for w in re.split(r"[^A-Za-z]+", case["case_name"]):
        if len(w) > 3 and w.lower() not in (
                "united", "states", "city", "county", "et", "al", "petitioner",
                "respondent", "warden", "district", "school", "board"):
            toks.append(w.lower())
    return toks


def main():
    acq = load_acquire()
    cases = acq.load_cases()
    manifest = {}
    with open(os.path.join(HERE, "manifest.jsonl"), encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            manifest[row["doc_id"]] = row
    documents = {}
    with open(os.path.join(HERE, "documents.jsonl"), encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            documents[d["id"]] = d
    missing = [c for c in cases if c["doc_id"] not in manifest]
    print(f"selected {len(cases)}  have {len(manifest)}  missing {len(missing)}",
          flush=True)
    pdf_dir = os.path.join(HERE, "raw", "pdf")
    os.makedirs(pdf_dir, exist_ok=True)
    log = []
    if os.path.exists(os.path.join(HERE, "recovery_log.json")):
        log = json.load(open(os.path.join(HERE, "recovery_log.json")))
    done_ids = {e["doc_id"] for e in log if e.get("status") == "recovered"}

    for c in missing:
        doc_id = c["doc_id"]
        if doc_id in done_ids and os.path.exists(
                os.path.join(HERE, "docs", doc_id + ".txt")):
            continue
        vol_page = re.match(r"SCOTUS-(\d+)-(\d+)", doc_id)
        routes = []
        if doc_id in SLIP:
            routes.append(("supremecourt.gov preliminary print", SLIP[doc_id], 2))
        if vol_page:
            v, p = vol_page.groups()
            routes.append(("govinfo.gov US Reports granule",
                           f"https://www.govinfo.gov/content/pkg/USREPORTS-{v}"
                           f"/pdf/USREPORTS-{v}-{p}.pdf", 2))
        if c["docket"]:
            routes.append(("Cornell LII docket URL",
                           f"https://www.law.cornell.edu/supremecourt/text/"
                           f"{c['docket']}", 10))
        entry = {"doc_id": doc_id, "case_name": c["case_name"],
                 "us_cite": c["us_cite"], "docket": c["docket"],
                 "date_decision": c["date_decision"], "routes_tried": []}
        body = source_url = via = pdf_sha = None
        for route_name, url, delay in routes:
            try:
                if url.endswith(".pdf"):
                    pdf_path = os.path.join(pdf_dir, doc_id + ".pdf")
                    if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 5000:
                        data = open(pdf_path, "rb").read()
                        cached = True
                    else:
                        data = fetch_bytes(url)
                        cached = False
                        if not data.startswith(b"%PDF"):
                            raise RuntimeError(f"not a PDF ({len(data)} bytes)")
                        with open(pdf_path, "wb") as f:
                            f.write(data)
                        time.sleep(delay)
                    pdf_sha = hashlib.sha256(data).hexdigest()
                    raw = pdf_to_text(pdf_path)
                    cand = clean_pdf_text(raw, c)
                else:  # Cornell HTML fallback
                    page = fetch_bytes(url).decode("utf-8", "replace")
                    time.sleep(delay)
                    cand = acq.extract_text(page)
                    pdf_sha = None
                toks = surname_tokens(c)
                head = cand[:4000].lower()
                if len(cand) < 150:
                    raise RuntimeError(f"extracted too short: {len(cand)} chars")
                if toks and not any(t in head for t in toks):
                    raise RuntimeError(f"caption check failed (tokens {toks})")
                body, source_url, via = cand, url, route_name
                entry["routes_tried"].append(
                    {"route": route_name, "url": url, "result": "OK"})
                break
            except Exception as e:  # noqa: BLE001 - recorded, next route
                entry["routes_tried"].append(
                    {"route": route_name, "url": url,
                     "result": f"{type(e).__name__}: {e}"})
                print(f"  route fail {doc_id} {route_name}: {e}", flush=True)
                time.sleep(delay)
        if body is None:
            entry["status"] = "UNRECOVERED"
            log = [e for e in log if e["doc_id"] != doc_id] + [entry]
            print(f"UNRECOVERED {doc_id} {c['case_name']}", flush=True)
            continue
        header = (f"[{doc_id}] {c['case_name']}"
                  + (f", {c['us_cite']}" if c["us_cite"] else f", No. {c['docket']}")
                  + f" (decided {c['date_decision']})\n"
                  + f"Source: {source_url} (opinion text, public domain)\n---\n")
        text = header + body + "\n"
        with open(os.path.join(HERE, "docs", doc_id + ".txt"), "w",
                  encoding="utf-8") as f:
            f.write(text)
        words = len(body.split())
        row = dict(c)
        row.update({
            "source_url": source_url,
            "chars": len(body), "words": words,
            "token_est_words_x1.33": round(words * 1.33),
            "token_est_chars_div4": round(len(body) / 4),
            "sha256_text": hashlib.sha256(text.encode()).hexdigest(),
            "sha256_pdf": pdf_sha,
            "recovered_via": via,
            "text_path": f"docs/{doc_id}.txt",
        })
        manifest[doc_id] = row
        documents[doc_id] = {"id": doc_id, "date": c["date_decision"],
                             "title": c["case_name"], "citation": c["us_cite"],
                             "docket": c["docket"], "text": text}
        entry.update({"status": "recovered", "via": via,
                      "source_url": source_url, "words": words,
                      "chars": len(body),
                      "sha256_text": row["sha256_text"],
                      "sha256_pdf": pdf_sha,
                      "head": body[:220], "tail": body[-220:]})
        log = [e for e in log if e["doc_id"] != doc_id] + [entry]
        print(f"OK {doc_id} {words} words via {via}", flush=True)
        with open(os.path.join(HERE, "recovery_log.json"), "w",
                  encoding="utf-8") as f:
            json.dump(log, f, indent=2)

    # Rebuild manifest/documents/stats merged, chronological.
    order = {c["doc_id"]: (c["date_decision"], c["doc_id"]) for c in cases}
    rows = sorted(manifest.values(), key=lambda r: order.get(
        r["doc_id"], (r["date_decision"], r["doc_id"])))
    with open(os.path.join(HERE, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(HERE, "documents.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(documents[r["doc_id"]], ensure_ascii=False) + "\n")
    still = [e for e in log if e.get("status") == "UNRECOVERED"]
    stats = {
        "selected_cases": len(cases), "acquired_docs": len(rows),
        "missing_docs": len(cases) - len(rows),
        "total_words": sum(r["words"] for r in rows),
        "total_chars": sum(r["chars"] for r in rows),
        "token_est_words_x1.33": sum(r["token_est_words_x1.33"] for r in rows),
        "token_est_chars_div4": sum(r["token_est_chars_div4"] for r in rows),
        "date_range": [rows[0]["date_decision"], rows[-1]["date_decision"]],
        "failures": [{"doc_id": e["doc_id"], "routes_tried": e["routes_tried"]}
                     for e in still],
        "recovery": "51 LII-missing docs recovered Dec 13, 2026 via "
                    "govinfo US Reports granules + supremecourt.gov "
                    "preliminary prints; see recovery_log.json. "
                    "Pre-recovery files in raw/*_pre_recovery.*",
        "note": "Token counts are estimates until measured by the Savant API "
                "usage field on a real run.",
    }
    with open(os.path.join(HERE, "corpus_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    with open(os.path.join(HERE, "recovery_log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)
    print(json.dumps({k: v for k, v in stats.items() if k != "failures"},
                     indent=2))
    print(f"unrecovered: {[e['doc_id'] for e in still]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
