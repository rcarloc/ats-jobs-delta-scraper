import json
import pathlib
import re
import subprocess
import unittest

DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs"


class TestAtsDocsSite(unittest.TestCase):
    def test_required_files_and_schema(self):
        for name in ("index.html", "app.js", "robots.txt", "sitemap.xml", "d8f4a92c6b1e4073a5c8f19e2d4b7a63.txt"):
            self.assertTrue((DOCS / name).exists(), f"Missing docs/{name}")
        html = (DOCS / "index.html").read_text(encoding="utf-8")
        self.assertIn("28a9e392ba214ce3b0c98f9e4c1db54a", html)
        self.assertIn("accommodating_fuel/ats-jobs-delta-scraper", html)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        schema = json.loads(m.group(1))
        self.assertEqual(len(schema["@graph"]), 2)

    def test_node_syntax_and_exports(self):
        subprocess.run(["node", "--check", str(DOCS / "app.js")], check=True)
        script = (
            "const a = require('./docs/app.js');"
            "const p = a.parseAtsTarget('https://boards.greenhouse.io/stripe');"
            "if (p.ats !== 'greenhouse' || p.slug !== 'stripe') process.exit(1);"
            "const p2 = a.parseAtsTarget('stripe.com');"
            "if (p2.ats !== null || p2.slug !== 'stripe') process.exit(2);"
            "const csv = a.toCsv([{jobKey:'k',ats:'ashby',companySlug:'linear',title:'Staff, Eng',department:'Core',location:'Remote',isRemote:true,compensationText:'$180K',publishedAt:'2026-12-13',jobUrl:'https://x'}]);"
            "if (!csv.includes('\"Staff, Eng\"')) process.exit(3);"
        )
        subprocess.run(["node", "-e", script], cwd=DOCS.parent, check=True)


if __name__ == "__main__":
    unittest.main()
