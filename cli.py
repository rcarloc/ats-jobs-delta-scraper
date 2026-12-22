"""Standalone zero-login CLI for 6 public ATS job board JSON APIs."""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import pathlib
import sys
from typing import Sequence

import httpx

from src.ats import HEADERS, filter_jobs, resolve_and_fetch

CSV_FIELDS = (
    "jobKey",
    "jobId",
    "ats",
    "companySlug",
    "title",
    "department",
    "team",
    "location",
    "isRemote",
    "salaryMin",
    "salaryMax",
    "salaryCurrency",
    "compensationText",
    "publishedAt",
    "jobUrl",
    "applyUrl",
)


async def fetch_jobs_cli(
    companies: Sequence[str],
    max_jobs: int = 25,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    cfg = {"maxJobsPerCompany": max_jobs, "includeDescription": False}
    own_client = client is None
    cli = client or httpx.AsyncClient(headers=HEADERS, timeout=20.0, follow_redirects=True)
    rows: list[dict] = []
    try:
        for comp in companies:
            fetched = await resolve_and_fetch(cli, comp, cfg)
            rows.extend(filter_jobs(fetched, cfg))
    finally:
        if own_client:
            await cli.aclose()
    return rows


def format_rows(rows: list[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Fetch jobs from Greenhouse, Ashby, Lever, SmartRecruiters, Workable, and Recruitee (no login)."
    )
    p.add_argument("--company", action="append", required=True, help="ATS board URL, career page URL, or slug (repeatable).")
    p.add_argument("--max-jobs", type=int, default=25, help="Max jobs per company (default: 25).")
    p.add_argument("--format", choices=("json", "csv"), default="json", help="Output format (default: json).")
    p.add_argument("--out", help="Write UTF-8 output to file instead of stdout.")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    rows = asyncio.run(fetch_jobs_cli(companies=args.company, max_jobs=args.max_jobs))
    text = format_rows(rows, args.format)
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.buffer.write(text.encode("utf-8"))
    print(
        f"Fetched {len(rows)} job(s). For scheduled net-new delta alerts ($1.50/1K, removed free): "
        "https://apify.com/accommodating_fuel/ats-jobs-delta-scraper",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
