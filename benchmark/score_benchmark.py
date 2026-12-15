#!/usr/bin/env python3
"""ArchiveProof benchmark harness: scoring + chunked-baseline structural simulation.

Two independent jobs:

1. SCORE a model results file against the synthetic ground truth.
   Expected results JSON shape (extra fields ignored):
     {"contradictions": [{"doc_ids": ["DOC-0001", "DOC-0300"],
                          "quotes": ["...", "..."], "description": "..."}],
      "timeline_events": [{"date": "2022-03-14", "doc_id": "DOC-0001"}],
      "relationships":   [{"subject": "...", "object": "..."}]}
   A predicted contradiction matches a ground-truth contradiction when its
   cited doc ids include BOTH ground-truth docs, or its quotes match BOTH
   ground-truth quotes (whitespace/case-normalized). One-sided matches are
   reported separately and do not count toward recall. Duplicate predictions
   of the same ground-truth item count as false positives.
   Citation correctness = share of predicted quotes that appear verbatim
   (normalized) in at least one cited document. This is the same check the
   product's deterministic verifier performs; it needs no model judge.
   Precision is a lower bound: a real-but-unplanted finding counts as a false
   positive until a human adjudicates it. Say so when reporting.

2. CHUNK SIMULATION (deterministic, no model involved): place every planted
   quote at its token offset in the concatenated archive (chronological
   order, tokens estimated as chars/4), cut the archive into non-overlapping
   chunks of 8K/32K/128K tokens, and compute how often both halves of a
   contradiction fall in the SAME chunk. A chunk-local pipeline (summarize or
   extract per chunk, then combine) cannot report a contradiction whose two
   halves it never sees together; co-occurrence is necessary, not sufficient,
   so these rates are an upper bound on chunk-local recall for this archive.
   This is a structural simulation, NOT a measured model result. Retrieval
   (RAG) pipelines are a different baseline and must be measured separately.

Usage:
  python3 score_benchmark.py --archive demo --verify
  python3 score_benchmark.py --archive demo --chunk-simulation
  python3 score_benchmark.py --archive demo --results results.json
  python3 score_benchmark.py --archive demo --oracle   # sanity: perfect score
"""
import argparse, json, os, re, statistics, sys

CHUNK_SIZES = [8_000, 32_000, 128_000]


def load_archive(path):
    docs = [json.loads(line) for line in open(os.path.join(path, "documents.jsonl"),
                                              encoding="utf-8")]
    gt = json.load(open(os.path.join(path, "ground_truth.json"), encoding="utf-8"))
    return docs, gt


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def est_tokens(text):
    return round(len(text) / 4)


def verify(docs, gt):
    by_id = {d["id"]: d for d in docs}
    checks = []
    for c in gt["contradictions"]:
        checks += [(c["id"], c["doc_a"], c["quote_a"]), (c["id"], c["doc_b"], c["quote_b"])]
    for t in gt["timeline_events"]:
        checks.append((t["id"], t["doc_id"], t["quote"]))
    for r in gt["relationships"]:
        checks += [(r["id"], r["doc_a"], r["quote_a"]), (r["id"], r["doc_b"], r["quote_b"])]
    bad = [(i, d) for i, d, q in checks
           if d not in by_id or by_id[d]["text"].count(q) != 1]
    return {"planted_quotes_checked": len(checks), "failures": bad,
            "ok": not bad}


def chunk_simulation(docs, gt):
    pos, cursor = {}, 0
    for d in docs:
        pos[d["id"]] = cursor
        cursor += est_tokens(d["text"])
    by_id = {d["id"]: d for d in docs}
    def quote_pos(doc_id, quote):
        text = by_id[doc_id]["text"]
        return pos[doc_id] + est_tokens(text[:text.index(quote)])
    pairs = [(quote_pos(c["doc_a"], c["quote_a"]),
              quote_pos(c["doc_b"], c["quote_b"])) for c in gt["contradictions"]]
    distances = [abs(b - a) for a, b in pairs]
    out = {
        "method": "non-overlapping sequential chunks over chronological archive; "
                  "tokens estimated chars/4; co-occurrence = both quotes in same chunk",
        "archive_token_estimate": cursor,
        "contradictions": len(pairs),
        "pair_token_distance_est": {
            "min": min(distances), "median": int(statistics.median(distances)),
            "max": max(distances)},
        "chunk_sizes": {},
    }
    for size in CHUNK_SIZES:
        together = sum(1 for a, b in pairs if a // size == b // size)
        out["chunk_sizes"][str(size)] = {
            "chunks": (cursor + size - 1) // size,
            "pairs_co_occurring": together,
            "co_occurrence_rate": round(together / len(pairs), 4),
            "structural_miss_rate": round(1 - together / len(pairs), 4),
        }
    return out


def score(docs, gt, results):
    by_id = {d["id"]: d for d in docs}
    preds = results.get("contradictions", [])
    matched_gt, matched_pred, one_sided = set(), 0, 0
    quotes_total = quotes_verified = 0
    for p in preds:
        p_docs = set(p.get("doc_ids") or
                     [p.get("doc_a"), p.get("doc_b")]) - {None}
        p_quotes = [norm(q) for q in (p.get("quotes") or
                    [p.get("quote_a"), p.get("quote_b")]) if q]
        for q in p_quotes:
            quotes_total += 1
            if any(q in norm(by_id[d]["text"]) for d in p_docs if d in by_id):
                quotes_verified += 1
        hit = None
        for c in gt["contradictions"]:
            if c["id"] in matched_gt:
                continue
            if {c["doc_a"], c["doc_b"]} <= p_docs or \
               {norm(c["quote_a"]), norm(c["quote_b"])} <= set(p_quotes):
                hit = c["id"]; break
        if hit:
            matched_gt.add(hit); matched_pred += 1
        elif any(c["doc_a"] in p_docs or c["doc_b"] in p_docs
                 for c in gt["contradictions"]):
            one_sided += 1
    n_gt, n_pred = len(gt["contradictions"]), len(preds)
    recall = matched_gt.__len__() / n_gt if n_gt else 0
    precision = matched_pred / n_pred if n_pred else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0

    tl_pred = results.get("timeline_events", [])
    tl_gt = {(t["date"], t["doc_id"]) for t in gt["timeline_events"]}
    tl_hit = sum(1 for t in tl_pred
                 if (t.get("date"), t.get("doc_id")) in tl_gt)
    rel_pred = results.get("relationships", [])
    rel_gt = {(norm(r["subject"]), norm(r["object"])) for r in gt["relationships"]}
    rel_hit = sum(1 for r in rel_pred
                  if (norm(r.get("subject")), norm(r.get("object"))) in rel_gt)
    return {
        "contradictions": {
            "ground_truth": n_gt, "predicted": n_pred,
            "matched": len(matched_gt), "one_sided_predictions": one_sided,
            "recall": round(recall, 4), "precision_lower_bound": round(precision, 4),
            "f1_lower_bound": round(f1, 4),
            "matched_ids": sorted(matched_gt),
            "missed_ids": [c["id"] for c in gt["contradictions"]
                           if c["id"] not in matched_gt],
        },
        "citation_correctness": {
            "quotes_predicted": quotes_total, "quotes_verified_verbatim": quotes_verified,
            "rate": round(quotes_verified / quotes_total, 4) if quotes_total else None,
        },
        "timeline_events": {"ground_truth": len(tl_gt), "predicted": len(tl_pred),
                            "matched": tl_hit,
                            "recall": round(tl_hit / len(tl_gt), 4) if tl_gt else None},
        "relationships": {"ground_truth": len(rel_gt), "predicted": len(rel_pred),
                          "matched": rel_hit,
                          "recall": round(rel_hit / len(rel_gt), 4) if rel_gt else None},
    }


def oracle_results(gt):
    """Perfect results built FROM ground truth — harness sanity check only.
    Never present oracle numbers as a model result."""
    return {
        "contradictions": [{"doc_ids": [c["doc_a"], c["doc_b"]],
                            "quotes": [c["quote_a"], c["quote_b"]]}
                           for c in gt["contradictions"]],
        "timeline_events": [{"date": t["date"], "doc_id": t["doc_id"]}
                            for t in gt["timeline_events"]],
        "relationships": [{"subject": r["subject"], "object": r["object"]}
                          for r in gt["relationships"]],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "demo"))
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--chunk-simulation", action="store_true")
    ap.add_argument("--results")
    ap.add_argument("--oracle", action="store_true")
    args = ap.parse_args()
    docs, gt = load_archive(args.archive)
    out = {}
    if args.verify or not (args.chunk_simulation or args.results or args.oracle):
        out["verify"] = verify(docs, gt)
    if args.chunk_simulation:
        out["chunk_simulation"] = chunk_simulation(docs, gt)
    if args.oracle:
        out["oracle_sanity_check_NOT_A_MODEL_RESULT"] = score(docs, gt, oracle_results(gt))
    if args.results:
        results = json.load(open(args.results, encoding="utf-8"))
        out["score"] = score(docs, gt, results)
    print(json.dumps(out, indent=2))
    return 0 if out.get("verify", {}).get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
