/* PubVerify SPA — hash router + views over the /api backend. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const view = $("#view");

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => Number(n || 0).toLocaleString("en-US");
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `${res.status}`;
    try { msg = (await res.json()).detail || msg; } catch (e) { /* keep status */ }
    throw new Error(msg);
  }
  return res.json();
}

function toast(msg, ms = 3500) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, ms);
}

/* ---------- theme ---------- */
$("#theme-toggle").addEventListener("click", () => {
  const cur = document.documentElement.dataset.theme ||
    (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("theme", next);
});
if (localStorage.getItem("theme")) document.documentElement.dataset.theme = localStorage.getItem("theme");

/* ---------- modal ---------- */
const backdrop = $("#modal-backdrop");
function openModal(html) { $("#modal-body").innerHTML = html; backdrop.hidden = false; $("#modal-close").focus(); }
function closeModal() { backdrop.hidden = true; }
$("#modal-close").addEventListener("click", closeModal);
backdrop.addEventListener("click", (e) => { if (e.target === backdrop) closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

/* ---------- shared renderers ---------- */
const statusBadge = (s) => {
  if (s === "Verified") return `<span class="badge verified">✓ Verified</span>`;
  if (s === "Partially Verified") return `<span class="badge partial">◐ Partial</span>`;
  return `<span class="badge failed">✕ ${esc(s || "Not Verified")}</span>`;
};
const riskLabel = (r) => `<span class="risk ${esc(r)}">${esc(r || "—")}</span>`;
const meterCell = (score, risk) =>
  `<div class="meter-cell"><div class="meter"><div class="fill ${esc(risk)}" style="width:${Math.max(score, 2)}%"></div></div><b>${score}</b></div>`;

function hbars(pairs, { mono = false } = {}) {
  const max = Math.max(...pairs.map(([, v]) => v), 1);
  return pairs.map(([label, v]) =>
    `<div class="hbar-row"><span class="lbl ${mono ? "mono" : ""}" title="${esc(label)}">${esc(label)}</span>
     <div class="hbar-track"><div class="hbar" style="width:${(v / max) * 100}%"></div></div>
     <span class="val">${num(v)}</span></div>`).join("") || `<p class="empty">No data yet</p>`;
}

function stackbar(segs) {
  const total = segs.reduce((a, s) => a + s.value, 0) || 1;
  const bar = segs.filter((s) => s.value > 0).map((s) =>
    `<div class="seg ${s.cls}" style="flex:${s.value}" title="${esc(s.label)}: ${num(s.value)}"></div>`).join("");
  const legend = segs.map((s) =>
    `<span class="key"><span class="sw seg ${s.cls}"></span>${esc(s.label)}: <b>${num(s.value)}</b></span>`).join("");
  return `<div class="stackbar">${bar || ""}</div><div class="legend">${legend}</div>`;
}

function sspTable(ssps, cap = 10) {
  if (!ssps?.length) return `<p class="empty">No seller declarations found.</p>`;
  const rows = ssps.slice(0, cap).map((s) => {
    const cls = s.verification === "Verified" ? "s-ok" : s.verification === "Not Verified" ? "s-bad" : "s-na";
    const mark = s.verification === "Verified" ? "✓" : s.verification === "Not Verified" ? "✕" : "–";
    return `<tr><td class="mono">${esc(s.name)}</td><td class="mono">${esc(s.publisher_id)}</td>
      <td><span class="chip">${esc(s.relationship)}</span></td><td class="${cls}">${mark} ${esc(s.verification)}</td></tr>`;
  }).join("");
  const more = ssps.length > cap ? `<p class="empty" style="padding:8px 0 0">+ ${num(ssps.length - cap)} more entries in the JSON export</p>` : "";
  return `<div class="tbl-wrap"><table class="ssp-tbl"><tbody>${rows}</tbody></table></div>${more}`;
}

function reportDetail(r) {
  const sig = r.signals || {};
  const isApp = r.inventory_type !== "Website";
  const kv = [
    ["Identifier", r.identifier, true],
    ["Inventory type", r.inventory_type],
    ["Developer", r.developer],
    ["Developer domain", r.developer_domain, true],
    [isApp ? "app-ads.txt" : "ads.txt", r.ads_txt_url || "not found", true],
    ["Overall verification", r.ads_txt_status],
    ["IAB category", [r.primary_iab_category, ...(r.secondary_iab_categories || [])].filter(Boolean).join(" · ")],
    ["Classification confidence", r.classification_confidence],
    isApp ? ["Downloads", sig.downloads || ""] : ["HTTPS", sig.https ? "yes" : "no"],
    isApp ? ["Reviews", sig.review_count ? num(sig.review_count) : ""] : ["Domain registered", sig.domain_age || ""],
    isApp ? ["Rating", sig.ratings ? Number(sig.ratings).toFixed(1) + " ★" : ""] : ["Ad refs / slots on homepage", `${sig.ad_requests ?? 0} / ${sig.ad_slots ?? 0}`],
    ["Refresh detected", sig.refresh_detected ? "yes" : "no"],
  ].filter(([, v]) => v !== "" && v != null);

  return `<div class="detail-grid">
    <div>
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px">
        ${statusBadge(r.verification_status)} ${riskLabel(r.risk_level)}
        <span class="meter-cell" style="min-width:160px">${meterCell(r.trust_score ?? 0, r.risk_level)}</span>
      </div>
      <h3>Evidence</h3>
      <dl class="kv">${kv.map(([k, v, mono]) => `<dt>${esc(k)}</dt><dd class="${mono ? "mono" : ""}">${esc(v)}</dd>`).join("")}</dl>
      <h3>Anomalies</h3>
      ${r.anomalies?.length ? `<ul class="anoms">${r.anomalies.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : `<p class="ok-note">✓ none detected</p>`}
      <p class="rec">${esc(r.recommendation || "")}</p>
    </div>
    <div>
      <h3>SSP relationships (${num((r.ssps || []).length)})</h3>
      ${sspTable(r.ssps || [])}
    </div>
  </div>`;
}

const downloadBlob = (data, filename, type) => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], { type }));
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
};

/* =========================================================
   Views
   ========================================================= */

async function dashboard() {
  view.innerHTML = `<div class="page-head"><div><h1>Dashboard</h1>
    <p>Supply-path verification across web, Android and iOS inventory</p></div>
    <div style="display:flex;gap:8px"><button class="btn" id="upload-btn">⭱ Upload CSV</button>
    <input type="file" id="csv-input" accept=".csv" hidden></div></div>
    <div id="dash-body"><p class="empty">Loading…</p></div>`;

  const body = $("#dash-body");
  let stats, history;
  try {
    [stats, history] = await Promise.all([api("/api/stats"), api("/api/history?page_size=6")]);
  } catch (e) { body.innerHTML = `<p class="empty">Failed to load: ${esc(e.message)}</p>`; return; }

  const t = stats.by_type || {};
  body.innerHTML = `
    <div class="grid tiles">
      <div class="card tile"><div class="t-label">Total publishers</div><div class="t-value">${num(stats.total)}</div><div class="t-sub">${num(t.Website || 0)} web · ${num(t.Android || 0)} android · ${num(t.iOS || 0)} ios</div></div>
      <div class="card tile"><div class="t-label">Verified</div><div class="t-value good">${num(stats.verified)}</div><div class="t-sub">full sellers.json match</div></div>
      <div class="card tile"><div class="t-label">Partially verified</div><div class="t-value">${num(stats.partially_verified)}</div><div class="t-sub">some entries unmatched</div></div>
      <div class="card tile"><div class="t-label">Failed</div><div class="t-value bad">${num(stats.failed)}</div><div class="t-sub">not verified / missing file</div></div>
      <div class="card tile"><div class="t-label">Average trust score</div><div class="t-value">${stats.avg_trust}</div><div class="t-sub">${num(stats.high_risk)} high-risk publisher${stats.high_risk === 1 ? "" : "s"}</div></div>
    </div>

    <div class="grid section-gap" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
      <div class="card"><h2>Inventory distribution</h2>
        ${stackbar([
          { label: "Website", value: t.Website || 0, cls: "c-web" },
          { label: "Android", value: t.Android || 0, cls: "c-android" },
          { label: "iOS", value: t.iOS || 0, cls: "c-ios" },
        ])}</div>
      <div class="card"><h2>Top IAB categories</h2>${hbars(stats.top_iab || [])}</div>
      <div class="card"><h2>SSP distribution — most-declared exchanges</h2>${hbars(stats.top_ssps || [], { mono: true })}</div>
      <div class="card"><h2>Verification trend</h2>
        <div class="cols">${(stats.trend || []).map(([day, n]) => {
          const max = Math.max(...stats.trend.map(([, v]) => v), 1);
          return `<div class="col"><span class="cv">${num(n)}</span><div class="bar" style="height:${(n / max) * 78}px"></div><span class="cl">${esc(day.slice(5))}</span></div>`;
        }).join("") || `<p class="empty">No runs yet</p>`}</div></div>
    </div>

    <div class="card section-gap">
      <h2>Verify new publishers</h2>
      <div class="dropzone" id="dropzone">
        <b>Drop a CSV here</b> or click to browse
        <div class="hint">Columns: Domain, Android Bundle ID, iOS Bundle ID, App Name (optional)</div>
      </div>
      <div id="upload-status" class="section-gap" hidden></div>
    </div>

    <div class="card section-gap">
      <h2>Recent verification history</h2>
      ${historyTable(history.items)}
      <div class="pager"><a href="#/results" class="btn small secondary">View all results →</a></div>
    </div>`;

  wireHistoryRows(body);

  // upload wiring
  const input = $("#csv-input"), dz = $("#dropzone");
  $("#upload-btn").addEventListener("click", () => input.click());
  dz.addEventListener("click", () => input.click());
  ["dragover", "dragenter"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
  dz.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) uploadCsv(e.dataTransfer.files[0]); });
  input.addEventListener("change", () => { if (input.files[0]) uploadCsv(input.files[0]); });

  async function uploadCsv(file) {
    const box = $("#upload-status");
    box.hidden = false;
    box.innerHTML = `<span class="spin on-panel"></span> Verifying <b>${esc(file.name)}</b> — fetching stores, ads.txt and sellers.json files. Large files can take a few minutes…`;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const maxSsps = localStorage.getItem("max_ssps") || 10;
      const reports = await api(`/api/upload?max_ssps=${maxSsps}`, { method: "POST", body: fd });
      box.innerHTML = `✓ Verified ${reports.length} publisher${reports.length === 1 ? "" : "s"}. <a href="#/results">See results →</a>`;
      toast(`Verified ${reports.length} publishers`);
      route(); // refresh dashboard numbers
    } catch (e) {
      box.innerHTML = `✕ Upload failed: ${esc(e.message)}`;
    }
  }
}

function historyTable(items) {
  if (!items?.length) return `<p class="empty">No verifications yet — upload a CSV to get started.</p>`;
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr>
    <th>Publisher</th><th>Type</th><th>IAB category</th><th>Status</th><th>Trust</th><th>Risk</th><th>When</th>
  </tr></thead><tbody>
  ${items.map((it) => `<tr class="clickable" data-id="${it.id}">
    <td><div class="pub-name">${esc(it.publisher_name)}</div><div class="mono">${esc(it.identifier)}</div></td>
    <td><span class="chip type">${esc(it.inventory_type)}</span></td>
    <td>${esc(it.primary_iab_category || "—")}</td>
    <td>${statusBadge(it.verification_status)}</td>
    <td>${meterCell(it.trust_score ?? 0, it.risk_level)}</td>
    <td>${riskLabel(it.risk_level)}</td>
    <td class="num" style="color:var(--ink-3)">${fmtDate(it.created_at)}</td>
  </tr>`).join("")}</tbody></table></div>`;
}

function wireHistoryRows(root) {
  root.querySelectorAll("tr.clickable").forEach((tr) => {
    tr.addEventListener("click", async () => {
      try {
        const item = await api(`/api/report/${tr.dataset.id}`);
        openModal(`<h2 style="margin:0 0 4px;font-size:17px">${esc(item.publisher_name)}</h2>
          <p style="margin:0 0 16px;color:var(--ink-3);font-size:12px">Verified ${fmtDate(item.created_at)}</p>
          ${reportDetail(item.report)}`);
      } catch (e) { toast("Could not load report: " + e.message); }
    });
  });
}

/* ---------- results ---------- */
const resultsState = { q: "", inventory: "", risk: "", status: "", sort: "created_at", order: "desc", page: 1 };

async function results() {
  const s = resultsState;
  view.innerHTML = `<div class="page-head"><div><h1>Verification Results</h1>
    <p>Every verified publisher, filterable and exportable</p></div>
    <div style="display:flex;gap:8px">
      <button class="btn small secondary" data-export="csv">CSV</button>
      <button class="btn small secondary" data-export="json">JSON</button>
      <button class="btn small secondary" data-export="xlsx">Excel</button>
      <button class="btn small secondary" id="print-btn">PDF / Print</button>
    </div></div>
    <div class="toolbar">
      <input type="search" id="r-q" placeholder="Search publisher, domain, bundle…" value="${esc(s.q)}">
      <select id="r-type"><option value="">All types</option><option>Website</option><option>Android</option><option>iOS</option></select>
      <select id="r-risk"><option value="">All risk levels</option><option>Low</option><option>Medium</option><option>High</option></select>
      <select id="r-status"><option value="">All statuses</option><option>Verified</option><option>Partially Verified</option><option>Not Verified</option></select>
    </div>
    <div class="card" id="r-table"><p class="empty">Loading…</p></div>`;

  $("#r-type").value = s.inventory; $("#r-risk").value = s.risk; $("#r-status").value = s.status;
  view.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", () => { location.href = `/api/export/${b.dataset.export}`; }));
  $("#print-btn").addEventListener("click", () => window.print());

  let debounce;
  $("#r-q").addEventListener("input", (e) => { clearTimeout(debounce); debounce = setTimeout(() => { s.q = e.target.value; s.page = 1; load(); }, 300); });
  [["r-type", "inventory"], ["r-risk", "risk"], ["r-status", "status"]].forEach(([id, key]) =>
    $("#" + id).addEventListener("change", (e) => { s[key] = e.target.value; s.page = 1; load(); }));

  async function load() {
    const qs = new URLSearchParams({ q: s.q, inventory: s.inventory, risk: s.risk, status: s.status, sort: s.sort, order: s.order, page: s.page, page_size: 12 });
    let data;
    try { data = await api("/api/history?" + qs); } catch (e) { $("#r-table").innerHTML = `<p class="empty">${esc(e.message)}</p>`; return; }
    const pages = Math.max(Math.ceil(data.total / data.page_size), 1);
    const arrow = (col) => (s.sort === col ? (s.order === "asc" ? " ↑" : " ↓") : "");
    const sortBtn = (col, label) => `<button data-sort="${col}">${label}${arrow(col)}</button>`;

    $("#r-table").innerHTML = `<div class="tbl-wrap"><table class="tbl"><thead><tr>
      <th>${sortBtn("publisher_name", "Publisher")}</th>
      <th>${sortBtn("inventory_type", "Type")}</th>
      <th>IAB category</th>
      <th>${sortBtn("verification_status", "Status")}</th>
      <th>${sortBtn("trust_score", "Trust")}</th>
      <th>${sortBtn("risk_level", "Risk")}</th>
      <th>${sortBtn("created_at", "When")}</th></tr></thead>
      <tbody>${data.items.map((it) => `<tr class="clickable" data-id="${it.id}">
        <td><div class="pub-name">${esc(it.publisher_name)}</div><div class="mono">${esc(it.identifier)}</div></td>
        <td><span class="chip type">${esc(it.inventory_type)}</span></td>
        <td>${esc(it.primary_iab_category || "—")}</td>
        <td>${statusBadge(it.verification_status)}</td>
        <td>${meterCell(it.trust_score ?? 0, it.risk_level)}</td>
        <td>${riskLabel(it.risk_level)}</td>
        <td class="num" style="color:var(--ink-3)">${fmtDate(it.created_at)}</td></tr>`).join("") ||
        `<tr><td colspan="7"><p class="empty">Nothing matches these filters.</p></td></tr>`}</tbody></table></div>
      <div class="pager">
        <span>${num(data.total)} result${data.total === 1 ? "" : "s"}</span>
        <button class="btn small ghost" id="pg-prev" ${s.page <= 1 ? "disabled" : ""}>← Prev</button>
        <span>Page ${s.page} / ${pages}</span>
        <button class="btn small ghost" id="pg-next" ${s.page >= pages ? "disabled" : ""}>Next →</button>
      </div>`;

    wireHistoryRows($("#r-table"));
    $("#r-table").querySelectorAll("[data-sort]").forEach((b) => b.addEventListener("click", () => {
      const col = b.dataset.sort;
      if (s.sort === col) s.order = s.order === "asc" ? "desc" : "asc";
      else { s.sort = col; s.order = col === "created_at" ? "desc" : "asc"; }
      load();
    }));
    $("#pg-prev").addEventListener("click", () => { s.page--; load(); });
    $("#pg-next").addEventListener("click", () => { s.page++; load(); });
  }
  load();
}

/* ---------- domain verification ---------- */
async function domain() {
  view.innerHTML = `<div class="page-head"><div><h1>Domain Verification</h1>
    <p>Verify a website's ads.txt against every declared SSP's sellers.json</p></div></div>
    <div class="card"><form id="dv-form" class="toolbar" style="margin:0">
      <input type="search" id="dv-input" placeholder="example.com" style="flex:1;max-width:420px" required>
      <button class="btn" id="dv-go">Verify domain</button>
    </form></div>
    <div id="dv-result" class="section-gap"></div>`;

  $("#dv-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const domainStr = $("#dv-input").value.trim();
    if (!domainStr) return;
    const btn = $("#dv-go");
    btn.disabled = true;
    btn.innerHTML = `<span class="spin"></span> Verifying…`;
    $("#dv-result").innerHTML = `<div class="card"><p class="empty">Fetching homepage, ads.txt and sellers.json files — big ads.txt files take a minute or two…</p></div>`;
    try {
      const maxSsps = localStorage.getItem("max_ssps") || 10;
      const r = await api(`/api/verify/one?identifier=${encodeURIComponent(domainStr)}&max_ssps=${maxSsps}`);
      $("#dv-result").innerHTML = `<div class="card">
        <div class="page-head" style="margin-bottom:10px"><div>
          <h1 style="font-size:17px">${esc(r.publisher_name)}</h1>
          <p class="mono" style="font-family:var(--mono)">${esc(r.identifier)} · ${esc(r.ads_txt_url || "no ads.txt found")}</p>
        </div></div>
        ${reportDetail(r)}</div>`;
      toast("Verification saved to history");
    } catch (err) {
      $("#dv-result").innerHTML = `<div class="card"><p class="empty">✕ ${esc(err.message)}</p></div>`;
    } finally {
      btn.disabled = false;
      btn.textContent = "Verify domain";
    }
  });
}

/* ---------- app intelligence ---------- */
async function apps() {
  view.innerHTML = `<div class="page-head"><div><h1>App Intelligence</h1>
    <p>Look up Android and iOS apps by bundle ID, App Store ID, or name</p></div></div>
    <div class="card"><form id="ai-form" class="toolbar" style="margin:0">
      <input type="search" id="ai-input" placeholder="com.spotify.music · id284882215 · “calm”" style="flex:1;max-width:460px" required>
      <button class="btn" id="ai-go">Search</button>
    </form></div>
    <div id="ai-result" class="section-gap"></div>`;

  $("#ai-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = $("#ai-input").value.trim();
    if (!q) return;
    const btn = $("#ai-go");
    btn.disabled = true;
    btn.innerHTML = `<span class="spin"></span>`;
    $("#ai-result").innerHTML = `<div class="card"><p class="empty">Searching stores…</p></div>`;
    try {
      const apps = await api(`/api/apps/search?query=${encodeURIComponent(q)}`);
      renderApps(apps);
    } catch (err) {
      $("#ai-result").innerHTML = `<div class="card"><p class="empty">✕ ${esc(err.message)}</p></div>`;
    } finally {
      btn.disabled = false;
      btn.textContent = "Search";
    }
  });

  function renderApps(list) {
    if (!list.length) { $("#ai-result").innerHTML = `<div class="card"><p class="empty">No apps found. Try an exact bundle ID (Android) or an app name (iOS catalog).</p></div>`; return; }
    window._apps = list;
    $("#ai-result").innerHTML = `<div class="card"><div class="tbl-wrap"><table class="tbl"><thead><tr>
      <th></th><th>App</th><th>Platform</th><th>Category</th><th>Developer</th><th>Rating</th><th>Reviews</th><th>Downloads</th><th>Updated</th><th></th>
    </tr></thead><tbody>
    ${list.map((a, i) => {
      const noMeta = !!a.error;
      return `<tr>
        <td>${a.icon ? `<img class="app-icon" src="${esc(a.icon)}" alt="">` : `<div class="app-icon ph">▣</div>`}</td>
        <td><div class="pub-name">${esc(a.title || a.bundle_id || "—")}</div><div class="mono">${esc(a.bundle_id || "")}</div></td>
        <td><span class="chip type">${esc(a.platform || "—")}</span></td>
        <td>${esc(a.category || "—")}</td>
        <td>${esc(a.developer || "—")}${a.developer_website ? `<div class="mono">${esc(a.developer_domain || a.developer_website)}</div>` : ""}${a.developer_email ? `<div class="mono">${esc(a.developer_email)}</div>` : ""}</td>
        <td class="num">${a.rating ? Number(a.rating).toFixed(1) + " ★" : "—"}</td>
        <td class="num">${a.review_count ? num(a.review_count) : "—"}</td>
        <td class="num">${esc(a.downloads || (a.platform === "iOS" ? "n/a" : "—"))}</td>
        <td class="num">${esc(a.last_updated || "—")}</td>
        <td style="white-space:nowrap">
          <button class="btn small secondary" data-view="${i}">View</button>
          <button class="btn small ghost" data-dl="${i}" ${noMeta ? "disabled title='Metadata unavailable'" : ""}>Download</button>
        </td></tr>`;
    }).join("")}</tbody></table></div></div>`;

    $("#ai-result").querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
      const a = window._apps[+b.dataset.view];
      const kv = [
        ["Bundle ID", a.bundle_id, true], ["Platform", a.platform], ["Category", a.category],
        ["Developer", a.developer], ["Developer website", a.developer_website, true],
        ["Developer email", a.developer_email, true],
        ["Rating", a.rating ? Number(a.rating).toFixed(2) : ""], ["Reviews", a.review_count ? num(a.review_count) : ""],
        ["Downloads", a.downloads], ["Released", (a.release_date || "").slice(0, 10)], ["Last updated", a.last_updated],
        ["Store URL", a.store_url, true],
      ].filter(([, v]) => v);
      openModal(`<div style="display:flex;gap:14px;align-items:center;margin-bottom:14px">
          ${a.icon ? `<img class="app-icon" style="width:56px;height:56px" src="${esc(a.icon)}" alt="">` : ""}
          <div><h2 style="margin:0;font-size:17px">${esc(a.title || a.bundle_id)}</h2>
          <span class="chip type">${esc(a.platform)}</span></div></div>
        <dl class="kv">${kv.map(([k, v, mono]) => `<dt>${esc(k)}</dt><dd class="${mono ? "mono" : ""}">${esc(v)}</dd>`).join("")}</dl>
        ${a.description ? `<h3 style="margin:16px 0 6px;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-3)">Description</h3><p style="font-size:13px;color:var(--ink-2);max-height:180px;overflow-y:auto">${esc(a.description)}</p>` : ""}
        <div class="section-gap"><button class="btn small" id="modal-verify">Run full verification →</button></div>`);
      $("#modal-verify").addEventListener("click", () => {
        closeModal();
        location.hash = "#/domain";
        setTimeout(() => { $("#dv-input").value = a.bundle_id; $("#dv-form").requestSubmit(); }, 60);
      });
    }));
    $("#ai-result").querySelectorAll("[data-dl]").forEach((b) => b.addEventListener("click", () => {
      const a = window._apps[+b.dataset.dl];
      downloadBlob(JSON.stringify(a, null, 2), `${(a.bundle_id || "app").replace(/[^\w.-]/g, "_")}.json`, "application/json");
    }));
  }
}

/* ---------- settings ---------- */
async function settings() {
  let stats;
  try { stats = await api("/api/stats"); } catch (e) { stats = { ai_mode: "unknown" }; }
  const maxSsps = localStorage.getItem("max_ssps") || 10;
  view.innerHTML = `<div class="page-head"><div><h1>Settings</h1><p>Prototype configuration and roadmap</p></div></div>
    <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
      <div class="card"><h2>AI engine</h2>
        <p style="font-size:13px;color:var(--ink-2)">Classification &amp; risk analysis mode:
        <b style="color:${stats.ai_mode === "claude" ? "var(--accent-strong)" : "var(--warn-ink)"}">${stats.ai_mode === "claude" ? "Claude API (claude-opus-4-8)" : "Heuristic fallback"}</b></p>
        <p style="font-size:12.5px;color:var(--ink-3)">Set <code style="font-family:var(--mono)">ANTHROPIC_API_KEY</code> in the server environment and restart to enable AI classification (IAB v3.0) and AI risk reasoning with structured outputs.</p>
        <p style="font-size:13px;color:var(--ink-2);margin-bottom:0">Scraping engine:
        <b style="color:${stats.scraper === "scrapy" ? "var(--accent-strong)" : "var(--warn-ink)"}">${stats.scraper === "scrapy" ? "Scrapy crawler" : "requests fallback"}</b></p></div>
      <div class="card"><h2>Verification depth</h2>
        <label style="font-size:13px;color:var(--ink-2)">Max SSP sellers.json files fetched per publisher
        <input type="number" id="set-maxssps" min="1" max="100" value="${esc(maxSsps)}"
          style="display:block;margin-top:6px;background:var(--page);border:1px solid var(--hairline);color:var(--ink);border-radius:8px;padding:7px 10px;width:110px"></label>
        <p style="font-size:12px;color:var(--ink-3);margin-bottom:0">Higher = fuller coverage, slower runs. Entries beyond the cap report “Unable to Verify”.</p></div>
      <div class="card"><h2>Production roadmap</h2>
        <ul style="margin:0;padding-left:18px;font-size:13px;color:var(--ink-2);line-height:1.8">
          <li>PostgreSQL (prototype uses SQLite)</li>
          <li>Playwright ad-request observation (prototype uses static homepage scan)</li>
          <li>Clerk/Auth0 authentication &amp; multi-tenant workspaces</li>
          <li>S3 report storage · Docker &amp; AWS deployment</li>
          <li>Job queue for large CSV batches with progress streaming</li>
        </ul></div>
    </div>`;
  $("#set-maxssps").addEventListener("change", (e) => {
    localStorage.setItem("max_ssps", e.target.value);
    toast("Saved — applies to new verifications");
  });
}

/* ---------- router ---------- */
const routes = { dashboard, results, domain, apps, settings };

function route() {
  const name = (location.hash.replace("#/", "") || "dashboard").split("?")[0];
  const fn = routes[name] || dashboard;
  document.querySelectorAll(".sidebar nav a").forEach((a) =>
    a.classList.toggle("active", a.dataset.route === (routes[name] ? name : "dashboard")));
  fn();
  view.focus({ preventScroll: true });
}
window.addEventListener("hashchange", route);

/* global search → results page */
$("#global-search").addEventListener("submit", (e) => {
  e.preventDefault();
  resultsState.q = $("#global-search-input").value.trim();
  resultsState.page = 1;
  if (location.hash === "#/results") route(); else location.hash = "#/results";
});

/* AI badge */
api("/api/stats").then((s) => {
  const b = $("#ai-badge");
  b.textContent = s.ai_mode === "claude" ? "AI: claude-opus-4-8" : "AI: heuristic mode";
  b.classList.toggle("claude", s.ai_mode === "claude");
}).catch(() => { $("#ai-badge").textContent = "API offline"; });

route();
