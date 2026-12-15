# Corpus — selection and acquisition

**Every U.S. Supreme Court search-and-seizure (Fourth Amendment) opinion,
1877–2026, in one context: 373 cases selected, 373/373 acquired.**

## Selection rule (fixed before any findings, no cherry-picking)

- Enumeration: Supreme Court Database release **SCDB_2026_01**
  (case-centered, LegalProvision file; terms 1946–2025), from
  Washington University.
- Filter: SCDB issue codes **10050** (search and seizure), **10060**
  (search and seizure, vehicles), **10070** (search and seizure, Crime
  Control Act) → 447 rows → **361 unique cases**.
- Plus 12 pre-1946 foundational decisions SCDB does not cover
  (*Ex parte Jackson* 1877 through *Goldman* 1942; list in
  `acquire_corpus.py`).
- **Total selected: 373 documents.**

## Sources (all public domain)

U.S. Supreme Court opinions are public domain (federal judicial works).
Texts retrieved from:

- **Cornell Legal Information Institute** (323 docs) — LII states that
  decisions retrieved via its pages can be used and redistributed
  without permission. Opinion text only; no LII markup or editorial
  material is shipped.
- **govinfo** U.S. Reports bound-volume PDFs, U.S. Government
  Publishing Office (48 docs).
- **supremecourt.gov** preliminary prints (2 docs).
- Case enumeration: **Supreme Court Database** (Washington University).

Per-document source URL + SHA-256: `manifest.jsonl`.
Recovery log for the 51 documents Cornell LII could not serve:
`recovery_log.json` (48 govinfo PDFs, 2 supremecourt.gov preliminary
prints, 1 Cornell LII docket-parts recovery).

Acquisition scripts (`acquire_corpus.py`, `recover_missing.py`) respect
robots crawl-delay and reproduce the corpus from the public sources
above. Raw cached HTML/PDFs are not shipped; the manifest, source URLs,
and SHA-256 hashes provide provenance.

## Packing

The shipped pack is `packed-full-nofn/` (373 documents, chronological
filenames). The pack rule — majority + concurrences + dissents kept
whole; Reporter's syllabus, counsel/amici listings, and footnotes
stripped, with documented PDF exceptions — is in `PACK.md`, with
per-document detail in `pack_full_nofn_stats.json`.
