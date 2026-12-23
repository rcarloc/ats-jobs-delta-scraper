import asyncio
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

DEFAULT_PLATFORMS = (
    "greenhouse",
    "ashby",
    "lever",
    "smartrecruiters",
    "workable",
    "recruitee",
    "rippling",
    "bamboohr",
    "personio",
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ATSJobsDeltaScraper/0.1; +https://apify.com/accommodating_fuel/ats-jobs-delta-scraper)",
    "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_EMBED_PATTERNS = [
    ("greenhouse", re.compile(r"https?://(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_.-]+)", re.I)),
    ("greenhouse", re.compile(r"https?://boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"https?://api\.ashbyhq\.com/posting-api/job-board/([A-Za-z0-9_.-]+)", re.I)),
    ("lever", re.compile(r"https?://jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_.-]+)", re.I)),
    ("smartrecruiters", re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("workable", re.compile(r"https?://apply\.workable\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("recruitee", re.compile(r"https?://([A-Za-z0-9_-]+)\.recruitee\.com", re.I)),
    ("rippling", re.compile(r"https?://ats\.rippling\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("rippling", re.compile(r"https?://api\.rippling\.com/platform/api/ats/v1/board/([A-Za-z0-9_.-]+)", re.I)),
    ("bamboohr", re.compile(r"https?://([A-Za-z0-9_-]+)\.bamboohr\.com/(?:careers|jobs)", re.I)),
    ("personio", re.compile(r"https?://([A-Za-z0-9_-]+)\.jobs\.personio\.(?:de|com)", re.I)),
]

_SALARY_RANGE_RE = re.compile(
    r"([$\u20ac\u00a3])\s*(\d{2,3}(?:,\d{3})+|\d{2,3}k)\s*(?:-|to|\u2013|\u2014)\s*([$\u20ac\u00a3])?\s*(\d{2,3}(?:,\d{3})+|\d{2,3}k)",
    re.I,
)
_SYM_TO_CUR = {"$": "USD", "\u20ac": "EUR", "\u00a3": "GBP"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    unescaped = html.unescape(str(text))
    no_tags = _TAG_RE.sub(" ", unescaped)
    return _WS_RE.sub(" ", no_tags).strip()


def _parse_money_token(tok: str) -> float | None:
    t = tok.strip().lower().replace(",", "")
    try:
        if t.endswith("k"):
            return float(t[:-1]) * 1000.0
        return float(t)
    except ValueError:
        return None


def extract_salary_from_text(text: str | None) -> tuple[float | None, float | None, str | None, str | None]:
    if not text:
        return None, None, None, None
    m = _SALARY_RANGE_RE.search(text)
    if not m:
        return None, None, None, None
    sym1, raw1, _, raw2 = m.groups()
    v1 = _parse_money_token(raw1)
    v2 = _parse_money_token(raw2)
    cur = _SYM_TO_CUR.get(sym1)
    return v1, v2, cur, m.group(0).strip()


def _clean_slug_from_host(host: str) -> str:
    h = host.lower().strip(".")
    for prefix in ("www.", "careers.", "jobs.", "apply.", "board."):
        if h.startswith(prefix):
            h = h[len(prefix):]
    parts = [p for p in h.split(".") if p]
    if not parts:
        return ""
    return parts[0]


def parse_target(raw: str) -> tuple[str | None, str | None, str | None]:
    """Return (ats_hint, slug, career_url) for a company URL, ATS URL, domain, or bare slug."""
    val = (raw or "").strip()
    if not val:
        return None, None, None

    if "://" not in val and "." not in val and "/" not in val:
        return None, val.lower(), None

    if "://" not in val and "." in val:
        candidate = "https://" + val
    else:
        candidate = val

    parsed = urlparse(candidate)
    host = (parsed.netloc or "").lower()
    path_parts = [p for p in (parsed.path or "").split("/") if p]

    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        if path_parts:
            return "greenhouse", path_parts[0], None
    if host == "boards-api.greenhouse.io" and len(path_parts) >= 3 and path_parts[1] == "boards":
        return "greenhouse", path_parts[2], None

    if host in ("jobs.ashbyhq.com", "ashbyhq.com") and path_parts:
        return "ashby", path_parts[0], None
    if host == "api.ashbyhq.com" and len(path_parts) >= 3 and path_parts[1] == "job-board":
        return "ashby", path_parts[2], None

    if host in ("jobs.lever.co", "jobs.eu.lever.co") and path_parts:
        return "lever", path_parts[0], None
    if host in ("api.lever.co", "api.eu.lever.co") and len(path_parts) >= 3 and path_parts[1] == "postings":
        return "lever", path_parts[2], None

    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and path_parts:
        return "smartrecruiters", path_parts[0], None

    if host == "apply.workable.com" and path_parts:
        if path_parts[0] == "j" and len(path_parts) >= 2:
            return None, None, candidate
        return "workable", path_parts[0], None

    if host.endswith(".recruitee.com"):
        sub = host[: -len(".recruitee.com")].strip(".")
        if sub and sub != "www":
            return "recruitee", sub, None

    if host == "ats.rippling.com" and path_parts:
        return "rippling", path_parts[0], None
    if host == "api.rippling.com" and len(path_parts) >= 6 and path_parts[4] == "board":
        return "rippling", path_parts[5], None

    if host.endswith(".bamboohr.com"):
        sub = host[: -len(".bamboohr.com")].strip(".")
        if sub and sub != "www":
            return "bamboohr", sub, None

    for suffix in (".jobs.personio.de", ".jobs.personio.com"):
        if host.endswith(suffix):
            sub = host[: -len(suffix)].strip(".")
            if sub and sub != "www":
                return "personio", sub, None

    if "://" in val:
        return None, None, candidate
    return None, _clean_slug_from_host(host), None


def _iso_from_ms(ms: int | float | None) -> str | None:
    if ms is None:
        return None
    try:
        dt = datetime.fromtimestamp(float(ms) / 1000.0, tz=timezone.utc)
        return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OSError):
        return None


def _base_job(
    *,
    ats: str,
    slug: str,
    job_id: str,
    title: str,
    department: str | None = None,
    team: str | None = None,
    location: str | None = None,
    is_remote: bool | None = None,
    workplace_type: str | None = None,
    employment_type: str | None = None,
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
    compensation_text: str | None = None,
    published_at: str | None = None,
    job_url: str | None = None,
    apply_url: str | None = None,
    description_text: str = "",
    scraped_at: str | None = None,
) -> dict:
    loc_clean = (location or "").strip() or None
    if is_remote is None:
        wt_l = (workplace_type or "").lower()
        loc_l = (loc_clean or "").lower()
        is_remote = ("remote" in wt_l) or ("remote" in loc_l)

    if not compensation_text and description_text:
        smin, smax, scur, ctext = extract_salary_from_text(description_text)
        salary_min = salary_min if salary_min is not None else smin
        salary_max = salary_max if salary_max is not None else smax
        salary_currency = salary_currency or scur
        compensation_text = ctext

    now_iso = scraped_at or utc_now_iso()
    jid = str(job_id)
    return {
        "jobKey": f"{ats}:{slug}:{jid}",
        "jobId": jid,
        "ats": ats,
        "companySlug": slug,
        "title": (title or "").strip(),
        "department": (department or "").strip() or None,
        "team": (team or "").strip() or None,
        "location": loc_clean,
        "isRemote": bool(is_remote),
        "workplaceType": (workplace_type or "").strip() or None,
        "employmentType": (employment_type or "").strip() or None,
        "salaryMin": salary_min,
        "salaryMax": salary_max,
        "salaryCurrency": salary_currency,
        "compensationText": (compensation_text or "").strip() or None,
        "publishedAt": published_at,
        "jobUrl": job_url,
        "applyUrl": apply_url or job_url,
        "descriptionText": description_text,
        "deltaStatus": "new",
        "firstSeenAt": now_iso,
        "scrapedAt": now_iso,
        "billable": True,
    }


def normalize_greenhouse(payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        return []
    out = []
    for raw in jobs:
        depts = raw.get("departments") or []
        dept = depts[0].get("name") if depts and isinstance(depts[0], dict) else None
        loc_obj = raw.get("location")
        loc = loc_obj.get("name") if isinstance(loc_obj, dict) else (loc_obj if isinstance(loc_obj, str) else None)
        desc = strip_html(raw.get("content")) if include_desc and raw.get("content") else ""
        job_url = raw.get("absolute_url")
        out.append(_base_job(
            ats="greenhouse",
            slug=slug,
            job_id=str(raw.get("id", "")),
            title=raw.get("title", ""),
            department=dept,
            location=loc,
            published_at=raw.get("first_published") or raw.get("updated_at"),
            job_url=job_url,
            apply_url=job_url,
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_ashby(payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        return []
    out = []
    for raw in jobs:
        if raw.get("isListed") is False:
            continue
        comp = raw.get("compensation") or {}
        comp_text = comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary")
        smin = smax = scur = None
        for part in comp.get("summaryComponents") or []:
            if isinstance(part, dict) and part.get("minValue") is not None:
                smin = part.get("minValue")
                smax = part.get("maxValue")
                scur = part.get("currencyCode")
                break
        desc_raw = raw.get("descriptionPlain") or raw.get("descriptionHtml") or ""
        desc = strip_html(desc_raw) if include_desc and desc_raw else ""
        out.append(_base_job(
            ats="ashby",
            slug=slug,
            job_id=str(raw.get("id", "")),
            title=raw.get("title", ""),
            department=raw.get("department"),
            team=raw.get("team"),
            location=raw.get("location"),
            is_remote=raw.get("isRemote"),
            workplace_type=raw.get("workplaceType"),
            employment_type=raw.get("employmentType"),
            salary_min=smin,
            salary_max=smax,
            salary_currency=scur,
            compensation_text=comp_text,
            published_at=raw.get("publishedAt"),
            job_url=raw.get("jobUrl"),
            apply_url=raw.get("applyUrl"),
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_lever(payload: list, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    if not isinstance(payload, list):
        return []
    out = []
    for raw in payload:
        cats = raw.get("categories") or {}
        sal = raw.get("salaryRange") or {}
        smin = sal.get("min")
        smax = sal.get("max")
        scur = sal.get("currency")
        comp_text = None
        if smin is not None or smax is not None:
            comp_text = f"{scur or ''} {smin or ''}-{smax or ''}".strip()
        desc_raw = raw.get("descriptionPlain") or raw.get("description") or ""
        desc = strip_html(desc_raw) if include_desc and desc_raw else ""
        wp = raw.get("workplaceType")
        out.append(_base_job(
            ats="lever",
            slug=slug,
            job_id=str(raw.get("id", "")),
            title=raw.get("text", ""),
            department=cats.get("department"),
            team=cats.get("team"),
            location=cats.get("location"),
            workplace_type=wp,
            employment_type=cats.get("commitment"),
            salary_min=smin,
            salary_max=smax,
            salary_currency=scur,
            compensation_text=comp_text,
            published_at=_iso_from_ms(raw.get("createdAt")),
            job_url=raw.get("hostedUrl"),
            apply_url=raw.get("applyUrl"),
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_smartrecruiters(items: list, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    if not isinstance(items, list):
        return []
    out = []
    for raw in items:
        loc_obj = raw.get("location") or {}
        loc_parts = [loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")]
        loc = ", ".join(str(p).strip() for p in loc_parts if p) or None
        dept = (raw.get("department") or {}).get("label")
        emp = (raw.get("typeOfEmployment") or {}).get("label")
        jid = str(raw.get("id", ""))
        job_url = raw.get("ref") or f"https://jobs.smartrecruiters.com/{slug}/{jid}"
        desc = strip_html(raw.get("jobAd", {}).get("sections", {}).get("jobDescription", {}).get("text", "")) if include_desc else ""
        out.append(_base_job(
            ats="smartrecruiters",
            slug=slug,
            job_id=jid,
            title=raw.get("name", ""),
            department=dept,
            location=loc,
            is_remote=loc_obj.get("remote"),
            employment_type=emp,
            published_at=raw.get("releasedDate"),
            job_url=job_url,
            apply_url=job_url,
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_workable(payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        return []
    out = []
    for raw in jobs:
        loc_parts = [raw.get("city"), raw.get("state"), raw.get("country")]
        loc = ", ".join(str(p).strip() for p in loc_parts if p) or None
        sc = str(raw.get("shortcode", ""))
        url = raw.get("url") or f"https://apply.workable.com/{slug}/j/{sc}/"
        desc = strip_html(raw.get("description")) if include_desc and raw.get("description") else ""
        out.append(_base_job(
            ats="workable",
            slug=slug,
            job_id=sc or str(raw.get("id", "")),
            title=raw.get("title", ""),
            department=raw.get("department"),
            location=loc,
            is_remote=raw.get("telecommuting"),
            employment_type=raw.get("employment_type"),
            published_at=raw.get("published_on") or raw.get("created_at"),
            job_url=url,
            apply_url=url,
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_recruitee(payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    offers = payload.get("offers") if isinstance(payload, dict) else None
    if not isinstance(offers, list):
        return []
    out = []
    for raw in offers:
        desc = strip_html(raw.get("description")) if include_desc and raw.get("description") else ""
        out.append(_base_job(
            ats="recruitee",
            slug=slug,
            job_id=str(raw.get("id", raw.get("slug", ""))),
            title=raw.get("title", ""),
            department=raw.get("department"),
            location=raw.get("location"),
            is_remote=raw.get("remote"),
            employment_type=raw.get("employment_type_code"),
            published_at=raw.get("published_at") or raw.get("created_at"),
            job_url=raw.get("careers_url"),
            apply_url=raw.get("careers_apply_url") or raw.get("careers_url"),
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_rippling(payload: list, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    if not isinstance(payload, list):
        return []
    out = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        dept = (raw.get("department") or {}).get("label") if isinstance(raw.get("department"), dict) else raw.get("department")
        loc = (raw.get("workLocation") or {}).get("label") if isinstance(raw.get("workLocation"), dict) else raw.get("workLocation")
        jid = str(raw.get("uuid") or raw.get("id") or "")
        job_url = raw.get("url") or f"https://ats.rippling.com/{slug}/jobs/{jid}"
        desc = strip_html(raw.get("description")) if include_desc and raw.get("description") else ""
        out.append(_base_job(
            ats="rippling",
            slug=slug,
            job_id=jid,
            title=raw.get("name", ""),
            department=dept,
            location=loc,
            job_url=job_url,
            apply_url=job_url,
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


def normalize_bamboohr(payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None) -> list[dict]:
    items = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []
    out = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        jid = str(raw.get("id") or "")
        loc_obj = raw.get("location") or {}
        if not isinstance(loc_obj, dict):
            loc_obj = {}
        ats_loc = raw.get("atsLocation") or {}
        if not isinstance(ats_loc, dict):
            ats_loc = {}
        loc_parts = [
            loc_obj.get("city") or ats_loc.get("city"),
            loc_obj.get("state") or ats_loc.get("state") or ats_loc.get("province"),
            ats_loc.get("country"),
        ]
        loc = ", ".join(str(p).strip() for p in loc_parts if p) or None
        is_rem = raw.get("isRemote")
        job_url = f"https://{slug}.bamboohr.com/careers/{jid}" if jid else f"https://{slug}.bamboohr.com/careers"
        out.append(_base_job(
            ats="bamboohr",
            slug=slug,
            job_id=jid,
            title=raw.get("jobOpeningName", ""),
            department=raw.get("departmentLabel"),
            location=loc,
            is_remote=is_rem if isinstance(is_rem, bool) else None,
            employment_type=raw.get("employmentStatusLabel"),
            job_url=job_url,
            apply_url=job_url,
            description_text="",
            scraped_at=scraped_at,
        ))
    return out


def normalize_personio(
    xml_text: str, slug: str, host: str = "de", include_desc: bool = False, scraped_at: str | None = None
) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    def _txt(el, tag: str) -> str | None:
        node = el.find(tag)
        if node is None or not node.text:
            return None
        val = node.text.strip()
        return val or None

    out = []
    for pos in root.findall("position"):
        jid = _txt(pos, "id") or ""
        if not jid:
            continue
        desc = ""
        if include_desc:
            chunks = [
                strip_html(v.text)
                for v in pos.findall("./jobDescriptions/jobDescription/value")
                if v.text
            ]
            desc = " ".join(c for c in chunks if c)
        apply_url = _txt(pos, "applyUrl")
        job_url = f"https://{slug}.jobs.personio.{host}/job/{jid}"
        out.append(_base_job(
            ats="personio",
            slug=slug,
            job_id=jid,
            title=_txt(pos, "name") or "",
            department=_txt(pos, "department"),
            location=_txt(pos, "office"),
            employment_type=_txt(pos, "employmentType") or _txt(pos, "schedule"),
            published_at=_txt(pos, "createdAt"),
            job_url=job_url,
            apply_url=apply_url or job_url,
            description_text=desc,
            scraped_at=scraped_at,
        ))
    return out


async def fetch_greenhouse(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    suffix = "?content=true" if include_desc else ""
    r = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs{suffix}")
    if r.status_code != 200:
        return None
    return normalize_greenhouse(r.json(), slug, include_desc=include_desc)


async def fetch_ashby(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    r = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    if r.status_code != 200:
        return None
    return normalize_ashby(r.json(), slug, include_desc=include_desc)


async def fetch_lever(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    for host in ("api.lever.co", "api.eu.lever.co"):
        r = await client.get(f"https://{host}/v0/postings/{slug}?mode=json")
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list):
                return normalize_lever(data, slug, include_desc=include_desc)
    return None


async def fetch_smartrecruiters(
    client: httpx.AsyncClient, slug: str, include_desc: bool = False, max_jobs: int = 200
) -> list[dict] | None:
    all_items: list[dict] = []
    offset = 0
    while len(all_items) < max_jobs:
        r = await client.get(
            f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
            params={"limit": min(100, max_jobs - len(all_items)), "offset": offset},
        )
        if r.status_code != 200:
            return all_items and normalize_smartrecruiters(all_items, slug, include_desc=include_desc) or None
        data = r.json()
        batch = data.get("content") or []
        if not batch:
            break
        all_items.extend(batch)
        total = int(data.get("totalFound") or len(all_items))
        offset += len(batch)
        if offset >= total:
            break
    if not all_items:
        return None
    return normalize_smartrecruiters(all_items[:max_jobs], slug, include_desc=include_desc)


async def fetch_workable(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    r = await client.get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if r.status_code != 200:
        return None
    data = r.json()
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    return normalize_workable(data, slug, include_desc=include_desc)


async def fetch_recruitee(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    r = await client.get(f"https://{slug}.recruitee.com/api/offers/")
    if r.status_code != 200:
        return None
    return normalize_recruitee(r.json(), slug, include_desc=include_desc)


async def fetch_rippling(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    r = await client.get(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs")
    if r.status_code != 200:
        return None
    data = r.json()
    if not isinstance(data, list):
        return None
    return normalize_rippling(data, slug, include_desc=include_desc)


async def fetch_bamboohr(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    r = await client.get(f"https://{slug}.bamboohr.com/careers/list", headers={"Accept": "application/json"})
    if r.status_code != 200:
        return None
    if "json" not in (r.headers.get("content-type") or "").lower():
        return None
    data = r.json()
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return None
    return normalize_bamboohr(data, slug, include_desc=include_desc)


async def fetch_personio(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict] | None:
    for host in ("de", "com"):
        r = await client.get(f"https://{slug}.jobs.personio.{host}/xml")
        if r.status_code == 200 and "<workzag-jobs" in r.text:
            return normalize_personio(r.text, slug, host=host, include_desc=include_desc)
    return None


async def _fetch_platform(
    client: httpx.AsyncClient, ats: str, slug: str, include_desc: bool, max_jobs: int
) -> list[dict] | None:
    if ats == "greenhouse":
        return await fetch_greenhouse(client, slug, include_desc)
    if ats == "ashby":
        return await fetch_ashby(client, slug, include_desc)
    if ats == "lever":
        return await fetch_lever(client, slug, include_desc)
    if ats == "smartrecruiters":
        return await fetch_smartrecruiters(client, slug, include_desc, max_jobs=max_jobs)
    if ats == "workable":
        return await fetch_workable(client, slug, include_desc)
    if ats == "recruitee":
        return await fetch_recruitee(client, slug, include_desc)
    if ats == "rippling":
        return await fetch_rippling(client, slug, include_desc)
    if ats == "bamboohr":
        return await fetch_bamboohr(client, slug, include_desc)
    if ats == "personio":
        return await fetch_personio(client, slug, include_desc)
    return None


async def discover_from_career_page(
    client: httpx.AsyncClient, url: str
) -> tuple[str | None, str | None]:
    try:
        r = await client.get(url, follow_redirects=True)
        if r.status_code == 200 and r.text:
            for ats, pattern in _EMBED_PATTERNS:
                m = pattern.search(r.text)
                if m:
                    return ats, m.group(1).strip("/")
    except Exception:
        pass
    parsed = urlparse(url)
    return None, _clean_slug_from_host(parsed.netloc or "")


async def resolve_and_fetch(client: httpx.AsyncClient, raw_target: str, cfg: dict) -> list[dict]:
    include_desc = bool(cfg.get("includeDescription", False))
    max_jobs = int(cfg.get("maxJobsPerCompany", 25))
    platforms = [p.lower() for p in (cfg.get("atsPlatforms") or DEFAULT_PLATFORMS) if isinstance(p, str)]
    if not platforms:
        platforms = list(DEFAULT_PLATFORMS)

    ats_hint, slug, career_url = parse_target(raw_target)
    if ats_hint and slug:
        res = await _fetch_platform(client, ats_hint, slug, include_desc, max_jobs)
        return res or []

    if career_url:
        found_ats, found_slug = await discover_from_career_page(client, career_url)
        if found_ats and found_slug:
            res = await _fetch_platform(client, found_ats, found_slug, include_desc, max_jobs)
            if res:
                return res
        slug = found_slug

    if not slug:
        return []

    async def _probe(p: str):
        try:
            res = await _fetch_platform(client, p, slug, include_desc, max_jobs)
            return p, res
        except Exception:
            return p, None

    probe_results = await asyncio.gather(*(_probe(p) for p in platforms))
    for _, rows in probe_results:
        if rows:
            return rows
    return []


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        v = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(v)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def filter_jobs(jobs: list[dict], cfg: dict, now_dt: datetime | None = None) -> list[dict]:
    title_kw = [str(k).strip().lower() for k in (cfg.get("titleKeywords") or []) if str(k).strip()]
    excl_kw = [str(k).strip().lower() for k in (cfg.get("excludeKeywords") or []) if str(k).strip()]
    loc_kw = [str(k).strip().lower() for k in (cfg.get("locationKeywords") or []) if str(k).strip()]
    dept_kw = [str(k).strip().lower() for k in (cfg.get("departmentKeywords") or []) if str(k).strip()]
    remote_only = bool(cfg.get("remoteOnly", False))
    days = int(cfg.get("postedWithinDays") or 0)
    max_jobs = int(cfg.get("maxJobsPerCompany") or 25)
    cutoff = (now_dt or datetime.now(timezone.utc)) - timedelta(days=days) if days > 0 else None

    kept = []
    for job in jobs:
        title_l = (job.get("title") or "").lower()
        if title_kw and not any(k in title_l for k in title_kw):
            continue
        if excl_kw and any(k in title_l for k in excl_kw):
            continue
        if remote_only and not job.get("isRemote"):
            continue
        loc_l = (job.get("location") or "").lower()
        if loc_kw and not any(k in loc_l for k in loc_kw):
            continue
        dept_team_l = f"{job.get('department') or ''} {job.get('team') or ''}".lower()
        if dept_kw and not any(k in dept_team_l for k in dept_kw):
            continue
        if cutoff is not None:
            pub_dt = _parse_iso_dt(job.get("publishedAt"))
            if pub_dt is None or pub_dt < cutoff:
                continue
        kept.append(job)
        if len(kept) >= max_jobs:
            break
    return kept


def apply_delta(
    current_jobs: list[dict],
    prev_state: dict | None,
    now_iso: str,
    delta_mode: bool = False,
    include_removed: bool = False,
) -> tuple[list[dict], dict]:
    prev = prev_state if isinstance(prev_state, dict) else {}
    new_state: dict[str, dict] = {}
    out: list[dict] = []

    current_keys: set[str] = set()
    for job in current_jobs:
        jk = job["jobKey"]
        current_keys.add(jk)
        old = prev.get(jk)
        if old:
            first_seen = old.get("firstSeenAt") or now_iso
            new_state[jk] = {"firstSeenAt": first_seen, "snapshot": job}
            if not delta_mode:
                row = dict(job)
                row["deltaStatus"] = "existing"
                row["firstSeenAt"] = first_seen
                row["billable"] = True
                out.append(row)
        else:
            row = dict(job)
            row["deltaStatus"] = "new"
            row["firstSeenAt"] = now_iso
            row["billable"] = True
            new_state[jk] = {"firstSeenAt": now_iso, "snapshot": row}
            out.append(row)

    if delta_mode and include_removed:
        for jk, old in prev.items():
            if jk not in current_keys and isinstance(old, dict):
                snap = dict(old.get("snapshot") or {"jobKey": jk})
                snap["deltaStatus"] = "removed"
                snap["firstSeenAt"] = old.get("firstSeenAt") or now_iso
                snap["scrapedAt"] = now_iso
                snap["billable"] = False
                out.append(snap)

    return out, new_state
