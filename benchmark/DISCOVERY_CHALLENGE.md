# HM-125 Discovery Challenge 001 — stronger retrieval vs full archive

Chat P01 STRATEGIC-002 highest-leverage fix. Purpose: test ArchiveProof's
discovery claim against a retrieval baseline a competent practitioner would
actually build, and publish the result whichever way it lands.

## PART 1 — FROZEN RUBRIC (written before condition C was run)

Frozen: Dec 14, 2026, before any condition-C retrieval or Savant call.
The SHA-256 of this file as frozen is recorded in the results JSON in
`evidence/`. Part 2 (results) is appended after the run; Part 1 is not edited.

### Conditions

- **A — Full archive (existing).** One Savant request, entire corpus:
  373 SCOTUS Fourth Amendment opinions 1877–2026 (packed-full-nofn,
  syllabus/counsel/footnotes stripped per documented pack rule),
  est. 3,205,604 tokens, actual prompt_tokens 2,911,034, cost $0.3123.
  Evidence: `evidence/live-flagship-20261214T175829Z.json`.
  Reference set = A's **5 quote-verified contradiction candidates**
  (9 candidates returned, 5 with both quotes verbatim-verified).
- **B — Existing 64K ablation.** Same model/prompt/verifier; single
  corpus-frequency TF-IDF query; top chunks within a 64,000 est.-token
  budget (63,090 retrieved, 1.97% of archive est. tokens; denominator =
  archive est. tokens 3,205,604). Same evidence file as A.
- **C — NEW hybrid iterative retrieval (this challenge).** Budget:
  **256,000 est. tokens of unique retrieved chunks across two iterations**
  (128,000 + 128,000), i.e. 4× B's budget and 7.99% of archive est. tokens
  (8.79% of A's actual prompt tokens) — still under 9% of the archive.
  Justification: 256K is a generous modern retrieval context (larger than
  most production RAG windows), so if discovery still differs at 4× B's
  budget with iteration, the difference is not an artifact of starving the
  baseline; if it does not differ, that is the honest publishable result.
  Transparency: because the final call re-presents round-1 chunks together
  with round-2 chunks, total excerpt tokens *presented* across C's two
  Savant calls (~384K est.) and total billed prompt tokens are reported
  separately from the 256K unique-retrieved budget. No external embedding
  API ($0 new spend); all Savant calls use already-loaded SubQ credits via
  the `run_live.py` credential surrogate, streaming only.
  **Spend cap for C: $0.50 of loaded credits** (expected ~$0.07 at list
  prices $0.10/1M in, $0.50/1M out). Abort rule: if round 1 alone costs
  > $0.25, do not run the final call; report the abort.

### Condition C method (fixed before running)

Same chunking as B (~1,500 est.-token paragraph-packed chunks, 2,528 chunks),
same model (`subq-savant-1.4`), same `SYSTEM_PROMPT`, same deterministic
verbatim verifier, `reasoning_effort=high`, for both C calls.

Retrieval is local and deterministic (stdlib only):

1. **Hybrid ranker.** Per query, two rankings over all chunks:
   (a) TF-IDF cosine similarity (sublinear TF, IDF = ln(1+N/(1+df)),
   L2-normalized sparse vectors) — the distributional/"semantic-ish"
   component; (b) BM25 lexical ranking (k1=1.2, b=0.75).
   Per-query hybrid score = reciprocal-rank fusion (RRF, k=60) of (a)+(b).
   Multi-query score = RRF across queries. Greedy fill to budget,
   max 4 chunks per document per round (diversity), chunk cost =
   est. tokens + 20 delimiter overhead (same accounting as B).
2. **Round 1 queries** — 16 broad Fourth Amendment doctrine-area queries,
   frozen verbatim below. No case names, no finding-specific language.
   The 5 known A findings were **not** fed into retrieval: the C script
   never reads the flagship evidence file. Disclosed limitation: the query
   author had seen A's topics in-session; mitigation is that these are
   standard textbook doctrine headings, frozen here before the run, and
   any reader can judge them. Retrieve 128K, run Savant (intermediate
   analysis, same prompt/verifier).
3. **Round 2 queries generated from round-1 output only**: one query per
   round-1 contradiction (topic + claim terms) and per overlooked fact,
   capped at 16, plus one pseudo-relevance-feedback expansion query
   (top-40 centroid terms of the 30 highest-scoring round-1 chunks).
   Retrieve an additional 128K of *new* chunks (round-1 chunk IDs excluded).
4. **Final analysis**: one Savant call over the union (256K unique est.
   tokens) in archive order, same prompt/model/verifier. C's headline
   metrics come from this final call; round-1 intermediate metrics are
   reported secondarily. Findings are not merged across calls.

Round-1 queries (frozen verbatim):

1. warrant requirement reasonableness probable cause exceptions
2. exclusionary rule suppression illegally obtained evidence remedy
3. automobile vehicle search containers probable cause
4. search incident to arrest person vehicle reaching distance
5. home entry arrest warrant consent exigent circumstances
6. privacy expectation technology surveillance listening recording
7. administrative inspection home business warrant regulatory
8. informant tip probable cause magistrate affidavit reliability
9. standing possessory offense challenge search personal rights
10. stop frisk reasonable suspicion weapons patdown
11. plain view seizure contraband incriminating character
12. consent search voluntariness custody warning
13. border search customs international mail packages
14. special needs drug testing students employees checkpoints
15. third party records bank telephone numbers disclosure
16. seizure property evidence papers private documents

### Metrics (all reported for A, B, C where available)

- Contradiction candidates returned; quote-verified count (both quotes
  verbatim in cited docs — verifier checks textual occurrence, **not**
  legal interpretation).
- Recovery of A's 5 verified candidates (adjudication below), as n/5.
- Novel valid findings: verified contradictions in B/C matching no A
  verified candidate (also note matches to A's 4 unverified candidates).
- Quote accuracy: quotes verified / quotes checked, whole analysis.
- Cost from API usage at list prices; elapsed wall time (retrieval + calls).
- Retrieved coverage: unique est. tokens and % of archive.

### Adjudication of overlap (topic matching)

Exact topic-string matching (used in the original ablation `compare()`)
is **not** the adjudication rule here; it understates overlap. Rule,
applied identically to B and C:

- **Recovered**: a verified contradiction in the condition addresses the
  **same legal question** as an A verified candidate — same opposing pair
  of rules — regardless of wording or which cases are cited.
- **Partial**: same doctrine area, different specific question or rule pair.
  Reported separately; does **not** count toward n/5.
- **Novel**: verified contradiction matching no A verified candidate
  (partial matches are listed as novel-with-partial-overlap).
- Each A candidate can be recovered at most once per condition.
- Adjudication is by topic/claim/quote inspection with a written reason
  per pair. Where feasible it is done on anonymized candidate lists
  (condition labels stripped) by an adjudicator who did not run C;
  any non-blind element is disclosed in Part 2.
- "Valid" = both quotes verbatim-verified **and** the two claims genuinely
  oppose as stated. Doctrinal evolution / express overruling counts as a
  contradiction *candidate* (that is what A itself returns); it is not
  claimed to be an unresolved inconsistency.

### Interpretation rules (fixed in advance)

- If C recovers some or all of the 5, say so plainly: the discovery
  difference narrows at 4× budget + iteration, and the claim must be
  restated accordingly (e.g. cost/simplicity/one-request, not exclusive
  discovery).
- If C recovers few/none but finds novel valid contradictions A missed,
  that cuts both ways and is reported as such (retrieval + iteration is
  itself a discovery method; neither condition is a superset).
- Single run per condition, temperature fixed at 1 by the API: results
  are one sample, not a distribution. No re-runs to improve the outcome;
  a failed/dropped call may be retried once for connection reasons only
  (streaming), and any retry is disclosed.
- API credits are not cash/revenue. Costs are list-price estimates from
  reported usage.

---

## PART 2 — RESULTS (appended after condition C ran, Dec 14, 2026)

Condition C run: `evidence/discovery-challenge-c-20261214T181154Z.json`
(log: `evidence/discovery-challenge-c.log`; code:
`benchmarks/discovery_challenge.py`). One run, no retries, no re-runs.
Summary JSON: `evidence/discovery-challenge-summary-20261214.json`.
Adjudication: anonymized candidate lists (condition labels stripped) scored
by an agent that did not run C, under Part 1 rules; one downgrade applied
by the runner, disclosed below. The query author had seen A's topics
in-session (disclosed in Part 1); queries were frozen generic doctrine
headings and the C script never reads the flagship evidence file.

### Headline numbers

| Metric | A: full archive (1 request) | B: 64K TF-IDF ablation | C: 256K hybrid iterative (2 requests) |
|---|---:|---:|---:|
| Context presented | 2,911,034 prompt tokens (whole archive) | 61,845 prompt tokens; 63,090 est. retrieved (1.97% of archive est.) | 252,106 est. unique retrieved (7.86% of archive est.; 8.66% of A's prompt tokens); 378,143 est. presented across 2 calls; 360,641 billed prompt tokens |
| Contradiction candidates | 9 | 4 | 12 |
| Quote-verified contradictions | 5 | 4 | 9 |
| …of which cross-document | 5 | 4 | 5 (4 same-document majority-vs-dissent) |
| Recovery of A's 5 verified | — (reference) | **1/5** (+2 partial) | **1/5** (+2 partial) |
| Novel verified (not in A's 5) | — | 3 (1 clean novel, 2 partial-overlap) | 8 (6 clean novel, 2 partial-overlap) |
| Quote accuracy, whole analysis | 54/64 = 84.4% | 50/54 = 92.6% | 62/68 = 91.2% (final call); round 1: 69/72 = 95.8% |
| All verified items | 45/55 | 46/50 | 50/56 (final call) |
| Cost (list price, from usage) | $0.3123 | $0.0201 | **$0.0582** total (round 1 $0.0152 + final $0.0430); cap was $0.50 |
| Elapsed | not recorded in evidence | not recorded | 458.2s total (retrieval 1.7s; calls 79.6s + 365.1s; index build ~7s) |

C round 1 (128K, intermediate): only 1 contradiction candidate (verified,
same-document) but 55 timeline events (53 verified) — the model spent its
output on timeline, so round-2 follow-up queries came mostly from
overlooked facts plus pseudo-relevance-feedback expansion. That is a real
weakness of this iteration design, reported as-is; the final union call
still produced 12 candidates.

### Adjudication detail

Reference A5: (R1) exclusion in state court, (R2) warrant whenever
reasonably practicable, (R3) electronic surveillance as search,
(R4) closed luggage in car, (R5) health-inspector home entry.

**B (4 verified):** recovered R4 (container in car = same question,
different cases). Partial R1 ×2: "Wolf should remain governing law"
(adjudicator scored this recovered R1; **downgraded to partial by the
runner** because claim B only criticizes Wolf's reasoning and states no
opposing exclusion rule — the adjudicator itself marked claims-oppose =
No) and "exclusionary rule constitutionally required" (general remedy
status, not state-court application). Novel: arrest-warrant entry into
third party's home. **Correction to the original ablation claim:**
exact topic-string matching reported B recall 0.0; under the semantic
same-question rule frozen in Part 1, B recovered **1/5**, not zero.
"RAG zero recovery" must not be published.

**C final (9 verified):** recovered R4 (luggage in car; same document
pair as A, reversed). Partial: administrative searches generally require
warrants (partial R5 — commercial-property/general rule vs health
inspector in a home; claims can coexist) and passenger's belongings
(partial R4). Clean novel verified (6): search incident to a later
arrest (timing), property interests vs privacy, hot-pursuit exigency
(same-case majority/dissent), probable cause alone for home entry,
aerial observation of curtilage (same-case), motor home / automobile
exception (same-case). Flagged C candidates matched A's unverified
Belton/Gant candidate (U2) — interesting, but unverified counts for
nothing under the rubric.
Validity caveats (quote-verified ≠ claim-supported): in 2 of C's 9
verified candidates a quote actually contradicts its claim as stated
(property-interests claim B; aerial-observation claim A), and 2 more have
weak one-sided quote support. The verifier checks textual occurrence
only, for every condition — A's R1/R3 second quotes are also weak
support. Fully sound clean-novel C findings: 2, plus 2 weak-support.

### Honest interpretation (per Part 1 rules)

1. **Stronger retrieval did not recover A's findings.** At 4× B's budget
   with hybrid ranking and iteration, C recovered the same 1/5 as B.
   Four of A's five cross-document foundational reversals (state
   exclusion, warrant practicability, electronic surveillance,
   health-inspector home entry) were not recovered by retrieval seeing
   7.86% of the archive. The discovery difference did **not** narrow on
   recovery — but the original "zero recovery" framing was wrong and is
   corrected above.
2. **Retrieval is itself a discovery method, and neither condition is a
   superset.** C returned more verified candidates than A (9 vs 5) and
   6 clean-novel ones A missed, at $0.058 vs $0.312. Any claim that
   full-archive finds "more" is false on count; the defensible claim is
   that the sets are largely disjoint, A's five are all cross-document
   (C: 5 of 9, with 4 same-case majority/dissent splits), and A needed
   no query design, one request, and no iteration logic.
3. **Publishable restatement:** "In one run each on 373 Supreme Court
   Fourth Amendment opinions (1877–2026), a single full-archive Savant
   request (2.91M prompt tokens, $0.31) and a strong hybrid iterative
   retrieval baseline (256K-token budget, 7.9% of the archive, $0.06)
   found largely disjoint quote-verified contradiction sets. Retrieval
   recovered 1 of the full archive's 5 verified candidates; the full
   archive missed 6 clean-novel verified candidates retrieval found.
   What one request buys is a different, cross-document discovery set
   with no queries to design — not strictly more discovery."
4. Limits: one sample per condition (API temperature fixed at 1);
   A/B elapsed unrecorded; C's round-1 output skewed to timeline,
   weakening iteration; query-author exposure to A's topics disclosed;
   adjudication anonymized but the P1 downgrade was the runner's call,
   documented above. Costs are list-price estimates from usage, paid
   from loaded credits; credits are not revenue.
