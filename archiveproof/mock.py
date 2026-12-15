"""Mock mode: canned structured output for the bundled synthetic demo archive.

Runs the FULL pipeline (pack -> analyze -> verify -> report/UI) with no API
key and $0 spend. One item is deliberately hallucinated (the Atlas-2 revenue
figure) so the deterministic verifier visibly catches and flags it — that
flag is the product working as designed, not a bug.
"""
from __future__ import annotations

from .core import Archive, estimate_cost_usd


def mock_analysis(archive: Archive) -> dict:
    analysis = {
        "summary": (
            "Halcyon Robotics' own records disagree about when and where it was "
            "founded, when Atlas-1 first shipped, who leads the company, and how "
            "much revenue and headcount it has — while a single-source lidar "
            "dependency, an expiring lease, and an expiring patent sit quietly "
            "in separate documents."
        ),
        "contradictions": [
            {
                "topic": "Founding date and place",
                "claim_a": {
                    "doc_id": "doc-001",
                    "claim": "Founded June 14, 2019, in Pittsburgh, Pennsylvania.",
                    "quote": "Halcyon Robotics was founded on June 14, 2019, in Pittsburgh, Pennsylvania, by Mara Ellison and Jonah Park.",
                },
                "claim_b": {
                    "doc_id": "doc-002",
                    "claim": "Founded in 2021 in Cleveland, Ohio.",
                    "quote": "Halcyon Robotics, founded in 2021 in Cleveland, Ohio, today announced the first customer shipment of its Atlas-1 warehouse robot on June 18, 2023.",
                },
                "why_it_matters": "Company age and home city differ between the founding record and the public announcement.",
            },
            {
                "topic": "First Atlas-1 customer shipment date",
                "claim_a": {
                    "doc_id": "doc-003",
                    "claim": "First customer shipment left March 3, 2023.",
                    "quote": "On March 3, 2023, the first customer shipment of Atlas-1 left the Pittsburgh facility for a regional grocery distributor.",
                },
                "claim_b": {
                    "doc_id": "doc-002",
                    "claim": "First customer shipment was June 18, 2023.",
                    "quote": "today announced the first customer shipment of its Atlas-1 warehouse robot on June 18, 2023",
                },
                "why_it_matters": "A three-and-a-half-month gap in the flagship product's ship date affects warranty, revenue recognition, and customer history.",
            },
            {
                "topic": "FY2024 revenue",
                "claim_a": {
                    "doc_id": "doc-004",
                    "claim": "FY2024 revenue was $2.4 million.",
                    "quote": "Halcyon Robotics reported FY2024 revenue of $2.4 million, up from $900,000 in FY2023.",
                },
                "claim_b": {
                    "doc_id": "doc-006",
                    "claim": "Revenue finished last year at about $4.2 million.",
                    "quote": "We finished last year at about $4.2 million in revenue, and I now run the company day to day as chief executive.",
                },
                "why_it_matters": "The founder's public figure is 75% higher than the finance summary.",
            },
            {
                "topic": "Headcount",
                "claim_a": {
                    "doc_id": "doc-002",
                    "claim": "112 employees.",
                    "quote": "Halcyon now employs 112 people across engineering, operations, and customer support.",
                },
                "claim_b": {
                    "doc_id": "doc-004",
                    "claim": "47 employees at end of FY2024.",
                    "quote": "The company ended FY2024 with 47 employees and a cash balance of $1.1 million.",
                },
                "why_it_matters": "Public headcount is more than double the finance record.",
            },
            {
                "topic": "Who is chief executive",
                "claim_a": {
                    "doc_id": "doc-005",
                    "claim": "Mara Ellison is chief executive officer (Jan 2025 board minutes).",
                    "quote": "Chief executive officer Mara Ellison opened the January 15, 2025, board meeting and reviewed the Atlas-1 deployment schedule.",
                },
                "claim_b": {
                    "doc_id": "doc-006",
                    "claim": "Jonah Park now runs the company as chief executive.",
                    "quote": "I now run the company day to day as chief executive.",
                },
                "why_it_matters": "Leadership of the company is claimed by two different people in different records.",
            },
        ],
        "timeline": [
            {
                "date": "2019-06-14",
                "event": "Halcyon Robotics founded in Pittsburgh by Mara Ellison and Jonah Park.",
                "doc_id": "doc-001",
                "quote": "Halcyon Robotics was founded on June 14, 2019, in Pittsburgh, Pennsylvania, by Mara Ellison and Jonah Park.",
            },
            {
                "date": "2023-03-03",
                "event": "First Atlas-1 customer shipment leaves Pittsburgh facility.",
                "doc_id": "doc-003",
                "quote": "On March 3, 2023, the first customer shipment of Atlas-1 left the Pittsburgh facility for a regional grocery distributor.",
            },
            {
                "date": "2023-11-02",
                "event": "Firmware update cuts false obstacle stops by 31%.",
                "doc_id": "doc-003",
                "quote": "A firmware update on November 2, 2023, reduced false obstacle stops by 31 percent in internal testing.",
            },
            {
                "date": "2025-01-15",
                "event": "Board approves second production line, subject to backup lidar supplier.",
                "doc_id": "doc-005",
                "quote": "The board approved a second production line, subject to securing a qualified backup lidar supplier.",
            },
            {
                "date": "2025-09-08",
                "event": "Atlas-2 pilot begins with the first Atlas-1 customer.",
                "doc_id": "doc-006",
                "quote": "A larger Atlas-2 pilot begins on September 8, 2025, with the same grocery distributor that received the first Atlas-1.",
            },
            {
                "date": "2026-12-31",
                "event": "Pittsburgh warehouse lease expires; renewal not negotiated.",
                "doc_id": "doc-004",
                "quote": "The Pittsburgh warehouse lease expires on December 31, 2026, and renewal terms have not yet been negotiated.",
            },
        ],
        "entities": [
            {
                "name": "Mara Ellison",
                "type": "person",
                "relationships": [
                    {"relation": "co-founded", "target": "Halcyon Robotics"},
                    {"relation": "chief executive officer of", "target": "Halcyon Robotics"},
                ],
                "doc_id": "doc-001",
                "quote": "Mara Ellison serves as chief executive officer, and Jonah Park serves as chief technology officer.",
            },
            {
                "name": "Jonah Park",
                "type": "person",
                "relationships": [
                    {"relation": "co-founded", "target": "Halcyon Robotics"},
                    {"relation": "chief technology officer of", "target": "Halcyon Robotics"},
                ],
                "doc_id": "doc-001",
                "quote": "Mara Ellison serves as chief executive officer, and Jonah Park serves as chief technology officer.",
            },
            {
                "name": "Atlas-1",
                "type": "product",
                "relationships": [
                    {"relation": "built by", "target": "Halcyon Robotics"},
                    {"relation": "depends on lidar from", "target": "Northstar Sensors"},
                ],
                "doc_id": "doc-003",
                "quote": "The Atlas-1 depends on a single-source lidar module from Northstar Sensors, and no qualified second supplier has been approved.",
            },
            {
                "name": "Northstar Sensors",
                "type": "organization",
                "relationships": [
                    {"relation": "sole lidar supplier to", "target": "Halcyon Robotics"}
                ],
                "doc_id": "doc-003",
                "quote": "The Atlas-1 depends on a single-source lidar module from Northstar Sensors, and no qualified second supplier has been approved.",
            },
        ],
        "overlooked_facts": [
            {
                "fact": "Atlas-1 has a single-source lidar supplier and no qualified backup.",
                "why_it_matters": "One supplier failure halts production; the board made the second line conditional on fixing this.",
                "doc_id": "doc-003",
                "quote": "The Atlas-1 depends on a single-source lidar module from Northstar Sensors, and no qualified second supplier has been approved.",
            },
            {
                "fact": "The core mapping patent expires in 2027.",
                "why_it_matters": "The moat has an expiry date that appears only in board minutes.",
                "doc_id": "doc-005",
                "quote": "Directors noted that the core mapping patent expires in 2027 and asked management to present a renewal and continuation strategy.",
            },
            {
                "fact": "Support contracts are 38% of revenue.",
                "why_it_matters": "Over a third of revenue is services, not robot sales — changes how the growth story reads.",
                "doc_id": "doc-004",
                "quote": "Customer support contracts accounted for 38 percent of FY2024 revenue.",
            },
            {
                # DELIBERATE hallucination: this quote does not exist in doc-004.
                # The verifier must flag it. This proves the anti-hallucination
                # layer works even when the model invents a plausible quote.
                "fact": "Atlas-2 pre-orders already total $9 million. [deliberate mock hallucination]",
                "why_it_matters": "If true it would triple revenue — which is exactly why it must be checked.",
                "doc_id": "doc-004",
                "quote": "Atlas-2 pre-orders already total $9 million heading into the pilot.",
            },
        ],
    }
    analysis["_meta"] = {
        "engine": "MOCK (canned output for demo_archive; no API call, $0)",
        "mode": "mock",
        "requests": 0,
        "prompt_tokens": archive.est_tokens,
        "completion_tokens": 0,
        "estimated_cost_usd": round(estimate_cost_usd(archive.est_tokens, 0), 6),
        "note": "One overlooked fact is a deliberate hallucination; the verifier flags it.",
    }
    return analysis
