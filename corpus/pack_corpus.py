#!/usr/bin/env python3
"""ArchiveProof corpus packing: apply the pre-fixed trim rule from CORPUS.md.

Rule (fixed before findings, never by interestingness):
  1. Strip Reporter syllabus sections.
  2. Strip counsel listings.
Originals in docs/ are untouched; trimmed copies go to packed/ with
chronological filenames (<decision-date>_<doc_id>.txt) so ArchiveProof's
sorted ingest packs the archive chronologically. Each packed doc keeps its
[SCOTUS-...] header line. Writes pack_stats.json with before/after counts
for both token estimates (words x1.33 and chars/4).
"""
import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

OPINION_MARKER = re.compile(
    r"[^\n]{0,90}delivered the opinion[^\n]*"
    r"|[^\n]{0,90}announced the judgment[^\n]*"
    r"|\nOpinion of the Court\s*\n"
    r"|Opinion of the Court by[^\n]*"
    r"|\bPER CURIAM\.[^\n]*|\nPer Curiam\b[^\n]*"
    r"|\n[A-Z][A-Z .'-]{2,30}, (?:Chief )?Justice\.\s*\n"
    r"|\n[A-Z][A-Z .'-]{2,30}, J\.\s*\n",
    re.I,
)
SYLLABUS = re.compile(r"\nSyllabus\s*\n")
COUNSEL = re.compile(
    r"argued the cause"
    r"|, for (?:the )?(?:petitioner|respondent|appellant|appellee|plaintiff|defendant)"
    r"|for (?:the )?United States\."
    r"|on the briefs?\b"
    r"|Briefs? of amici|briefs? were filed",
    re.I,
)


def stats(texts):
    words = sum(len(t.split()) for t in texts)
    chars = sum(len(t) for t in texts)
    return {
        "docs": len(texts),
        "words": words,
        "chars": chars,
        "token_est_words_x1.33": round(words * 1.33),
        "token_est_chars_div4": round(chars / 4),
    }


def find_opinion_marker(text):
    """First opinion-start marker, skipping the syllabus summary line
    ("X, J., delivered the opinion of the Court, in which ... joined.
    Y, J., filed a concurring opinion, post, p. ...") which sits before
    the counsel listings and otherwise defeats both strips (found in the
    govinfo-recovered docs, Dec 13, 2026). Falls back to the first match
    if every match looks like a summary line. Same pre-fixed trim rule;
    this only identifies the true opinion start."""
    first = None
    for m in OPINION_MARKER.finditer(text, 0, 40000):
        if first is None:
            first = m
        para_start = text.rfind("\n\n", 0, m.start()) + 2
        para_end = text.find("\n\n", m.start())
        para = text[para_start: para_end if para_end > 0 else len(text)]
        if len(para) < 600 and (("in which" in para and "joined" in para)
                                or ("post, p." in para and
                                    ("concurring" in para
                                     or "dissenting" in para))):
            continue  # syllabus summary line, not the opinion heading
        return m
    return first


def trim(text):
    """Return (stage1_text, stage2_text, info). Stage1 = syllabus stripped,
    stage2 = syllabus + counsel stripped."""
    info = {"syllabus_stripped": False, "counsel_stripped": False,
            "opinion_marker": False, "syllabus_to_opinion": False}
    marker = find_opinion_marker(text)
    if not marker:
        return text, text, info
    info["opinion_marker"] = True
    op_start = marker.start()
    # Counsel segment: first counsel-pattern line before the opinion.
    counsel_start = None
    cm = COUNSEL.search(text, 0, op_start)
    if cm:
        counsel_start = text.rfind("\n", 0, cm.start()) + 1
    stage1 = text
    sm = SYLLABUS.search(text, 0, 8000)
    if sm and sm.start() < op_start:
        # Syllabus ends at counsel listings if present, else at the opinion.
        end = counsel_start if (counsel_start and counsel_start > sm.start()) else op_start
        info["syllabus_to_opinion"] = end == op_start
        stage1 = text[: sm.start()] + "\n" + text[end:]
        info["syllabus_stripped"] = True
    # Stage 2: remove counsel segment (recomputed on stage1 text).
    stage2 = stage1
    marker2 = find_opinion_marker(stage1)
    if marker2:
        cm2 = COUNSEL.search(stage1, 0, marker2.start())
        if cm2:
            cs = stage1.rfind("\n", 0, cm2.start()) + 1
            stage2 = stage1[:cs] + stage1[marker2.start():].lstrip("\n")
            info["counsel_stripped"] = True
    return stage1, stage2, info


def main():
    manifest = {}
    with open(os.path.join(HERE, "manifest.jsonl"), encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            manifest[row["doc_id"]] = row
    packed_dir = os.path.join(HERE, "packed")
    os.makedirs(packed_dir, exist_ok=True)
    for old in glob.glob(os.path.join(packed_dir, "*.txt")):
        os.remove(old)

    before, after1, after2 = [], [], []
    counts = {"syllabus_stripped": 0, "counsel_stripped": 0,
              "no_opinion_marker": [], "syllabus_to_opinion": 0}
    for path in sorted(glob.glob(os.path.join(HERE, "docs", "*.txt"))):
        doc_id = os.path.splitext(os.path.basename(path))[0]
        text = open(path, encoding="utf-8").read()
        s1, s2, info = trim(text)
        before.append(text); after1.append(s1); after2.append(s2)
        counts["syllabus_stripped"] += info["syllabus_stripped"]
        counts["counsel_stripped"] += info["counsel_stripped"]
        counts["syllabus_to_opinion"] += info["syllabus_to_opinion"]
        if not info["opinion_marker"]:
            counts["no_opinion_marker"].append(doc_id)
        date = manifest.get(doc_id, {}).get("date_decision", "9999-99-99")
        out = os.path.join(packed_dir, f"{date}_{doc_id}.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write(s2)

    result = {
        "rule": "CORPUS.md pre-fixed trim: (1) strip Reporter syllabus, "
                "(2) strip counsel listings; never by interestingness",
        "before": stats(before),
        "after_syllabus_strip": stats(after1),
        "after_syllabus_and_counsel_strip": stats(after2),
        "counts": counts,
        "packed_dir": "packed/ (chronological <date>_<doc_id>.txt)",
        "note": "Token counts are estimates (words x1.33; chars/4 = "
                "ArchiveProof estimate) until Savant API usage on a real run.",
    }
    with open(os.path.join(HERE, "pack_stats.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
