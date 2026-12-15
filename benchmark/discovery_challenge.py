#!/usr/bin/env python3
"""Discovery Challenge 001, condition C: hybrid iterative retrieval.

Implements benchmarks/DISCOVERY_CHALLENGE.md Part 1 exactly (frozen rubric).
This script NEVER reads the flagship evidence file: round-1 queries are the
broad doctrine queries frozen in the rubric, round-2 queries are generated
from round-1 model output only. Savant calls go through run_live.py's
credential surrogate (streaming); the real key never enters this process.

Usage: python3 discovery_challenge.py [--dry-run]
  --dry-run: round-1 retrieval only, no API calls, prints counts/timing.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent  # hm-125-contextmax/
sys.path.insert(0, str(BASE / "build"))
sys.path.insert(0, str(BASE))  # for run_live surrogate wiring

from archiveproof.ablation import chunk_archive, pack_chunks, _terms  # noqa: E402
from archiveproof.core import SYSTEM_PROMPT, ingest, verify_analysis  # noqa: E402

ROUND1_QUERIES = [
    "warrant requirement reasonableness probable cause exceptions",
    "exclusionary rule suppression illegally obtained evidence remedy",
    "automobile vehicle search containers probable cause",
    "search incident to arrest person vehicle reaching distance",
    "home entry arrest warrant consent exigent circumstances",
    "privacy expectation technology surveillance listening recording",
    "administrative inspection home business warrant regulatory",
    "informant tip probable cause magistrate affidavit reliability",
    "standing possessory offense challenge search personal rights",
    "stop frisk reasonable suspicion weapons patdown",
    "plain view seizure contraband incriminating character",
    "consent search voluntariness custody warning",
    "border search customs international mail packages",
    "special needs drug testing students employees checkpoints",
    "third party records bank telephone numbers disclosure",
    "seizure property evidence papers private documents",
]
ROUND_BUDGET = 128_000          # est. tokens per round; 256K unique total
MAX_CHUNKS_PER_DOC = 4
RRF_K = 60
COST_CAP_USD = 0.50
ROUND1_ABORT_USD = 0.25
RUBRIC_SHA256_FROZEN = (
    "aa73faad9284589a310d9673f865455803135ff07f8eaf2564d49970f92752ff"
)


class Index:
    """TF-IDF cosine + BM25 over chunks, stdlib only."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.term_counts = [Counter(_terms(c.text)) for c in chunks]
        self.doc_len = [sum(tc.values()) for tc in self.term_counts]
        self.avg_len = sum(self.doc_len) / max(1, len(chunks))
        df: Counter = Counter()
        for tc in self.term_counts:
            df.update(tc.keys())
        n = len(chunks)
        self.idf = {t: math.log(1 + n / (1 + d)) for t, d in df.items()}
        # L2-normalized TF-IDF vectors (sparse dicts)
        self.vectors = []
        for tc in self.term_counts:
            vec = {t: (1 + math.log(c)) * self.idf[t] for t, c in tc.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.vectors.append({t: v / norm for t, v in vec.items()})
        # inverted index term -> chunk indices, for fast scoring
        self.postings: dict[str, list[int]] = {}
        for i, tc in enumerate(self.term_counts):
            for t in tc:
                self.postings.setdefault(t, []).append(i)

    def _query_vector(self, query: str) -> dict[str, float]:
        qc = Counter(_terms(query))
        vec = {t: (1 + math.log(c)) * self.idf.get(t, 0.0)
               for t, c in qc.items() if t in self.idf}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def cosine_scores(self, query: str) -> dict[int, float]:
        qv = self._query_vector(query)
        scores: dict[int, float] = {}
        for term, qw in qv.items():
            for i in self.postings.get(term, []):
                w = self.vectors[i].get(term)
                if w:
                    scores[i] = scores.get(i, 0.0) + qw * w
        return scores

    def bm25_scores(self, query: str, k1: float = 1.2,
                    b: float = 0.75) -> dict[int, float]:
        scores: dict[int, float] = {}
        for term in set(_terms(query)):
            if term not in self.idf:
                continue
            for i in self.postings.get(term, []):
                tf = self.term_counts[i][term]
                denom = tf + k1 * (1 - b + b * self.doc_len[i] / self.avg_len)
                scores[i] = scores.get(i, 0.0) + self.idf[term] * (
                    tf * (k1 + 1) / denom)
        return scores

    @staticmethod
    def _rrf(rankings: list[dict[int, float]]) -> dict[int, float]:
        fused: dict[int, float] = {}
        for scores in rankings:
            ranked = sorted(scores, key=scores.get, reverse=True)
            for rank, i in enumerate(ranked, start=1):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank)
        return fused

    def hybrid_scores(self, queries: list[str]) -> dict[int, float]:
        """Per query: RRF(TF-IDF cosine, BM25). Across queries: RRF again."""
        per_query = []
        for q in queries:
            per_query.append(self._rrf([self.cosine_scores(q),
                                        self.bm25_scores(q)]))
        return self._rrf(per_query)

    def centroid_expansion_terms(self, chunk_idx: list[int],
                                 top_n: int = 40) -> list[str]:
        centroid: Counter = Counter()
        for i in chunk_idx:
            for t, w in self.vectors[i].items():
                centroid[t] += w
        return [t for t, _ in centroid.most_common(top_n)]


def select(index: Index, scores: dict[int, float], budget: int,
           exclude_ids: set[str]) -> list[int]:
    """Greedy fill by fused score; per-doc cap; +20 overhead per chunk."""
    ranked = sorted(scores, key=scores.get, reverse=True)
    chosen: list[int] = []
    per_doc: Counter = Counter()
    used = 0
    for i in ranked:
        chunk = index.chunks[i]
        if chunk.chunk_id in exclude_ids:
            continue
        if per_doc[chunk.doc_id] >= MAX_CHUNKS_PER_DOC:
            continue
        cost = chunk.est_tokens + 20
        if used + cost > budget:
            continue
        chosen.append(i)
        per_doc[chunk.doc_id] += 1
        used += cost
    return chosen


def round2_queries(analysis: dict) -> list[str]:
    """Follow-up queries from round-1 output only (topics + claims/facts)."""
    queries = []
    for c in analysis.get("contradictions", []):
        text = " ".join([
            c.get("topic", ""),
            (c.get("claim_a") or {}).get("claim", ""),
            (c.get("claim_b") or {}).get("claim", ""),
        ])
        terms = [t for t, _ in Counter(_terms(text)).most_common(12)]
        if terms:
            queries.append(" ".join(terms))
    for f in analysis.get("overlooked_facts", []):
        terms = [t for t, _ in Counter(
            _terms(f.get("fact", ""))).most_common(10)]
        if terms:
            queries.append(" ".join(terms))
    return queries[:16]


def counts(analysis: dict) -> dict:
    out = {}
    for key in ("contradictions", "timeline", "entities", "overlooked_facts"):
        items = analysis.get(key, [])
        out[key] = {"total": len(items),
                    "verified": sum(1 for i in items if i.get("verified"))}
    return out


def main() -> int:
    dry = "--dry-run" in sys.argv
    t_start = time.time()
    archive = ingest(str(BASE / "benchmarks/corpus/packed-full-nofn"))
    chunks = chunk_archive(archive)
    print(f"archive docs={len(archive.documents)} "
          f"est_tokens={archive.est_tokens:,} chunks={len(chunks)}",
          flush=True)
    t0 = time.time()
    index = Index(chunks)
    print(f"index built in {time.time()-t0:.1f}s", flush=True)

    # ---- Round 1 retrieval (frozen doctrine queries) ----
    t0 = time.time()
    scores1 = index.hybrid_scores(ROUND1_QUERIES)
    idx1 = select(index, scores1, ROUND_BUDGET, exclude_ids=set())
    chunks1 = [chunks[i] for i in idx1]
    tokens1 = sum(c.est_tokens for c in chunks1)
    retrieval1_s = time.time() - t0
    print(f"round1: {len(chunks1)} chunks, {tokens1:,} est tokens, "
          f"{len({c.doc_id for c in chunks1})} docs, "
          f"{retrieval1_s:.1f}s", flush=True)
    if dry:
        print("dry run: no API calls made")
        return 0

    # Live Savant via surrogate (streaming). Import wires savant._post.
    import run_live  # noqa: F401
    from archiveproof.savant import call_savant

    def analyze(selected_chunks):
        ordered = sorted(selected_chunks,
                         key=lambda c: (c.doc_id, c.chunk_id))
        # archive order = chunk list order
        order = {c.chunk_id: i for i, c in enumerate(chunks)}
        ordered.sort(key=lambda c: order[c.chunk_id])
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": pack_chunks(ordered)}]
        est = sum(c.est_tokens for c in ordered)
        t = time.time()
        raw = call_savant(messages, est, reasoning_effort="high")
        elapsed = time.time() - t
        return verify_analysis(raw, archive), elapsed

    print("round1 Savant call (streaming)...", flush=True)
    analysis1, call1_s = analyze(chunks1)
    cost1 = analysis1["_meta"]["estimated_cost_usd"]
    print(f"round1 done {call1_s:.1f}s cost=${cost1:.4f} "
          f"counts={counts(analysis1)} "
          f"quotes={analysis1['verification']}", flush=True)
    if cost1 > ROUND1_ABORT_USD:
        print(f"ABORT: round1 cost ${cost1:.4f} > ${ROUND1_ABORT_USD} "
              "abort rule; final call not run", file=sys.stderr)
        return 3

    # ---- Round 2 retrieval (queries from round-1 output + PRF) ----
    t0 = time.time()
    queries2 = round2_queries(analysis1)
    top30 = sorted(idx1, key=lambda i: scores1.get(i, 0), reverse=True)[:30]
    expansion = index.centroid_expansion_terms(top30)
    queries2_all = queries2 + [" ".join(expansion)]
    scores2 = index.hybrid_scores(queries2_all)
    idx2 = select(index, scores2, ROUND_BUDGET,
                  exclude_ids={c.chunk_id for c in chunks1})
    chunks2 = [chunks[i] for i in idx2]
    tokens2 = sum(c.est_tokens for c in chunks2)
    retrieval2_s = time.time() - t0
    print(f"round2: {len(queries2)} follow-up queries + PRF expansion; "
          f"{len(chunks2)} new chunks, {tokens2:,} est tokens, "
          f"{len({c.doc_id for c in chunks2})} docs, "
          f"{retrieval2_s:.1f}s", flush=True)

    # ---- Final analysis over union ----
    union = chunks1 + chunks2
    union_tokens = sum(c.est_tokens for c in union)
    print(f"final Savant call over union {len(union)} chunks "
          f"{union_tokens:,} est tokens (streaming)...", flush=True)
    analysis_final, call2_s = analyze(union)
    cost2 = analysis_final["_meta"]["estimated_cost_usd"]
    total_cost = round(cost1 + cost2, 6)
    print(f"final done {call2_s:.1f}s cost=${cost2:.4f} "
          f"total=${total_cost:.4f} counts={counts(analysis_final)} "
          f"quotes={analysis_final['verification']}", flush=True)
    if total_cost > COST_CAP_USD:
        print(f"WARNING: total cost ${total_cost:.4f} exceeded cap "
              f"${COST_CAP_USD}", file=sys.stderr)

    result = {
        "challenge": "HM-125 Discovery Challenge 001, condition C",
        "rubric_file": "benchmarks/DISCOVERY_CHALLENGE.md",
        "rubric_sha256_as_frozen": RUBRIC_SHA256_FROZEN,
        "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": (
            "Hybrid iterative retrieval: TF-IDF cosine + BM25, RRF fusion, "
            "16 frozen broad doctrine queries (round 1, 128K est tokens), "
            "Savant intermediate analysis, follow-up queries generated from "
            "round-1 output + pseudo-relevance-feedback centroid expansion "
            "(round 2, +128K new chunks), final Savant call over 256K "
            "unique retrieved est tokens in archive order. Same chunking, "
            "model subq-savant-1.4, SYSTEM_PROMPT, verifier, "
            "reasoning_effort=high as conditions A/B. Streaming via "
            "run_live.py credential surrogate. Script never reads the "
            "flagship evidence file."
        ),
        "budget_unique_retrieved_est_tokens": ROUND_BUDGET * 2,
        "archive_est_tokens": archive.est_tokens,
        "archive_documents": len(archive.documents),
        "chunks_total": len(chunks),
        "round1": {
            "queries": ROUND1_QUERIES,
            "chunks_retrieved": len(chunks1),
            "retrieved_est_tokens": tokens1,
            "retrieved_doc_ids": sorted({c.doc_id for c in chunks1}),
            "retrieved_chunk_ids": sorted(c.chunk_id for c in chunks1),
            "retrieval_seconds": round(retrieval1_s, 2),
            "call_seconds": round(call1_s, 2),
            "counts": counts(analysis1),
            "analysis": analysis1,
        },
        "round2": {
            "followup_queries_from_round1_output": queries2,
            "prf_expansion_terms": expansion,
            "chunks_retrieved_new": len(chunks2),
            "retrieved_est_tokens_new": tokens2,
            "retrieved_doc_ids": sorted({c.doc_id for c in chunks2}),
            "retrieved_chunk_ids": sorted(c.chunk_id for c in chunks2),
            "retrieval_seconds": round(retrieval2_s, 2),
        },
        "final": {
            "union_chunks": len(union),
            "union_unique_retrieved_est_tokens": union_tokens,
            "union_coverage_percent_of_archive_est": round(
                100.0 * union_tokens / archive.est_tokens, 2),
            "presented_excerpt_est_tokens_across_calls": tokens1 + union_tokens,
            "call_seconds": round(call2_s, 2),
            "counts": counts(analysis_final),
            "analysis": analysis_final,
        },
        "cost": {
            "round1_usd": cost1,
            "final_usd": cost2,
            "total_usd": total_cost,
            "cap_usd": COST_CAP_USD,
            "basis": "list prices $0.10/1M input, $0.50/1M output, "
                     "from API-reported usage; paid from loaded credits",
            "prompt_tokens_total": (
                analysis1["_meta"]["prompt_tokens"]
                + analysis_final["_meta"]["prompt_tokens"]),
            "completion_tokens_total": (
                analysis1["_meta"]["completion_tokens"]
                + analysis_final["_meta"]["completion_tokens"]),
        },
        "elapsed_seconds_total": round(time.time() - t_start, 2),
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = BASE / "evidence" / f"discovery-challenge-c-{stamp}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"saved: {out}")
    for c in analysis_final["contradictions"]:
        print(f"  [{'VERIFIED' if c.get('verified') else 'FLAGGED'}] "
              f"{c.get('topic')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
