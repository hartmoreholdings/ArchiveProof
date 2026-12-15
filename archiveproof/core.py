"""Core engine: ingest, pack, estimate, verify.

Design principle: the model proposes, deterministic code disposes.
SubQ Savant reads the ENTIRE archive in one request and returns structured
claims with verbatim quotes. Nothing is trusted on the model's word alone:
every quote is checked, character-for-character (whitespace-normalized),
against the document it cites. Unverified items are flagged, never hidden.
"""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".rst", ".text"}
CONTEXT_LIMIT_TOKENS = 4_000_000
BUDGET_WARN_TOKENS = 3_800_000
INPUT_PRICE_PER_MILLION = 0.10   # USD, SubQ Savant list price
OUTPUT_PRICE_PER_MILLION = 0.50  # USD, SubQ Savant list price


@dataclass
class Document:
    doc_id: str
    path: str          # path relative to the archive root, POSIX style
    text: str

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def est_tokens(self) -> int:
        return estimate_tokens(self.text)


@dataclass
class Archive:
    root: str
    documents: list[Document] = field(default_factory=list)

    @property
    def total_chars(self) -> int:
        return sum(d.chars for d in self.documents)

    @property
    def total_words(self) -> int:
        return sum(d.words for d in self.documents)

    @property
    def est_tokens(self) -> int:
        return sum(d.est_tokens for d in self.documents)

    def by_id(self) -> dict[str, Document]:
        return {d.doc_id: d for d in self.documents}

    def stats(self) -> dict:
        return {
            "root": self.root,
            "documents": len(self.documents),
            "characters": self.total_chars,
            "words": self.total_words,
            "estimated_tokens": self.est_tokens,
            "context_limit_tokens": CONTEXT_LIMIT_TOKENS,
            "context_used_percent": round(
                100.0 * self.est_tokens / CONTEXT_LIMIT_TOKENS, 4
            ),
            "budget_status": budget_status(self.est_tokens),
            "estimated_input_cost_usd": round(
                estimate_cost_usd(self.est_tokens, 0), 6
            ),
            "files": [
                {
                    "doc_id": d.doc_id,
                    "path": d.path,
                    "characters": d.chars,
                    "words": d.words,
                    "estimated_tokens": d.est_tokens,
                }
                for d in self.documents
            ],
        }


def estimate_tokens(text: str) -> int:
    """Conservative heuristic estimate (~4 chars/token for English prose).

    Deliberately simple and dependency-free. It is an estimate for budgeting,
    not a tokenizer; the API's reported usage is authoritative after a run.
    """
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (
        input_tokens / 1_000_000 * INPUT_PRICE_PER_MILLION
        + output_tokens / 1_000_000 * OUTPUT_PRICE_PER_MILLION
    )


def budget_status(est_tokens: int) -> str:
    """'ok' | 'warn' (>3.8M) | 'exceeds' (>4M context limit)."""
    if est_tokens > CONTEXT_LIMIT_TOKENS:
        return "exceeds"
    if est_tokens > BUDGET_WARN_TOKENS:
        return "warn"
    return "ok"


def ingest(root: str | Path) -> Archive:
    """Recursively ingest .txt/.md documents under *root* (or a single file)."""
    root_path = Path(root).expanduser()
    if not root_path.exists():
        raise FileNotFoundError(f"Archive path does not exist: {root_path}")

    if root_path.is_file():
        files = [root_path]
        base = root_path.parent
    else:
        files = sorted(
            p
            for p in root_path.rglob("*")
            if p.is_file()
            and p.suffix.lower() in SUPPORTED_SUFFIXES
            and not any(part.startswith(".") for part in p.relative_to(root_path).parts)
        )
        base = root_path

    documents: list[Document] = []
    for i, path in enumerate(files, start=1):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise OSError(f"Could not read {path}: {exc}") from exc
        documents.append(
            Document(
                doc_id=f"doc-{i:03d}",
                path=path.relative_to(base).as_posix(),
                text=text,
            )
        )
    if not documents:
        raise ValueError(
            f"No supported documents ({', '.join(sorted(SUPPORTED_SUFFIXES))}) "
            f"found under {root_path}"
        )
    return Archive(root=str(root_path), documents=documents)


SYSTEM_PROMPT = """You are a whole-archive intelligence engine. You receive an ENTIRE document
archive in a single context. Reason across ALL documents simultaneously.
Return ONLY valid JSON (no markdown fences, no commentary) matching this schema:

{
  "summary": "2-3 sentence synthesis of the archive",
  "contradictions": [
    {"topic": "...",
     "claim_a": {"doc_id": "doc-001", "claim": "...", "quote": "verbatim quote"},
     "claim_b": {"doc_id": "doc-002", "claim": "...", "quote": "verbatim quote"},
     "why_it_matters": "..."}
  ],
  "timeline": [
    {"date": "YYYY-MM-DD or as stated", "event": "...",
     "doc_id": "doc-001", "quote": "verbatim quote"}
  ],
  "entities": [
    {"name": "...", "type": "person|organization|product|place|other",
     "relationships": [{"relation": "...", "target": "..."}],
     "doc_id": "doc-001", "quote": "verbatim quote"}
  ],
  "overlooked_facts": [
    {"fact": "...", "why_it_matters": "...",
     "doc_id": "doc-001", "quote": "verbatim quote"}
  ]
}

Hard rules:
- Every quote MUST be copied verbatim, character for character, from the cited
  document. Quotes will be machine-checked against the source; invented or
  paraphrased quotes will be flagged and discarded.
- Keep each quote SHORT: one exact fragment of 8-25 words, copied with its
  original capitalization and punctuation. Short exact fragments verify;
  long reconstructed sentences fail. Never stitch two passages together.
- Double-check every doc_id: the quote must appear in that exact document,
  not merely somewhere in the archive.
- A contradiction requires two claims that cannot both be true as stated.
- Timeline events must be dated in the source; sort them chronologically.
- Prefer cross-document findings that no single document reveals alone.
- Depth targets for a large archive: aim for 10 contradictions, 25 timeline
  events, 10 entities, 8 overlooked facts. These are targets, not quotas:
  fewer fully-verified findings beat padded or invented ones.
- The archive fits your context window by design. Do not decline for length
  and do not ask for a narrower archive. Quotes that fail verification are
  flagged and filtered by the machine checker — that safety net exists so
  you should attempt the full analysis, not refuse it. An empty report is
  the only useless outcome.
- If a section has no findings, return an empty list for it."""


def pack_archive(archive: Archive) -> str:
    """Pack the ENTIRE archive into one prompt payload, with stable doc ids."""
    parts = [
        f"ARCHIVE: {len(archive.documents)} documents, "
        f"~{archive.est_tokens:,} estimated tokens. "
        "Analyze the whole archive at once.\n"
    ]
    for doc in archive.documents:
        parts.append(
            f'\n<<<DOC id="{doc.doc_id}" path="{doc.path}">>>\n'
            f"{doc.text}\n<<<END DOC {doc.doc_id}>>>\n"
        )
    return "".join(parts)


def build_messages(archive: Archive) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": pack_archive(archive)},
    ]


# --------------------------------------------------------------------------
# Deterministic citation verification — the anti-hallucination layer.
# --------------------------------------------------------------------------

def normalize_whitespace(text: str) -> str:
    return " ".join((text or "").split())


def quote_exists(doc_text: str, quote: str) -> bool:
    """True iff *quote* appears verbatim in *doc_text* (whitespace-normalized).

    Case-sensitive on purpose: verbatim means verbatim. Only runs of
    whitespace (line wraps, indentation) are forgiven.
    """
    needle = normalize_whitespace(quote)
    if not needle:
        return False
    return needle in normalize_whitespace(doc_text)


def _check(docs: dict[str, Document], doc_id: str, quote: str) -> bool:
    doc = docs.get(doc_id or "")
    if doc is None:
        return False
    return quote_exists(doc.text, quote or "")


def verify_analysis(analysis: dict, archive: Archive) -> dict:
    """Annotate every item with verification status; return a new dict.

    An item is `verified` only if every quote it carries exists verbatim in
    its cited document. Flagged items stay in the report, clearly marked —
    the user sees exactly what the model got wrong.
    """
    docs = archive.by_id()
    result = copy.deepcopy(analysis)
    for key in ("contradictions", "timeline", "entities", "overlooked_facts"):
        if not isinstance(result.get(key), list):
            result[key] = []

    quotes_checked = 0
    quotes_verified = 0

    for item in result["contradictions"]:
        checks = {}
        for side in ("claim_a", "claim_b"):
            claim = item.get(side) or {}
            ok = _check(docs, claim.get("doc_id", ""), claim.get("quote", ""))
            claim["verified"] = ok
            checks[side] = ok
            quotes_checked += 1
            quotes_verified += int(ok)
        item["verified"] = all(checks.values())

    for key in ("timeline", "entities", "overlooked_facts"):
        for item in result[key]:
            ok = _check(docs, item.get("doc_id", ""), item.get("quote", ""))
            item["verified"] = ok
            quotes_checked += 1
            quotes_verified += int(ok)

    # Timeline in chronological order where dates parse as ISO-ish prefixes.
    result["timeline"].sort(key=lambda e: str(e.get("date", "")))

    all_items = (
        result["contradictions"]
        + result["timeline"]
        + result["entities"]
        + result["overlooked_facts"]
    )
    verified_items = sum(1 for i in all_items if i.get("verified"))
    result["verification"] = {
        "method": "deterministic verbatim quote check (whitespace-normalized, "
                  "case-sensitive) against the cited source document",
        "items_total": len(all_items),
        "items_verified": verified_items,
        "items_flagged": len(all_items) - verified_items,
        "quotes_checked": quotes_checked,
        "quotes_verified": quotes_verified,
        "quote_verification_rate": (
            round(quotes_verified / quotes_checked, 4) if quotes_checked else None
        ),
    }
    return result


def drop_unverified(analysis: dict) -> dict:
    """Return a copy with flagged items removed (verification summary kept)."""
    result = copy.deepcopy(analysis)
    for key in ("contradictions", "timeline", "entities", "overlooked_facts"):
        result[key] = [i for i in result.get(key, []) if i.get("verified")]
    return result


_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def parse_model_json(content: str) -> dict:
    """Robustly extract a JSON object from model output."""
    import json

    if not content or not content.strip():
        raise ValueError("Model returned empty content")
    candidates = [content.strip()]
    fence = _JSON_FENCE.search(content)
    if fence:
        candidates.insert(0, fence.group(1).strip())
    start, end = content.find("{"), content.rfind("}")
    if start != -1 and end > start:
        candidates.append(content[start : end + 1])
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
            continue
        if isinstance(parsed, dict):
            return parsed
        last_error = ValueError("Model JSON was not an object")
    raise ValueError(f"Could not parse model output as JSON: {last_error}")


# --------------------------------------------------------------------------
# Hero finding: lead with ONE shocking verified contradiction, not architecture.
# --------------------------------------------------------------------------

_NUMBER = re.compile(r"\$?\d[\d,]*\.?\d*")


def _numbers(text: str) -> list[float]:
    out = []
    for match in _NUMBER.findall(text or ""):
        try:
            value = float(match.replace("$", "").replace(",", ""))
        except ValueError:
            continue
        if value > 0:
            out.append(value)
    return out


def hero_score(contradiction: dict) -> float:
    """Rank contradictions by how hard they hit in the first 5 seconds.

    Verified-only is enforced by the caller. Scoring rewards: large numeric
    disparity between the two claims (money, headcount, dates), high-stakes
    topic words, and claims from different documents (cross-document proof
    that no single file reveals the problem).
    """
    a, b = contradiction.get("claim_a") or {}, contradiction.get("claim_b") or {}
    score = 0.0
    nums_a = _numbers(f"{a.get('claim', '')} {a.get('quote', '')}")
    nums_b = _numbers(f"{b.get('claim', '')} {b.get('quote', '')}")
    if nums_a and nums_b:
        ratio = max(max(nums_a), max(nums_b)) / max(1.0, min(min(nums_a), min(nums_b)))
        # Cap the ratio term so a stray year-vs-dollar comparison can't win.
        score += min(ratio, 10.0)
        if "$" in (a.get("quote", "") + b.get("quote", "")):
            score += 3.0  # money contradictions land hardest
    topic = (contradiction.get("topic") or "").lower()
    for word in ("revenue", "money", "founded", "chief executive", "ceo",
                 "deadline", "expires", "safety", "death", "fraud"):
        if word in topic:
            score += 2.0
    if a.get("doc_id") and a.get("doc_id") != b.get("doc_id"):
        score += 1.0  # cross-document: invisible to single-doc reading
    return score


def pick_hero(analysis: dict) -> dict | None:
    """The single most shocking VERIFIED contradiction, or None.

    Unverified items can never be the hero — the lead claim must be one the
    deterministic verifier has already proven verbatim in both sources.
    """
    verified = [c for c in analysis.get("contradictions", []) if c.get("verified")]
    if not verified:
        return None
    return max(verified, key=hero_score)
