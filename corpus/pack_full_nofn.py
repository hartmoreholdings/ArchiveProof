#!/usr/bin/env python3
"""ArchiveProof corpus pack, Trim Step 5 (adopted Dec 13, 2026):
footnote-stripped FULL pack -> packed-full-nofn/ (same 373 filenames as
packed/; packed/ untouched). Majority + concurrences + dissents all kept;
syllabus + counsel trim (Steps 1-2) retained. Majority-only pack
(packed-majority/, Trim Step 4) is the fallback variant.

Exact rule (documented in PACK.md, never by interestingness):
  LII-sourced docs (323, incl. Safford 557-364 from its cached .ZS/.ZO/.ZX/
  .ZX1/.ZX2 part files): re-extract from cached raw HTML in raw/html/ with
  footnote markup removed BEFORE text extraction --
    * <div class="footnotes">...</div> blocks (balanced-div removal),
    * slip-format Notes blocks: <hr><h2|h3 class="fnheader">Notes</h..>
      followed by <p class="footnote"> bodies (case-insensitive),
    * inline footnote reference anchors (class="footnote" / "footref",
      or aria-label="footnote N").
  Then the original extract_text + header + pack_corpus.trim (syllabus +
  counsel) pipeline. Verified per doc: the same pipeline WITHOUT footnote
  stripping reproduces packed/ byte-for-byte; if it ever did not, or raw
  HTML were missing, the doc would fall back to packed/ text and be listed.
  PDF-sourced docs (50 govinfo/supremecourt): footnotes are page-bottom
  small type interleaved in packed/ text, and docs/ carries manual QA edits
  the clean pipeline does not reproduce, so blocks are identified from the
  cached raw PDF typography (pdftotext -bbox) and deleted from packed/ text
  only on an exact word-sequence match:
    * born-digital PDFs (44): a footnote block = words set in smaller type
      (height <10.4pt vs 10.5pt body) below the last body line of a page
      with >=20 body words, beginning with a footnote marker (digit/*/
      dagger, standalone or attached) or continuing a validated block from
      the previous page; appendix-headed blocks excluded. The block's word
      sequence (marker glyphs dropped; ligatures/soft-hyphens normalized;
      packed standalone marker tokens may intervene; first/last token may
      be merged into an adjacent body token) must match packed/ exactly --
      otherwise the block is KEPT and listed as unmatched.
    * scanned-OCR PDFs (6: 364-283, 399-519/520/521, 442-465, 471-146):
      typography unreliable; kept whole and listed.
  Inline superscript reference numbers inside PDF body text (e.g.
  "vehicle,2") are not removed; LII inline references are removed via
  markup. $0, no API calls. Token estimates: words x1.33 and chars/4.
"""
import glob
import html as html_mod
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import acquire_corpus as acq  # noqa: E402
import pack_corpus as pc  # noqa: E402

OUT = os.path.join(HERE, "packed-full-nofn")
OLD_OCR = {"SCOTUS-364-283", "SCOTUS-399-519", "SCOTUS-399-520",
           "SCOTUS-399-521", "SCOTUS-442-465", "SCOTUS-471-146"}
SAFFORD_PARTS = [".ZS", ".ZO", ".ZX", ".ZX1", ".ZX2"]
LIG = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
MARKER = re.compile(r"\d{1,2}|\*|†")


def stats(texts):
    words = sum(len(t.split()) for t in texts)
    chars = sum(len(t) for t in texts)
    return {"docs": len(texts), "words": words, "chars": chars,
            "token_est_words_x1.33": round(words * 1.33),
            "token_est_chars_div4": round(chars / 4),
            "pct_of_4m_words_x1.33": round(words * 1.33 / 40000, 1),
            "pct_of_4m_chars_div4": round(chars / 4 / 40000, 1)}


def header(doc_id):
    t = open(os.path.join(HERE, "docs", doc_id + ".txt"),
             encoding="utf-8").read()
    return t.split("---\n", 1)[0] + "---\n"


# ---------- LII footnote stripping ----------
def strip_lii_footnotes(page):
    """Remove footnote bodies + inline refs from LII HTML.
    Returns (page, counts dict)."""
    counts = {"div_blocks": 0, "notes_blocks": 0, "refs": 0}
    while True:
        m = re.search(r'<div class="footnotes">', page)
        if not m:
            break
        depth, end = 0, None
        for mm in re.finditer(r"<div\b[^>]*>|</div>", page[m.start():]):
            depth += -1 if mm.group(0).startswith("</") else 1
            if depth == 0:
                end = m.start() + mm.end()
                break
        if end is None:
            raise ValueError("unbalanced div.footnotes")
        page = page[:m.start()] + " " + page[end:]
        counts["div_blocks"] += 1
    page, n = re.subn(
        r'(?:<hr\s*/?>\s*)?<h[23] class="fnheader">.*?</h[23]>'
        r'(?:\s*<p class="footnote"[^>]*>.*?</p>)+',
        " ", page, flags=re.S | re.I)
    counts["notes_blocks"] += n
    for pat in (r'<a[^>]*class="footnote"[^>]*>[^<]*</a>',
                r'<a[^>]*class="footref"[^>]*>.*?</a>',
                r'<a[^>]*aria-label="footnote [^"]*"[^>]*>.*?</a>'):
        page, n = re.subn(pat, "", page, flags=re.S | re.I)
        counts["refs"] += n
    return page, counts


def lii_body(doc_id, strip):
    """Opinion body from cached raw HTML, optionally footnote-stripped."""
    if doc_id == "SCOTUS-557-364":
        parts, totals = [], {"div_blocks": 0, "notes_blocks": 0, "refs": 0}
        for suf in SAFFORD_PARTS:
            page = open(os.path.join(HERE, "raw", "html",
                                     doc_id + suf + ".html"),
                        encoding="utf-8", errors="replace").read()
            if strip:
                page, c = strip_lii_footnotes(page)
                for k in totals:
                    totals[k] += c[k]
                if re.search(r'class="(?:footnote|footnotes|fnheader|'
                             r'footref)"', page, re.I):
                    raise ValueError(f"leftover footnote markup {suf}")
            body = acq.extract_text(page)
            if suf != ".ZS":
                body = body[body.find("\n\nJustice "):]
            parts.append(body)
        return "".join(parts), totals
    page = open(os.path.join(HERE, "raw", "html", doc_id + ".html"),
                encoding="utf-8", errors="replace").read()
    counts = {"div_blocks": 0, "notes_blocks": 0, "refs": 0}
    if strip:
        page, counts = strip_lii_footnotes(page)
        if re.search(r'class="(?:footnote|footnotes|fnheader|footref)"',
                     page, re.I):
            raise ValueError("leftover footnote markup")
    return acq.extract_text(page), counts


# ---------- PDF footnote blocks (bbox typography) ----------
def norm(w):
    for k, v in LIG.items():
        w = w.replace(k, v)
    return w.replace("\xad", "")


def eq(w):
    return norm(w).lstrip("*†")


def pdf_blocks(doc_id):
    """Validated footnote blocks: list of (page, core_tokens, reason).
    Core tokens exclude marker glyphs (height <6.5pt digit/*/dagger)."""
    out = subprocess.run(
        ["pdftotext", "-bbox",
         os.path.join(HERE, "raw", "pdf", doc_id + ".pdf"), "-"],
        capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
    pages = re.findall(r"<page[^>]*>(.*?)</page>", out, re.S)
    res, prev = [], False
    for pi, pg in enumerate(pages):
        words = [(float(x1), float(y1), float(y2) - float(y1),
                  html_mod.unescape(w))
                 for x1, y1, x2, y2, w in re.findall(
                     r'<word xMin="([\d.]+)" yMin="([\d.]+)" '
                     r'xMax="([\d.]+)" yMax="([\d.]+)">([^<]+)</word>', pg)]
        body = [w for w in words if 10.4 <= w[2] <= 10.6]
        if len(body) < 20:
            prev = False
            continue
        ymax = max(w[1] for w in body)
        cand = [w for w in words if w[2] < 10.4 and w[1] > ymax + 2]
        cand.sort(key=lambda w: (w[1], w[0]))
        lines = []
        for w in cand:
            if lines and w[1] - lines[-1][0][1] <= 4:
                lines[-1].append(w)
            else:
                lines.append([w])
        cand = [w for line in lines
                for w in sorted(line, key=lambda w: w[0])]
        toks = []  # [text, height, raw]
        for x, y, h, w in cand:
            if (toks and (toks[-1][2].endswith("\xad")
                          or toks[-1][2].endswith("-"))
                    and (w[:1].islower() or w[:1] == "[")):
                raw = toks[-1][2][:-1] + w
                toks[-1] = [norm(raw), toks[-1][1], raw]
            else:
                toks.append([norm(w), h, w])
        texts = [t[0] for t in toks]
        valid, reason = False, ""
        if len(toks) >= 3:
            if MARKER.fullmatch(texts[0]) or re.match(r"^[*†]\S", texts[0]):
                valid, reason = True, "marker"
            elif prev:
                valid, reason = True, "continuation"
            if texts[0].upper().startswith("APPENDIX"):
                valid, reason = False, "appendix-guard"
        if toks and valid:
            core = [eq(t[0]) for t in toks
                    if not (t[1] < 6.5 and MARKER.fullmatch(t[0]))]
            lead = texts[0] if MARKER.fullmatch(texts[0]) else (
                texts[0][0] if re.match(r"^[*†]\S", texts[0]) else None)
            res.append((pi, core, reason, lead))
        prev = valid
    return res


def find_block(ptoks, core, cursor, spans):
    """Find core word sequence in packed tokens [(eq_text, start, end)].
    Packed standalone marker tokens may intervene; a core token ending in
    '-' may merge with the next core token into one packed token; first
    core token may be the suffix of a packed token (merged with body) and
    last core token the prefix of one. Returns (char_start, char_end,
    tok_start, tok_end) or None. Non-overlapping with spans."""
    n = len(ptoks)
    for s in range(cursor, n):
        t0 = ptoks[s][0]
        start_off = None
        if t0 == core[0]:
            start_off = ptoks[s][1]
        elif len(t0) > len(core[0]) and t0.endswith(core[0]):
            start_off = ptoks[s][2] - len(core[0])
        if start_off is None:
            continue
        i, j = s, 0
        while j < len(core) and i < n:
            pt, ct = ptoks[i][0], core[j]
            if pt == ct or (j == 0 and pt.endswith(ct)) or (
                    j == len(core) - 1 and len(pt) > len(ct)
                    and pt.startswith(ct)):
                i += 1
                j += 1
            elif (ct.endswith("-") and j + 1 < len(core)
                    and ct[:-1] + core[j + 1] == pt):
                i += 1
                j += 2
            elif MARKER.fullmatch(pt):
                i += 1
            else:
                break
        if j == len(core):
            end_off = ptoks[i - 1][2]
            if ptoks[i - 1][0] != core[-1]:  # merged suffix: keep body tail
                end_off = ptoks[i - 1][1] + len(core[-1])
            if any(not (end_off <= a or start_off >= b) for a, b in spans):
                continue
            return start_off, end_off, s, i
    return None


def pdf_strip(doc_id, packed_text):
    """Delete matched footnote blocks from packed text.
    Returns (new_text, info)."""
    ptoks = [(eq(m.group(0)), m.start(), m.end())
             for m in re.finditer(r"\S+", packed_text)]
    dtoks = [(eq(t), 0, 0) for t in open(
        os.path.join(HERE, "docs", doc_id + ".txt"),
        encoding="utf-8").read().split()]
    spans, cursor = [], 0
    info = {"blocks_matched": 0, "blocks_unmatched": [],
            "blocks_trimmed_region": 0, "words_removed": 0}
    for pi, core, reason, lead in pdf_blocks(doc_id):
        found = (find_block(ptoks, core, cursor, spans)
                 or find_block(ptoks, core, 0, spans))
        if not found:
            if find_block(dtoks, core, 0, []):
                info["blocks_trimmed_region"] += 1
            else:
                info["blocks_unmatched"].append(
                    {"page": pi, "reason": reason, "words": len(core),
                     "first_words": " ".join(core[:12])})
            continue
        start, end, ts, te = found
        # Also delete a standalone marker token immediately before the
        # block (footnote number left at the end of the body paragraph).
        if lead and ts > 0 and ptoks[ts - 1][0] == lead:
            gap = packed_text[ptoks[ts - 1][2]:start]
            if gap.strip() == "":
                start = ptoks[ts - 1][1]
        spans.append((start, end))
        info["blocks_matched"] += 1
        info["words_removed"] += len(core)
        cursor = max(cursor, te)
    # Apply deletions back-to-front with paragraph-break cleanup.
    text = packed_text
    for start, end in sorted(spans, reverse=True):
        before, after = text[:start], text[end:]
        if before.endswith("\n\n") and after.startswith("\n\n"):
            after = after[2:]
        elif before.endswith(" ") and after.startswith(" "):
            after = after[1:]
        elif before.endswith("\n\n") and after.startswith("\n"):
            after = after[1:]
        text = before + after
    info["spans_deleted"] = len(spans)
    return text, info


def main():
    manifest = {}
    with open(os.path.join(HERE, "manifest.jsonl"), encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            manifest[row["doc_id"]] = row
    packed_files = sorted(os.listdir(os.path.join(HERE, "packed")))
    assert len(packed_files) == 373, len(packed_files)
    os.makedirs(OUT, exist_ok=True)
    for old in glob.glob(os.path.join(OUT, "*.txt")):
        os.remove(old)

    before_texts, after_texts = [], []
    report = {
        "rule": "Trim Step 5: footnote-stripped FULL "
                "pack; majority+concurrences+dissents kept, syllabus+"
                "counsel trim retained. LII: raw-HTML re-extraction with "
                "footnote markup removed. PDF: bbox-typography footnote "
                "blocks deleted from packed/ on exact word-sequence "
                "match only; unmatched blocks and scanned-OCR docs kept "
                "whole and listed. See PACK.md Trim Step 5.",
        "lii_docs": 0, "lii_docs_changed": 0, "lii_fallback": [],
        "lii_footnote_markup": {"div_blocks": 0, "notes_blocks": 0,
                                "refs": 0},
        "pdf_docs": 0, "pdf_docs_stripped": 0, "pdf_kept_whole": [],
        "pdf_blocks_matched": 0, "pdf_blocks_trimmed_region": 0,
        "pdf_blocks_unmatched": [], "per_doc": {},
    }
    for fname in packed_files:
        doc_id = fname.split("_", 1)[1][:-4]
        packed_text = open(os.path.join(HERE, "packed", fname),
                           encoding="utf-8").read()
        before_texts.append(packed_text)
        row = manifest[doc_id]
        if "cornell" in row["source_url"]:
            report["lii_docs"] += 1
            try:
                body0, _ = lii_body(doc_id, strip=False)
                _, repro, _ = pc.trim(header(doc_id) + body0 + "\n")
                if repro != packed_text:
                    raise ValueError("reproduction != packed/")
                body, counts = lii_body(doc_id, strip=True)
                _, new_text, _ = pc.trim(header(doc_id) + body + "\n")
                for k in report["lii_footnote_markup"]:
                    report["lii_footnote_markup"][k] += counts[k]
            except Exception as e:  # noqa: BLE001 - listed fallback
                new_text = packed_text
                report["lii_fallback"].append(
                    {"doc_id": doc_id, "reason": f"{type(e).__name__}: {e}"})
            if new_text != packed_text:
                report["lii_docs_changed"] += 1
            kind = "lii"
        else:
            report["pdf_docs"] += 1
            kind = "pdf"
            if doc_id in OLD_OCR:
                new_text = packed_text
                report["pdf_kept_whole"].append(
                    {"doc_id": doc_id,
                     "reason": "scanned-OCR PDF; typography unreliable"})
            else:
                new_text, info = pdf_strip(doc_id, packed_text)
                report["pdf_blocks_matched"] += info["blocks_matched"]
                report["pdf_blocks_trimmed_region"] += \
                    info["blocks_trimmed_region"]
                for b in info["blocks_unmatched"]:
                    report["pdf_blocks_unmatched"].append(
                        {"doc_id": doc_id, **b})
                if info["blocks_matched"]:
                    report["pdf_docs_stripped"] += 1
                else:
                    report["pdf_kept_whole"].append(
                        {"doc_id": doc_id,
                         "reason": "no footnote blocks matched "
                                   "(none found or all unmatched)"})
                report["per_doc"][doc_id] = info
        after_texts.append(new_text)
        report["per_doc"].setdefault(doc_id, {})["kind"] = kind
        report["per_doc"][doc_id]["words_before"] = len(packed_text.split())
        report["per_doc"][doc_id]["words_after"] = len(new_text.split())
        with open(os.path.join(OUT, fname), "w", encoding="utf-8") as f:
            f.write(new_text)

    report["before_full_pack"] = stats(before_texts)
    report["after_footnote_stripped"] = stats(after_texts)
    report["target_chars_div4_le_3.4m"] = (
        report["after_footnote_stripped"]["token_est_chars_div4"]
        <= 3_400_000)
    report["note"] = ("Token counts are estimates (words x1.33; chars/4) "
                      "until Savant API usage on a real run. packed/ and "
                      "packed-majority/ untouched.")
    with open(os.path.join(HERE, "pack_full_nofn_stats.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    summary = {k: v for k, v in report.items()
               if k not in ("per_doc", "pdf_blocks_unmatched")}
    summary["pdf_blocks_unmatched_count"] = len(
        report["pdf_blocks_unmatched"])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
