import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone

import httpx

from src.ats import (
    apply_delta,
    extract_salary_from_text,
    filter_jobs,
    normalize_ashby,
    normalize_bamboohr,
    normalize_greenhouse,
    normalize_lever,
    normalize_personio,
    normalize_recruitee,
    normalize_rippling,
    normalize_smartrecruiters,
    normalize_workable,
    parse_target,
    resolve_and_fetch,
)


class TestParseTarget(unittest.TestCase):
    def test_direct_urls(self):
        self.assertEqual(parse_target("https://boards.greenhouse.io/stripe"), ("greenhouse", "stripe", None))
        self.assertEqual(parse_target("https://job-boards.greenhouse.io/figma/jobs/123"), ("greenhouse", "figma", None))
        self.assertEqual(parse_target("https://jobs.ashbyhq.com/linear"), ("ashby", "linear", None))
        self.assertEqual(parse_target("https://jobs.lever.co/palantir"), ("lever", "palantir", None))
        self.assertEqual(parse_target("https://jobs.eu.lever.co/n26"), ("lever", "n26", None))
        self.assertEqual(parse_target("https://jobs.smartrecruiters.com/Visa"), ("smartrecruiters", "Visa", None))
        self.assertEqual(parse_target("https://apply.workable.com/beehiiv"), ("workable", "beehiiv", None))
        self.assertEqual(parse_target("https://acme.recruitee.com/"), ("recruitee", "acme", None))
        self.assertEqual(parse_target("https://ats.rippling.com/rippling/jobs"), ("rippling", "rippling", None))
        self.assertEqual(parse_target("https://api.rippling.com/platform/api/ats/v1/board/rippling/jobs"), ("rippling", "rippling", None))
        self.assertEqual(parse_target("https://acme.bamboohr.com/careers"), ("bamboohr", "acme", None))
        self.assertEqual(parse_target("https://personio.jobs.personio.de/"), ("personio", "personio", None))
        self.assertEqual(parse_target("https://acme.jobs.personio.com/xml"), ("personio", "acme", None))

    def test_generic_career_and_slugs(self):
        self.assertEqual(parse_target("https://linear.app/careers"), (None, None, "https://linear.app/careers"))
        self.assertEqual(parse_target("linear"), (None, "linear", None))
        self.assertEqual(parse_target("stripe.com"), (None, "stripe", None))


class TestNormalizers(unittest.TestCase):
    def test_greenhouse_and_salary_regex(self):
        payload = {
            "jobs": [
                {
                    "id": 101,
                    "title": "Senior Backend Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
                    "location": {"name": "Remote - US"},
                    "departments": [{"name": "Engineering"}],
                    "first_published": "2026-12-08T10:00:00Z",
                    "content": "<p>Pay range $150,000 - $195,000 base.</p>",
                }
            ]
        }
        rows = normalize_greenhouse(payload, "acme", include_desc=True)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["jobKey"], "greenhouse:acme:101")
        self.assertTrue(r["isRemote"])
        self.assertEqual(r["department"], "Engineering")
        self.assertEqual(r["salaryMin"], 150000.0)
        self.assertEqual(r["salaryMax"], 195000.0)
        self.assertEqual(r["salaryCurrency"], "USD")

    def test_ashby_normalizer(self):
        payload = {
            "jobs": [
                {
                    "id": "a1",
                    "title": "Staff Engineer",
                    "department": "Product",
                    "team": "Core",
                    "location": "San Francisco",
                    "isRemote": False,
                    "workplaceType": "Hybrid",
                    "employmentType": "FullTime",
                    "isListed": True,
                    "publishedAt": "2026-12-09T01:00:00Z",
                    "jobUrl": "https://jobs.ashbyhq.com/linear/a1",
                    "applyUrl": "https://jobs.ashbyhq.com/linear/a1/application",
                    "compensation": {
                        "compensationTierSummary": "$180K - $220K",
                        "summaryComponents": [{"minValue": 180000, "maxValue": 220000, "currencyCode": "USD"}],
                    },
                },
                {"id": "hidden", "title": "Unlisted", "isListed": False},
            ]
        }
        rows = normalize_ashby(payload, "linear")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["compensationText"], "$180K - $220K")
        self.assertEqual(rows[0]["salaryMin"], 180000)

    def test_lever_smartrecruiters_workable_recruitee(self):
        lev = normalize_lever(
            [
                {
                    "id": "l1",
                    "text": "Solutions Architect",
                    "categories": {"department": "Sales", "team": "Field", "location": "London", "commitment": "Full-time"},
                    "createdAt": 1765324800000,
                    "workplaceType": "remote",
                    "hostedUrl": "https://jobs.lever.co/acme/l1",
                    "salaryRange": {"min": 90000, "max": 120000, "currency": "GBP"},
                }
            ],
            "acme",
        )
        self.assertEqual(lev[0]["salaryCurrency"], "GBP")
        self.assertTrue(lev[0]["isRemote"])
        self.assertTrue(lev[0]["publishedAt"].startswith("2025-12-10"))

        sr = normalize_smartrecruiters(
            [
                {
                    "id": "sr1",
                    "name": "Product Manager",
                    "department": {"label": "Product"},
                    "location": {"city": "Berlin", "country": "de", "remote": True},
                    "typeOfEmployment": {"label": "Full-time"},
                    "releasedDate": "2026-12-05T00:00:00Z",
                }
            ],
            "acme",
        )
        self.assertEqual(sr[0]["location"], "Berlin, de")
        self.assertTrue(sr[0]["isRemote"])

        wk = normalize_workable(
            {
                "jobs": [
                    {
                        "shortcode": "W123",
                        "title": "Growth Lead",
                        "department": "Marketing",
                        "city": "NYC",
                        "country": "US",
                        "telecommuting": False,
                    }
                ]
            },
            "acme",
        )
        self.assertEqual(wk[0]["jobId"], "W123")
        self.assertIn("apply.workable.com/acme/j/W123", wk[0]["jobUrl"])

        rc = normalize_recruitee(
            {"offers": [{"id": 99, "title": "QA Engineer", "location": "Remote", "remote": True, "careers_url": "https://acme.recruitee.com/o/qa"}]},
            "acme",
        )
        self.assertEqual(rc[0]["jobKey"], "recruitee:acme:99")

    def test_rippling_bamboohr_personio(self):
        rp = normalize_rippling(
            [
                {
                    "uuid": "r1",
                    "name": "Account Executive",
                    "department": {"id": "Sales", "label": "Sales"},
                    "workLocation": {"id": "NY", "label": "New York"},
                    "url": "https://ats.rippling.com/rippling/jobs/r1",
                }
            ],
            "rippling",
        )
        self.assertEqual(rp[0]["jobKey"], "rippling:rippling:r1")
        self.assertEqual(rp[0]["department"], "Sales")
        self.assertEqual(rp[0]["location"], "New York")

        bb = normalize_bamboohr(
            {
                "result": [
                    {
                        "id": "170",
                        "jobOpeningName": "Support Engineer",
                        "departmentLabel": "Support",
                        "employmentStatusLabel": "Full-Time",
                        "location": {"city": "Austin", "state": "Texas"},
                        "atsLocation": {"country": "United States"},
                        "isRemote": True,
                    }
                ]
            },
            "acme",
        )
        self.assertEqual(bb[0]["jobKey"], "bamboohr:acme:170")
        self.assertTrue(bb[0]["isRemote"])
        self.assertEqual(bb[0]["jobUrl"], "https://acme.bamboohr.com/careers/170")

        pxml = """<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
  <position>
    <id>2919702</id>
    <name>Backend Engineer</name>
    <department>Engineering</department>
    <office>Munich</office>
    <employmentType>permanent</employmentType>
    <createdAt>2026-12-03T10:48:46+00:00</createdAt>
    <jobDescriptions><jobDescription><name>About</name><value>&lt;p&gt;Build APIs.&lt;/p&gt;</value></jobDescription></jobDescriptions>
  </position>
</workzag-jobs>"""
        pe = normalize_personio(pxml, "personio", host="de", include_desc=True)
        self.assertEqual(pe[0]["jobKey"], "personio:personio:2919702")
        self.assertEqual(pe[0]["location"], "Munich")
        self.assertIn("Build APIs.", pe[0]["descriptionText"])

    def test_extract_salary_eur(self):
        smin, smax, cur, txt = extract_salary_from_text("Range: €80k-€100k per year")
        self.assertEqual((smin, smax, cur), (80000.0, 100000.0, "EUR"))
        self.assertIn("80k", txt)


class TestFiltersAndDelta(unittest.TestCase):
    def test_filters(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        jobs = [
            {
                "jobKey": "1",
                "title": "Senior Python Engineer",
                "department": "Engineering",
                "team": "Platform",
                "location": "Remote - US",
                "isRemote": True,
                "publishedAt": (now - timedelta(days=2)).isoformat().replace("+00:00", "Z"),
            },
            {
                "jobKey": "2",
                "title": "Intern Python Engineer",
                "department": "Engineering",
                "team": "Platform",
                "location": "Remote - US",
                "isRemote": True,
                "publishedAt": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            },
            {
                "jobKey": "3",
                "title": "Account Executive",
                "department": "Sales",
                "team": "Enterprise",
                "location": "New York",
                "isRemote": False,
                "publishedAt": (now - timedelta(days=20)).isoformat().replace("+00:00", "Z"),
            },
        ]
        filtered = filter_jobs(
            jobs,
            {
                "titleKeywords": ["python"],
                "excludeKeywords": ["intern"],
                "remoteOnly": True,
                "postedWithinDays": 7,
                "maxJobsPerCompany": 10,
            },
            now_dt=now,
        )
        self.assertEqual([j["jobKey"] for j in filtered], ["1"])

    def test_delta_mode_lifecycle(self):
        j1 = {"jobKey": "ashby:linear:1", "title": "Eng 1"}
        j2 = {"jobKey": "ashby:linear:2", "title": "Eng 2"}
        j3 = {"jobKey": "ashby:linear:3", "title": "Eng 3"}

        # Run 1
        out1, st1 = apply_delta([j1, j2], None, "2026-12-09T00:00:00Z", delta_mode=True, include_removed=True)
        self.assertEqual(len(out1), 2)
        self.assertTrue(all(r["deltaStatus"] == "new" and r["billable"] is True for r in out1))

        # Run 2: j1 kept, j2 removed, j3 added
        out2, st2 = apply_delta([j1, j3], st1, "2026-12-10T00:00:00Z", delta_mode=True, include_removed=True)
        statuses = {r["jobKey"]: (r["deltaStatus"], r["billable"]) for r in out2}
        self.assertEqual(statuses, {
            "ashby:linear:3": ("new", True),
            "ashby:linear:2": ("removed", False),
        })
        self.assertNotIn("ashby:linear:1", statuses)
        self.assertIn("ashby:linear:1", st2)
        self.assertEqual(st2["ashby:linear:1"]["firstSeenAt"], "2026-12-09T00:00:00Z")


class TestLiveIntegration(unittest.TestCase):
    def test_live_three_platforms(self):
        async def _run():
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                a = await resolve_and_fetch(client, "https://jobs.ashbyhq.com/linear", {"maxJobsPerCompany": 5})
                g = await resolve_and_fetch(client, "https://boards.greenhouse.io/stripe", {"maxJobsPerCompany": 5})
                l = await resolve_and_fetch(client, "https://jobs.lever.co/palantir", {"maxJobsPerCompany": 5})
                return a, g, l

        a, g, l = asyncio.run(_run())
        self.assertGreater(len(a), 0)
        self.assertGreater(len(g), 0)
        self.assertGreater(len(l), 0)
        self.assertEqual(a[0]["ats"], "ashby")
        self.assertEqual(g[0]["ats"], "greenhouse")
        self.assertEqual(l[0]["ats"], "lever")
        self.assertTrue(a[0]["title"] and a[0]["jobUrl"])
        self.assertTrue(g[0]["title"] and g[0]["jobUrl"])
        self.assertTrue(l[0]["title"] and l[0]["jobUrl"])


if __name__ == "__main__":
    unittest.main()
