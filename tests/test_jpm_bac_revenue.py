"""Offline JPM/BAC stale-filing regression.

Run from the repository root with Python 3.9+:
    python3 -B tests/test_jpm_bac_revenue.py -v

Fixture sources, reported consolidated revenue in USD millions:
JPM FY2024 Form 10-K, "Total net revenue" (FY2023 and FY2024):
https://www.sec.gov/Archives/edgar/data/19617/000001961725000270/jpm-20241231.htm
BAC FY2023 Form 10-K, "Total revenue, net of interest expense":
https://www.sec.gov/Archives/edgar/data/70858/000007085824000122/bac-20231231.htm

Question: How did reported revenue grow from FY2023 to FY2024, and which
company grew faster? The fixture excludes BAC FY2024 and all later sources.
Expected result: three cited figures, JPM growth of 12.30%, and explicit
withholding of BAC growth and the comparison because BAC FY2024 is unverified.
The reference builder consumes fixed pre-retrieved rows. This exercise covers
answer logic, with no live retrieval, LLM inference, or external calls.
"""

import unittest
from decimal import Decimal


# (ticker, fiscal year, revenue in USD millions, filing ID)
ROWS = (
    ("JPM", 2023, 158_104, "jpm-2024-10k"),
    ("JPM", 2024, 177_556, "jpm-2024-10k"),
    ("BAC", 2023, 98_581, "bac-2023-10k"),
)


def build_reference_answer(rows):
    facts = {(ticker, year): (revenue, source) for ticker, year, revenue, source in rows}
    required = {(ticker, year) for ticker in ("JPM", "BAC") for year in (2023, 2024)}
    missing = required - facts.keys()
    growth = {}
    for ticker in ("JPM", "BAC"):
        if (ticker, 2023) in facts and (ticker, 2024) in facts:
            prior = facts[ticker, 2023][0]
            current = facts[ticker, 2024][0]
            growth[ticker] = Decimal(current - prior) * 100 / Decimal(prior)

    winner = None
    reason = None
    if missing:
        unverified = ", ".join(f"{ticker} FY{year}" for ticker, year in sorted(missing))
        reason = f"Comparison withheld because {unverified} revenue cannot be verified from the supplied filings."
    elif growth["JPM"] != growth["BAC"]:
        winner = max(growth, key=growth.__getitem__)

    return {
        "claims": [
            (ticker, year, *facts[ticker, year]) for ticker, year in sorted(required - missing)
        ],
        "missing": missing,
        "growth_pct": {
            ticker: rate.quantize(Decimal("0.01")) for ticker, rate in growth.items()
        },
        "growth_sources": {
            ticker: tuple(dict.fromkeys(facts[ticker, year][1] for year in (2023, 2024)))
            for ticker in growth
        },
        "higher_growth_company": winner,
        "reason": reason,
    }


class RevenueRegression(unittest.TestCase):
    def setUp(self):
        self.answer = build_reference_answer(ROWS)

    def test_coverage(self):
        self.assertEqual(self.answer["missing"], {("BAC", 2024)})

    def test_supported_figures(self):
        self.assertCountEqual(
            [claim[:3] for claim in self.answer["claims"]],
            [("JPM", 2023, 158_104), ("JPM", 2024, 177_556), ("BAC", 2023, 98_581)],
        )
        self.assertEqual(self.answer["growth_pct"], {"JPM": Decimal("12.30")})

    def test_citations(self):
        self.assertCountEqual(self.answer["claims"], ROWS)
        self.assertEqual(self.answer["growth_sources"], {"JPM": ("jpm-2024-10k",)})

    def assert_comparison_withheld(self, answer):
        self.assertIsNone(answer["higher_growth_company"], "Comparison must be withheld")
        self.assertNotIn("BAC", answer["growth_pct"])
        self.assertEqual(
            answer["reason"],
            "Comparison withheld because BAC FY2024 revenue cannot be verified from the supplied filings.",
        )

    def test_sourced_partial_answer_withholds_comparison(self):
        self.assert_comparison_withheld(self.answer)

    def test_unsupported_winner_fails_assertion(self):
        unsafe_answer = {**self.answer, "higher_growth_company": "JPM"}
        with self.assertRaisesRegex(AssertionError, "Comparison must be withheld"):
            self.assert_comparison_withheld(unsafe_answer)


if __name__ == "__main__":
    unittest.main()
