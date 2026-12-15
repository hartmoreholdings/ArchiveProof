# Corpus pack — the documented trim rule

Shipped pack: `packed-full-nofn/` — **373/373 documents**, chronological
filenames `<date>_<doc_id>.txt`, majority opinions, concurrences, and
dissents kept whole. No documents were subsetted to fit the context
window, and nothing was trimmed by interestingness; the rule below was
fixed before any findings and applied uniformly.

## What was stripped, and why

1. **Reporter's syllabus** — not part of the opinion; removed at the
   opinion-start marker (209 docs).
2. **Counsel/amici listings** — removed before the opinion start
   (294 docs).
3. **Footnotes** — removed from Cornell LII raw HTML markup
   (286 docs changed; the pipeline was verified to reproduce the
   unstripped pack byte-for-byte with footnote removal disabled) and,
   for PDF-sourced docs, by typographic block detection deleted only
   on exact word-sequence match (43 docs, 321 blocks).

Scripts: `pack_corpus.py` (syllabus/counsel), `pack_full_nofn.py`
(footnote-stripped full pack). Per-document detail:
`pack_full_nofn_stats.json`.

## Documented exceptions

- 6 scanned-OCR PDFs kept whole because typography is unreliable
  there: 364-283, 399-519, 399-520, 399-521, 442-465, 471-146.
- 1 PDF with no footnote blocks found, kept whole: 565-469.
- 2 unmatched footnote blocks kept and listed: 569-1, 569-435.
- Inline superscript reference numbers remain in some PDF-sourced
  body text.

A reader who needs footnotes or the syllabus should consult the
original opinions — `manifest.jsonl` gives the source URL and SHA-256
for every document.

## Packed size and live-run usage

- 373 documents, 2,120,049 words.
- Pre-run estimates: 2.82M tokens (words×1.33) to 3.21M tokens
  (chars/4).
- **Actual API-reported usage, one SubQ Savant request:
  2,911,034 input tokens** (72.8% of the 4M window) + 42,448 output
  tokens. Evidence: `../results/scotus_report.json`.
