# Multi-ATS Jobs Scraper API & Delta Monitor — Greenhouse, Ashby, Lever, Rippling, BambooHR, Personio, SmartRecruiters, Workable & Recruitee

Pull live job postings directly from the official public JSON/XML APIs behind **nine ATS platforms** (**Greenhouse, Ashby, Lever US/EU, SmartRecruiters, Workable, Recruitee, Rippling, BambooHR, and Personio**) — no HTML scraping, no browser rendering, no cookies. Includes a zero-login **Python CLI**, live **CSV/JSON export** explorer, **Slack/n8n alerts**, **MCP server** support, and scheduled **net-new delta** tracking.

- **Live Browser Demo (No Login):** [rcarloc.github.io/ats-jobs-delta-scraper](https://rcarloc.github.io/ats-jobs-delta-scraper/)
- **Apify Actor (`$1.50/1K`):** [apify.com/accommodating_fuel/ats-jobs-delta-scraper](https://apify.com/accommodating_fuel/ats-jobs-delta-scraper)
- **API Reference Guide:** [Public ATS JSON APIs Compared](https://rcarloc.github.io/guides/public-ats-json-apis-guide.html)
- **Companion repo:** [github.com/rcarloc/ats-jobs-delta-scraper](https://github.com/rcarloc/ats-jobs-delta-scraper)

---

## Local Python CLI (No Login)

Query all nine ATS feeds locally (`httpx` only, zero API keys or proxies):

```bash
python cli.py --company https://jobs.ashbyhq.com/linear --company https://boards.greenhouse.io/stripe --max-jobs 25 --format csv --out jobs.csv
python cli.py --company https://ats.rippling.com/rippling/jobs --company https://personio.jobs.personio.de --max-jobs 10 --format json
```

---

## Why this Actor

- **Direct public JSON/XML APIs.** No selectors to break, no rendering costs, no proxy guesswork.
- **Nine ATS platforms, one schema.** Greenhouse, Ashby, Lever (US + EU), SmartRecruiters, Workable, Recruitee, Rippling, BambooHR, and Personio all normalize into the same output shape.
- **Auto-discovery.** Hand it a career page URL (`https://jobs.ashbyhq.com/linear`) or a bare slug (`stripe`) and it resolves the ATS embed for you.
- **Net-New Delta Mode.** Scheduled runs only emit postings you haven't seen before.
- **Pay for delivered jobs only.** No actor-start fee. Empty or unknown boards cost $0.

---

## Supported ATS Platforms

| ATS | Typical input | Notes |
| --- | --- | --- |
| Greenhouse | `https://boards.greenhouse.io/stripe` or `stripe` | Public board JSON API; departments and offices preserved |
| Ashby | `https://jobs.ashbyhq.com/linear` or `linear` | Includes `compensationTierSummary` when the board publishes it |
| Lever | `https://jobs.lever.co/palantir` or `palantir` | US and EU hosts supported (`jobs.lever.co`, `jobs.eu.lever.co`) |
| SmartRecruiters | `https://careers.smartrecruiters.com/{company}` or company slug | Posting list plus detail records |
| Workable | `https://apply.workable.com/{slug}` or slug | Remote flags and location data normalized |
| Recruitee | `https://{company}.recruitee.com` or company slug | Departments, teams, and publish dates |
| Rippling | `https://ats.rippling.com/{slug}/jobs` | Public `api.rippling.com/platform/api/ats/v1/board/{slug}/jobs` JSON |
| BambooHR | `https://{company}.bamboohr.com/careers` | Public `/careers/list` JSON feed |
| Personio | `https://{company}.jobs.personio.de` (or `.com`) | Public `/xml` job feed |

---

## Net-New Delta Mode

Set `deltaMode: true` and the Actor writes every seen `jobKey` into an Apify Named Key-Value Store (`stateStoreName`, default `ats-jobs-delta-state`). On the next run, jobs already in that store are skipped — so a daily or weekly schedule delivers **only postings that appeared since the last run**.

| Behavior | Setting | Result |
| --- | --- | --- |
| Net-new only | `deltaMode: true` | Already-seen `jobKey`s are filtered out and not billed |
| Churned jobs | `includeRemoved: true` | Disappeared postings are emitted with `deltaStatus: "removed"` and `billable: false` — free |
| Empty / unknown board | any | Zero postings delivered, **$0** charged |
| Full re-scrape | `deltaMode: false` | Every live posting is returned on every run |

Because state lives in the Key-Value Store rather than in a run, the memory survives across schedules, redeploys, and manual runs.

---

## Pricing

Pay-per-event, billed per delivered job posting:

- **$0.0015 per posting** — **$1.50 per 1,000 jobs** (flat PPE rate across all tiers)
- **No actor-start fee**
- **No repeat-run double billing** in Delta Mode: a job is billed once, when it is first delivered
- Removed postings (`billable: false`) and empty boards are free

A daily monitor across a dozen mid-size boards typically lands in the cents-per-day range.

---

## Input

```json
{
  "companies": [
    "https://jobs.ashbyhq.com/linear",
    "https://boards.greenhouse.io/stripe",
    "https://jobs.lever.co/palantir"
  ],
  "deltaMode": true,
  "stateStoreName": "ats-jobs-delta-state",
  "includeRemoved": false,
  "maxJobsPerCompany": 25
}
```

`companies` accepts ATS board URLs, full career page URLs, or bare company slugs. Set `deltaMode: false` for a one-off full snapshot, or flip `includeRemoved: true` to also emit postings that vanished since the previous run.

---

## Output

One JSON object per posting:

```json
{
  "jobKey": "ashby:linear:8f2c1d4e-77aa-4b1e-9b60-2f0c9a1d3e57",
  "jobId": "8f2c1d4e-77aa-4b1e-9b60-2f0c9a1d3e57",
  "ats": "ashby",
  "companySlug": "linear",
  "title": "Senior Product Engineer",
  "department": "Engineering",
  "team": "Product",
  "location": "Remote (US)",
  "isRemote": true,
  "compensationText": "$180K – $240K",
  "publishedAt": "2026-12-08T17:04:11.000Z",
  "jobUrl": "https://jobs.ashbyhq.com/linear/8f2c1d4e-77aa-4b1e-9b60-2f0c9a1d3e57",
  "deltaStatus": "new",
  "billable": true
}
```

| Field | Description |
| --- | --- |
| `jobKey` | Stable cross-run identity: `{ats}:{companySlug}:{jobId}` |
| `jobId` | Native posting ID from the ATS |
| `ats` | Source platform |
| `companySlug` | Resolved company identifier |
| `title` / `department` / `team` | Normalized role metadata where the board provides it |
| `location` / `isRemote` | Normalized location plus a boolean remote flag |
| `compensationText` | Salary or range as published (Ashby includes `compensationTierSummary`) |
| `publishedAt` | Original publish timestamp, ISO 8601 |
| `jobUrl` | Canonical application URL |
| `deltaStatus` | `new`, `existing`, or `removed` |
| `billable` | `false` for removed postings (unbilled) |

---

## Use Cases

**Clay enrichment.** Run the Actor on a schedule, push the dataset into Clay, and enrich net-new postings with headcount, funding, and tech-stack data. Because Delta Mode emits only fresh roles, you enrich each posting once.

**n8n Slack hiring alerts.** The companion repo ships [`n8n/ats-new-jobs-slack-alert.json`](https://github.com/rcarloc/ats-jobs-delta-scraper/blob/main/n8n/ats-new-jobs-slack-alert.json) — import it, wire in your Slack webhook, and every net-new posting from your tracked companies lands in a channel. Pair with `includeRemoved: true` to flag closed roles too.

**Recruiting intelligence.** Track hiring velocity by department and location across competitors, spot team build-outs before they're announced, and watch which roles stay open the longest.

**MCP / AI agents.** Feed the normalized schema to an MCP server or agent tool so an LLM can answer "who's hiring Go engineers in Berlin this week?" from live data instead of a stale index.

---

## FAQ

**Do I pay again for the same job on every scheduled run?**
No. With `deltaMode: true`, each `jobKey` is billed once, on first delivery. Later runs skip it.

**What happens if a board is empty or the slug is wrong?**
Nothing is delivered and nothing is charged — $0.

**Can I also collect jobs that disappeared?**
Yes. `includeRemoved: true` emits them with `deltaStatus: "removed"` and `billable: false`, at no cost.

**Do I need API keys, cookies, or proxies?**
No. The Actor reads the public JSON endpoints these ATS platforms expose for their own career pages.

---

## Quick API & MCP Integration

### cURL (Synchronous Run -> JSON Array)

```bash
curl -X POST "https://api.apify.com/v2/acts/accommodating_fuel~ats-jobs-delta-scraper/run-sync-get-dataset-items?token=$APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"companies":["https://jobs.ashbyhq.com/linear","https://boards.greenhouse.io/stripe"],"deltaMode":true,"maxJobsPerCompany":50}'
```

### Python (`apify-client`)

```python
from apify_client import ApifyClient

client = ApifyClient("<APIFY_TOKEN>")
run = client.actor("accommodating_fuel/ats-jobs-delta-scraper").call(
    run_input={"companies": ["https://jobs.ashbyhq.com/linear"], "deltaMode": True}
)
jobs = client.dataset(run["defaultDatasetId"]).list_items().items
```

### Apify MCP Server (AI Agents)

Point any MCP client (Claude, Cursor, Windsurf) at `@apify/actors-mcp-server` with `APIFY_TOKEN` to query live career-page openings across all six ATS platforms:

```json
{
  "mcpServers": {
    "ats-jobs": {
      "command": "npx",
      "args": ["-y", "@apify/actors-mcp-server", "--actors", "accommodating_fuel/ats-jobs-delta-scraper"],
      "env": { "APIFY_TOKEN": "<APIFY_TOKEN>" }
    }
  }
}
```

---

## Related Delta-Mode Actors

| Actor / Tool | Purpose | Link |
|---|---|---|
| **App Store Reviews Delta Monitor** | iOS App Store reviews across any country with pain-point tags & net-new alerts | [apify.com/accommodating_fuel/appstore-reviews-delta-monitor](https://apify.com/accommodating_fuel/appstore-reviews-delta-monitor) |
| **HistDiff Wayback Diff Tracker** | Compare archived pricing, terms & docs versions across two dates | [apify.com/accommodating_fuel/histdiff](https://apify.com/accommodating_fuel/histdiff) |
| **Free Browser Explorer (No Login)** | Test Ashby, Greenhouse & Lever jobs live before automating | [rcarloc.github.io/ats-jobs-delta-scraper](https://rcarloc.github.io/ats-jobs-delta-scraper/) |

---

## Links

- **Live Browser Demo:** [rcarloc.github.io/ats-jobs-delta-scraper](https://rcarloc.github.io/ats-jobs-delta-scraper/)
- **Actor:** [apify.com/accommodating_fuel/ats-jobs-delta-scraper](https://apify.com/accommodating_fuel/ats-jobs-delta-scraper)
- **Source, input schemas, and the n8n workflow:** [github.com/rcarloc/ats-jobs-delta-scraper](https://github.com/rcarloc/ats-jobs-delta-scraper)
