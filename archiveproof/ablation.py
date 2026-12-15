"""Same-model 64K-RAG ablation: the publishable control experiment.

Question it answers: "Would a conventional small-context model with
retrieval do just as well?" Control design — everything held constant
except how much of the archive the model can see:

  FULL : entire archive in ONE Savant request (up to 4M tokens).
  RAG  : archive chunked, lexical (TF-IDF) retrieval selects the top
         chunks that fit a 64K-token budget, SAME model
         (subq-savant-1.4), SAME system prompt, SAME deterministic
         verbatim verifier.

Any finding the full run verifies that the RAG run misses is evidence
for long context itself, not for a better prompt or a better model.
"""
from __future__ import annotations

import copy
import math
import re
from collections import Counter
from dataclasses import dataclass

from .core import (
    SYSTEM_PROMPT,
    Archive,
    estimate_cost_usd,
    estimate_tokens,
    normalize_whitespace,
    verify_analysis,
)
from .mock import mock_analysis
from .savant import call_savant

DEFAULT_RAG_BUDGET_TOKENS = 64_000
CHUNK_TARGET_TOKENS = 1_500

_STOPWORDS = set(
    "the a an and or of to in is was were are be been for on with as at by "
    "it its this that from has have had not but who whom which what when "
    "where why how all any each other than then there these those into "
    "over under after before between about".split()
)
_WORD = re.compile(r"[a-z][a-z0-9\-']+")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    path: str
    text: str

    @property
    def est_tokens(self) -> int:
        return estimate_tokens(self.text)


def chunk_archive(archive: Archive,
                  target_tokens: int = CHUNK_TARGET_TOKENS) -> list[Chunk]:
    """Split documents into paragraph-packed chunks of ~target_tokens."""
    chunks: list[Chunk] = []
    for doc in archive.documents:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", doc.text) if p.strip()]
        if not paragraphs:
            paragraphs = [doc.text]
        current: list[str] = []
        current_tokens = 0
        index = 0

        def flush() -> None:
            nonlocal current, current_tokens, index
            if current:
                index += 1
                chunks.append(Chunk(
                    chunk_id=f"{doc.doc_id}#c{index}",
                    doc_id=doc.doc_id, path=doc.path,
                    text="\n\n".join(current),
                ))
                current, current_tokens = [], 0

        for para in paragraphs:
            para_tokens = estimate_tokens(para)
            # A single oversized paragraph is hard-split by characters.
            while para_tokens > target_tokens:
                cut = target_tokens * 4
                flush()
                index += 1
                chunks.append(Chunk(
                    chunk_id=f"{doc.doc_id}#c{index}",
                    doc_id=doc.doc_id, path=doc.path, text=para[:cut],
                ))
                para = para[cut:]
                para_tokens = estimate_tokens(para)
            if current and current_tokens + para_tokens > target_tokens:
                flush()
            current.append(para)
            current_tokens += para_tokens
        flush()
    return chunks


def _terms(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOPWORDS]


def retrieval_query(archive: Archive, top_n: int = 60) -> Counter:
    """Corpus-agnostic query: the archive's own most frequent content terms,
    plus stakes vocabulary (dates, money, leadership, deadlines) so retrieval
    gets its best fair shot at contradiction-bearing chunks."""
    counts: Counter = Counter()
    for doc in archive.documents:
        counts.update(_terms(doc.text))
    query = Counter(dict(counts.most_common(top_n)))
    for word in ("date", "founded", "announced", "reported", "revenue",
                 "employees", "chief", "executive", "expires", "deadline",
                 "million", "percent", "first", "approved"):
        query[word] += 5
    return query


def retrieve(chunks: list[Chunk], query: Counter,
             budget_tokens: int = DEFAULT_RAG_BUDGET_TOKENS) -> list[Chunk]:
    """TF-IDF rank chunks against the query; take top chunks within budget."""
    if not chunks:
        return []
    doc_freq: Counter = Counter()
    chunk_terms: list[Counter] = []
    for chunk in chunks:
        terms = Counter(_terms(chunk.text))
        chunk_terms.append(terms)
        doc_freq.update(terms.keys())
    n = len(chunks)

    def score(i: int) -> float:
        total = 0.0
        for term, q_weight in query.items():
            tf = chunk_terms[i].get(term, 0)
            if tf:
                idf = math.log(1 + n / (1 + doc_freq[term]))
                total += q_weight * (1 + math.log(tf)) * idf
        # Numbers/dates/money mark claim-bearing chunks; small fair boost.
        total += 2.0 * len(re.findall(r"\$?\d[\d,]*\.?\d*", chunks[i].text))
        return total

    ranked = sorted(range(n), key=score, reverse=True)
    selected: list[Chunk] = []
    used = 0
    for i in ranked:
        cost = chunks[i].est_tokens + 20  # delimiter overhead
        if used + cost > budget_tokens:
            continue
        selected.append(chunks[i])
        used += cost
    # Present retrieved chunks in original archive order, as a RAG system would.
    order = {c.chunk_id: i for i, c in enumerate(chunks)}
    selected.sort(key=lambda c: order[c.chunk_id])
    return selected


def pack_chunks(chunks: list[Chunk]) -> str:
    parts = [
        f"RETRIEVED EXCERPTS: {len(chunks)} chunks selected by retrieval. "
        "Analyze what you can see. Cite the doc id shown for each excerpt.\n"
    ]
    for chunk in chunks:
        parts.append(
            f'\n<<<DOC id="{chunk.doc_id}" path="{chunk.path}" '
            f'chunk="{chunk.chunk_id}">>>\n{chunk.text}\n'
            f"<<<END DOC {chunk.doc_id}>>>\n"
        )
    return "".join(parts)


def _mock_rag_analysis(archive: Archive, retrieved: list[Chunk]) -> dict:
    """Simulate RAG honestly in mock mode: the model can only find what the
    retrieved chunks contain. A canned finding survives only if every quote
    it cites is present verbatim in the retrieved text."""
    seen = normalize_whitespace("\n".join(c.text for c in retrieved))
    full = mock_analysis(archive)

    def visible(quote: str) -> bool:
        return normalize_whitespace(quote) in seen

    result = copy.deepcopy(full)
    result["contradictions"] = [
        c for c in full["contradictions"]
        if visible(c["claim_a"]["quote"]) and visible(c["claim_b"]["quote"])
    ]
    for key in ("timeline", "entities", "overlooked_facts"):
        result[key] = [i for i in full[key] if visible(i["quote"])]
    result["summary"] = (
        "Mock RAG simulation: only findings whose quotes appear in the "
        "retrieved chunks survive."
    )
    tokens = sum(c.est_tokens for c in retrieved)
    result["_meta"] = {
        "engine": "MOCK RAG simulation (no API call, $0)",
        "mode": "mock-rag",
        "requests": 0,
        "prompt_tokens": tokens,
        "completion_tokens": 0,
        "estimated_cost_usd": round(estimate_cost_usd(tokens, 0), 6),
    }
    return result


def _counts(analysis: dict) -> dict:
    out = {}
    for key in ("contradictions", "timeline", "entities", "overlooked_facts"):
        items = analysis.get(key, [])
        out[key] = {
            "total": len(items),
            "verified": sum(1 for i in items if i.get("verified")),
        }
    out["verified_total"] = sum(v["verified"] for v in out.values())
    return out


def compare(full: dict, rag: dict) -> dict:
    """Publishable comparison: what full-context found that 64K RAG missed."""
    def topics(analysis: dict) -> set[str]:
        return {
            normalize_whitespace(c.get("topic", "")).lower()
            for c in analysis.get("contradictions", []) if c.get("verified")
        }

    full_topics, rag_topics = topics(full), topics(rag)
    missed = sorted(full_topics - rag_topics)
    return {
        "full": _counts(full),
        "rag": _counts(rag),
        "verified_contradiction_topics_full": sorted(full_topics),
        "verified_contradiction_topics_rag": sorted(rag_topics),
        "contradictions_missed_by_rag": missed,
        "contradiction_recall_rag_vs_full": (
            round(len(full_topics & rag_topics) / len(full_topics), 4)
            if full_topics else None
        ),
    }


def run_ablation(archive: Archive, full_analysis: dict, mock: bool,
                 budget_tokens: int = DEFAULT_RAG_BUDGET_TOKENS,
                 reasoning_effort: str = "high",
                 max_tokens: int | None = None) -> dict:
    """Run the 64K-RAG control against an already-verified full analysis."""
    chunks = chunk_archive(archive)
    retrieved = retrieve(chunks, retrieval_query(archive), budget_tokens)
    retrieved_tokens = sum(c.est_tokens for c in retrieved)

    if mock:
        rag_raw = _mock_rag_analysis(archive, retrieved)
    else:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": pack_chunks(retrieved)},
        ]
        rag_raw = call_savant(messages, retrieved_tokens,
                              reasoning_effort=reasoning_effort,
                              max_tokens=max_tokens)
    # Same verifier, against the FULL archive (quotes cite original doc ids).
    rag = verify_analysis(rag_raw, archive)

    return {
        "method": (
            "Same model (subq-savant-1.4), same system prompt, same "
            "deterministic verbatim verifier. Only the visible context "
            f"differs: entire archive vs top TF-IDF-retrieved chunks "
            f"within a {budget_tokens:,}-token budget."
        ),
        "budget_tokens": budget_tokens,
        "chunks_total": len(chunks),
        "chunks_retrieved": len(retrieved),
        "retrieved_doc_ids": sorted({c.doc_id for c in retrieved}),
        "archive_est_tokens": archive.est_tokens,
        "rag_est_tokens": retrieved_tokens,
        "rag_archive_coverage_percent": (
            round(100.0 * retrieved_tokens / archive.est_tokens, 2)
            if archive.est_tokens else None
        ),
        "comparison": compare(full_analysis, rag),
        "rag_analysis": rag,
    }


def render_ablation_markdown(ablation: dict) -> str:
    """Markdown table ready to paste into the README / X thread."""
    c = ablation["comparison"]
    rows = [
        ("Verified contradictions", "contradictions"),
        ("Verified timeline events", "timeline"),
        ("Verified entities", "entities"),
        ("Verified overlooked facts", "overlooked_facts"),
    ]
    lines = [
        "## Ablation: whole archive (one Savant request) vs same-model 64K RAG",
        "",
        f"Same model (`subq-savant-1.4`), same prompt, same deterministic "
        f"verbatim verifier. RAG saw {ablation['chunks_retrieved']} of "
        f"{ablation['chunks_total']} chunks "
        f"(~{ablation['rag_est_tokens']:,} of "
        f"~{ablation['archive_est_tokens']:,} est. tokens, "
        f"{ablation['rag_archive_coverage_percent']}% of the archive).",
        "",
        "| Metric | Whole archive (1 request) | 64K RAG baseline |",
        "|---|---:|---:|",
    ]
    for label, key in rows:
        lines.append(
            f"| {label} | {c['full'][key]['verified']} | "
            f"{c['rag'][key]['verified']} |"
        )
    lines += [
        f"| **Total verified findings** | **{c['full']['verified_total']}** "
        f"| **{c['rag']['verified_total']}** |",
        "",
    ]
    if c["contradictions_missed_by_rag"]:
        lines.append(
            "Verified contradictions the 64K RAG baseline missed: "
            + "; ".join(c["contradictions_missed_by_rag"]) + "."
        )
    recall = c["contradiction_recall_rag_vs_full"]
    if recall is not None:
        lines.append(
            f"RAG contradiction recall vs whole-archive: {recall:.0%}."
        )
    return "\n".join(lines)
