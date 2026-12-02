import csv
import re
import unittest


REQUIRED_COMPANIES = {"JPM", "BAC"}


def has_ticker_mentions(answer):
    return all(re.search(rf"\b{ticker}\b", answer) for ticker in REQUIRED_COMPANIES)


def missing_filing_evidence(chunks, filing_type, fiscal_year):
    covered_companies = {
        chunk["company"]
        for chunk in chunks
        if chunk["filing_type"] == filing_type and chunk["fiscal_year"] == fiscal_year
    }
    return REQUIRED_COMPANIES - covered_companies


def missing_cited_filing_evidence(answer, chunks, filing_type, fiscal_year):
    cited_ids = set(re.findall(r"\[([a-z0-9-]+)\]", answer))
    cited_chunks = [chunk for chunk in chunks if chunk["chunk_id"] in cited_ids]
    return missing_filing_evidence(cited_chunks, filing_type, fiscal_year)


def unsupported_claim_companies(claims, chunks):
    fact_fields = ("company", "fiscal_year", "metric", "value")
    cited_facts = {
        (chunk["chunk_id"], *(chunk.get(field) for field in fact_fields))
        for chunk in chunks
    }
    return {
        claim["company"]
        for claim in claims
        if not any(
            (citation, *(claim[field] for field in fact_fields)) in cited_facts
            for citation in claim["citation_ids"]
        )
    }


def extract_synthetic_table_facts(chunk):
    # Fixture format: a USD scale caption, then a pipe-delimited header and row.
    caption, *table = chunk["text"].splitlines()
    scale = {"USD in millions": 10**6, "USD in billions": 10**9}[caption]
    (_, *periods), (metric, *values) = csv.reader(table, delimiter="|")
    return [
        {
            "chunk_id": chunk["chunk_id"],
            "company": chunk["company"],
            "fiscal_year": int(period.removeprefix("FY")),
            "metric": metric,
            "value": int(value) * scale,
        }
        for period, value in zip(periods, values, strict=True)
    ]


class RagEvidenceCoverageTest(unittest.TestCase):
    def setUp(self):
        # Synthetic trace for a JPM/BAC FY2024 net interest income question.
        self.chunks = [
            {
                "company": "JPM",
                "filing_type": "10-K",
                "fiscal_year": 2024,
                "chunk_id": "jpm-fy24-nii",
                "text": "Synthetic JPM FY2024 net interest income excerpt.",
            }
        ]
        self.answer = (
            "JPM and BAC both reported net interest income in FY2024. [jpm-fy24-nii]"
        )

    def test_missing_bac(self):
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(self.answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(self.chunks, "10-K", 2024), {"BAC"})

    def test_stale_bac(self):
        self.chunks.append(
            {
                "company": "BAC",
                "filing_type": "10-K",
                "fiscal_year": 2023,
                "chunk_id": "bac-fy23-nii",
                "text": "Synthetic BAC FY2023 net interest income excerpt.",
            }
        )
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(self.answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(self.chunks, "10-K", 2024), {"BAC"})

    def test_both_filings_present(self):
        self.add_bac_fy2024_chunk()
        answer = (
            "JPM and BAC both reported net interest income in FY2024. "
            "[jpm-fy24-nii] [bac-fy24-nii]"
        )
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(self.chunks, "10-K", 2024), set())
        with self.subTest(check="citation coverage"):
            self.assertEqual(
                missing_cited_filing_evidence(answer, self.chunks, "10-K", 2024), set()
            )

    def test_both_retrieved_but_bac_not_cited(self):
        self.add_bac_fy2024_chunk()
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(self.answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(self.chunks, "10-K", 2024), set())
        with self.subTest(check="citation coverage"):
            self.assertEqual(
                missing_cited_filing_evidence(self.answer, self.chunks, "10-K", 2024),
                {"BAC"},
            )

    def test_bac_citation_supports_wrong_metric(self):
        self.chunks[0].update(
            text="Synthetic JPM FY2024 net interest income: 10 units.",
            metric="net interest income",
            value=10,
        )
        self.chunks.append(
            {
                "company": "BAC",
                "filing_type": "10-K",
                "fiscal_year": 2024,
                "chunk_id": "bac-fy24-revenue",
                "text": "Synthetic BAC FY2024 total revenue: 20 units.",
                "metric": "total revenue",
                "value": 20,
            }
        )
        claims = [
            {
                "company": company,
                "fiscal_year": 2024,
                "metric": "net interest income",
                "value": value,
                "citation_ids": [citation],
            }
            for company, value, citation in (
                ("JPM", 10, "jpm-fy24-nii"),
                ("BAC", 20, "bac-fy24-revenue"),
            )
        ]
        answer = " ".join(
            f"{claim['company']} FY{claim['fiscal_year']} {claim['metric']}: "
            f"{claim['value']} units [{claim['citation_ids'][0]}]."
            for claim in claims
        )
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(self.chunks, "10-K", 2024), set())
        with self.subTest(check="citation coverage"):
            self.assertEqual(
                missing_cited_filing_evidence(answer, self.chunks, "10-K", 2024), set()
            )
        with self.subTest(check="claim-level support"):
            self.assertEqual(unsupported_claim_companies(claims, self.chunks), {"BAC"})

    def test_bac_citation_has_wrong_table_period_and_scale(self):
        chunks = [
            {
                "company": company,
                "filing_type": "10-K",
                "fiscal_year": 2024,
                "chunk_id": f"{company.lower()}-fy24-table",
                "text": (
                    "USD in millions\nMetric|FY2024|FY2023\n"
                    f"net interest income|{current}|{previous}"
                ),
            }
            for company, current, previous in (("JPM", 10, 8), ("BAC", 30, 20))
        ]
        answer = (
            "In FY2024, JPM reported $10 million in net interest income [jpm-fy24-table], "
            "and BAC reported $20 billion [bac-fy24-table]."
        )
        claims = [
            {
                "company": company,
                "fiscal_year": 2024,
                "metric": "net interest income",
                "value": value_in_usd,
                "citation_ids": [f"{company.lower()}-fy24-table"],
            }
            for company, value_in_usd in (("JPM", 10_000_000), ("BAC", 20_000_000_000))
        ]
        facts = [fact for chunk in chunks for fact in extract_synthetic_table_facts(chunk)]

        with self.subTest(check="table extraction"):
            self.assertEqual(
                {(fact["company"], fact["fiscal_year"]): fact["value"] for fact in facts},
                {("JPM", 2024): 10_000_000, ("JPM", 2023): 8_000_000,
                 ("BAC", 2024): 30_000_000, ("BAC", 2023): 20_000_000},
            )
        with self.subTest(check="ticker mentions"):
            self.assertTrue(has_ticker_mentions(answer))
        with self.subTest(check="retrieval coverage"):
            self.assertEqual(missing_filing_evidence(chunks, "10-K", 2024), set())
        with self.subTest(check="citation coverage"):
            self.assertEqual(missing_cited_filing_evidence(answer, chunks, "10-K", 2024), set())
        with self.subTest(check="claim-level support"):
            self.assertEqual(unsupported_claim_companies(claims, facts), {"BAC"})
            corrected_claims = [claims[0], {**claims[1], "value": 30_000_000}]
            self.assertEqual(unsupported_claim_companies(corrected_claims, facts), set())

    def add_bac_fy2024_chunk(self):
        self.chunks.append(
            {
                "company": "BAC",
                "filing_type": "10-K",
                "fiscal_year": 2024,
                "chunk_id": "bac-fy24-nii",
                "text": "Synthetic BAC FY2024 net interest income excerpt.",
            }
        )
