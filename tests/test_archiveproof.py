"""Tests: python3 -m unittest discover -s tests -v  (stdlib only, no key)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archiveproof.cli import build_report, main, render_text
from archiveproof.core import (
    budget_status,
    drop_unverified,
    estimate_cost_usd,
    estimate_tokens,
    ingest,
    pack_archive,
    parse_model_json,
    quote_exists,
    verify_analysis,
)

DEMO = Path(__file__).resolve().parent.parent / "demo_archive"


class TestIngestAndPacking(unittest.TestCase):
    def test_ingest_demo_archive(self):
        archive = ingest(DEMO)
        self.assertEqual(len(archive.documents), 6)
        self.assertEqual(archive.documents[0].doc_id, "doc-001")
        self.assertGreater(archive.total_words, 0)
        self.assertGreater(archive.est_tokens, 0)

    def test_pack_contains_entire_archive_with_ids(self):
        archive = ingest(DEMO)
        packed = pack_archive(archive)
        for doc in archive.documents:
            self.assertIn(f'id="{doc.doc_id}"', packed)
            self.assertIn(doc.text.strip().splitlines()[0], packed)

    def test_ingest_missing_path_raises(self):
        with self.assertRaises(FileNotFoundError):
            ingest("/nonexistent/archiveproof-test")

    def test_ingest_empty_dir_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                ingest(tmp)


class TestEstimatesAndBudget(unittest.TestCase):
    def test_token_estimate(self):
        self.assertEqual(estimate_tokens(""), 0)
        self.assertEqual(estimate_tokens("abcd"), 1)
        self.assertEqual(estimate_tokens("a" * 400), 100)

    def test_cost_estimate(self):
        # 1M in @ $0.10 + 1M out @ $0.50 = $0.60; a full 4M archive = $0.40 in.
        self.assertAlmostEqual(estimate_cost_usd(1_000_000, 1_000_000), 0.60)
        self.assertAlmostEqual(estimate_cost_usd(4_000_000, 0), 0.40)

    def test_budget_guard(self):
        self.assertEqual(budget_status(1_000_000), "ok")
        self.assertEqual(budget_status(3_800_001), "warn")
        self.assertEqual(budget_status(4_000_001), "exceeds")


class TestQuoteVerification(unittest.TestCase):
    def test_verbatim_quote_found(self):
        self.assertTrue(quote_exists("The lease expires in 2026.",
                                     "lease expires in 2026"))

    def test_whitespace_normalized(self):
        self.assertTrue(quote_exists("The lease\nexpires   in 2026.",
                                     "lease expires in 2026"))

    def test_hallucinated_quote_rejected(self):
        self.assertFalse(quote_exists("Revenue was $2.4 million.",
                                      "Revenue was $9 million."))

    def test_case_sensitive_verbatim(self):
        self.assertFalse(quote_exists("Mara Ellison is CEO.",
                                      "mara ellison is CEO"))

    def test_empty_quote_rejected(self):
        self.assertFalse(quote_exists("anything", "  "))


class TestMockPipelineEndToEnd(unittest.TestCase):
    def setUp(self):
        self.report = build_report(ingest(DEMO), mock=True)
        self.analysis = self.report["analysis"]

    def test_all_contradictions_verified(self):
        self.assertEqual(len(self.analysis["contradictions"]), 5)
        self.assertTrue(all(c["verified"] for c in self.analysis["contradictions"]))

    def test_timeline_sorted_and_verified(self):
        dates = [t["date"] for t in self.analysis["timeline"]]
        self.assertEqual(dates, sorted(dates))
        self.assertTrue(all(t["verified"] for t in self.analysis["timeline"]))

    def test_deliberate_hallucination_flagged(self):
        flagged = [f for f in self.analysis["overlooked_facts"] if not f["verified"]]
        self.assertEqual(len(flagged), 1)
        self.assertIn("hallucination", flagged[0]["fact"])
        v = self.analysis["verification"]
        self.assertEqual(v["items_flagged"], 1)
        self.assertEqual(v["quotes_checked"], v["quotes_verified"] + 1)

    def test_drop_unverified(self):
        cleaned = drop_unverified(self.analysis)
        self.assertTrue(all(f["verified"] for f in cleaned["overlooked_facts"]))
        self.assertEqual(len(cleaned["overlooked_facts"]),
                         len(self.analysis["overlooked_facts"]) - 1)

    def test_unknown_doc_id_flagged(self):
        archive = ingest(DEMO)
        fake = {"timeline": [{"date": "2020-01-01", "event": "x",
                              "doc_id": "doc-999", "quote": "anything"}]}
        result = verify_analysis(fake, archive)
        self.assertFalse(result["timeline"][0]["verified"])

    def test_render_text_mentions_verification(self):
        text = render_text(self.report)
        self.assertIn("VERIFICATION", text)
        self.assertIn("FLAGGED", text)

    def test_cli_analyze_mock_exit_zero(self):
        self.assertEqual(main(["analyze", str(DEMO), "--mock"]), 0)


class TestModelJsonParsing(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(parse_model_json('{"a": 1}'), {"a": 1})

    def test_fenced_json(self):
        self.assertEqual(parse_model_json('```json\n{"a": 1}\n```'), {"a": 1})

    def test_json_with_prose_around_it(self):
        self.assertEqual(parse_model_json('Here you go: {"a": 1} done'), {"a": 1})

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_model_json("no json here")


if __name__ == "__main__":
    unittest.main()


class TestSavantPayloadRules(unittest.TestCase):
    """API traps from intel: temperature, max_tokens, model pin, reasoning."""

    def test_payload_pins_model_and_omits_temperature_and_cap(self):
        from archiveproof.savant import build_payload
        payload = build_payload([{"role": "user", "content": "x"}])
        self.assertEqual(payload["model"], "subq-savant-1.4")
        self.assertNotIn("latest", payload["model"])
        self.assertNotIn("temperature", payload)  # fixed at 1; else HTTP 400
        self.assertNotIn("max_tokens", payload)   # omitted: reasoning headroom
        self.assertEqual(payload["reasoning_effort"], "high")

    def test_reasoning_effort_choices(self):
        from archiveproof.savant import build_payload
        for effort in ("low", "high", "max"):
            self.assertEqual(
                build_payload([], reasoning_effort=effort)["reasoning_effort"],
                effort)
        with self.assertRaises(ValueError):
            build_payload([], reasoning_effort="none")

    def test_low_max_tokens_rejected(self):
        from archiveproof.savant import build_payload
        with self.assertRaises(ValueError):
            build_payload([], max_tokens=32_000)  # the empty-output trap
        self.assertEqual(
            build_payload([], max_tokens=131_072)["max_tokens"], 131_072)


class TestHeroAndAblation(unittest.TestCase):
    def test_hero_is_verified_contradiction(self):
        from archiveproof.core import pick_hero
        report = build_report(ingest(DEMO), mock=True)
        self.assertIsNotNone(report["hero"])
        self.assertTrue(report["hero"]["verified"])

    def test_hero_never_unverified(self):
        from archiveproof.core import pick_hero
        fake = {"contradictions": [{
            "topic": "Revenue", "verified": False,
            "claim_a": {"doc_id": "doc-001", "claim": "$1", "quote": "$1"},
            "claim_b": {"doc_id": "doc-002", "claim": "$999", "quote": "$999"},
        }]}
        self.assertIsNone(pick_hero(fake))

    def test_chunking_and_retrieval_budget(self):
        from archiveproof.ablation import chunk_archive, retrieve, retrieval_query
        archive = ingest(DEMO)
        chunks = chunk_archive(archive)
        self.assertGreater(len(chunks), 0)
        # Tiny budget must be respected (chunk + overhead accounting).
        selected = retrieve(chunks, retrieval_query(archive), budget_tokens=200)
        self.assertLessEqual(sum(c.est_tokens + 20 for c in selected), 200)

    def test_mock_ablation_comparison(self):
        from archiveproof.ablation import render_ablation_markdown
        report = build_report(ingest(DEMO), mock=True, ablate=True,
                              rag_budget=300)
        ablation = report["ablation"]
        comparison = ablation["comparison"]
        # Full archive sees everything; a 300-token RAG window cannot.
        self.assertGreater(comparison["full"]["verified_total"],
                           comparison["rag"]["verified_total"])
        self.assertLess(ablation["rag_archive_coverage_percent"], 100)
        table = render_ablation_markdown(ablation)
        self.assertIn("64K RAG", table)
        self.assertIn("Whole archive", table)

    def test_cli_ablate_mock_exit_zero(self):
        self.assertEqual(main(["ablate", str(DEMO), "--mock"]), 0)
