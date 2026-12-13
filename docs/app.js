"use strict";

function parseAtsTarget(raw) {
  const val = String(raw || "").trim();
  if (!val) return { ats: null, slug: null };
  if (!val.includes("://") && !val.includes(".")) {
    return { ats: null, slug: val.toLowerCase() };
  }
  const cand = val.includes("://") ? val : `https://${val}`;
  let u;
  try {
    u = new URL(cand);
  } catch {
    return { ats: null, slug: val.toLowerCase() };
  }
  const host = u.hostname.toLowerCase();
  const parts = u.pathname.split("/").filter(Boolean);
  if ((host === "boards.greenhouse.io" || host === "job-boards.greenhouse.io") && parts[0]) {
    return { ats: "greenhouse", slug: parts[0] };
  }
  if ((host === "jobs.ashbyhq.com" || host === "ashbyhq.com") && parts[0]) {
    return { ats: "ashby", slug: parts[0] };
  }
  if ((host === "jobs.lever.co" || host === "jobs.eu.lever.co") && parts[0]) {
    return { ats: "lever", slug: parts[0] };
  }
  const cleaned = host.replace(/^(www|careers|jobs|apply|board)\./, "").split(".")[0];
  return { ats: null, slug: cleaned || null };
}

function csvEscape(v) {
  const s = String(v == null ? "" : v);
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

function toCsv(rows) {
  const cols = [
    "jobKey",
    "ats",
    "companySlug",
    "title",
    "department",
    "location",
    "isRemote",
    "compensationText",
    "publishedAt",
    "jobUrl",
  ];
  const header = cols.join(",");
  const lines = rows.map((r) => cols.map((c) => csvEscape(r[c])).join(","));
  return [header, ...lines].join("\r\n");
}

if (typeof document !== "undefined") {
  let allJobs = [];
  const $ = (id) => document.getElementById(id);

  function downloadFile(name, mime, text) {
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function filteredJobs() {
    const q = ($("filter-q").value || "").trim().toLowerCase();
    const rem = $("remote-only").checked;
    return allJobs.filter((j) => {
      if (rem && !j.isRemote) return false;
      if (q) {
        const hay = `${j.title} ${j.department || ""} ${j.location || ""} ${j.compensationText || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderJobs() {
    const rows = filteredJobs();
    $("result-count").textContent = `Showing ${rows.length} of ${allJobs.length} live jobs`;
    const list = $("jobs-list");
    list.innerHTML = "";
    if (!rows.length) {
      list.innerHTML = '<div class="empty">No matching open roles.</div>';
      return;
    }
    const frag = document.createDocumentFragment();
    for (const j of rows) {
      const card = document.createElement("article");
      card.className = "card";
      const remoteBadge = j.isRemote ? '<span class="tag remote">Remote</span>' : "";
      const compBadge = j.compensationText ? `<span class="tag comp">${j.compensationText}</span>` : "";
      card.innerHTML = `
        <div class="card-head">
          <span class="badge">${j.ats.toUpperCase()} &middot; ${j.companySlug}</span>
          <span class="meta">${(j.publishedAt || "").slice(0, 10)}</span>
        </div>
        <h3><a target="_blank" rel="noopener"></a></h3>
        <div class="card-foot">
          <span class="meta"></span>
          <span class="tags">${remoteBadge} ${compBadge}</span>
        </div>
      `;
      const link = card.querySelector("h3 a");
      link.href = j.jobUrl || "#";
      link.textContent = j.title || "(Untitled)";
      card.querySelector(".card-foot .meta").textContent = [j.department, j.location].filter(Boolean).join(" · ") || "Unspecified location";
      frag.appendChild(card);
    }
    list.appendChild(frag);
  }

  async function fetchPlatform(ats, slug) {
    if (ats === "greenhouse") {
      const r = await fetch(`https://boards-api.greenhouse.io/v1/boards/${encodeURIComponent(slug)}/jobs`);
      if (!r.ok) return null;
      const d = await r.json();
      return (d.jobs || []).map((x) => {
        const loc = x.location && x.location.name ? x.location.name : "";
        return {
          jobKey: `greenhouse:${slug}:${x.id}`,
          ats: "greenhouse",
          companySlug: slug,
          title: x.title || "",
          department: (x.departments && x.departments[0] && x.departments[0].name) || "",
          location: loc,
          isRemote: loc.toLowerCase().includes("remote"),
          compensationText: "",
          publishedAt: x.first_published || x.updated_at || "",
          jobUrl: x.absolute_url || "",
        };
      });
    }
    if (ats === "ashby") {
      const r = await fetch(`https://api.ashbyhq.com/posting-api/job-board/${encodeURIComponent(slug)}?includeCompensation=true`);
      if (!r.ok) return null;
      const d = await r.json();
      return (d.jobs || [])
        .filter((x) => x.isListed !== false)
        .map((x) => ({
          jobKey: `ashby:${slug}:${x.id}`,
          ats: "ashby",
          companySlug: slug,
          title: x.title || "",
          department: x.department || x.team || "",
          location: x.location || "",
          isRemote: Boolean(x.isRemote || String(x.workplaceType || "").toLowerCase().includes("remote")),
          compensationText: (x.compensation && x.compensation.compensationTierSummary) || "",
          publishedAt: x.publishedAt || "",
          jobUrl: x.jobUrl || "",
        }));
    }
    if (ats === "lever") {
      const r = await fetch(`https://api.lever.co/v0/postings/${encodeURIComponent(slug)}?mode=json`);
      if (!r.ok) return null;
      const d = await r.json();
      if (!Array.isArray(d)) return null;
      return d.map((x) => {
        const c = x.categories || {};
        const sal = x.salaryRange || {};
        const comp = sal.min != null || sal.max != null ? `${sal.currency || ""} ${sal.min || ""}-${sal.max || ""}`.trim() : "";
        const loc = c.location || "";
        return {
          jobKey: `lever:${slug}:${x.id}`,
          ats: "lever",
          companySlug: slug,
          title: x.text || "",
          department: c.department || c.team || "",
          location: loc,
          isRemote: String(x.workplaceType || "").toLowerCase().includes("remote") || loc.toLowerCase().includes("remote"),
          compensationText: comp,
          publishedAt: x.createdAt ? new Date(x.createdAt).toISOString() : "",
          jobUrl: x.hostedUrl || "",
        };
      });
    }
    return null;
  }

  async function runFetch() {
    const raw = $("target-input").value.trim();
    const status = $("status");
    if (!raw) return;
    $("fetch-btn").disabled = true;
    status.textContent = "Querying ATS public JSON board...";
    try {
      const parsed = parseAtsTarget(raw);
      if (!parsed.slug) throw new Error("Provide a Greenhouse/Ashby/Lever URL or company slug.");
      let rows = null;
      if (parsed.ats) {
        rows = await fetchPlatform(parsed.ats, parsed.slug);
      } else {
        for (const candidate of ["ashby", "greenhouse", "lever"]) {
          rows = await fetchPlatform(candidate, parsed.slug);
          if (rows && rows.length) break;
        }
      }
      if (!rows || !rows.length) {
        throw new Error(`No public Greenhouse, Ashby, or Lever jobs found for "${parsed.slug}". Try our Apify Actor for 6-ATS discovery + Workable/SmartRecruiters/Recruitee.`);
      }
      allJobs = rows;
      status.textContent = `Loaded ${rows.length} live openings via direct ${rows[0].ats.toUpperCase()} JSON API.`;
      renderJobs();
    } catch (err) {
      status.textContent = `Error: ${err.message}`;
    } finally {
      $("fetch-btn").disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("fetch-btn").addEventListener("click", runFetch);
    $("filter-q").addEventListener("input", renderJobs);
    $("remote-only").addEventListener("change", renderJobs);
    document.querySelectorAll("[data-example]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("target-input").value = btn.getAttribute("data-example");
        runFetch();
      });
    });
    $("dl-csv").addEventListener("click", () => {
      const rows = filteredJobs();
      if (rows.length) downloadFile("ats-jobs.csv", "text/csv;charset=utf-8", toCsv(rows));
    });
    $("dl-json").addEventListener("click", () => {
      const rows = filteredJobs();
      if (rows.length) downloadFile("ats-jobs.json", "application/json;charset=utf-8", JSON.stringify(rows, null, 2));
    });
    runFetch();
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { parseAtsTarget, toCsv };
}
