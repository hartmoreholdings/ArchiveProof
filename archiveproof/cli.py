"""Command-line interface: ingest / analyze / report / serve."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ablation import render_ablation_markdown, run_ablation
from .core import (
    BUDGET_WARN_TOKENS,
    Archive,
    budget_status,
    drop_unverified,
    estimate_cost_usd,
    ingest,
    pick_hero,
    verify_analysis,
)
from .mock import mock_analysis
from .savant import SavantError, analyze_with_savant
from .server import serve


def build_report(archive: Archive, mock: bool, drop: bool = False,
                 reasoning_effort: str = "high",
                 max_tokens: int | None = None,
                 ablate: bool = False,
                 rag_budget: int = 64_000) -> dict:
    """Full pipeline: pack whole archive -> one analysis -> verify every quote."""
    status = budget_status(archive.est_tokens)
    if status == "exceeds":
        raise ValueError(
            f"Archive is ~{archive.est_tokens:,} estimated tokens, over Savant's "
            "4,000,000-token context. Split the archive or trim documents."
        )
    if status == "warn":
        print(
            f"WARNING: ~{archive.est_tokens:,} estimated tokens exceeds the "
            f"{BUDGET_WARN_TOKENS:,}-token budget guard (4M context limit). "
            "The estimate is heuristic; the request may still fit.",
            file=sys.stderr,
        )
    analysis = (mock_analysis(archive) if mock else
                analyze_with_savant(archive, reasoning_effort, max_tokens))
    verified = verify_analysis(analysis, archive)
    if drop:
        verified = drop_unverified(verified)
    report = {"archive": archive.stats(), "analysis": verified,
              "hero": pick_hero(verified)}
    if ablate:
        report["ablation"] = run_ablation(
            archive, verified, mock=mock, budget_tokens=rag_budget,
            reasoning_effort=reasoning_effort, max_tokens=max_tokens)
    return report


def render_text(report: dict) -> str:
    a, r = report["archive"], report["analysis"]
    v, m = r.get("verification", {}), r.get("_meta", {})
    hero = report.get("hero") or pick_hero(r)
    lines = []
    if hero:
        lines += [
            "THE ARCHIVE CONTRADICTS ITSELF — verified verbatim in both sources:",
            f"  {hero.get('topic')}",
            f"  A ({hero['claim_a'].get('doc_id')}): {hero['claim_a'].get('claim')}",
            f"     \"{hero['claim_a'].get('quote')}\"",
            f"  B ({hero['claim_b'].get('doc_id')}): {hero['claim_b'].get('claim')}",
            f"     \"{hero['claim_b'].get('quote')}\"",
            f"  Why it matters: {hero.get('why_it_matters')}",
            "",
        ]
    lines += [
        "ARCHIVEPROOF — whole-archive contradiction & timeline report",
        f"Archive: {a['documents']} documents, {a['words']:,} words, "
        f"~{a['estimated_tokens']:,} est. tokens in ONE request "
        f"({a['context_used_percent']}% of 4M context)",
        f"Engine: {m.get('engine', 'unknown')} | est. cost "
        f"${m.get('estimated_cost_usd', 0):.4f}",
        f"VERIFICATION: {v.get('quotes_verified')}/{v.get('quotes_checked')} quotes "
        f"verified verbatim; {v.get('items_flagged')} item(s) FLAGGED",
        "",
        f"Summary: {r.get('summary', '')}",
        "",
        f"CONTRADICTIONS ({len(r.get('contradictions', []))})",
    ]
    for c in r.get("contradictions", []):
        mark = "VERIFIED" if c.get("verified") else "FLAGGED"
        lines += [
            f"  [{mark}] {c.get('topic')}",
            f"    A ({c['claim_a'].get('doc_id')}): {c['claim_a'].get('claim')}",
            f"       \"{c['claim_a'].get('quote')}\"",
            f"    B ({c['claim_b'].get('doc_id')}): {c['claim_b'].get('claim')}",
            f"       \"{c['claim_b'].get('quote')}\"",
            f"    Why: {c.get('why_it_matters')}",
        ]
    lines += ["", f"TIMELINE ({len(r.get('timeline', []))})"]
    for t in r.get("timeline", []):
        mark = "VERIFIED" if t.get("verified") else "FLAGGED"
        lines.append(
            f"  {t.get('date')}  [{mark}] {t.get('event')} ({t.get('doc_id')})"
        )
    lines += ["", f"ENTITIES ({len(r.get('entities', []))})"]
    for e in r.get("entities", []):
        rels = "; ".join(
            f"{x.get('relation')} -> {x.get('target')}"
            for x in e.get("relationships", [])
        )
        mark = "VERIFIED" if e.get("verified") else "FLAGGED"
        lines.append(f"  [{mark}] {e.get('name')} ({e.get('type')}): {rels}")
    lines += ["", f"OVERLOOKED FACTS ({len(r.get('overlooked_facts', []))})"]
    for f in r.get("overlooked_facts", []):
        mark = "VERIFIED" if f.get("verified") else "FLAGGED"
        lines += [
            f"  [{mark}] {f.get('fact')} ({f.get('doc_id')})",
            f"       \"{f.get('quote')}\"",
        ]
    if report.get("ablation"):
        lines += ["", render_ablation_markdown(report["ablation"])]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="archiveproof",
        description="Whole-archive contradiction + timeline engine powered by "
                    "SubQ Savant's 4M-token context, with deterministic "
                    "verbatim citation verification.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", help="Show archive stats + token/cost estimate")
    p.add_argument("path")

    p = sub.add_parser("analyze", help="Analyze the whole archive in one request")
    p.add_argument("path")
    p.add_argument("--mock", action="store_true",
                   help="Canned output for demo_archive; no API key, $0")
    p.add_argument("--out", help="Write JSON report to this file")
    p.add_argument("--drop-unverified", action="store_true",
                   help="Remove flagged items instead of showing them marked")
    p.add_argument("--reasoning-effort", choices=["low", "high", "max"],
                   default="high")
    p.add_argument("--max-tokens", type=int, default=None,
                   help="Output cap; omit (default) or >=131072. Reasoning "
                        "tokens count against it — low caps return empty.")
    p.add_argument("--ablate", action="store_true",
                   help="Also run the same-model 64K-RAG ablation")
    p.add_argument("--rag-budget", type=int, default=64_000)

    p = sub.add_parser("report", help="Render a saved JSON report as text")
    p.add_argument("file")

    p = sub.add_parser("ablate", help="Full archive vs same-model 64K RAG")
    p.add_argument("path")
    p.add_argument("--mock", action="store_true")
    p.add_argument("--out", help="Write JSON report (incl. ablation) here")
    p.add_argument("--reasoning-effort", choices=["low", "high", "max"],
                   default="high")
    p.add_argument("--max-tokens", type=int, default=None)
    p.add_argument("--rag-budget", type=int, default=64_000)

    p = sub.add_parser("serve", help="Analyze, then serve the local web UI")
    p.add_argument("path")
    p.add_argument("--mock", action="store_true")
    p.add_argument("--ablate", action="store_true")
    p.add_argument("--reasoning-effort", choices=["low", "high", "max"],
                   default="high")
    p.add_argument("--max-tokens", type=int, default=None)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")

    args = parser.parse_args(argv)
    try:
        if args.command == "ingest":
            archive = ingest(args.path)
            stats = archive.stats()
            print(json.dumps(stats, indent=2))
            print(
                f"\n~{stats['estimated_tokens']:,} tokens = "
                f"{stats['context_used_percent']}% of Savant's 4M context; "
                f"est. input cost ${estimate_cost_usd(stats['estimated_tokens'], 0):.4f} "
                f"at $0.10/1M input tokens. Budget: {stats['budget_status']}.",
                file=sys.stderr,
            )
            return 0

        if args.command == "analyze":
            report = build_report(
                ingest(args.path), mock=args.mock, drop=args.drop_unverified,
                reasoning_effort=args.reasoning_effort,
                max_tokens=args.max_tokens, ablate=args.ablate,
                rag_budget=args.rag_budget,
            )
            print(render_text(report))
            if args.out:
                Path(args.out).write_text(
                    json.dumps(report, indent=2), encoding="utf-8"
                )
                print(f"\nJSON report written to {args.out}", file=sys.stderr)
            return 0

        if args.command == "ablate":
            report = build_report(
                ingest(args.path), mock=args.mock, ablate=True,
                reasoning_effort=args.reasoning_effort,
                max_tokens=args.max_tokens, rag_budget=args.rag_budget,
            )
            print(render_text(report))
            if args.out:
                Path(args.out).write_text(
                    json.dumps(report, indent=2), encoding="utf-8")
                print(f"\nJSON report written to {args.out}", file=sys.stderr)
            return 0

        if args.command == "report":
            report = json.loads(Path(args.file).read_text(encoding="utf-8"))
            print(render_text(report))
            return 0

        if args.command == "serve":
            archive = ingest(args.path)
            try:
                report = build_report(
                    archive, mock=args.mock, ablate=args.ablate,
                    reasoning_effort=args.reasoning_effort,
                    max_tokens=args.max_tokens)
            except (SavantError, ValueError) as exc:
                # UI still loads with stats + the error, so the fix is visible.
                report = {
                    "archive": archive.stats(),
                    "analysis": {"contradictions": [], "timeline": [],
                                 "entities": [], "overlooked_facts": [],
                                 "verification": {}, "_meta": {"mode": "blocked"}},
                    "error": str(exc),
                }
            serve(report, host=args.host, port=args.port)
            return 0
    except (FileNotFoundError, ValueError, OSError, SavantError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
