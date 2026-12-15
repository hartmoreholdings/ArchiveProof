# Institutional Memory at Scale — ArchiveProof

### The Court vs. Itself: 149 years of Fourth Amendment law in one request

**149 years. 373 Supreme Court cases. One AI request. What if the most
important connection is one nobody knew to search for?**

Institutions forget what they said. ArchiveProof gives an archive a
memory of itself: we packed **every qualifying U.S. Supreme Court
search-and-seizure opinion under the documented selection rule below,
1877 to 2026 — 373 cases, majority opinions, concurrences, and dissents,
2,911,034 input tokens — into a single SubQ Savant request** and asked
where the Court contradicts itself. Then deterministic code re-checked
every quoted passage against the opinion it cites. Anything the model
invented or paraphrased is flagged, never silently trusted. The model
proposes; deterministic code disposes. The flagship run returned **5
quote-verified contradiction candidates** (see the audit note below on
what "verified" does and does not mean).

> **The discovery — a historical doctrinal reversal: a "cardinal rule" discarded 20 months later.**
> 1948, *Trupiano v. United States*, 334 U.S. 699: "It is a cardinal
> rule that, in seizing goods and articles, law enforcement agents must
> secure and use search warrants wherever reasonably practicable." vs.
> 1950, *United States v. Rabinowitz*, 339 U.S. 56: "The relevant test
> is not whether it is reasonable to procure a search warrant, but
> whether the search was reasonable." Both quotes machine-verified
> verbatim against the opinions; *Rabinowitz* expressly overruled
> *Trupiano* on this point. Nobody queries these two lesser-known cases
> together — the whole-archive request surfaced the pair on its own.
>
> **The calibration example** — the famous pair the system should find,
> and did: 1949, *Wolf v. Colorado*, 338 U.S. 25: "the Fourteenth
> Amendment does not forbid the admission of evidence obtained by an
> unreasonable search and seizure" vs. 1961, *Mapp v. Ohio*, 367 U.S.
> 643: "all evidence obtained by searches and seizures in violation of
> the Constitution" [is inadmissible]. *Wolf* governed from 1949 until
> *Mapp* overruled it in 1961 — doctrinal evolution, presented as a
> calibration check, not as an unresolved contradiction.

Built for the [Subquadratic Contextmaxxing competition](https://subq.ai/contextmax)
by Hartmore Holdings. Python 3 standard library only — zero dependencies.

## Why this needs Savant's 4M context

A contradiction lives *between* documents. The governing Fourth Amendment
test flips across this corpus — physical trespass (*Olmstead* 1928,
*Goldman* 1942) to reasonable expectation of privacy (*Katz* 1967) to the
trespass revival (*Jones* 2012, *Jardines* 2013); third-party doctrine
(*Miller* 1976, *Smith* 1979) to *Carpenter* (2018). Chunking + retrieval
(RAG) shows a model only the excerpts a keyword search already knew to
look for — it cannot surface a conflict between two passages nobody
thought to query together, 80 years apart. ArchiveProof removes the
retrieval bottleneck: Savant sees all 373 opinions simultaneously, so
cross-document reasoning is archive-wide rather than query-dependent.

If this worked equally well on a small-context model, it wouldn't be worth
building. Below is the control experiment that tests exactly that.

## The corpus — exactly what was packed, and what was stripped

**Selection (fixed before any findings, no cherry-picking):** Supreme
Court Database (SCDB_2026_01) issue codes 10050 / 10060 / 10070 (search
and seizure) — 361 unique cases — plus 12 pre-1946 foundational decisions
SCDB does not cover (*Ex parte Jackson* 1877 through *Goldman* 1942).
Total selected: **373. Acquired: 373/373.**

**Sources (all public domain):** Cornell Legal Information Institute
(323 docs), govinfo U.S. Reports bound-volume PDFs (48), supremecourt.gov
preliminary prints (2). Per-document source URL + SHA-256 in
`corpus/manifest.jsonl`; recovery log in `corpus/recovery_log.json`.
Supreme Court opinions are public domain; LII states decisions retrieved
via its pages can be used and redistributed without permission. We ship
opinion text only — no LII markup or editorial material.

**Pack rule (documented, applied uniformly, never by interestingness):**
majority + concurrences + dissents kept whole; the Reporter's syllabus,
counsel/amici listings, and footnotes stripped. Syllabus/counsel removed
at the opinion-start marker (209 / 294 docs respectively). Footnotes
removed from LII raw HTML markup (286 docs changed, pipeline verified to
reproduce the unstripped pack byte-for-byte) and, for PDF-sourced docs,
by typographic block detection deleted only on exact word-sequence match
(43 docs, 321 blocks). **Documented exceptions:** 6 scanned-OCR PDFs kept
whole because typography is unreliable there (364-283, 399-519/520/521,
442-465, 471-146), 1 PDF with no footnote blocks found (565-469), and 2
unmatched footnote blocks kept and listed (569-1, 569-435). Full rule and
per-doc lists: `corpus/PACK.md`, `corpus/pack_full_nofn_stats.json`.

**Packed size:** 373 documents, 2,120,049 words; estimated 2.82M tokens
(words×1.33) to 3.21M tokens (chars/4) before the run; actual API-reported
input: **2,911,034 tokens** in one request — 72.8% of Savant's
4M window, with the remainder as reasoning/output headroom. No documents
were subsetted to fit.

## How Savant is used (competition requirement)

- **Core long-context work is done by SubQ Savant** via the official API:
  `POST https://api.subq.ai/v1/chat/completions`, model pinned to
  `subq-savant-1.4` (never `-latest`).
- The **entire archive is packed into a single request** with stable
  document IDs and explicit delimiters, so the model can cite sources
  precisely.
- **Structured output** (`response_format: json_schema`, strict) forces
  the findings schema: contradictions (claim A vs claim B, each with doc
  ID + verbatim quote), timeline events, entities/relationships,
  overlooked facts. If structured output is rejected, the client retries
  once without it and relies on robust JSON extraction + the verifier.
- `reasoning_effort` configurable (`low` / `high` / `max`, default `high`).
- **`max_tokens` omitted by default** (caps below 128K rejected): reasoning
  tokens count against the cap, and a 32K cap is known to return empty
  content on million-token inputs. No `temperature` sent — Savant fixes
  it at 1 and returns HTTP 400 for anything else.
- API key comes **only** from the `SUBQ_API_KEY` environment variable —
  never command line, logged, or written to disk.
- Token estimate + context-budget guard (warn >3.8M estimated, refuse
  above the 4M shared input+output limit) and cost estimation at list
  price ($0.10/1M input, $0.50/1M output) run before any request.

Everything else — ingestion, packing, retrieval for the ablation, quote
verification, reporting, UI — is local deterministic code. No other AI
model is used.

## The anti-hallucination verifier

For every finding, ArchiveProof checks that the quoted text occurs
**verbatim** (whitespace-normalized, case-sensitive) in the cited
document. That is all the verifier proves: **textual occurrence, not
legal interpretation.** A "quote-verified contradiction candidate" is a
pair whose two quotes provably exist in the cited opinions; whether
the pair is an express overruling, a doctrinal tension, or a factual
distinction is a legal judgment for the reader, and the two quotes are
always shown side by side for exactly that judgment. Results show as ✓ VERIFIED VERBATIM or ✗ FLAGGED — QUOTE NOT
IN SOURCE, with a summary count. Flagged items stay visible so you can
see exactly what the model got wrong, or drop them with
`--drop-unverified`. The report and UI lead with a quote-verified candidate — the lead
claim is always one whose quotes the verifier has already confirmed in
both sources. Live run: **54/64 quotes
verified verbatim** across 55 findings (45 items verified, 10 flagged).

The verifier proves quotes are real; it does not prove the model's
*interpretation* (that two claims truly conflict) — which is why both
quotes are always shown side by side for human judgment. In law, some
"contradictions" are doctrinal evolution and some are live tensions;
ArchiveProof surfaces the pairs with receipts and lets the reader judge.

## Discovery Challenge 001 — full archive vs retrieval (A / B / C)

We tested the discovery claim against retrieval baselines a competent
practitioner would actually build, under a rubric frozen before the
strongest baseline ran (`benchmark/DISCOVERY_CHALLENGE.md`, code in
`benchmark/discovery_challenge.py`, summary in
`results/discovery_challenge_summary_20261214.json`). Same model
(`subq-savant-1.4`), same prompt, same deterministic verifier in every
condition; only the visible context differs. Overlap was adjudicated
semantically — same legal question, regardless of wording or cases
cited — not by exact topic-string matching. (An earlier exact-string
comparison understated overlap and is superseded by this adjudication;
the raw exact-string fields in `results/scotus_ablation.json` and
`results/scotus_report.json` are preserved as-run and carry a
correction note.)

| Metric | A: full archive, 1 request | B: 64K TF-IDF retrieval | C: 256K hybrid iterative retrieval, 2 requests |
|---|---|---|---|
| Context presented | 2,911,034 prompt tokens (whole archive) | 61,845 prompt tokens; 63,090 est. retrieved (1.97% of archive est. tokens) | 252,106 est. unique retrieved (7.86% of archive est. tokens); 360,641 billed prompt tokens across 2 calls |
| Contradiction candidates | 9 | 4 | 12 |
| Quote-verified candidates | 5 | 4 | 9 |
| …of which cross-document | 5 | 4 | 5 (4 same-document majority-vs-dissent) |
| Recovery of A's 5 verified | — (reference) | **1/5** (+2 partial) | **1/5** (+2 partial) |
| Novel verified (not in A's 5) | — | 3 (1 clean novel, 2 partial-overlap) | 8 (6 clean novel, 2 partial-overlap) |
| Quote accuracy, whole analysis | 54/64 = 84.4% | 50/54 = 92.6% | 62/68 = 91.2% (final call) |
| Cost (list price, from usage) | $0.3123 | $0.0201 | $0.0582 total |

Condition C is the strong baseline: hybrid TF-IDF + BM25 ranking,
16 broad doctrine-area queries, a second retrieval round generated
from round-1 output, and a 256K-token budget — 4× B's budget, still
under 8% of the archive. It recovered the same 1 of A's 5 as B did.
But it also found more quote-verified candidates than A, including
6 clean-novel ones A missed, at about a fifth of A's cost. Neither
condition is a superset of the other.

> **The bounded claim:** In one run each on 373 Supreme Court Fourth
> Amendment opinions (1877–2026), a single full-archive Savant request
> (2.91M prompt tokens, $0.31) and a strong hybrid iterative retrieval
> baseline (256K-token budget, 7.9% of the archive, $0.06) found largely
> disjoint quote-verified contradiction sets. Retrieval recovered 1 of
> the full archive's 5 verified candidates; the full archive missed
> 6 clean-novel verified candidates retrieval found. What one request
> buys is a different, cross-document discovery set without designing
> targeted retrieval queries in advance — not strictly more discovery.
> One archive. Different access strategies. Different discoveries.

Caveats, stated plainly:

- **One sample per condition.** The API fixes temperature at 1; these
  are single runs, not distributions, and no condition was re-run to
  improve its outcome.
- **Quote-verified ≠ claim-supported.** The verifier checks textual
  occurrence only, for every condition. In 2 of C's 9 verified
  candidates a quote actually contradicts its claim as stated, and
  2 more have weak one-sided support; some of A's quotes are also weak
  support for their claims. Fully sound clean-novel C findings: 2,
  plus 2 weak-support.
- A's five are all cross-document; 4 of C's 9 are same-case
  majority-vs-dissent splits, a different (easier to retrieve) shape.
- Costs are list-price estimates from reported usage, paid from loaded
  API credits; credits are not cash or revenue. A's $0.3123 is the
  flagship request only (2,911,034 input + 42,448 output tokens), not
  total project spend.
- Coverage denominators are the tool's pre-run estimates: B retrieved
  63,090 / 3,205,604 archive est. tokens = 1.97% (45 of 2,528 chunks);
  C retrieved 252,106 est. unique tokens = 7.86%. API-reported prompt
  tokens are in the table.
- Full-archive findings by type: contradiction candidates 9
  (5 quote-verified), timeline 25 (22 verified), entities 12
  (11 verified), overlooked facts 9 (7 verified).

## Benchmark — synthetic ground truth (measurement instrument)

The real corpus has no ground-truth list, so no recall number is claimed
from it. Measurement uses a separate synthetic archive with planted
ground truth (`benchmark/`, deterministic, seed 125): 406 documents,
**30 planted contradictions** (same fact, two values, documents years
apart), 24 timeline events, 10 relationships; all **104/104 planted
quotes verified verbatim** by the scorer. Scoring is deterministic —
recall = matched pairs / 30 (both docs or both quotes required),
precision is a stated lower bound, citation correctness is the same
verbatim check the product applies. No model judge.

**Chunked-baseline structural simulation (labelled simulation, not a
measured model result):** cutting the chronologically ordered synthetic
archive into non-overlapping chunks, both halves of a planted
contradiction co-occur in the same chunk **0/30 times at 8K and 0/30 at
32K** (10/30 at 128K; at 1M-token scale, 0/30 even at 128K). Co-occurrence
is an *upper bound* on chunk-local recall — a pipeline that never sees
both halves together cannot report the contradiction, and the model
inside the chunk still has to notice. This models chunk-local pipelines
only; the retrieval baseline above is measured, not simulated. Planted
pairs are deliberately years apart, mirroring restatement drift in real
archives; rates are a property of this archive + ordering, not a
universal constant. Methodology: `benchmark/BENCHMARK.md`.

## Quick start

Requires Python 3.10+. No installation, no dependencies.

```bash
# 1. Full pipeline, NO api key ($0, canned demo output incl. one
#    deliberately hallucinated fact the verifier catches)
python3 app.py analyze demo_archive --mock

# 2. Same, plus the same-model 64K-RAG ablation table
python3 app.py ablate demo_archive --mock

# 3. Local web UI (hero contradiction, side-by-side citations,
#    vertical timeline, verification badges)
python3 app.py serve demo_archive --mock --ablate
#    -> http://127.0.0.1:8765

# 4. Corpus stats / token + cost estimate (373 opinions, no key needed)
python3 app.py ingest corpus/packed-full-nofn

# 5. Re-render the published live-run results (no key, no cost)
python3 app.py report results/scotus_report.json

# 6. Real run against Savant (key from https://console.subq.ai)
export SUBQ_API_KEY=...        # never commit this
python3 app.py analyze corpus/packed-full-nofn --out results/scotus_report.json
python3 app.py ablate  corpus/packed-full-nofn --out results/scotus_ablation.json

# Tests (stdlib unittest, no key needed)
python3 -m unittest discover -s tests -v
```

Useful flags: `--reasoning-effort low|high|max`, `--max-tokens N`
(≥131072 or omit), `--rag-budget 64000`, `--drop-unverified`,
`--port`/`--host` for `serve`.

ArchiveProof is corpus-agnostic: any folder of `.txt`/`.md` documents
works — case archives, diligence rooms, organizational records, a century
of filings. `demo_archive/` is a small synthetic archive with planted
contradictions so the mock demo and tests run anywhere with no key.

## Architecture

```
archiveproof/
  core.py      ingest · pack whole archive · token/cost/budget guard
               deterministic verbatim verifier · hero-finding ranking
  savant.py    Savant API client (pinned model, structured output,
               reasoning_effort, max_tokens/temperature traps handled)
  ablation.py  chunking · TF-IDF retrieval · 64K-RAG control · comparison
  mock.py      canned demo output (incl. one deliberate hallucination)
  cli.py       ingest / analyze / ablate / report / serve
  server.py    single-file local web UI (stdlib http.server, no assets)
tests/         unittest suite (31 tests): packing, verifier true/false,
               mock end-to-end, payload rules, ablation, hero selection
demo_archive/  synthetic demo corpus with planted contradictions
corpus/        373 packed opinions + manifest, pack rule, pack scripts
benchmark/     synthetic ground-truth archive + deterministic scorer;
               Discovery Challenge 001 rubric/results + condition-C code
results/       published live-run report + ablation (re-renderable) +
               Discovery Challenge summary
```

## Privacy & safety

- Your archive is sent only to the SubQ API, only when you run without
  `--mock`, and only with your own key. Mock mode makes no network calls.
- Don't point it at confidential material unless you're comfortable with
  the sponsor's data terms (Chat Completions inputs/outputs deleted
  within 60 days per SubQ's FAQ; ZDR available in the console). The
  competition corpus is entirely public domain.
- `.gitignore` excludes `.env`, keys, and generated reports. No secrets
  are in this repo.

## Limitations (honest ones)

- Token counts before a run are heuristic estimates; the API's reported
  usage (2,911,034) is authoritative afterward.
- Footnote stripping has the documented PDF exceptions listed above;
  inline superscript reference numbers remain in some PDF-sourced body
  text. Syllabus/counsel/footnote removal is by rule, but a reader who
  needs footnotes should consult the original opinions — manifest gives
  the source for every document.
- The verifier proves quotes exist, not that the model's interpretation
  is correct. Doctrinal change over 149 years produces real evolution
  alongside genuine tension; findings are evidence pairs, not legal
  conclusions. This is not legal advice.
- One run, one prompt, temperature fixed at 1 by the API: findings are a
  sample, not an exhaustive census of every tension in the corpus.
  Absence of a finding proves nothing.
- Very large archives mean long model runs (reasoning over millions of
  tokens takes minutes). Reports save as JSON for re-rendering without
  re-running.

## License & attribution

Code: MIT — see [LICENSE](LICENSE).
Corpus: U.S. Supreme Court opinions are public domain. Texts retrieved
from Cornell Legal Information Institute, govinfo (U.S. Government
Publishing Office), and supremecourt.gov; case enumeration from the
Supreme Court Database (Washington University). Pack scripts and manifest
in `corpus/` reproduce the corpus from those public sources.
