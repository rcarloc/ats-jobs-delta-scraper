import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import cli


class TestAtsCli(unittest.TestCase):
    def test_format_csv_and_json(self):
        rows = [
            {
                "jobKey": "ashby:linear:abc",
                "jobId": "abc",
                "ats": "ashby",
                "companySlug": "linear",
                "title": "Engineer",
                "department": "Eng",
                "team": "Core",
                "location": "Remote",
                "isRemote": True,
                "salaryMin": 180000,
                "salaryMax": 220000,
                "salaryCurrency": "USD",
                "compensationText": "$180K - $220K",
                "publishedAt": "2026-12-22T00:00:00Z",
                "jobUrl": "https://jobs.ashbyhq.com/linear/abc",
                "applyUrl": "https://jobs.ashbyhq.com/linear/abc",
            }
        ]
        csv_text = cli.format_rows(rows, "csv")
        self.assertIn("ashby:linear:abc", csv_text)
        self.assertIn("$180K - $220K", csv_text)
        parsed = json.loads(cli.format_rows(rows, "json"))
        self.assertEqual(parsed[0]["ats"], "ashby")

    def test_fetch_jobs_cli_mocked(self):
        sample = [
            {"jobKey": "ashby:linear:1", "title": "Role 1"},
            {"jobKey": "ashby:linear:2", "title": "Role 2"},
        ]
        with patch("cli.resolve_and_fetch", new=AsyncMock(return_value=sample)):
            out = asyncio.run(cli.fetch_jobs_cli(companies=["https://jobs.ashbyhq.com/linear"], max_jobs=1))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["jobKey"], "ashby:linear:1")


if __name__ == "__main__":
    unittest.main()
