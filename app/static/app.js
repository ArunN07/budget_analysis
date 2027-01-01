/* BudgetPulse Analytics — Interactive D3.js v7 Dashboard */

const state = {
  activeTab: "overview",
  year: "ALL",
  month: "ALL",
  account: "ALL",
  excludeTransfers: true,
  excludeLoans: true,
  drillViz: "donut",
  drillIncViz: "donut",
  drillFlow: "expense",
  drillData: null,
  drillNode: null,
  drillIncData: null,
  drillIncNode: null,
  drawerFilter: {},
  fcHorizon: 12,
  fcExpDelta: 0,
  fcIncDelta: 0,
  fcRobust: true,
  isPrintMode: false,
  theme: "dark",
  monthsByYear: {},
  dataVersion: null,
  defaultPeriod: null,
  pagesOff: [],
  canExportPdf: true,
  exportTableRows: 20,
  chartScale: 1,
  partialMonth: null,
  currency: { code: "INR", symbol: "₹", locale: "en-IN", compactStyle: "indian" },
};

const ICON_SUN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`;
const ICON_MOON = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;

function applyTheme(theme, { persist = true, rerender = false } = {}) {
  const next = theme === "light" ? "light" : "dark";
  state.theme = next;
  document.documentElement.dataset.theme = next;
  if (persist) {
    try { localStorage.setItem("bp_theme", next); } catch (_) {}
  }
  const btn = document.getElementById("btn-theme");
  const iconEl = document.getElementById("theme-icon");
  const labelEl = document.getElementById("theme-label");
  if (iconEl) iconEl.innerHTML = next === "dark" ? ICON_SUN : ICON_MOON;
  if (labelEl) labelEl.textContent = next === "dark" ? "Light" : "Dark";
  if (btn) {
    const tip = next === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme";
    btn.title = tip;
    btn.setAttribute("aria-label", tip);
  }
  if (rerender) redrawCharts();
}

const fmtINR = (v) => {
  const num = Number(v || 0);
  const sign = num < 0 ? "-" : "";
  const cur = state.currency || { symbol: "₹", locale: "en-IN" };
  return `${sign}${cur.symbol}${Math.abs(num).toLocaleString(cur.locale, { maximumFractionDigits: 0 })}`;
};

const fmtCompact = (v) => {
  const num = Number(v || 0);
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";
  const cur = state.currency || { symbol: "₹", compactStyle: "indian" };
  if (cur.compactStyle === "indian") {
    if (abs >= 1e7) return `${sign}${cur.symbol}${(abs / 1e7).toFixed(2)}Cr`;
    if (abs >= 1e5) return `${sign}${cur.symbol}${(abs / 1e5).toFixed(1)}L`;
    if (abs >= 1e3) return `${sign}${cur.symbol}${(abs / 1e3).toFixed(1)}k`;
    return `${sign}${cur.symbol}${abs.toFixed(0)}`;
  }
  if (abs >= 1e9) return `${sign}${cur.symbol}${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}${cur.symbol}${(abs / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${sign}${cur.symbol}${(abs / 1e3).toFixed(1)}k`;
  return `${sign}${cur.symbol}${abs.toFixed(0)}`;
};

const fmtRate = (pct) => (Math.abs(pct) > 999 ? `${pct < 0 ? "below −" : "above "}999%` : `${pct}%`);

function applyMetaState(meta) {
  state.monthsByYear = meta.months_by_year || {};
  state.partialMonth = meta.partial_month || null;
  state.canExportPdf = meta.can_export_pdf !== false;
  state.exportTableRows = Math.max(1, Math.round(Number(meta.export_table_rows) || 20));
  document.getElementById("btn-sign-out").hidden = !meta.login;
  state.currency = {
    code: meta.currency || "INR",
    symbol: meta.currency_symbol || "₹",
    locale: meta.locale || "en-IN",
    compactStyle: meta.compact_style || "indian",
  };
  state.dataVersion = meta.data_version || null;
  state.pagesOff = meta.pages_off || [];
  state.labels = meta.labels || {};
  document.querySelectorAll(".sidebar .tab[data-tab]").forEach((t) => { t.hidden = state.pagesOff.includes(t.dataset.tab); });
  ["btn-sync", "btn-full-sync"].forEach((id) => { document.getElementById(id).hidden = !meta.source?.can_sync; });
  document.getElementById("meta-badge").textContent =
    `${meta.source?.label ? `${meta.source.label} · ` : ""}${(meta.total_transactions || 0).toLocaleString()} txns · ${meta.min_date || "-"} → ${meta.max_date || "-"}`;
}

/** How a family member is shown: by relation, or by name if the user wants names. */
const memberLabel = (name) => state.labels?.[name] || name;

function selectDefaultPeriod(meta) {
  // Open on the latest complete month: an in-progress month usually has no salary yet.
  state.year = meta.default_year ? String(meta.default_year) : "ALL";
  state.month = meta.default_month ? String(meta.default_month) : "ALL";
  state.defaultPeriod = `${state.year}|${state.month}`;
}

function renderFilterOptions(meta) {
  const years = meta.years || [];
  const accounts = meta.accounts || [];
  if (state.year !== "ALL" && !years.includes(Number(state.year))) state.year = "ALL";
  if (state.account !== "ALL" && !accounts.includes(state.account)) state.account = "ALL";
  const yearSel = document.getElementById("filter-year");
  yearSel.innerHTML = `<option value="ALL">All Years</option>` +
    [...years].reverse().map((y) => `<option value="${y}">${y}</option>`).join("");
  yearSel.value = state.year;
  syncMonthOptions();
  const accSel = document.getElementById("filter-account");
  accSel.innerHTML = `<option value="ALL">All Accounts (${accounts.length})</option>` +
    accounts.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("");
  accSel.value = state.account;
}

const tooltip = d3.select("#tooltip");
function showTip(evt, html) {
  tooltip.html(html).style("opacity", 1);
  const w = tooltip.node().offsetWidth;
  const h = tooltip.node().offsetHeight;
  let x = evt.clientX + 14;
  let y = evt.clientY - 12;
  if (x + w > window.innerWidth - 12) x = evt.clientX - w - 14;
  if (y + h > window.innerHeight - 12) y = window.innerHeight - h - 12;
  tooltip.style("left", `${x}px`).style("top", `${y}px`);
}
function hideTip() {
  tooltip.style("opacity", 0);
}

function queryParams(extra = {}) {
  const p = new URLSearchParams({
    year: state.year,
    month: state.month,
    account: state.account,
    exclude_transfers: String(state.excludeTransfers),
    exclude_loans: String(state.excludeLoans),
    ...extra,
  });
  return p.toString();
}

/** Best human-readable message from a failed API response. */
async function readError(res) {
  const body = await res.text();
  try {
    const detail = JSON.parse(body).detail;
    if (typeof detail === "string") return detail;
  } catch (_) {}
  return body || `HTTP ${res.status}`;
}

// Every dashboard render owns one controller. Starting a new render aborts the previous one, so a slow
// response for old filters can never overwrite the current view.
let renderController = new AbortController();

const printResponses = new Map(); // Exports render each tab several times; the data is the same every time.

async function apiGet(path, { signal = renderController.signal } = {}) {
  if (state.isPrintMode) {
    if (!printResponses.has(path)) {
      printResponses.set(path, fetch(path).then(async (res) => {
        if (!res.ok) throw new Error(await readError(res));
        return res.text();
      }));
    }
    return JSON.parse(await printResponses.get(path));
  }
  const res = await fetch(path, { signal });
  if (!res.ok) throw new Error(await readError(res));
  const data = await res.json();
  signal?.throwIfAborted();
  return data;
}

/** Run a render; returns true only if it finished and is still the current one. */
async function guardedRender(renderFn) {
  renderController.abort();
  const mine = new AbortController();
  renderController = mine;
  try {
    await renderFn();
    if (mine.signal.aborted) return false;
    setLoadError(null);
    return true;
  } catch (err) {
    if (mine.signal.aborted) return false;
    console.error(err);
    setLoadError(err);
    return false;
  }
}

function setLoadError(err) {
  const box = document.getElementById("load-error");
  document.querySelectorAll(".tab-panel.load-failed").forEach((el) => el.classList.remove("load-failed"));
  if (!box) return;
  box.hidden = !err;
  if (!err) return;
  document.getElementById("load-error-text").textContent =
    `Couldn't load data for these filters: ${err.message || err}. The greyed-out figures below are from the previous selection.`;
  document.getElementById(`tab-${state.activeTab}`)?.classList.add("load-failed");
}

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Exports draw every chart at several heights and keep the one that fills the sheet (see print_layout.js). */
const chartH = (px) => Math.round(px * state.chartScale);

/** Round marks (1, 3, 10, 30…) for a log axis; D3's own set collides once labels carry a currency symbol. */
const logTicks = (x) => {
  const [lo, hi] = x.domain();
  return d3.range(Math.floor(Math.log10(lo)), Math.ceil(Math.log10(hi)) + 1).flatMap((e) => [10 ** e, 3 * 10 ** e]).filter((v) => v >= lo && v <= hi);
};

/** Label heights nudged apart so that close values stay readable. */
function spreadLabels(values, gap, max) {
  const order = d3.range(values.length).sort((a, b) => values[a] - values[b]), out = [...values];
  order.forEach((i, k) => { if (k) out[i] = Math.max(out[i], out[order[k - 1]] + gap); });
  for (let k = order.length - 1, limit = max; k >= 0; k--, limit -= gap) out[order[k]] = Math.min(out[order[k]], limit);
  return out;
}

const isPartialMonth = (year, month) =>
  Boolean(state.partialMonth) && state.partialMonth === `${year}-${String(month).padStart(2, "0")}`;

function syncMonthOptions() {
  const monthSel = document.getElementById("filter-month");
  const avail = state.year === "ALL"
    ? [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    : (state.monthsByYear[state.year] || []);
  monthSel.innerHTML = `<option value="ALL">All Months</option>` +
    avail.map((m) => `<option value="${m}">${MONTH_NAMES[m]}${isPartialMonth(state.year, m) ? " (in progress)" : ""}</option>`).join("");
  if (state.month !== "ALL" && !avail.includes(Number(state.month))) {
    state.month = "ALL";
  }
  monthSel.value = state.month;
}

/** Under the name of a person whose debts count only from a date that the user set. */
const countedHint = (p) => (p.counted ? `<br/><span class="card-hint">${escapeHtml(p.counted)}</span>` : "");

// Spread into openDrawer() filters for panels built on full history, so the top-bar period does not hide rows.
const ALL_TIME = { year: "ALL", month: "ALL" };

async function openDrawer(filter = {}, title = "Transactions") {
  state.drawerFilter = { ...filter };
  document.getElementById("drawer-title").textContent = title;
  document.getElementById("drawer-search").value = filter.search || "";
  const effective = { ...filter };
  const isAllTime = effective.year === "ALL" && effective.month === "ALL";
  if (!effective.ym && !effective.date && !isAllTime) {
    if (state.year !== "ALL" && !filter.year) effective.year = state.year;
    if (state.month !== "ALL" && !filter.month) effective.month = MONTH_NAMES[Number(state.month)] || state.month;
  }
  const pills = Object.entries(effective)
    .filter(([, v]) => v && v !== "ALL")
    .map(([k, v]) => `<span class="pill">${escapeHtml(k)}: ${escapeHtml(v)}</span>`)
    .join("");
  document.getElementById("drawer-pills").innerHTML = (isAllTime ? '<span class="pill">All time</span>' : "") + pills || '<span class="pill">All Filtered</span>';
  document.getElementById("drawer").classList.add("open");
  document.getElementById("drawer-backdrop").classList.add("open");
  await loadDrawerTransactions();
}

function closeDrawer() {
  document.getElementById("drawer").classList.remove("open");
  document.getElementById("drawer-backdrop").classList.remove("open");
}

const DRAWER_PAGE_SIZE = 300;
let drawerController = new AbortController();

async function loadDrawerTransactions({ append = false } = {}) {
  drawerController.abort();
  const mine = new AbortController();
  drawerController = mine;
  const tbody = document.querySelector("#table-drawer tbody");
  const summary = document.getElementById("drawer-summary");
  const moreBtn = document.getElementById("drawer-more");
  const offset = append ? tbody.querySelectorAll("tr").length : 0;
  const q = document.getElementById("drawer-search").value.trim();
  const extra = { ...state.drawerFilter, limit: String(DRAWER_PAGE_SIZE), offset: String(offset) };
  if (q) extra.search = q;
  if (extra.ym || extra.date) { extra.year = "ALL"; extra.month = "ALL"; }
  moreBtn.disabled = true;
  try {
    const data = await apiGet(`/api/transactions?${queryParams(extra)}`, { signal: mine.signal });
    const rowsHtml = data.items
      .map(
        (t) => `
    <tr>
      <td>${escapeHtml(t.date)}</td>
      <td>${escapeHtml(t.account)}</td>
      <td>${escapeHtml(t.category)}</td>
      <td><strong>${escapeHtml(t.description)}</strong><br/><span style="color:#8fa1c2;font-size:11px">${escapeHtml(t.payee)}${t.note ? " · " + escapeHtml(t.note) : ""}</span>${t.returned > 0 ? `<br/><span class="pill pill-on">${fmtINR(t.returned)} came back</span>` : t.kind === "refund" ? '<br/><span class="pill pill-on">Money back, taken off an earlier payment</span>' : ""}${t.financed > 0 ? `<br/><span class="pill pill-on">${fmtINR(t.financed)} ${t.amount < 0 ? "paid by a bank loan, so not your spending" : "used for the purchase"}</span>` : ""}</td>
      <td class="num ${t.amount >= 0 ? "pos" : "neg"}">${fmtINR(t.amount)}</td>
    </tr>`
      )
      .join("");
    if (append) tbody.insertAdjacentHTML("beforeend", rowsHtml);
    else tbody.innerHTML = rowsHtml;
    const shown = offset + data.items.length;
    summary.textContent = `${data.total.toLocaleString()} txns | ` + (extra.flow === "expense" ? `Cost ${fmtINR(data.cost)}${data.returned > 0 ? ` after ${fmtINR(data.returned)} came back` : ""}${data.financed > 0 ? `, without ${fmtINR(data.financed)} that a loan paid` : ""}` : `Net ${fmtINR(data.sum)}`) + (data.left_out ? ` | ${data.left_out.toLocaleString()} left out by your filters` : "");
    moreBtn.hidden = shown >= data.total;
    moreBtn.textContent = `Load more (${shown.toLocaleString()} of ${data.total.toLocaleString()} shown)`;
  } catch (err) {
    if (mine.signal.aborted) return;
    if (!append) tbody.innerHTML = "";
    summary.textContent = `Couldn't load transactions: ${err.message}`;
  } finally {
    if (!mine.signal.aborted) moreBtn.disabled = false;
  }
}

async function init() {
  const urlP = new URLSearchParams(window.location.search);
  const isPrintMode = urlP.get("print_mode") === "1";
  state.isPrintMode = isPrintMode;
  const initialTheme = urlP.get("theme") || (() => {
    try { return localStorage.getItem("bp_theme"); } catch (_) { return null; }
  })() || "dark";
  applyTheme(initialTheme, { persist: !isPrintMode, rerender: false });
  if (isPrintMode) {
    document.body.classList.remove("sidebar-open");
    if (urlP.get("year")) state.year = urlP.get("year");
    if (urlP.get("month")) state.month = urlP.get("month");
    if (urlP.get("account")) state.account = urlP.get("account");
    if (urlP.get("exclude_transfers")) state.excludeTransfers = urlP.get("exclude_transfers") === "true";
    if (urlP.get("exclude_loans")) state.excludeLoans = urlP.get("exclude_loans") === "true";
    if (urlP.get("drill_viz")) state.drillViz = urlP.get("drill_viz");
    if (urlP.get("drill_inc_viz")) state.drillIncViz = urlP.get("drill_inc_viz");
    if (urlP.get("drill_flow")) state.drillFlow = urlP.get("drill_flow");
    if (urlP.get("horizon")) state.fcHorizon = Number(urlP.get("horizon"));
    if (urlP.get("expense_delta_pct")) state.fcExpDelta = Number(urlP.get("expense_delta_pct"));
    if (urlP.get("income_delta_pct")) state.fcIncDelta = Number(urlP.get("income_delta_pct"));
    if (urlP.get("robust_outliers")) state.fcRobust = urlP.get("robust_outliers") === "true";
  }

  const meta = await apiGet("/api/meta", { signal: null });
  applyMetaState(meta);
  if (!isPrintMode) selectDefaultPeriod(meta);
  renderFilterOptions(meta);
  const yearSel = document.getElementById("filter-year");
  const accSel = document.getElementById("filter-account");
  yearSel.addEventListener("change", () => {
    state.year = yearSel.value;
    syncMonthOptions();
    redrawCharts();
  });
  const monthSel = document.getElementById("filter-month");
  monthSel.addEventListener("change", () => {
    state.month = monthSel.value;
    redrawCharts();
  });
  accSel.addEventListener("change", () => { state.account = accSel.value; redrawCharts(); });
  document.getElementById("toggle-transfers").addEventListener("change", (e) => {
    state.excludeTransfers = e.target.checked; redrawCharts();
  });
  document.getElementById("toggle-loans").addEventListener("change", (e) => {
    state.excludeLoans = e.target.checked; redrawCharts();
  });

  const toggleSidebar = (forceOpen) => {
    const willOpen = typeof forceOpen === "boolean" ? forceOpen : !document.body.classList.contains("sidebar-open");
    document.body.classList.toggle("sidebar-open", willOpen);
    setTimeout(redrawCharts, 220);
  };
  document.getElementById("btn-menu")?.addEventListener("click", () => toggleSidebar());
  document.getElementById("btn-menu-close")?.addEventListener("click", () => toggleSidebar(false));

  document.getElementById("btn-theme")?.addEventListener("click", () => {
    applyTheme(state.theme === "dark" ? "light" : "dark", { persist: true, rerender: true });
  });

  const settingsBtn = document.getElementById("btn-settings");
  const settingsMenu = document.getElementById("settings-menu");
  settingsBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    settingsMenu?.classList.toggle("open");
  });
  document.addEventListener("click", (e) => {
    if (settingsMenu?.classList.contains("open") && !settingsMenu.contains(e.target) && e.target !== settingsBtn) {
      settingsMenu.classList.remove("open");
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      settingsMenu?.classList.remove("open");
    }
  });

  document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => openTab(btn.dataset.tab)));

  document.querySelectorAll("#drill-viz-pills .viz-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll("#drill-viz-pills .viz-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.drillViz = pill.dataset.viz;
      drawDrilldownViz("expense");
    });
  });
  document.querySelectorAll("#drill-inc-viz-pills .viz-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll("#drill-inc-viz-pills .viz-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.drillIncViz = pill.dataset.viz;
      drawDrilldownViz("income");
    });
  });

  const bindFc = () => {
    state.fcHorizon = Number(document.getElementById("fc-horizon").value);
    state.fcExpDelta = Number(document.getElementById("fc-exp-delta").value);
    state.fcIncDelta = Number(document.getElementById("fc-inc-delta").value);
    state.fcRobust = document.getElementById("fc-robust").checked;
    document.getElementById("fc-exp-val").textContent = `${state.fcExpDelta > 0 ? "+" : ""}${state.fcExpDelta}%`;
    document.getElementById("fc-inc-val").textContent = `${state.fcIncDelta > 0 ? "+" : ""}${state.fcIncDelta}%`;
    guardedRender(renderForecast);
  };
  document.getElementById("fc-horizon").addEventListener("change", bindFc);
  document.getElementById("fc-exp-delta").addEventListener("input", bindFc);
  document.getElementById("fc-inc-delta").addEventListener("input", bindFc);
  document.getElementById("fc-robust").addEventListener("change", bindFc);
  document.getElementById("fc-reset").addEventListener("click", () => {
    document.getElementById("fc-horizon").value = "12";
    document.getElementById("fc-exp-delta").value = "0";
    document.getElementById("fc-inc-delta").value = "0";
    document.getElementById("fc-robust").checked = true;
    bindFc();
  });

  document.getElementById("btn-ledger").addEventListener("click", () => {
    settingsMenu?.classList.remove("open");
    openDrawer({}, "Transaction Ledger");
  });
  document.getElementById("btn-pdf").addEventListener("click", () => {
    settingsMenu?.classList.remove("open");
    exportFullPdf();
  });
  document.getElementById("drawer-close").addEventListener("click", closeDrawer);
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);
  let searchTimer;
  document.getElementById("drawer-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadDrawerTransactions(), 200);
  });
  document.getElementById("drawer-more").addEventListener("click", () => loadDrawerTransactions({ append: true }));
  document.getElementById("load-error-retry").addEventListener("click", () => refreshActiveTab());

  const setBtnLabel = (btn, text) => {
    const sp = btn.querySelector("span");
    if (sp) sp.textContent = text;
    else btn.textContent = text;
  };
  document.getElementById("btn-sync").addEventListener("click", () => window.startSync(false));
  document.getElementById("btn-full-sync").addEventListener("click", () => window.startSync(true));
  document.getElementById("btn-open-setup").addEventListener("click", () => {
    settingsMenu?.classList.remove("open");
    openTab("setup");
  });
  document.getElementById("btn-rebuild-meta")?.addEventListener("click", async () => {
    const btn = document.getElementById("btn-rebuild-meta");
    btn.disabled = true;
    setBtnLabel(btn, "Rebuilding...");
    try {
      const res = await fetch("/api/reload", { method: "POST" });
      if (!res.ok) throw new Error(await readError(res));
      const out = await res.json();
      await window.showNewData(out.meta);
      settingsMenu?.classList.remove("open");
    } catch (err) {
      alert(`Rebuild failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      setBtnLabel(btn, "Rebuild Metadata & Profile");
    }
  });

  if (isPrintMode) {
    document.body.classList.add("printing-all-pages");
    if (window.updateScopeBadges) window.updateScopeBadges();
    const mName = state.month === "ALL" ? "All Months" : MONTH_NAMES[Number(state.month)];
    document.getElementById("print-meta").textContent =
      `Scope: Year ${state.year} · ${mName} · Account: ${state.account} · Transfers Excluded: ${state.excludeTransfers} · Loans Excluded: ${state.excludeLoans} · Generated: ${new Date().toLocaleString()}`;
    const onlyTab = urlP.get("tab") in TAB_RENDERERS ? urlP.get("tab") : null;
    // The setup page and hidden pages are not part of a report.
    const left = ["setup", ...state.pagesOff].filter((tab) => tab !== onlyTab);
    left.forEach((tab) => { document.querySelectorAll(`#tab-${tab}, .tab[data-tab="${tab}"]`).forEach((el) => el.remove()); delete TAB_RENDERERS[tab]; });
    const panel = onlyTab && document.getElementById(urlP.get("panel") || "")?.closest(".card") ? urlP.get("panel") : null;
    const isImage = urlP.get("image") === "1";
    if (panel) window.isolatePanel(panel, urlP.get("part") === "true");
    const renderAll = async () => {
      const tabs = Object.keys(TAB_RENDERERS).filter((tab) => !onlyTab || tab === onlyTab);
      const results = await Promise.allSettled([...tabs.map((tab) => TAB_RENDERERS[tab]()), ...(panel ? [] : [window.renderGoalStrips(tabs)])]);
      if (onlyTab) window.applyPageView(urlP.get("view"));
      return results;
    };
    // Before a panel is measured, it needs its notes and its final number of rows.
    const renderReady = async () => {
      const results = await renderAll();
      if (window.applyTableSortsFromUrl) window.applyTableSortsFromUrl();
      if (isImage) truncateAllTablesForFullPdf(state.exportTableRows);
      return results;
    };
    if (panel) await window.renderAdvisorNotes().catch(console.error);
    const sections = panel ? await window.renderPanel(panel, renderReady) : isImage ? await renderAll() : await window.renderAtEverySize(renderAll);
    const failed = sections.filter((r) => r.status === "rejected");
    if (failed.length) {
      failed.forEach((r) => console.error(r.reason));
      document.getElementById("print-meta").textContent += ` · WARNING: ${failed.length} section(s) could not be loaded and are incomplete`;
    }
    if (window.applyTableSortsFromUrl) window.applyTableSortsFromUrl();
    if (!panel || isImage) truncateAllTablesForFullPdf(state.exportTableRows);
    try { await window.renderAdvisorNotes(); } catch (err) { console.error(err); }
    if (window.updateScopeBadges) window.updateScopeBadges();
    if (isImage) window.composePageImage(onlyTab, panel);
    else window.composePrintPages(onlyTab, panel);
    window.__PRINT_READY = true;
    if (urlP.get("browser_print") === "1") window.offerBrowserPrint();
    return;
  }

  await (meta.total_transactions ? refreshActiveTab() : openTab("setup")); // Nothing to show yet: start with the data.
}

function truncateAllTablesForFullPdf(maxRows = state.exportTableRows) {
  const limit = Math.max(1, Math.round(Number(maxRows) || 20));
  document.querySelectorAll(".tab-panel table").forEach((table) => {
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    const allRows = [...tbody.querySelectorAll("tr")];
    const pinned = [];
    const dataRows = [];
    allRows.forEach((tr) => {
      const isFooter = Boolean(tr.querySelector("td[colspan]")) || tr.style.fontWeight === "700";
      if (isFooter) pinned.push(tr);
      else dataRows.push(tr);
    });
    if (dataRows.length <= limit) return;
    const total = dataRows.length;
    dataRows.slice(limit).forEach((tr) => tr.remove());
    const cols = table.querySelectorAll("thead th").length || 1;
    const note = document.createElement("tr");
    note.className = "rows-note";
    note.dataset.total = String(total);
    note.innerHTML = `<td colspan="${cols}" class="card-hint" style="text-align:center;">Showing top ${limit} of ${total.toLocaleString()} rows. Export this panel as PDF, CSV, or Excel to get every row.</td>`;
    tbody.appendChild(note);
    pinned.forEach((tr) => tbody.appendChild(tr));
  });
}

const TAB_RENDERERS = {
  overview: () => renderOverview(),
  drilldown: () => renderDrilldown(),
  buckets: () => renderBuckets(),
  heatmap: () => renderHeatmap(),
  predict: () => window.renderPredictTab?.(),
  forecast: () => renderForecast(),
  insights: () => renderInsights(),
  gallery: () => renderGallery(),
  setup: () => window.renderSetupTab(),
  mlab: () => window.renderMlLabTab(),
  economics: () => window.renderEconomicsTab(),
  loans: () => window.renderLoansTab?.(),
  proscons: () => window.renderProsConsTab?.(),
  family: () => window.renderFamilyCareTab?.(),
  eq: () => window.renderEqTab?.(),
  investing: () => window.renderInvestingTab(),
  separation: () => window.renderSeparationTab(),
  coach: () => window.renderCoachTab?.(),
  cfp: () => window.renderCfpTab?.(),
  goal: () => window.renderGoalTab(),
};

function openTab(name) {
  const btn = document.querySelector(`.tab[data-tab="${name}"]`);
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  state.activeTab = name;
  document.getElementById("active-tab-pill").textContent = btn.textContent;
  document.getElementById("btn-page-export").disabled = name === "setup";
  window.scrollTo(0, 0);
  return refreshActiveTab();
}

/** After a change of filter, theme, or width. Settings has nothing that depends on them, and a redraw would empty a form that is being filled in. */
const redrawCharts = () => (state.activeTab === "setup" ? undefined : refreshActiveTab());

/** Resolves when the panels are drawn. The notes follow on their own: if they are slow or fail, the panels are still correct. */
async function refreshActiveTab() {
  if (state.pagesOff.includes(state.activeTab)) return openTab("overview");
  const section = document.getElementById(`tab-${state.activeTab}`);
  document.querySelectorAll(".tab-panel.is-loading").forEach((el) => el.classList.remove("is-loading"));
  section.classList.add("is-loading");
  if (window.updateScopeBadges) window.updateScopeBadges();
  window.holdAdvisorNotes();
  if (!(await guardedRender(() => Promise.all([TAB_RENDERERS[state.activeTab](), window.renderGoalStrips([state.activeTab])])))) {
    if (!document.getElementById("load-error").hidden) {
      section.classList.remove("is-loading");
      window.clearAdvisorNotes();
    }
    return;
  }
  section.classList.remove("is-loading");
  if (state.activeTab === "setup") return; // Settings has nothing to advise on.
  window.renderAdvisorNotes().catch((err) => {
    if (err.name === "AbortError") return; // A newer page or filter is loading its own notes.
    window.clearAdvisorNotes();
    console.error(err);
  });
}

/* ---------- TAB 1: OVERVIEW, CASHFLOW TIMELINE & SANKEY ---------- */
async function renderOverview() {
  const [ov, sk, dd, ddInc] = await Promise.all([
    apiGet(`/api/overview?${queryParams()}`),
    apiGet(`/api/sankey?${queryParams()}`),
    apiGet(`/api/drilldown?${queryParams({ flow: "expense" })}`),
    apiGet(`/api/drilldown?${queryParams({ flow: "income" })}`),
  ]);
  const k = ov.kpis;
  document.getElementById("kpi-grid").innerHTML = `
    <div class="kpi">
      <div class="kpi-label">${state.account === "ALL" ? "Net Worth" : "Account Balance"} (Live)</div>
      <div class="kpi-value ${k.net_worth >= 0 ? "info" : "neg"}">${fmtINR(k.net_worth)}</div>
      <div class="kpi-sub">Assets ${fmtCompact(k.assets)} · Debt ${fmtCompact(k.liabilities)}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Total Income</div>
      <div class="kpi-value pos">${fmtINR(k.total_income)}</div>
      <div class="kpi-sub">${k.capital_inflow > 0 ? `Excludes ${fmtCompact(k.capital_inflow)} borrowed or withdrawn from savings` : `Avg ${fmtCompact(k.avg_monthly_income)} / mo`}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Total Expense</div>
      <div class="kpi-value neg">${fmtINR(k.total_expense)}</div>
      <div class="kpi-sub">${k.invested > 0 ? `Includes ${fmtCompact(k.invested)} moved to savings` : `Avg ${fmtCompact(k.avg_monthly_expense)} / mo`}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Net Savings</div>
      <div class="kpi-value ${k.net_savings >= 0 ? "pos" : "neg"}">${fmtINR(k.net_savings)}</div>
      <div class="kpi-sub">Savings Rate: ${fmtRate(k.savings_rate)} · savings count as saved</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Scope</div>
      <div class="kpi-value">${k.tx_count.toLocaleString()}</div>
      <div class="kpi-sub">${k.months_count} active month${k.months_count === 1 ? "" : "s"}</div>
    </div>
  `;
  const ddRoot = d3.hierarchy(dd).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  drawPieOrDonut("chart-overview-donut", ddRoot, {
    isDonut: true,
    height: 330,
    onSelect: (node) =>
      node.data.level === "other_group"
        ? jumpToOtherDrilldown(node.children.map((c) => c.data.name), node.data.name)
        : jumpToCategoryDrilldown(node.data.name),
  });
  drawDrillBarChart("chart-overview-bars", ddRoot, {
    height: 330,
    maxBars: 10,
    includeOther: true,
    onSelect: (node) =>
      node.data.level === "other_group"
        ? jumpToOtherDrilldown(node.children.map((c) => c.data.name), node.data.name)
        : jumpToCategoryDrilldown(node.data.name, "expense"),
  });
  const incRoot = d3.hierarchy(ddInc).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  drawPieOrDonut("chart-overview-inc-donut", incRoot, {
    isDonut: true,
    height: 330,
    onSelect: (node) =>
      node.data.level === "other_group"
        ? openDrawer({ flow: "income" }, "Other Income Sources")
        : jumpToCategoryDrilldown(node.data.name, "income"),
  });
  drawDrillBarChart("chart-overview-inc-bars", incRoot, {
    height: 330,
    maxBars: 10,
    includeOther: true,
    onSelect: (node) =>
      node.data.level === "other_group"
        ? openDrawer({ flow: "income" }, "Other Income Sources")
        : jumpToCategoryDrilldown(node.data.name, "income"),
  });
  drawCashflowChart(trendFor(ov, "chart-cashflow"));
  drawYearlyComboChart(ov.yearly || []);
  drawSurplusDivergingChart(trendFor(ov, "chart-surplus"));
  if (window.updateScopeBadges) window.updateScopeBadges();
  drawSankeyChart(sk);
}

async function jumpToOtherDrilldown(categoryNames, label = "Other Expenses") {
  state.activeTab = "drilldown";
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === "drilldown"));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-drilldown"));
  const pill = document.getElementById("active-tab-pill");
  if (pill) pill.textContent = "Category Drilldown (D3)";
  if (!(await guardedRender(renderDrilldown))) return;
  const root = d3.hierarchy(state.drillData).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  const nameSet = new Set(categoryNames);
  const subset = (root.children || []).filter((c) => nameSet.has(c.data.name));
  state.drillNode = makeOtherGroupNode(root, subset, label);
  drawDrilldownViz("expense");
}

function makeOtherGroupNode(parentNode, subset, label) {
  const virtual = {
    data: { name: label, level: "other_group" },
    value: subset.reduce((s, n) => s + n.value, 0),
    depth: parentNode.depth + 1,
    parent: parentNode,
    children: subset,
    ancestors() {
      return [virtual, ...parentNode.ancestors()];
    },
  };
  return virtual;
}

async function jumpToCategoryDrilldown(categoryName, flow = "expense") {
  state.activeTab = "drilldown";
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === "drilldown"));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-drilldown"));
  const pill = document.getElementById("active-tab-pill");
  if (pill) pill.textContent = "Category Drilldown (D3)";
  if (!(await guardedRender(renderDrilldown))) return;
  const isInc = flow === "income";
  const raw = isInc ? state.drillIncData : state.drillData;
  const root = d3.hierarchy(raw).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  const target = (root.children || []).find((c) => c.data.name === categoryName);
  if (isInc) {
    state.drillIncNode = target || root;
    drawDrilldownViz("income");
    document.getElementById("chart-drilldown-inc")?.scrollIntoView({ behavior: "smooth", block: "center" });
  } else {
    state.drillNode = target || root;
    drawDrilldownViz("expense");
  }
}

/** A short selection makes a useless time series, so show the 24 months up to it and fade the rest. */
function trendFor(ov, chartId) {
  const cf = ov.cashflow || [], card = document.getElementById(chartId)?.closest(".card");
  const useTrend = cf.length < 6 && (ov.trend || []).length > cf.length;
  if (card) {
    if (useTrend) card.dataset.scopeNote = `Last ${ov.trend.length} months · your selection is solid`;
    else delete card.dataset.scopeNote;
  }
  return useTrend ? ov.trend : cf;
}
const fadeOf = (d) => (d.selected === false ? 0.38 : 1);

function drawCashflowChart(data) {
  const el = document.getElementById("chart-cashflow");
  el.innerHTML = "";
  if (!data.length) { el.innerHTML = "<p class='card-hint'>No data for current filters.</p>"; return; }

  const width = Math.max(el.clientWidth, 680);
  const height = chartH(360);
  const m = { top: 24, right: 68, bottom: 42, left: 68 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(data.map((d) => d.ym)).range([m.left, width - m.right]).padding(0.22);
  const maxBar = d3.max(data, (d) => Math.max(d.income, d.expense)) || 1;
  const y = d3.scaleLinear().domain([0, maxBar * 1.12]).nice().range([height - m.bottom, m.top]);
  const nwExt = d3.extent(data, (d) => d.net_worth);
  const yNW = d3.scaleLinear().domain([Math.min(0, nwExt[0] || 0), Math.max(1, nwExt[1] || 1)]).nice().range([height - m.bottom, m.top]);

  const tickStep = Math.max(1, Math.ceil(data.length / 16));
  const xTicks = data.filter((_, i) => i % tickStep === 0).map((d) => d.ym);
  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(xTicks)).selectAll("text").attr("fill", "#8fa1c2").style("font-size", "11px");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#8fa1c2");
  svg.append("g").attr("transform", `translate(${width - m.right},0)`)
    .call(d3.axisRight(yNW).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#38bdf8");

  const bw = Math.max(2, x.bandwidth() / 2);
  const bars = svg.append("g").selectAll("g").data(data).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${d.ym}</strong> (${d.count} txns)<br/>Income: <span class="pos">${fmtINR(d.income)}</span><br/>Expense: <span class="neg">${fmtINR(d.expense)}</span><br/>Net: ${fmtINR(d.net)}<br/>Net Worth: <span class="info">${fmtINR(d.net_worth)}</span><br/><em style="color:#8fa1c2">Click to inspect transactions</em>`
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));

  bars.append("rect").attr("x", (d) => x(d.ym)).attr("y", (d) => y(d.income))
    .attr("width", bw).attr("height", (d) => Math.max(0, y(0) - y(d.income)))
    .attr("fill", "#10b981").attr("opacity", (d) => 0.78 * fadeOf(d)).attr("rx", 2);
  bars.append("rect").attr("x", (d) => x(d.ym) + bw).attr("y", (d) => y(d.expense))
    .attr("width", bw).attr("height", (d) => Math.max(0, y(0) - y(d.expense)))
    .attr("fill", "#f43f5e").attr("opacity", (d) => 0.82 * fadeOf(d)).attr("rx", 2);

  const lineMA = d3.line().x((d) => x(d.ym) + x.bandwidth() / 2).y((d) => y(d.expense_ma3)).curve(d3.curveMonotoneX);
  svg.append("path").datum(data).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2).attr("d", lineMA);

  const lineNW = d3.line().x((d) => x(d.ym) + x.bandwidth() / 2).y((d) => yNW(d.net_worth)).curve(d3.curveMonotoneX);
  svg.append("path").datum(data).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2.2).attr("stroke-dasharray", "5,3").attr("d", lineNW);

  if (data.length <= 2) {
    svg.selectAll("circle.nw-pt").data(data).join("circle")
      .attr("cx", (d) => x(d.ym) + x.bandwidth() / 2).attr("cy", (d) => yNW(d.net_worth))
      .attr("r", 5).attr("fill", "#38bdf8");
  }

  const legend = [["Income", "#10b981"], ["Expense", "#f43f5e"], ["3M Avg Spend", "#f59e0b"], ["Net Worth (Right)", "#38bdf8"]];
  const lg = svg.append("g").attr("transform", `translate(${m.left}, 12)`);
  legend.forEach(([label, col], i) => {
    const g = lg.append("g").attr("transform", `translate(${i * 145}, 0)`);
    g.append("rect").attr("width", 10).attr("height", 10).attr("y", -8).attr("fill", col).attr("rx", 2);
    g.append("text").attr("x", 15).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "11px").text(label);
  });
}

function drawSankeyChart(sk) {
  const el = document.getElementById("chart-sankey");
  el.innerHTML = "";
  if (!sk.links || !sk.links.length) { el.innerHTML = "<p class='card-hint'>No flow data available.</p>"; return; }

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(460);
  const headerH = 28;
  const topPad = headerH + 8, bottomPad = 12;
  const plotH = Math.max(120, height - topPad - bottomPad);
  const leftCount = sk.nodes.filter((n) => n.group === "income").length;
  const rightCount = sk.nodes.filter((n) => n.group === "expense" || n.group === "savings").length;
  const maxCol = Math.max(leftCount, rightCount, 1);
  // Scale nodePadding with available plot height so dense columns never squish the flow bands in A4 exports.
  const nodePad = maxCol > 1 ? Math.max(4, Math.min(14, Math.floor((plotH * 0.36) / (maxCol - 1)))) : 14;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const sankey = d3.sankey().nodeWidth(18).nodePadding(nodePad).extent([[16, topPad], [width - 16, height - bottomPad]]);
  const graph = sankey({ nodes: sk.nodes.map((d) => ({ ...d })), links: sk.links.map((d) => ({ ...d })) });
  const colorMap = { income: "#10b981", pool: "#38bdf8", expense: "#f43f5e", savings: "#a78bfa" };

  const totalIncome = sk.total_income ?? d3.sum(graph.nodes.filter((n) => n.group === "income"), (n) => n.value);
  const totalExpense = sk.total_expense ?? d3.sum(graph.nodes.filter((n) => n.group === "expense"), (n) => n.value);
  const netFlow = sk.net_flow ?? (totalIncome - totalExpense);
  const netLabel = netFlow >= 0 ? "Net Savings" : "Net Deficit";
  const netColor = netFlow >= 0 ? colorMap.savings : colorMap.expense;

  // Column totals inside the SVG so they stay visible in screen, PDF, PNG, and SVG exports.
  const hdr = svg.append("g").attr("transform", "translate(0, 17)");
  const addSummary = (x, anchor, label, value, color) => {
    const t = hdr.append("text").attr("x", x).attr("y", 0).attr("text-anchor", anchor).attr("fill", "#94a3b8").style("font-size", "12.5px");
    t.append("tspan").attr("fill", color).text("● ");
    t.append("tspan").text(`${label}: `);
    t.append("tspan").attr("fill", color).attr("font-weight", "700").text(fmtINR(value));
  };
  addSummary(16, "start", "Total Income", totalIncome, colorMap.income);
  addSummary(width / 2, "middle", netLabel, netFlow, netColor);
  addSummary(width - 16, "end", "Total Expense", totalExpense, colorMap.expense);

  svg.append("g").attr("fill", "none").selectAll("path").data(graph.links).join("path")
    .attr("d", d3.sankeyLinkHorizontal())
    .attr("stroke", (d) => colorMap[d.target.group] || "#64748b")
    .attr("stroke-opacity", 0.35).attr("stroke-width", (d) => Math.max(2, d.width))
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.source.name)} → ${escapeHtml(d.target.name)}</strong><br/>${fmtINR(d.value)}`))
    .on("mouseleave", hideTip);

  const node = svg.append("g").selectAll("g").data(graph.nodes).join("g").style("cursor", "pointer")
    .on("click", (_, d) => {
      if (d.group === "expense" && d.name.startsWith("Other Expenses")) {
        jumpToOtherDrilldown(sk.other_expense_categories || [], d.name);
      } else if (d.group === "expense") {
        jumpToCategoryDrilldown(d.name);
      } else if (d.group === "income" && !d.name.startsWith("Other")) {
        openDrawer({ category: d.name, flow: "income" }, `Income — ${d.name}`);
      }
    });

  node.append("rect").attr("x", (d) => d.x0).attr("y", (d) => d.y0)
    .attr("height", (d) => Math.max(4, d.y1 - d.y0)).attr("width", (d) => d.x1 - d.x0)
    .attr("fill", (d) => colorMap[d.group] || "#38bdf8").attr("rx", 3)
    .on("mousemove", (evt, d) => {
      const tip = d.group === "pool"
        ? `<strong>${escapeHtml(d.name)}</strong><br/>Total Income: ${fmtINR(totalIncome)}<br/>Total Expense: ${fmtINR(totalExpense)}<br/>${netLabel}: ${fmtINR(netFlow)}`
        : `<strong>${escapeHtml(d.name)}</strong><br/>${fmtINR(d.value)}`;
      showTip(evt, tip);
    })
    .on("mouseleave", hideTip);

  node.append("text")
    .attr("x", (d) => (d.x0 < width / 2 ? d.x1 + 8 : d.x0 - 8))
    .attr("y", (d) => (d.y1 + d.y0) / 2).attr("dy", "0.35em")
    .attr("text-anchor", (d) => (d.x0 < width / 2 ? "start" : "end"))
    .attr("fill", "#e2e8f0").style("font-size", height < 360 ? "11px" : "12px")
    .text((d) => `${d.name} (${fmtCompact(d.value)})`);
}

/* ---------- TAB 2: CATEGORY -> DESCRIPTION -> PAYEE -> NOTE DRILLDOWN ---------- */
async function renderDrilldown() {
  const [expData, incData] = await Promise.all([
    apiGet(`/api/drilldown?${queryParams({ flow: "expense" })}`),
    apiGet(`/api/drilldown?${queryParams({ flow: "income" })}`),
  ]);
  state.drillData = expData;
  state.drillIncData = incData;
  state.drillNode = d3.hierarchy(expData).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  state.drillIncNode = d3.hierarchy(incData).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  drawDrilldownViz("expense");
  drawDrilldownViz("income");
  drawCategoryTrendsChart(expData.trends || [], expData.trend_years || []);
}

function _drillCtx(flow = "expense") {
  const isInc = flow === "income";
  return {
    flow,
    chartId: isInc ? "chart-drilldown-inc" : "chart-drilldown",
    crumbId: isInc ? "drill-inc-breadcrumbs" : "drill-breadcrumbs",
    listId: isInc ? "drill-inc-side-list" : "drill-side-list",
    viz: isInc ? state.drillIncViz : state.drillViz,
    getNode: () => (isInc ? state.drillIncNode : state.drillNode),
    setNode: (n) => { if (isInc) state.drillIncNode = n; else state.drillNode = n; },
  };
}

function renderBreadcrumbs(node, flow = "expense") {
  const ctx = _drillCtx(flow);
  const trail = node.ancestors().reverse();
  const box = document.getElementById(ctx.crumbId);
  if (!box) return;
  box.innerHTML = "";
  trail.forEach((n, idx) => {
    const span = document.createElement("span");
    span.className = "crumb";
    span.textContent = `${n.data.name} (${fmtCompact(n.value)})`;
    span.onclick = () => { ctx.setNode(n); drawDrilldownViz(flow); };
    box.appendChild(span);
    if (idx < trail.length - 1) {
      const sep = document.createElement("span");
      sep.style.color = "#8fa1c2";
      sep.textContent = "›";
      box.appendChild(sep);
    }
  });
  if (node.depth > 0) {
    const btn = document.createElement("button");
    btn.className = "btn btn-ghost";
    btn.style.marginLeft = "auto";
    btn.textContent = "View Matching Transactions";
    btn.onclick = () => openDrillTransactions(node, flow);
    box.appendChild(btn);
  }
}

function openDrillTransactions(node, flow = "expense") {
  const d = node.data;
  const f = { flow };
  if (d.level === "category") {
    f.category = d.name;
  } else if (d.level === "description") {
    f.category = d.category;
    f.description = d.name;
  } else if (d.level === "payee") {
    f.category = d.category;
    f.description = d.description;
    f.payee = d.name;
  } else if (d.level === "note") {
    f.category = d.category;
    f.description = d.description;
    f.payee = d.payee;
    f.note = d.name;
  }
  openDrawer(f, `${d.name} (${flow})`);
}

const PALETTE = [
  "#38bdf8", "#10b981", "#f43f5e", "#f59e0b", "#a78bfa",
  "#22d3ee", "#fb7185", "#34d399", "#fbbf24", "#818cf8",
  "#2dd4bf", "#f97316", "#c084fc", "#60a5fa", "#94a3b8",
];

function handleDrillSelect(node, flow = "expense") {
  const ctx = _drillCtx(flow);
  if (node.children && node.children.length) {
    ctx.setNode(node);
    drawDrilldownViz(flow);
  } else {
    openDrillTransactions(node, flow);
  }
}

function groupNodeWithOther(focusNode, maxDirect = 10) {
  const kids = focusNode.children || [];
  if (kids.length <= maxDirect) return focusNode;
  const top = kids.slice(0, maxDirect);
  const rest = kids.slice(maxDirect);
  const otherNode = makeOtherGroupNode(focusNode, rest, `Other (${rest.length}) ›`);
  const groupedChildren = [...top, otherNode];
  return {
    data: { ...focusNode.data, children: groupedChildren.map((c) => c.data) },
    value: focusNode.value,
    depth: focusNode.depth,
    parent: focusNode.parent,
    children: groupedChildren,
    ancestors: () => focusNode.ancestors(),
  };
}

function drawDrilldownViz(flow = "expense") {
  const ctx = _drillCtx(flow);
  const focusNode = ctx.getNode();
  if (!focusNode) return;
  const chartEl = document.getElementById(ctx.chartId);
  if (chartEl) { chartEl.style.maxHeight = ""; chartEl.style.overflowY = ""; }
  renderBreadcrumbs(focusNode, flow);
  const displayNode = groupNodeWithOther(focusNode, 10);
  renderDrillSideList(displayNode, flow);
  const onSelect = (n) => handleDrillSelect(n, flow);
  if (ctx.viz === "donut") {
    drawPieOrDonut(ctx.chartId, displayNode, { isDonut: true, height: 460, maxSlices: 11, onSelect });
  } else if (ctx.viz === "pie") {
    drawPieOrDonut(ctx.chartId, displayNode, { isDonut: false, height: 460, maxSlices: 11, onSelect });
  } else if (ctx.viz === "bar") {
    drawDrillBarChart(ctx.chartId, displayNode, { height: 460, maxBars: 11, includeOther: false, onSelect });
  } else if (ctx.viz === "sunburst") {
    drawSunburst(displayNode, ctx.chartId, flow);
  } else if (ctx.viz === "pack") {
    drawCirclePack(displayNode, ctx.chartId, flow);
  } else if (ctx.viz === "icicle") {
    drawIcicle(displayNode, ctx.chartId, flow);
  } else {
    drawTreemap(displayNode, ctx.chartId, flow);
  }
}

function renderDrillSideList(focusNode, flow = "expense") {
  const ctx = _drillCtx(flow);
  const box = document.getElementById(ctx.listId);
  if (!box) return;
  const kids = focusNode.children || [];
  const total = focusNode.value || 1;
  if (!kids.length) {
    box.innerHTML = `<div style="padding:14px;" class="card-hint">Leaf level reached. Click "View Matching Transactions" above.</div>`;
    return;
  }
  box.innerHTML = kids
    .map((c, i) => {
      const pct = ((c.value / total) * 100).toFixed(1);
      const col = PALETTE[i % PALETTE.length];
      return `
      <div class="drill-row" data-idx="${i}">
        <div class="drill-name">
          <span class="swatch" style="background:${col}"></span>
          <span class="drill-label" title="${escapeHtml(c.data.name)}">${escapeHtml(c.data.name)}</span>
        </div>
        <div class="drill-meta">
          <div>${fmtINR(c.value)}</div>
          <div class="drill-pct">${pct}% ${c.children ? "›" : "↗"}</div>
        </div>
      </div>`;
    })
    .join("");
  box.querySelectorAll(".drill-row").forEach((row) => {
    row.addEventListener("click", () => handleDrillSelect(kids[Number(row.dataset.idx)], flow));
  });
}

function drawTreemap(focusNode, containerId = "chart-drilldown", flow = "expense") {
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const children = focusNode.children || [];
  if (!children.length) { el.innerHTML = "<p class='card-hint'>No items at this level.</p>"; return; }

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(470);
  const sub = d3.hierarchy({ name: focusNode.data.name, children: children.map((c) => c.data) })
    .sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  d3.treemap().size([width, height]).paddingOuter(4).paddingInner(4).round(true)(sub);

  const color = d3.scaleOrdinal(d3.schemeTableau10);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const tiles = svg.selectAll("g").data(sub.children || []).join("g")
    .attr("transform", (d) => `translate(${d.x0},${d.y0})`).style("cursor", "pointer")
    .on("mousemove", (evt, d) => {
      const pct = ((d.value / (focusNode.value || 1)) * 100).toFixed(1);
      showTip(evt, `<strong>${escapeHtml(d.data.name)}</strong><br/>${fmtINR(d.value)} (${pct}%)<br/><em style="color:#8fa1c2">${d.children ? "Click to drill down" : "Click to view transactions"}</em>`);
    })
    .on("mouseleave", hideTip)
    .on("click", (_, d) => {
      const match = (focusNode.children || []).find((c) => c.data.name === d.data.name);
      if (match) handleDrillSelect(match, flow);
    });

  tiles.append("rect")
    .attr("width", (d) => Math.max(0, d.x1 - d.x0))
    .attr("height", (d) => Math.max(0, d.y1 - d.y0))
    .attr("fill", (_, i) => color(i)).attr("fill-opacity", 0.84).attr("rx", 6);

  tiles.append("text").attr("x", 8).attr("y", 20).attr("fill", "#ffffff")
    .style("font-size", "12px").style("font-weight", "600")
    .text((d) => (d.x1 - d.x0 > 75 && d.y1 - d.y0 > 30 ? d.data.name : ""));
  tiles.append("text").attr("x", 8).attr("y", 36).attr("fill", "rgba(255,255,255,0.85)")
    .style("font-size", "11px")
    .text((d) => (d.x1 - d.x0 > 75 && d.y1 - d.y0 > 46 ? fmtCompact(d.value) : ""));
}

function drawSunburst(focusNode, containerId = "chart-drilldown", flow = "expense") {
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const children = focusNode.children || [];
  if (!children.length) { el.innerHTML = "<p class='card-hint'>No items at this level.</p>"; return; }

  const width = Math.max(el.clientWidth || 720, 680);
  const height = Math.max(600, Math.min(720, Math.round(width * 0.82)));
  const radius = Math.min(width, height) / 2 - 10;
  const sub = d3.hierarchy(focusNode.data).sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  d3.partition().size([2 * Math.PI, radius])(sub);

  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2})`);

  const maxDepth = Math.min(2, Math.max(1, sub.height || 1));
  const innerHole = 62;
  const ringW = (radius - innerHole) / maxDepth;
  const r0 = (d) => innerHole + (d.depth - 1) * ringW;
  const r1 = (d) => innerHole + d.depth * ringW - 2;

  const arc = d3.arc()
    .startAngle((d) => d.x0).endAngle((d) => d.x1)
    .padAngle(0.006)
    .padRadius(radius / 2)
    .innerRadius(r0).outerRadius(r1);

  const depthOpacity = [0, 0.9, 0.62];
  const descendants = sub.descendants().filter((d) => d.depth > 0 && d.depth <= 2 && (d.x1 - d.x0) >= 0.004);
  g.selectAll("path").data(descendants).join("path")
    .attr("d", arc)
    .attr("fill", (d) => { let a = d; while (a.depth > 1) a = a.parent; const idx = (sub.children || []).indexOf(a); return PALETTE[Math.max(0, idx) % PALETTE.length]; })
    .attr("fill-opacity", (d) => depthOpacity[d.depth] || 0.4)
    .attr("stroke", "#0b1020").attr("stroke-width", (d) => (d.depth <= 2 ? 1 : 0.6))
    .style("cursor", "pointer")
    .on("mousemove", (evt, d) => {
      const pct = ((d.value / (sub.value || 1)) * 100).toFixed(1);
      const trail = d.ancestors().reverse().slice(1).map((x) => escapeHtml(x.data.name)).join(" → ");
      showTip(evt, `<strong>${trail}</strong><br/>${fmtINR(d.value)} (${pct}%) · Layer ${d.depth}/${maxDepth}<br/><em style="color:var(--muted)">Click to drill down</em>`);
    })
    .on("mouseleave", hideTip)
    .on("click", (_, d) => {
      const pathNames = d.ancestors().reverse().slice(1).map((x) => x.data.name);
      let cur = focusNode;
      for (const nm of pathNames) {
        const nxt = (cur.children || []).find((c) => c.data.name === nm);
        if (nxt) cur = nxt;
      }
      handleDrillSelect(cur, flow);
    });

  g.selectAll("text.sb-lbl")
    .data(descendants.filter((d) => (d.x1 - d.x0) >= 0.085 && (d.x1 - d.x0) * ((r0(d) + r1(d)) / 2) >= 16 && ringW >= 34))
    .join("text")
    .attr("class", "sb-lbl")
    .attr("transform", (d) => {
      const ang = ((d.x0 + d.x1) / 2) * (180 / Math.PI) - 90;
      const rMid = (r0(d) + r1(d)) / 2;
      return `rotate(${ang}) translate(${rMid},0) rotate(${ang > 90 ? 180 : 0})`;
    })
    .attr("text-anchor", "middle").attr("dy", "0.35em")
    .attr("fill", "#0b1020")
    .style("font-size", (d) => (d.depth <= 2 ? "9px" : "8px"))
    .style("font-weight", "700").style("pointer-events", "none")
    .text((d) => {
      const maxCh = Math.max(3, Math.floor((ringW - 10) / 6.0));
      const nm = String(d.data.name || "");
      return nm.length > maxCh ? nm.slice(0, maxCh - 1) + "…" : nm;
    });

  g.append("text").attr("text-anchor", "middle").attr("dy", "-0.3em").attr("fill", "#e6edf7")
    .style("font-size", "15px").style("font-weight", "700").text(focusNode.data.name.slice(0, 18));
  g.append("text").attr("text-anchor", "middle").attr("dy", "1.2em").attr("fill", "#38bdf8")
    .style("font-size", "14px").style("font-weight", "700").text(fmtCompact(focusNode.value));
}


/* ---------- TAB 3: HEATMAP, HIGH-EXPENSE DATES & WEEKDAY PATTERN ---------- */
async function renderHeatmap() {
  const [hm, ins, daily] = await Promise.all([
    apiGet(`/api/heatmap?${queryParams(ALL_TIME)}`),
    apiGet(`/api/insights?${queryParams()}`),
    apiGet(`/api/daily-expenses?${queryParams()}`),
  ]);
  drawDailyHighChart(daily);
  drawDayOfMonthChart(daily.day_of_month || []);
  renderHighDatesTable(daily.top_dates || []);
  drawHeatmapChart(hm);
  drawWeekdayChart(ins.weekday_pattern || []);
}

function drawDailyHighChart(daily) {
  const el = document.getElementById("chart-daily-high");
  if (!el) return;
  el.innerHTML = "";
  const titleEl = document.getElementById("daily-chart-title");
  if (titleEl) {
    titleEl.textContent = daily.is_single_month
      ? `Daily Expenses (${state.year}-${String(state.month).padStart(2, "0")})`
      : "Top 20 Highest-Expense Dates (D3 Bar Chart)";
  }
  const data = daily.daily_series || [];
  if (!data.length) { el.innerHTML = "<p class='card-hint'>No expense dates in current filter.</p>"; return; }

  const width = Math.max(el.clientWidth, 480);
  const height = chartH(330);
  const m = { top: 18, right: 16, bottom: 56, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(data.map((d) => d.date)).range([m.left, width - m.right]).padding(0.22);
  const maxVal = d3.max(data, (d) => d.expense) || 1;
  const y = d3.scaleLinear().domain([0, maxVal * 1.12]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickFormat((d) => (daily.is_single_month ? d.slice(8) : d.slice(2))))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px")
    .attr("transform", daily.is_single_month ? "" : "rotate(-42)").style("text-anchor", daily.is_single_month ? "middle" : "end");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  svg.selectAll("rect").data(data).join("rect")
    .attr("x", (d) => x(d.date)).attr("y", (d) => y(d.expense))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.expense)))
    .attr("fill", (d) => (d.expense >= maxVal * 0.7 ? "#f43f5e" : "#f59e0b")).attr("rx", 4).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${d.date} (${d.weekday})</strong><br/>Total Expense: <span class="neg">${fmtINR(d.expense)}</span> (${d.count} txns)<br/>Top Driver: ${escapeHtml(d.top_category)} — ${escapeHtml(d.top_description)} (${fmtCompact(d.top_amount)})<br/><em style="color:#8fa1c2">Click to view transactions</em>`
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => openDrawer({ date: d.date, flow: "expense" }, `Expenses — ${d.date}`));
}

function drawDayOfMonthChart(dom) {
  const el = document.getElementById("chart-dom");
  if (!el) return;
  el.innerHTML = "";
  if (!dom.length) return;

  const width = Math.max(el.clientWidth, 480);
  const height = chartH(330);
  const m = { top: 18, right: 16, bottom: 34, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(dom.map((d) => String(d.day))).range([m.left, width - m.right]).padding(0.18);
  const maxVal = d3.max(dom, (d) => d.total) || 1;
  const y = d3.scaleLinear().domain([0, maxVal * 1.12]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(dom.filter((_, i) => i % 2 === 0).map((d) => String(d.day))))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  svg.selectAll("rect").data(dom).join("rect")
    .attr("x", (d) => x(String(d.day))).attr("y", (d) => y(d.total))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.total)))
    .attr("fill", (d) => (d.total >= maxVal * 0.75 ? "#f43f5e" : "#38bdf8")).attr("rx", 3)
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>Day ${d.day} of Month</strong><br/>Total Spend: ${fmtINR(d.total)}<br/>Avg per Active Day: ${fmtINR(d.avg_per_active_day)}<br/>Transactions: ${d.tx_count.toLocaleString()} across ${d.active_days} days`
    ))
    .on("mouseleave", hideTip);
}

function renderHighDatesTable(rows) {
  const tbody = document.querySelector("#table-high-dates tbody");
  if (!tbody) return;
  tbody.innerHTML =
    rows
      .map(
        (r) => `
      <tr class="clickable" data-date="${escapeHtml(r.date)}">
        <td><strong>${escapeHtml(r.date)}</strong></td>
        <td>${escapeHtml(r.weekday)}</td>
        <td class="num neg"><strong>${fmtINR(r.expense)}</strong></td>
        <td class="num">${r.count}</td>
        <td>${escapeHtml(r.top_category)} — <span style="color:#8fa1c2">${escapeHtml(r.top_description)}</span> (${fmtCompact(r.top_amount)})</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="5" class="card-hint">No expense dates in current filter.</td></tr>`;
  tbody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => openDrawer({ date: tr.dataset.date, flow: "expense" }, `Expenses — ${tr.dataset.date}`))
  );
}

function drawHeatmapChart(hm) {
  const el = document.getElementById("chart-heatmap");
  el.innerHTML = "";
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const years = [...(hm.years || [])].reverse();
  if (!years.length) return;

  const width = Math.max(el.clientWidth, 720);
  const cellH = chartH(30);
  const m = { top: 28, right: 20, bottom: 20, left: 56 };
  const height = m.top + m.bottom + years.length * cellH;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(d3.range(1, 13)).range([m.left, width - m.right]).padding(0.08);
  const y = d3.scaleBand().domain(years).range([m.top, height - m.bottom]).padding(0.12);
  const maxExp = d3.quantile(hm.cells.map((c) => c.expense).sort(d3.ascending), 0.95) || 1;
  const color = d3.scaleSequential(d3.interpolateInferno).domain([0, maxExp]);

  svg.append("g").attr("transform", `translate(0,${m.top - 6})`)
    .call(d3.axisTop(x).tickFormat((mo) => months[mo - 1]).tickSize(0))
    .call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "12px");
  svg.append("g").attr("transform", `translate(${m.left - 6},0)`)
    .call(d3.axisLeft(y).tickSize(0))
    .call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "12px");

  const filtered = state.year !== "ALL" || state.month !== "ALL";
  const isSelected = (d) => filtered && (state.year === "ALL" || d.year === Number(state.year)) && (state.month === "ALL" || d.month === Number(state.month));
  const cells = svg.append("g").selectAll("g").data(hm.cells).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${d.ym}</strong> (${d.count} txns)<br/>Expense: <span class="neg">${fmtINR(d.expense)}</span><br/>Income: <span class="pos">${fmtINR(d.income)}</span><br/>Net: ${fmtINR(d.net)}<br/><em style="color:#8fa1c2">Click to inspect month</em>`
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));

  cells.append("rect")
    .attr("x", (d) => x(d.month)).attr("y", (d) => y(d.year))
    .attr("width", x.bandwidth()).attr("height", y.bandwidth())
    .attr("rx", 5).attr("fill", (d) => (d.expense > 0 ? color(Math.min(d.expense, maxExp)) : "#1e293b"))
    .attr("stroke", (d) => (isSelected(d) ? "#38bdf8" : "none")).attr("stroke-width", 3);

  cells.append("text")
    .attr("x", (d) => x(d.month) + x.bandwidth() / 2)
    .attr("y", (d) => y(d.year) + y.bandwidth() / 2 + 4)
    .attr("text-anchor", "middle")
    .attr("fill", (d) => (d.expense > maxExp * 0.55 ? "#0b1020" : "#e2e8f0"))
    .style("font-size", "10px").style("font-weight", "600")
    .text((d) => (x.bandwidth() > 48 && d.expense > 0 ? fmtCompact(d.expense) : ""));
}

function drawWeekdayChart(data) {
  const el = document.getElementById("chart-weekday");
  if (!el) return;
  el.innerHTML = "";
  if (!data || !data.length) { el.innerHTML = "<p class='card-hint'>No weekday data in current filter.</p>"; return; }

  const width = Math.max(el.clientWidth, 560);
  const height = chartH(285);
  const m = { top: 26, right: 64, bottom: 32, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(data.map((d) => d.day)).range([m.left, width - m.right]).padding(0.28);
  const yTot = d3.scaleLinear().domain([0, (d3.max(data, (d) => d.total) || 1) * 1.15]).nice().range([height - m.bottom, m.top]);
  const yAvg = d3.scaleLinear().domain([0, (d3.max(data, (d) => d.avg_tx) || 1) * 1.18]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(yTot).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#38bdf8");
  svg.append("g").attr("transform", `translate(${width - m.right},0)`).call(d3.axisRight(yAvg).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#f59e0b");

  svg.append("g").selectAll("rect").data(data).join("rect")
    .attr("x", (d) => x(d.day)).attr("y", (d) => yTot(d.total))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, yTot(0) - yTot(d.total)))
    .attr("fill", (d) => (d.day === "Sat" || d.day === "Sun" ? "#a78bfa" : "#38bdf8")).attr("fill-opacity", 0.82).attr("rx", 6)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.day}</strong><br/>Total Spend: <span class="info">${fmtINR(d.total)}</span><br/>Avg / Tx: <span class="warn">${fmtINR(d.avg_tx)}</span><br/>Transactions: ${d.count.toLocaleString()}`))
    .on("mouseleave", hideTip);

  const avgLine = d3.line().x((d) => x(d.day) + x.bandwidth() / 2).y((d) => yAvg(d.avg_tx)).curve(d3.curveMonotoneX);
  svg.append("path").datum(data).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.4).attr("d", avgLine);
  svg.append("g").selectAll("circle").data(data).join("circle")
    .attr("cx", (d) => x(d.day) + x.bandwidth() / 2).attr("cy", (d) => yAvg(d.avg_tx))
    .attr("r", 4.5).attr("fill", "#f59e0b").attr("stroke", "#0b1020").attr("stroke-width", 1.5)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.day}</strong><br/>Avg Transaction: <span class="warn">${fmtINR(d.avg_tx)}</span><br/>Total Spend: ${fmtINR(d.total)} (${d.count} txns)`))
    .on("mouseleave", hideTip);

  const lg = svg.append("g").attr("transform", `translate(${m.left}, 12)`);
  [["Total Spend (Left)", "#38bdf8"], ["Weekend Spend", "#a78bfa"], ["Avg Tx Size (Right)", "#f59e0b"]].forEach(([lbl, col], i) => {
    const g = lg.append("g").attr("transform", `translate(${i * 140}, 0)`);
    g.append("rect").attr("width", 10).attr("height", 10).attr("y", -8).attr("fill", col).attr("rx", 2);
    g.append("text").attr("x", 14).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "11px").text(lbl);
  });
}

/* ---------- TAB 4: ML, FORECASTING, CLUSTERING & DIAGNOSTICS ---------- */
async function renderForecast() {
  const qs = new URLSearchParams({
    horizon: String(state.fcHorizon),
    account: state.account,
    exclude_transfers: String(state.excludeTransfers),
    exclude_loans: String(state.excludeLoans),
    expense_delta_pct: String(state.fcExpDelta),
    income_delta_pct: String(state.fcIncDelta),
    robust_outliers: String(state.fcRobust),
  }).toString();
  const ml = await apiGet(`/api/ml-analysis?${qs}`);
  if (ml.error) return;

  const diag = ml.diagnostics || {};
  const fc = ml.forecast || {};
  const m = fc.model_metrics || {};
  const st = ml.stats || {};

  document.getElementById("diag-save-badge").textContent =
    `Potential 20% trim savings: ${fmtINR(diag.potential_monthly_save)}/mo (${fmtCompact(diag.potential_annual_save)}/yr)`;
  drawHealthGauge(diag.health_score || 0);

  const pillarNames = {
    savings_rate: "Savings Rate",
    debt_ratio: "Debt Buffer",
    stability: "Spend Stability",
    inflation_control: "Creep Control",
    balance: "Diversification",
  };
  document.getElementById("diag-pillars").innerHTML = Object.entries(diag.pillars || {})
    .map(([k, v]) => `
      <div class="pillar-row">
        <span style="width:96px;color:var(--muted)">${pillarNames[k] || k}</span>
        <div class="pillar-bar"><div class="pillar-fill" style="width:${(v.score / v.max) * 100}%"></div></div>
        <span style="width:36px;text-align:right">${v.score}/${v.max}</span>
      </div>`)
    .join("");

  document.getElementById("diag-issues").innerHTML =
    (diag.issues || [])
      .map(
        (it) => `
      <div class="issue-card ${it.severity}">
        <div><span class="sev-tag sev-${it.severity}">${escapeHtml(it.severity)}</span><strong>${escapeHtml(it.title)}</strong></div>
        <div style="margin-top:4px;color:var(--text);font-size:13px">${escapeHtml(it.finding)}</div>
        <div style="margin-top:4px;color:var(--accent);font-size:12px"><strong>Action:</strong> ${escapeHtml(it.fix)}</div>
      </div>`
      )
      .join("") +
    (diag.wins || [])
      .map((w) => `<div class="issue-card" style="border-left-color:#10b981"><strong class="pos">Strength:</strong> ${escapeHtml(w)}</div>`)
      .join("");

  document.getElementById("hw-accuracy-badge").textContent =
    m.expense_typical_miss_pct == null ? "Too little history to test" : `Usual miss in tests: income ${m.income_typical_miss_pct}%, spending ${m.expense_typical_miss_pct}%`;

  document.getElementById("fc-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Projected Income (${state.fcHorizon}M)</div><div class="kpi-value pos">${fmtINR(m.projected_income)}</div></div>
    <div class="kpi"><div class="kpi-label">Projected Expense (${state.fcHorizon}M)</div><div class="kpi-value neg">${fmtINR(m.projected_expense)}</div></div>
    <div class="kpi"><div class="kpi-label">Median End Net Worth (P50)</div><div class="kpi-value info">${fmtINR(m.projected_nw_p50)}</div><div class="kpi-sub">P10 ${fmtCompact(m.projected_nw_p10)} → P90 ${fmtCompact(m.projected_nw_p90)}</div></div>
    <div class="kpi"><div class="kpi-label">Prob. Positive Savings</div><div class="kpi-value ${(m.prob_positive_savings || 0) >= 60 ? "pos" : "warn"}">${m.prob_positive_savings}%</div><div class="kpi-sub">Share of simulated futures that end ahead</div></div>
  `;

  drawForecastChart(fc.history || [], fc.forecast || []);
  drawMonteCarloNWChart(fc.history || [], fc.forecast || []);
  renderCreditHealth(ml.credit_health || {});
  if (window.renderTimeSeriesPanels) await window.renderTimeSeriesPanels();
  drawMonthClustersChart(ml.clusters || {});
  drawCategoryClustersChart((ml.clusters || {}).categories || []);
  drawCorrelationMatrix(st.correlation_labels || [], st.correlation_matrix || []);

  const ed = st.expense_dist || {};
  document.getElementById("stats-strip").innerHTML = `
    <div class="kpi"><div class="kpi-label">Median / Mo</div><div class="kpi-value" style="font-size:16px">${fmtCompact(ed.median)}</div><div class="kpi-sub">Mean ${fmtCompact(ed.mean)}</div></div>
    <div class="kpi"><div class="kpi-label">Volatility (CV)</div><div class="kpi-value warn" style="font-size:16px">${ed.cv}%</div><div class="kpi-sub">Skew ${ed.skewness}</div></div>
    <div class="kpi"><div class="kpi-label">Pareto 80%</div><div class="kpi-value info" style="font-size:16px">${st.pareto_80_categories}/${st.total_categories}</div><div class="kpi-sub">Gini ${st.gini_concentration}</div></div>
  `;

  const cBody = document.querySelector("#table-creep tbody");
  cBody.innerHTML =
    (diag.lifestyle_creep || [])
      .map(
        (r) => `
      <tr class="clickable" data-cat="${escapeHtml(r.category)}">
        <td><strong>${escapeHtml(r.category)}</strong></td>
        <td class="num">${fmtINR(r.prior_12m)}</td>
        <td class="num">${fmtINR(r.recent_12m)}</td>
        <td class="num neg">+${r.pct_increase}% (+${fmtCompact(r.delta)})</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="4" class="card-hint">No major lifestyle creep (>20%) detected.</td></tr>`;
  cBody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => jumpToCategoryDrilldown(tr.dataset.cat))
  );
}

function drawHealthGauge(score) {
  const el = document.getElementById("chart-health-gauge");
  if (!el) return;
  el.innerHTML = "";
  const w = 260, h = 165, r = 96;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
  const g = svg.append("g").attr("transform", `translate(${w / 2},${h - 22})`);
  const bgArc = d3.arc().innerRadius(r - 18).outerRadius(r).startAngle(-Math.PI / 2).endAngle(Math.PI / 2).cornerRadius(8);
  const fgEnd = -Math.PI / 2 + (Math.max(0, Math.min(100, score)) / 100) * Math.PI;
  const fgArc = d3.arc().innerRadius(r - 18).outerRadius(r).startAngle(-Math.PI / 2).endAngle(fgEnd).cornerRadius(8);
  const col = score >= 70 ? "#10b981" : score >= 45 ? "#f59e0b" : "#f43f5e";

  g.append("path").attr("d", bgArc()).attr("fill", "#1e293b");
  g.append("path").attr("d", fgArc()).attr("fill", col);
  g.append("text").attr("text-anchor", "middle").attr("y", -26).attr("fill", col)
    .style("font-size", "34px").style("font-weight", "800").text(`${score}`);
  g.append("text").attr("text-anchor", "middle").attr("y", -4).attr("fill", "#94a3b8")
    .style("font-size", "11px").text("HEALTH SCORE / 100");
}

function drawForecastChart(history, forecast) {
  const el = document.getElementById("chart-forecast");
  el.innerHTML = "";
  const all = [...history.map((d) => ({ ...d, isFc: false })), ...forecast.map((d) => ({ ...d, isFc: true }))];
  if (!all.length) return;

  const width = Math.max(el.clientWidth, 520);
  const height = chartH(350);
  const m = { top: 24, right: 20, bottom: 40, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scalePoint().domain(all.map((d) => d.ym)).range([m.left, width - m.right]);
  const maxY = d3.max(all, (d) => Math.max(d.income || 0, d.expense || 0, d.expense_p90 || 0)) || 1;
  const y = d3.scaleLinear().domain([0, maxY * 1.1]).nice().range([height - m.bottom, m.top]);

  const step = Math.max(1, Math.ceil(all.length / 10));
  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(all.filter((_, i) => i % step === 0).map((d) => d.ym)))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  if (forecast.length && history.length) {
    const splitX = x(forecast[0].ym);
    svg.append("line").attr("x1", splitX).attr("x2", splitX).attr("y1", m.top).attr("y2", height - m.bottom)
      .attr("stroke", "#475569").attr("stroke-dasharray", "4,4");
    const band = d3.area().x((d) => x(d.ym)).y0((d) => y(d.expense_p10)).y1((d) => y(d.expense_p90)).curve(d3.curveMonotoneX);
    svg.append("path").datum(forecast).attr("fill", "#f43f5e").attr("fill-opacity", 0.2).attr("d", band);
  }

  const lineExp = d3.line().x((d) => x(d.ym)).y((d) => y(d.expense)).curve(d3.curveMonotoneX);
  const lineInc = d3.line().x((d) => x(d.ym)).y((d) => y(d.income)).curve(d3.curveMonotoneX);

  svg.append("path").datum(history).attr("fill", "none").attr("stroke", "#f43f5e").attr("stroke-width", 2).attr("d", lineExp);
  svg.append("path").datum(history).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 1.8).attr("d", lineInc);

  const bridge = history.length ? [history[history.length - 1], ...forecast] : forecast;
  svg.append("path").datum(bridge).attr("fill", "none").attr("stroke", "#f43f5e").attr("stroke-width", 2.4).attr("stroke-dasharray", "6,4").attr("d", lineExp);
  svg.append("path").datum(bridge).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 2.2).attr("stroke-dasharray", "6,4").attr("d", lineInc);

  svg.selectAll("circle").data(all).join("circle")
    .attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.expense)).attr("r", 3.2)
    .attr("fill", (d) => (d.isFc ? "#a78bfa" : "#f43f5e")).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${d.ym} ${d.isFc ? "(Forecast)" : "(Actual)"}</strong><br/>Income: <span class="pos">${fmtINR(d.income)}</span><br/>Expense: <span class="neg">${fmtINR(d.expense)}</span>` +
      (d.isFc ? `<br/>Likely spending: ${fmtCompact(d.expense_p10)} – ${fmtCompact(d.expense_p90)}` : "")
    ))
    .on("mouseleave", hideTip);
  wrapLegend(svg, [{ name: "Income", color: "#10b981" }, { name: "Spending", color: "#f43f5e" }, { name: "Forecast month", color: "#a78bfa" }], m.left, 14, width - m.left);
}

function drawMonteCarloNWChart(history, forecast) {
  const el = document.getElementById("chart-mc-nw");
  if (!el) return;
  el.innerHTML = "";
  const histPts = history.map((d) => ({ ym: d.ym, p50: d.net_worth, isFc: false }));
  const fcPts = forecast.map((d) => ({ ym: d.ym, p10: d.nw_p10, p50: d.nw_p50, p90: d.nw_p90, isFc: true }));
  const all = [...histPts, ...fcPts];
  if (!all.length) return;

  const width = Math.max(el.clientWidth, 520);
  const height = chartH(350);
  const m = { top: 24, right: 20, bottom: 40, left: 68 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scalePoint().domain(all.map((d) => d.ym)).range([m.left, width - m.right]);
  const vals = all.flatMap((d) => (d.isFc ? [d.p10, d.p50, d.p90] : [d.p50]));
  const ext = d3.extent(vals);
  const y = d3.scaleLinear().domain([Math.min(0, (ext[0] || 0) * 1.1), Math.max(1, (ext[1] || 1) * 1.1)]).nice().range([height - m.bottom, m.top]);

  const step = Math.max(1, Math.ceil(all.length / 10));
  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(all.filter((_, i) => i % step === 0).map((d) => d.ym)))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0))
    .attr("stroke", "#475569").attr("stroke-dasharray", "3,3");

  if (fcPts.length) {
    const area = d3.area().x((d) => x(d.ym)).y0((d) => y(d.p10)).y1((d) => y(d.p90)).curve(d3.curveMonotoneX);
    svg.append("path").datum(fcPts).attr("fill", "#38bdf8").attr("fill-opacity", 0.2).attr("d", area);
  }
  const line = d3.line().x((d) => x(d.ym)).y((d) => y(d.p50)).curve(d3.curveMonotoneX);
  svg.append("path").datum(histPts).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2.2).attr("d", line);
  const bridge = histPts.length ? [histPts[histPts.length - 1], ...fcPts] : fcPts;
  svg.append("path").datum(bridge).attr("fill", "none").attr("stroke", "#a78bfa").attr("stroke-width", 2.5).attr("stroke-dasharray", "6,3").attr("d", line);

  svg.selectAll("circle").data(fcPts).join("circle")
    .attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.p50)).attr("r", 3.5).attr("fill", "#a78bfa")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym} (Projected Net Worth)</strong><br/>Optimistic P90: <span class="pos">${fmtINR(d.p90)}</span><br/>Median P50: <span class="info">${fmtINR(d.p50)}</span><br/>Pessimistic P10: <span class="neg">${fmtINR(d.p10)}</span>`))
    .on("mouseleave", hideTip);
}

function renderCreditHealth(ch) {
  if (!ch || !ch.summary) return;
  const s = ch.summary;
  const badge = document.getElementById("cc-score-badge");
  if (badge) badge.textContent = `Credit Health Score: ${ch.score}/100`;

  document.getElementById("cc-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Credit Health Score</div><div class="kpi-value ${ch.score >= 70 ? "pos" : ch.score >= 45 ? "warn" : "neg"}">${ch.score} / 100</div><div class="kpi-sub">12M Repayment: ${s.r12_repay_pct}%</div></div>
    <div class="kpi"><div class="kpi-label">Current CC Debt</div><div class="kpi-value ${s.total_cc_debt > 0 ? "neg" : "pos"}">${fmtINR(s.total_cc_debt)}</div><div class="kpi-sub">${s.debt_to_cash_pct}% of liquid cash (${fmtCompact(s.liquid_assets)})</div></div>
    <div class="kpi"><div class="kpi-label">12M CC Spend Share</div><div class="kpi-value info">${s.cc_share_of_spend_pct}%</div><div class="kpi-sub">${fmtINR(s.r12_cc_spend)} charged</div></div>
    <div class="kpi"><div class="kpi-label">Lending on CCs</div><div class="kpi-value ${s.r12_cc_loan_to > 10000 ? "warn" : "pos"}">${fmtINR(s.r12_cc_loan_to)}</div><div class="kpi-sub">Latest mo: ${fmtINR(s.latest_cc_loan_to)}</div></div>
    <div class="kpi"><div class="kpi-label">12M CC Fees &amp; Losses</div><div class="kpi-value ${s.r12_cc_fees_losses > 5000 ? "neg" : "pos"}">${fmtINR(s.r12_cc_fees_losses)}</div><div class="kpi-sub">Surcharges &amp; payment losses</div></div>
  `;

  document.getElementById("cc-flags").innerHTML =
    (ch.flags || [])
      .map(
        (f) => `
      <div class="issue-card ${f.severity}">
        <div><span class="sev-tag sev-${f.severity}">${escapeHtml(f.severity)}</span><strong>${escapeHtml(f.title)}</strong></div>
        <div style="margin-top:4px;color:var(--text);font-size:13px">${escapeHtml(f.finding)}</div>
        <div style="margin-top:4px;color:var(--accent);font-size:12px"><strong>Action:</strong> ${escapeHtml(f.fix)}</div>
      </div>`
      )
      .join("") +
    (ch.strengths || [])
      .map((st) => `<div class="issue-card" style="border-left-color:#10b981"><strong class="pos">Strength:</strong> ${escapeHtml(st)}</div>`)
      .join("");

  const tbody = document.querySelector("#table-cc-cards tbody");
  tbody.innerHTML = (ch.cards || [])
    .map(
      (c) => `
    <tr class="clickable" data-acc="${escapeHtml(c.name)}">
      <td><strong>${escapeHtml(c.name)}</strong></td>
      <td class="num ${c.current_debt > 0 ? "neg" : "pos"}">${fmtINR(c.current_debt)}</td>
      <td class="num">${fmtINR(c.peak_debt)}<br/><span style="color:#8fa1c2;font-size:10px">${escapeHtml(c.peak_date)}</span></td>
      <td class="num">${fmtINR(c.r12_spend)}</td>
      <td class="num pos">${c.repay_pct}%</td>
    </tr>`
    )
    .join("");
  tbody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, account: tr.dataset.acc, exclude_transfers: "false", exclude_loans: "false" }, `Credit Card — ${tr.dataset.acc}`))
  );

  const el = document.getElementById("chart-cc-cats");
  el.innerHTML = "";
  const cats = ch.top_categories || [];
  if (!cats.length) { el.innerHTML = "<p class='card-hint'>No recent CC spend categories.</p>"; return; }
  const width = Math.max(el.clientWidth, 400);
  const height = chartH(290);
  const m = { top: 8, right: 78, bottom: 20, left: 145 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const y = d3.scaleBand().domain(cats.map((d) => d.category)).range([m.top, height - m.bottom]).padding(0.24);
  const x = d3.scaleLinear().domain([0, (d3.max(cats, (d) => d.amount) || 1) * 1.08]).range([m.left, width - m.right]);

  svg.append("g").attr("transform", `translate(${m.left - 4},0)`).call(d3.axisLeft(y).tickSize(0))
    .call((g) => g.select(".domain").remove()).selectAll("text").attr("fill", "#cbd5e1").style("font-size", "11px")
    .text((t) => (t.length > 18 ? t.slice(0, 17) + "…" : t));

  const gRows = svg.append("g").selectAll("g").data(cats).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.category)}</strong><br/>12M CC Spend: ${fmtINR(d.amount)}<br/><em style="color:#8fa1c2">Click to drill down</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category));

  gRows.append("rect").attr("x", m.left).attr("y", (d) => y(d.category))
    .attr("width", (d) => Math.max(2, x(d.amount) - m.left)).attr("height", y.bandwidth())
    .attr("fill", "#f43f5e").attr("fill-opacity", 0.85).attr("rx", 4);
  gRows.append("text").attr("x", (d) => x(d.amount) + 6).attr("y", (d) => y(d.category) + y.bandwidth() / 2 + 4)
    .attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "600").text((d) => fmtCompact(d.amount));
}

function drawMonthClustersChart(clusters) {
  const el = document.getElementById("chart-cluster-months");
  if (!el) return;
  el.innerHTML = "";
  const pts = clusters.months || [];
  if (!pts.length) return;

  const width = Math.max(el.clientWidth, 500);
  const height = chartH(350);
  const m = { top: 46, right: 20, bottom: 42, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const xCap = d3.quantile(pts.map((p) => p.income).sort(d3.ascending), 0.96) || 1;
  const yCap = d3.quantile(pts.map((p) => p.expense).sort(d3.ascending), 0.96) || 1;
  const x = d3.scaleLinear().domain([0, xCap * 1.15]).nice().range([m.left, width - m.right]);
  const y = d3.scaleLinear().domain([0, yCap * 1.15]).nice().range([height - m.bottom, m.top]);
  const r = d3.scaleSqrt().domain([0, d3.max(pts, (d) => d.count) || 1]).range([3.5, 11]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  const diagMax = Math.min(x.domain()[1], y.domain()[1]);
  svg.append("line").attr("x1", x(0)).attr("y1", y(0)).attr("x2", x(diagMax)).attr("y2", y(diagMax))
    .attr("stroke", "#475569").attr("stroke-dasharray", "4,4");

  svg.selectAll("circle").data(pts).join("circle")
    .attr("cx", (d) => x(Math.min(d.income, x.domain()[1])))
    .attr("cy", (d) => y(Math.min(d.expense, y.domain()[1])))
    .attr("r", (d) => r(d.count)).attr("fill", (d) => d.color).attr("fill-opacity", 0.78)
    .attr("stroke", "#0b1020").attr("stroke-width", 1).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${d.ym}</strong> · <span style="color:${d.color}">${escapeHtml(d.cluster_name)}</span><br/>Income: ${fmtINR(d.income)}<br/>Expense: ${fmtINR(d.expense)}<br/>Savings Rate: ${d.savings_rate}% (${d.count} txns)`
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));

  wrapLegend(svg, (clusters.month_summary || []).map((c) => ({ name: `${c.name} (${c.months})`, color: c.color })), m.left - 30, 14, width - m.left);
}

function drawCategoryClustersChart(cats) {
  const el = document.getElementById("chart-cluster-cats");
  if (!el) return;
  el.innerHTML = "";
  if (!cats.length) return;

  const width = Math.max(el.clientWidth, 500);
  const height = chartH(350);
  const m = { top: 28, right: 20, bottom: 42, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleLog().domain([Math.max(100, d3.min(cats, (d) => d.avg_monthly) || 100), (d3.max(cats, (d) => d.avg_monthly) || 1000) * 1.2]).range([m.left, width - m.right]);
  const y = d3.scaleLinear().domain([0, (d3.max(cats, (d) => d.cv) || 100) * 1.1]).nice().range([height - m.bottom, m.top]);
  const r = d3.scaleSqrt().domain([0, d3.max(cats, (d) => d.total) || 1]).range([5, 22]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(logTicks(x)).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");

  svg.selectAll("circle").data(cats).join("circle")
    .attr("cx", (d) => x(Math.max(100, d.avg_monthly))).attr("cy", (d) => y(d.cv))
    .attr("r", (d) => r(d.total)).attr("fill", (d) => d.color).attr("fill-opacity", 0.78)
    .attr("stroke", "#0b1020").attr("stroke-width", 1.2).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${escapeHtml(d.category)}</strong><br/>Cluster: <span style="color:${d.color}">${escapeHtml(d.cluster_name)}</span><br/>Avg / Active Mo: ${fmtINR(d.avg_monthly)}<br/>Volatility (CV): ${d.cv}%<br/>Total: ${fmtINR(d.total)} (${d.months_active} mos)`
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category));

  svg.selectAll("text.cat-lbl").data(cats.slice(0, 8)).join("text")
    .attr("x", (d) => x(Math.max(100, d.avg_monthly))).attr("y", (d) => y(d.cv) - r(d.total) - 3)
    .attr("text-anchor", "middle").attr("fill", "#e2e8f0").style("font-size", "10px").style("pointer-events", "none")
    .text((d) => d.category.slice(0, 14));
}

function drawCorrelationMatrix(labels, matrix) {
  const el = document.getElementById("chart-corr");
  if (!el) return;
  el.innerHTML = "";
  if (!labels.length) return;

  const width = Math.max(el.clientWidth, 460);
  const height = chartH(380);
  const m = { top: 82, right: 56, bottom: 16, left: 130 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(labels).range([m.left, width - m.right]).padding(0.06);
  const y = d3.scaleBand().domain(labels).range([m.top, height - m.bottom]).padding(0.06);
  const color = d3.scaleDiverging(d3.interpolateRdBu).domain([1, 0, -1]);

  svg.append("g").attr("transform", `translate(0,${m.top - 4})`)
    .call(d3.axisTop(x).tickSize(0)).call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px")
    .attr("transform", "rotate(-32)").style("text-anchor", "start")
    .text((t) => (t.length > 14 ? t.slice(0, 13) + "…" : t));
  svg.append("g").attr("transform", `translate(${m.left - 4},0)`)
    .call(d3.axisLeft(y).tickSize(0)).call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px")
    .text((t) => (t.length > 17 ? t.slice(0, 16) + "…" : t));

  const cells = svg.append("g").selectAll("g").data(matrix).join("g")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.x)} × ${escapeHtml(d.y)}</strong><br/>Pearson r = <strong>${d.r}</strong>`))
    .on("mouseleave", hideTip);

  cells.append("rect").attr("x", (d) => x(d.x)).attr("y", (d) => y(d.y))
    .attr("width", x.bandwidth()).attr("height", y.bandwidth()).attr("rx", 4)
    .attr("fill", (d) => color(d.r));

  cells.append("text")
    .attr("x", (d) => x(d.x) + x.bandwidth() / 2).attr("y", (d) => y(d.y) + y.bandwidth() / 2 + 3)
    .attr("text-anchor", "middle").attr("fill", (d) => (Math.abs(d.r) > 0.5 ? "#ffffff" : "#0b1020"))
    .style("font-size", "10px").style("font-weight", "600")
    .text((d) => d.r.toFixed(2));
}

/* ---------- TAB 5: INSIGHTS & ACCOUNT RECONCILIATION ---------- */
async function renderInsights() {
  const [ins, acc, behav] = await Promise.all([
    apiGet(`/api/insights?${queryParams()}`),
    apiGet("/api/accounts"),
    apiGet(`/api/behavioral-insights?${queryParams()}`),
  ]);
  renderBehavioralInsights(behav);

  document.getElementById("insight-cards").innerHTML = (ins.cards || [])
    .map(
      (c) => `
    <div class="insight-card ${c.severity || "info"}">
      <div class="kpi-label">${escapeHtml(c.title)}</div>
      <div class="insight-metric">${escapeHtml(c.metric)}</div>
      <div class="kpi-sub">${escapeHtml(c.detail)}</div>
    </div>`
    )
    .join("");

  drawParetoChart(ins.pareto || []);
  drawTxBucketsChart(ins.tx_buckets || []);
  drawAssetsDebtChart(acc.assets_vs_debt || []);

  const anomBody = document.querySelector("#table-anomalies tbody");
  anomBody.innerHTML = (ins.anomalies || [])
    .map(
      (a) => `
    <tr class="clickable" data-ym="${escapeHtml(a.ym)}" data-is-date="${a.is_date ? "1" : "0"}">
      <td><strong>${escapeHtml(a.ym)}</strong></td>
      <td class="num neg">${fmtINR(a.expense)}</td>
      <td class="num warn">${a.vs_avg_pct >= 0 ? "+" : ""}${a.vs_avg_pct}% (${a.z_score}σ)</td>
      <td>${a.top_drivers.map((d) => `${escapeHtml(d.category)} (${fmtCompact(d.amount)})`).join(", ")}</td>
    </tr>`
    )
    .join("") || `<tr><td colspan="4" class="card-hint">No outlier months detected in current scope.</td></tr>`;
  anomBody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => {
      if (tr.dataset.isDate === "1") openDrawer({ date: tr.dataset.ym, flow: "expense" }, `High-Spend Date — ${tr.dataset.ym}`);
      else openDrawer({ ym: tr.dataset.ym, flow: "expense" }, `Anomaly Month — ${tr.dataset.ym}`);
    })
  );

  const recBody = document.querySelector("#table-recurring tbody");
  recBody.innerHTML = (ins.recurring || [])
    .map(
      (r) => `
    <tr class="clickable" data-payee="${escapeHtml(r.payee)}">
      <td><strong>${escapeHtml(r.payee)}</strong></td>
      <td>${escapeHtml(r.category)}</td>
      <td class="num">${r.months_active}</td>
      <td class="num">${fmtINR(r.avg_amount)}</td>
      <td class="num neg">${fmtINR(r.total_spent)}</td>
    </tr>`
    )
    .join("");
  recBody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => openDrawer({ payee: tr.dataset.payee, flow: "expense" }, `Payee — ${tr.dataset.payee}`))
  );

  drawAccountsBarChart(acc.accounts || []);

  const accBody = document.querySelector("#table-accounts tbody");
  accBody.innerHTML = (acc.accounts || [])
    .map(
      (a) => `
    <tr class="clickable" data-acc="${escapeHtml(a.name)}">
      <td><strong>${escapeHtml(a.name)}</strong></td>
      <td>${escapeHtml(a.account_type)}</td>
      <td>${escapeHtml(a.opening_date)}</td>
      <td class="num">${fmtINR(a.signed_initial_balance)}</td>
      <td class="num ${a.transactions_net >= 0 ? "pos" : "neg"}">${fmtINR(a.transactions_net)}</td>
      <td class="num ${a.computed_balance >= 0 ? "pos" : "neg"}"><strong>${fmtINR(a.computed_balance)}</strong></td>
      <td class="num">${fmtINR(a.budgetpulse_balance)}</td>
      <td class="num ${Math.abs(a.reconciliation_diff) > 1 ? "warn" : ""}">${fmtINR(a.reconciliation_diff)}</td>
      <td class="num">${a.tx_count.toLocaleString()}</td>
    </tr>`
    )
    .join("");
  accBody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, account: tr.dataset.acc, exclude_transfers: "false", exclude_loans: "false" }, `Account — ${tr.dataset.acc}`))
  );
}

const DONUT_LEGEND_W = 176;

/** The largest radius that leaves room for the legend. On very narrow panels the donut goes first. */
function donutRadius(width, height, pad) {
  const full = Math.min(width, height) / 2 - pad, beside = (width - DONUT_LEGEND_W - 30) / 2;
  return beside >= 80 ? Math.min(full, beside) : full;
}

/** Draw a legend beside a donut when there is room (see donutRadius). Returns the x position for the donut's centre. */
function donutLegend(svg, width, height, radius, items) {
  const legendW = DONUT_LEGEND_W;
  if (width < radius * 2 + legendW + 30) return width / 2;
  const cx = (width - legendW - 24) / 2, x = cx + radius + 24, total = d3.sum(items, (d) => d.value) || 1;
  const step = Math.min(23, (height - 16) / items.length), y0 = height / 2 - (step * (items.length - 1)) / 2;
  const rows = svg.append("g").attr("class", "donut-legend").selectAll("g").data(items).join("g").attr("transform", (_, i) => `translate(${x},${y0 + i * step})`);
  rows.append("rect").attr("y", -8).attr("width", 10).attr("height", 10).attr("rx", 2).attr("fill", (d) => d.color);
  rows.append("text").attr("x", 16).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "11px").text((d) => (d.name.length > 19 ? `${d.name.slice(0, 18)}…` : d.name));
  rows.append("text").attr("x", legendW - 4).attr("y", 1).attr("text-anchor", "end").attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "700").text((d) => `${((d.value / total) * 100).toFixed(1)}%`);
  return cx;
}

function drawPieOrDonut(containerId, focusNode, { isDonut = true, height: fullHeight = 420, onSelect }) {
  const height = chartH(fullHeight);
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const kids = focusNode.children || [];
  if (!kids.length) { el.innerHTML = "<p class='card-hint'>No data at this level.</p>"; return; }

  const top = kids.slice(0, 10);
  const rest = kids.slice(10);
  const slices = top.map((n, i) => ({ name: n.data.name, value: n.value, node: n, color: PALETTE[i % PALETTE.length] }));
  if (rest.length === 1) {
    slices.push({ name: rest[0].data.name, value: rest[0].value, node: rest[0], color: "#64748b" });
  } else if (rest.length) {
    const otherLabel = `Other (${rest.length})`;
    const otherNode = makeOtherGroupNode(focusNode, rest, otherLabel);
    slices.push({ name: otherLabel, value: otherNode.value, node: otherNode, color: "#64748b" });
  }

  const width = Math.max(el.clientWidth, 360);
  const radius = donutRadius(width, height, 22);
  const innerR = isDonut ? radius * 0.56 : 0;
  const total = focusNode.value || 1;

  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const cx = donutLegend(svg, width, height, radius, slices);
  const g = svg.append("g").attr("transform", `translate(${cx},${height / 2})`);

  const pie = d3.pie().value((d) => d.value).sort(null).padAngle(isDonut ? 0.015 : 0.008);
  const arc = d3.arc().innerRadius(innerR).outerRadius(radius).cornerRadius(isDonut ? 5 : 2);
  const arcHover = d3.arc().innerRadius(innerR).outerRadius(radius + 9).cornerRadius(isDonut ? 6 : 3);
  const labelArc = d3.arc().innerRadius(innerR + (radius - innerR) * 0.62).outerRadius(innerR + (radius - innerR) * 0.62);

  let centerTitle = null, centerVal = null, centerSub = null;
  if (isDonut) {
    centerTitle = g.append("text").attr("text-anchor", "middle").attr("dy", "-1.5em").attr("fill", "#8fa1c2").style("font-size", "11px").text(focusNode.data.name.slice(0, 22));
    centerVal = g.append("text").attr("text-anchor", "middle").attr("dy", "0.25em").attr("fill", "#e6edf7").style("font-size", "20px").style("font-weight", "700").text(fmtCompact(total));
    centerSub = g.append("text").attr("text-anchor", "middle").attr("dy", "1.7em").attr("fill", "#38bdf8").style("font-size", "11px").text(`${kids.length} items${state.isPrintMode ? "" : " · click to drill"}`);
  }

  const paths = g.selectAll("path").data(pie(slices)).join("path")
    .attr("fill", (d) => d.data.color).attr("fill-opacity", 0.9)
    .attr("stroke", "#0b1020").attr("stroke-width", 1.5)
    .style("cursor", (d) => (d.data.node ? "pointer" : "default"))
    .on("mouseenter", function (_, d) {
      d3.select(this).transition().duration(140).attr("d", arcHover).attr("fill-opacity", 1);
      if (isDonut) {
        centerTitle.text(d.data.name.slice(0, 22));
        centerVal.text(fmtCompact(d.data.value));
        centerSub.text(`${((d.data.value / total) * 100).toFixed(1)}% of total`);
      }
    })
    .on("mousemove", (evt, d) => {
      const pct = ((d.data.value / total) * 100).toFixed(1);
      showTip(evt, `<strong>${escapeHtml(d.data.name)}</strong><br/>${fmtINR(d.data.value)} (${pct}%)<br/><em style="color:#8fa1c2">${d.data.node ? "Click to drill down" : "See full list on right"}</em>`);
    })
    .on("mouseleave", function () {
      d3.select(this).transition().duration(140).attr("d", arc).attr("fill-opacity", 0.9);
      hideTip();
      if (isDonut) {
        centerTitle.text(focusNode.data.name.slice(0, 22));
        centerVal.text(fmtCompact(total));
        centerSub.text(`${kids.length} items${state.isPrintMode ? "" : " · click to drill"}`);
      }
    })
    .on("click", (_, d) => { if (d.data.node && onSelect) onSelect(d.data.node); });

  if (state.isPrintMode) {
    paths.attr("d", arc);
  } else {
    paths.transition().duration(420).attrTween("d", (d) => {
      const interp = d3.interpolate({ startAngle: d.startAngle, endAngle: d.startAngle }, d);
      return (t) => arc(interp(t));
    });
  }

  g.selectAll("text.slice-pct").data(pie(slices)).join("text")
    .attr("class", "slice-pct").attr("transform", (d) => `translate(${labelArc.centroid(d)})`)
    .attr("text-anchor", "middle").attr("dy", "0.35em").attr("fill", "#0b1020")
    .style("font-size", "11px").style("font-weight", "700").style("pointer-events", "none")
    .text((d) => ((d.data.value / total) * 100 >= 5.5 ? `${((d.data.value / total) * 100).toFixed(0)}%` : ""));
}

function drawDrillBarChart(containerId, focusNode, { height: fullHeight = 420, maxBars = 12, includeOther = false, onSelect }) {
  const height = chartH(fullHeight);
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const allKids = focusNode.children || [];
  if (!allKids.length) { el.innerHTML = "<p class='card-hint'>No data at this level.</p>"; return; }

  let kids = maxBars ? allKids.slice(0, maxBars) : [...allKids];
  if (maxBars && includeOther && allKids.length > maxBars) {
    const rest = allKids.slice(maxBars);
    kids.push(makeOtherGroupNode(focusNode, rest, `Other (${rest.length}) ›`));
  }

  const total = focusNode.value || 1;
  const width = Math.max(el.clientWidth, 420);
  const chartHeight = maxBars ? height : Math.max(height, kids.length * 30 + 36);
  el.style.maxHeight = maxBars ? "" : "480px";
  el.style.overflowY = maxBars ? "" : "auto";
  const m = { top: 12, right: 118, bottom: 24, left: 155 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${chartHeight}`).style("width", "100%");

  const y = d3.scaleBand().domain(kids.map((d) => d.data.name)).range([m.top, chartHeight - m.bottom]).padding(0.24);
  const x = d3.scaleLinear().domain([0, (d3.max(kids, (d) => d.value) || 1) * 1.05]).range([m.left, width - m.right]);

  svg.append("g").attr("transform", `translate(${m.left - 4},0)`)
    .call(d3.axisLeft(y).tickSize(0)).call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#cbd5e1").style("font-size", "11px")
    .text((t) => (t.length > 20 ? t.slice(0, 19) + "…" : t));

  const rows = svg.append("g").selectAll("g").data(kids).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => {
      const pct = ((d.value / total) * 100).toFixed(1);
      showTip(evt, `<strong>${escapeHtml(d.data.name)}</strong><br/>${fmtINR(d.value)} (${pct}%)<br/><em style="color:#8fa1c2">${d.children ? "Click to drill down" : "Click to inspect transactions"}</em>`);
    })
    .on("mouseleave", hideTip)
    .on("click", (_, d) => onSelect && onSelect(d));

  rows.append("rect")
    .attr("x", m.left).attr("y", (d) => y(d.data.name))
    .attr("width", Math.max(0, width - m.left - m.right)).attr("height", y.bandwidth())
    .attr("fill", "#1e293b").attr("rx", 5);

  const barRects = rows.append("rect")
    .attr("x", m.left).attr("y", (d) => y(d.data.name))
    .attr("height", y.bandwidth()).attr("rx", 5)
    .attr("fill", (d, i) => (d.data.level === "other_group" ? "#64748b" : PALETTE[i % PALETTE.length])).attr("fill-opacity", 0.88);
  if (state.isPrintMode) {
    barRects.attr("width", (d) => Math.max(2, x(d.value) - m.left));
  } else {
    barRects.attr("width", 0).transition().duration(380).attr("width", (d) => Math.max(2, x(d.value) - m.left));
  }

  rows.append("text")
    .attr("x", (d) => x(d.value) + 8)
    .attr("y", (d) => y(d.data.name) + y.bandwidth() / 2 + 4)
    .attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "600")
    .text((d) => `${fmtCompact(d.value)} (${((d.value / total) * 100).toFixed(1)}%)`);
}

function drawAccountsBarChart(accounts) {
  const el = document.getElementById("chart-accounts-bar");
  const tbody = document.querySelector("#table-active-accounts tbody");
  if (!el) return;
  el.innerHTML = "";

  const active = accounts.filter((a) => Math.abs(a.budgetpulse_balance) >= 1);
  const assets = active.filter((a) => a.budgetpulse_balance > 0).sort((a, b) => b.budgetpulse_balance - a.budgetpulse_balance);
  const debts = active.filter((a) => a.budgetpulse_balance < 0).sort((a, b) => a.budgetpulse_balance - b.budgetpulse_balance);
  const totalAssets = d3.sum(assets, (a) => a.budgetpulse_balance);
  const totalDebt = d3.sum(debts, (a) => Math.abs(a.budgetpulse_balance));
  const netWorth = totalAssets - totalDebt;

  if (tbody) {
    const ordered = [...assets, ...debts];
    tbody.innerHTML =
      ordered
        .map((a) => {
          const isPos = a.budgetpulse_balance >= 0;
          const denom = isPos ? (totalAssets || 1) : (totalDebt || 1);
          const share = ((Math.abs(a.budgetpulse_balance) / denom) * 100).toFixed(1);
          return `
          <tr class="clickable" data-acc="${escapeHtml(a.name)}">
            <td><strong>${escapeHtml(a.name)}</strong><br/><span style="color:#8fa1c2;font-size:10px">Last: ${escapeHtml(a.last_tx_date)}</span></td>
            <td><span class="pill" style="background:${isPos ? "rgba(16,185,129,0.16);color:#10b981" : "rgba(244,63,94,0.16);color:#f43f5e"}">${isPos ? "Asset" : "Credit"}</span></td>
            <td class="num ${isPos ? "pos" : "neg"}"><strong>${fmtINR(a.budgetpulse_balance)}</strong></td>
            <td class="num">${share}%</td>
          </tr>`;
        })
        .join("") +
      `<tr style="background:var(--bg-elev);font-weight:700">
        <td colspan="2">Net Worth (Assets ${fmtCompact(totalAssets)} − Debt ${fmtCompact(totalDebt)})</td>
        <td class="num ${netWorth >= 0 ? "info" : "neg"}" colspan="2">${fmtINR(netWorth)}</td>
      </tr>`;
    tbody.querySelectorAll("tr.clickable").forEach((tr) =>
      tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, account: tr.dataset.acc, exclude_transfers: "false", exclude_loans: "false" }, `Account — ${tr.dataset.acc}`))
    );
  }

  if (!active.length) { el.innerHTML = "<p class='card-hint'>No non-zero account balances.</p>"; return; }

  // Build Waterfall steps: Assets stepping up -> Debts stepping down -> Net Worth total
  const steps = [];
  let running = 0;
  assets.forEach((a) => {
    const start = running;
    running += a.budgetpulse_balance;
    steps.push({ label: a.name, delta: a.budgetpulse_balance, y0: start, y1: running, kind: "asset", acc: a });
  });
  debts.forEach((a) => {
    const start = running;
    running += a.budgetpulse_balance;
    steps.push({ label: a.name, delta: a.budgetpulse_balance, y0: start, y1: running, kind: "debt", acc: a });
  });
  steps.push({ label: "Net Worth", delta: netWorth, y0: 0, y1: netWorth, kind: "total", acc: null });

  const width = Math.max(el.clientWidth, 560);
  const height = chartH(325);
  const m = { top: 26, right: 18, bottom: 68, left: 62 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(steps.map((d) => d.label)).range([m.left, width - m.right]).padding(0.28);
  const allVals = steps.flatMap((d) => [d.y0, d.y1, 0]);
  const ext = d3.extent(allVals);
  const y = d3.scaleLinear().domain([ext[0] * 1.18, ext[1] * 1.18]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px")
    .attr("transform", "rotate(-26)").style("text-anchor", "end")
    .text((t) => (t.length > 15 ? t.slice(0, 14) + "…" : t));
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0))
    .attr("stroke", "#475569").attr("stroke-width", 1.3);

  // Connector lines between consecutive waterfall bars
  for (let i = 0; i < steps.length - 1; i++) {
    const cur = steps[i], nxt = steps[i + 1];
    svg.append("line")
      .attr("x1", x(cur.label) + x.bandwidth()).attr("x2", x(nxt.label))
      .attr("y1", y(cur.y1)).attr("y2", y(cur.y1))
      .attr("stroke", "#475569").attr("stroke-dasharray", "3,3");
  }

  const bars = svg.append("g").selectAll("g").data(steps).join("g")
    .style("cursor", (d) => (d.acc ? "pointer" : "default"))
    .on("mousemove", (evt, d) => showTip(evt,
      `<strong>${escapeHtml(d.label)}</strong><br/>Balance: <span class="${d.delta >= 0 ? "pos" : "neg"}">${fmtINR(d.delta)}</span>` +
      (d.acc ? `<br/>Running Total: ${fmtINR(d.y1)}<br/><em style="color:#8fa1c2">Click to view transactions</em>` : "")
    ))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => { if (d.acc) openDrawer({ ...ALL_TIME, account: d.acc.name, exclude_transfers: "false", exclude_loans: "false" }, `Account — ${d.acc.name}`); });

  bars.append("rect")
    .attr("x", (d) => x(d.label))
    .attr("y", (d) => y(Math.max(d.y0, d.y1)))
    .attr("width", x.bandwidth())
    .attr("height", (d) => Math.max(3, Math.abs(y(d.y0) - y(d.y1))))
    .attr("rx", 5)
    .attr("fill", (d) => (d.kind === "asset" ? "#10b981" : d.kind === "debt" ? "#f43f5e" : (d.delta >= 0 ? "#38bdf8" : "#a78bfa")));

  bars.append("text")
    .attr("x", (d) => x(d.label) + x.bandwidth() / 2)
    .attr("y", (d) => (d.delta >= 0 ? y(Math.max(d.y0, d.y1)) - 6 : y(Math.min(d.y0, d.y1)) + 13))
    .attr("text-anchor", "middle").attr("fill", "#e2e8f0").style("font-size", "10px").style("font-weight", "700")
    .text((d) => fmtCompact(d.delta));
}

function drawYearlyComboChart(yearly) {
  const el = document.getElementById("chart-yearly-evo");
  if (!el) return;
  el.innerHTML = "";
  if (!yearly.length) { el.innerHTML = "<p class='card-hint'>No yearly data.</p>"; return; }

  const width = Math.max(el.clientWidth, 480);
  const height = chartH(320);
  const m = { top: 24, right: 48, bottom: 36, left: 62 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(yearly.map((d) => String(d.year))).range([m.left, width - m.right]).padding(0.24);
  const y = d3.scaleLinear().domain([0, (d3.max(yearly, (d) => Math.max(d.income, d.expense)) || 1) * 1.12]).nice().range([height - m.bottom, m.top]);
  const ySR = d3.scaleLinear().domain([-60, 60]).range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${width - m.right},0)`).call(d3.axisRight(ySR).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#a78bfa");

  const bw = Math.max(2, x.bandwidth() / 2);
  const g = svg.append("g").selectAll("g").data(yearly).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.year}</strong><br/>Income: <span class="pos">${fmtINR(d.income)}</span><br/>Expense: <span class="neg">${fmtINR(d.expense)}</span><br/>Savings Rate: <strong>${d.savings_rate}%</strong><br/><em style="color:#8fa1c2">Click to filter to ${d.year}</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => {
      const yrSel = document.getElementById("filter-year");
      yrSel.value = String(d.year);
      yrSel.dispatchEvent(new Event("change"));
    });

  g.append("rect").attr("x", (d) => x(String(d.year))).attr("y", (d) => y(d.income))
    .attr("width", bw).attr("height", (d) => Math.max(0, y(0) - y(d.income))).attr("fill", "#10b981").attr("opacity", 0.8).attr("rx", 2);
  g.append("rect").attr("x", (d) => x(String(d.year)) + bw).attr("y", (d) => y(d.expense))
    .attr("width", bw).attr("height", (d) => Math.max(0, y(0) - y(d.expense))).attr("fill", "#f43f5e").attr("opacity", 0.82).attr("rx", 2);

  const lineSR = d3.line().x((d) => x(String(d.year)) + x.bandwidth() / 2).y((d) => ySR(Math.max(-60, Math.min(60, d.savings_rate)))).curve(d3.curveMonotoneX);
  svg.append("path").datum(yearly).attr("fill", "none").attr("stroke", "#a78bfa").attr("stroke-width", 2.2).attr("d", lineSR);
  svg.append("g").selectAll("circle").data(yearly).join("circle")
    .attr("cx", (d) => x(String(d.year)) + x.bandwidth() / 2).attr("cy", (d) => ySR(Math.max(-60, Math.min(60, d.savings_rate))))
    .attr("r", 3.5).attr("fill", "#a78bfa");
}

function drawSurplusDivergingChart(cf) {
  const el = document.getElementById("chart-surplus");
  if (!el) return;
  el.innerHTML = "";
  const data = cf.slice(-36);
  if (!data.length) { el.innerHTML = "<p class='card-hint'>No monthly data.</p>"; return; }

  const width = Math.max(el.clientWidth, 480);
  const height = chartH(320);
  const m = { top: 18, right: 18, bottom: 38, left: 64 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(data.map((d) => d.ym)).range([m.left, width - m.right]).padding(0.2);
  const maxAbs = d3.max(data, (d) => Math.abs(d.net)) || 1;
  const y = d3.scaleLinear().domain([-maxAbs * 1.1, maxAbs * 1.1]).nice().range([height - m.bottom, m.top]);

  const step = Math.max(1, Math.ceil(data.length / 8));
  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(data.filter((_, i) => i % step === 0).map((d) => d.ym)))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#475569");

  svg.append("g").selectAll("rect").data(data).join("rect")
    .attr("x", (d) => x(d.ym)).attr("y", (d) => (d.net >= 0 ? y(d.net) : y(0)))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(2, Math.abs(y(d.net) - y(0))))
    .attr("fill", (d) => (d.net >= 0 ? "#10b981" : "#f43f5e")).attr("opacity", fadeOf).attr("rx", 3).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym}</strong><br/>Net ${d.net >= 0 ? "Surplus" : "Deficit"}: <span class="${d.net >= 0 ? "pos" : "neg"}">${fmtINR(d.net)}</span><br/>Income: ${fmtINR(d.income)} · Expense: ${fmtINR(d.expense)}`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));
}

function drawParetoChart(pareto) {
  const el = document.getElementById("chart-pareto");
  if (!el) return;
  el.innerHTML = "";
  if (!pareto.length) { el.innerHTML = "<p class='card-hint'>No expense data for Pareto curve.</p>"; return; }

  const width = Math.max(el.clientWidth, 680);
  const height = chartH(330);
  const m = { top: 20, right: 54, bottom: 72, left: 66 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(pareto.map((d) => d.category)).range([m.left, width - m.right]).padding(0.22);
  const y = d3.scaleLinear().domain([0, (d3.max(pareto, (d) => d.amount) || 1) * 1.12]).nice().range([height - m.bottom, m.top]);
  const yPct = d3.scaleLinear().domain([0, 100]).range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px")
    .attr("transform", "rotate(-32)").style("text-anchor", "end")
    .text((t) => (t.length > 16 ? t.slice(0, 15) + "…" : t));
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#38bdf8");
  svg.append("g").attr("transform", `translate(${width - m.right},0)`).call(d3.axisRight(yPct).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#f59e0b");

  // 80% threshold line
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", yPct(80)).attr("y2", yPct(80))
    .attr("stroke", "#f43f5e").attr("stroke-dasharray", "5,4").attr("stroke-opacity", 0.8);

  svg.append("g").selectAll("rect").data(pareto).join("rect")
    .attr("x", (d) => x(d.category)).attr("y", (d) => y(d.amount))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.amount)))
    .attr("fill", (d) => (d.cum_pct <= 82 ? "#38bdf8" : "#64748b")).attr("rx", 4).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.category)}</strong><br/>Spend: ${fmtINR(d.amount)}<br/>Cumulative Share: <span class="warn">${d.cum_pct}%</span><br/><em style="color:#8fa1c2">Click to drill down</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category));

  const cumLine = d3.line().x((d) => x(d.category) + x.bandwidth() / 2).y((d) => yPct(d.cum_pct)).curve(d3.curveMonotoneX);
  svg.append("path").datum(pareto).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.4).attr("d", cumLine);
  svg.append("g").selectAll("circle").data(pareto).join("circle")
    .attr("cx", (d) => x(d.category) + x.bandwidth() / 2).attr("cy", (d) => yPct(d.cum_pct))
    .attr("r", 3.8).attr("fill", "#f59e0b");
}

function drawCategoryTrendsChart(trends, years) {
  const el = document.getElementById("chart-cat-trends");
  if (!el) return;
  el.innerHTML = "";
  if (!trends || !trends.length || !years || !years.length) {
    el.innerHTML = "<p class='card-hint'>No trend data available for current filters.</p>";
    return;
  }

  // Responsive HTML legend pills (no horizontal SVG clipping)
  const legendBar = document.createElement("div");
  legendBar.style.cssText = "display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;";
  el.appendChild(legendBar);

  const width = Math.max(el.clientWidth || 720, 680);
  const height = chartH(310);
  const m = { top: 14, right: 130, bottom: 34, left: 68 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scalePoint().domain(years.map(String)).range([m.left, width - m.right]).padding(0.2);
  const maxY = d3.max(trends, (tr) => d3.max(tr.series, (d) => d.value)) || 1;
  const y = d3.scaleLinear().domain([0, maxY * 1.12]).nice().range([height - m.bottom, m.top]);

  // Subtle horizontal gridlines
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickSize(-(width - m.left - m.right)).tickFormat(""))
    .call((g) => g.select(".domain").remove())
    .selectAll("line").attr("stroke", "#1e293b").attr("stroke-dasharray", "3,3");

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "11px");
  svg.append("g").attr("transform", `translate(${m.left},0)`)
    .call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  const line = d3.line().x((d) => x(String(d.year))).y((d) => y(d.value)).curve(d3.curveMonotoneX);
  const seriesGroups = [];
  const endY = spreadLabels(trends.map((tr) => y(tr.series[tr.series.length - 1].value)), 13, height - m.bottom);
  svg.append("g").selectAll("text").data(trends).join("text").attr("x", width - m.right + 4).attr("y", (_, i) => endY[i] + 4)
    .attr("fill", (_, i) => PALETTE[i % PALETTE.length]).style("font-size", "11px").style("font-weight", "600").text((tr) => (tr.category.length > 19 ? `${tr.category.slice(0, 18)}…` : tr.category));

  trends.forEach((tr, i) => {
    const col = PALETTE[i % PALETTE.length];
    const sg = svg.append("g").attr("class", `trend-series-${i}`);
    sg.append("path").datum(tr.series).attr("fill", "none").attr("stroke", col).attr("stroke-width", 2.4).attr("d", line);
    sg.selectAll("circle").data(tr.series).join("circle")
      .attr("cx", (d) => x(String(d.year))).attr("cy", (d) => y(d.value)).attr("r", 3.6)
      .attr("fill", col).attr("stroke", "#0b1020").attr("stroke-width", 1).style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(tr.category)} (${d.year})</strong><br/>${fmtINR(d.value)}<br/><em style="color:#8fa1c2">Click legend to drill down</em>`))
      .on("mouseleave", hideTip)
      .on("click", () => jumpToCategoryDrilldown(tr.category, state.drillFlow));
    seriesGroups.push(sg);

    const pill = document.createElement("span");
    pill.className = "viz-pill";
    pill.style.cssText = "display:inline-flex;align-items:center;gap:6px;padding:4px 9px;";
    pill.innerHTML = `<span class="swatch" style="background:${col}"></span>${escapeHtml(tr.category)}`;
    pill.onmouseenter = () => seriesGroups.forEach((g, idx) => g.attr("opacity", idx === i ? 1 : 0.18));
    pill.onmouseleave = () => seriesGroups.forEach((g) => g.attr("opacity", 1));
    pill.onclick = () => jumpToCategoryDrilldown(tr.category, state.drillFlow);
    legendBar.appendChild(pill);
  });
}

function drawTxBucketsChart(buckets) {
  const el = document.getElementById("chart-tx-hist");
  if (!el) return;
  el.innerHTML = "";
  if (!buckets.length) return;

  const width = Math.max(el.clientWidth, 480);
  const height = chartH(320);
  const m = { top: 24, right: 62, bottom: 42, left: 56 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(buckets.map((d) => d.bucket)).range([m.left, width - m.right]).padding(0.24);
  const yCnt = d3.scaleLinear().domain([0, (d3.max(buckets, (d) => d.count) || 1) * 1.15]).nice().range([height - m.bottom, m.top]);
  const yTot = d3.scaleLinear().domain([0, (d3.max(buckets, (d) => d.total) || 1) * 1.15]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(yCnt).ticks(5)).selectAll("text").attr("fill", "#38bdf8");
  svg.append("g").attr("transform", `translate(${width - m.right},0)`).call(d3.axisRight(yTot).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#f59e0b");

  svg.append("g").selectAll("rect").data(buckets).join("rect")
    .attr("x", (d) => x(d.bucket)).attr("y", (d) => yCnt(d.count))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, yCnt(0) - yCnt(d.count)))
    .attr("fill", "#38bdf8").attr("fill-opacity", 0.78).attr("rx", 4)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.bucket}</strong><br/>Transactions: <span class="info">${d.count.toLocaleString()}</span><br/>Total Spend: <span class="warn">${fmtINR(d.total)}</span>`))
    .on("mouseleave", hideTip);

  const line = d3.line().x((d) => x(d.bucket) + x.bandwidth() / 2).y((d) => yTot(d.total)).curve(d3.curveMonotoneX);
  svg.append("path").datum(buckets).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.4).attr("d", line);
  svg.append("g").selectAll("circle").data(buckets).join("circle")
    .attr("cx", (d) => x(d.bucket) + x.bandwidth() / 2).attr("cy", (d) => yTot(d.total))
    .attr("r", 4).attr("fill", "#f59e0b");
}

function drawAssetsDebtChart(series) {
  const el = document.getElementById("chart-assets-debt");
  if (!el) return;
  el.innerHTML = "";
  if (!series.length) return;

  const width = Math.max(el.clientWidth, 680);
  const height = chartH(290);
  const m = { top: 22, right: 20, bottom: 36, left: 66 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scalePoint().domain(series.map((d) => d.ym)).range([m.left, width - m.right]);
  const maxY = d3.max(series, (d) => Math.max(d.assets, d.debt)) || 1;
  const y = d3.scaleLinear().domain([0, maxY * 1.12]).nice().range([height - m.bottom, m.top]);

  const step = Math.max(1, Math.ceil(series.length / 10));
  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`)
    .call(d3.axisBottom(x).tickValues(series.filter((_, i) => i % step === 0).map((d) => d.ym)))
    .selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  const areaA = d3.area().x((d) => x(d.ym)).y0(y(0)).y1((d) => y(d.assets)).curve(d3.curveMonotoneX);
  const areaD = d3.area().x((d) => x(d.ym)).y0(y(0)).y1((d) => y(d.debt)).curve(d3.curveMonotoneX);
  svg.append("path").datum(series).attr("fill", "#10b981").attr("fill-opacity", 0.28).attr("stroke", "#10b981").attr("stroke-width", 2).attr("d", areaA);
  svg.append("path").datum(series).attr("fill", "#f43f5e").attr("fill-opacity", 0.32).attr("stroke", "#f43f5e").attr("stroke-width", 2).attr("d", areaD);

  svg.append("g").selectAll("circle").data(series).join("circle")
    .attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.assets)).attr("r", 2.8).attr("fill", "#10b981")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym}</strong><br/>Liquid Assets: <span class="pos">${fmtINR(d.assets)}</span><br/>Credit Card Debt: <span class="neg">${fmtINR(d.debt)}</span><br/>Net Worth: <span class="info">${fmtINR(d.net)}</span>`))
    .on("mouseleave", hideTip);
}

/* ---------- D3 GALLERY CHARTS ---------- */
function drawCirclePack(focusNode, containerId = "chart-drilldown", flow = "expense") {
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const kids = focusNode.children || [];
  if (!kids.length) { el.innerHTML = "<p class='card-hint'>No items at this level.</p>"; return; }

  const width = Math.max(el.clientWidth, 620);
  const height = chartH(470);
  const sub = d3.hierarchy({ name: focusNode.data.name, children: kids.map((c) => c.data) })
    .sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  d3.pack().size([width, height]).padding(4)(sub);

  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const nodes = sub.descendants().filter((d) => d.depth > 0 && d.depth <= 2);

  const g = svg.selectAll("g").data(nodes).join("g")
    .attr("transform", (d) => `translate(${d.x},${d.y})`).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.data.name)}</strong><br/>${fmtINR(d.value)}<br/><em style="color:#8fa1c2">Click to drill down</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => {
      const path = d.ancestors().reverse().slice(1).map((x) => x.data.name);
      let cur = focusNode;
      for (const nm of path) {
        const nxt = (cur.children || []).find((c) => c.data.name === nm);
        if (nxt) cur = nxt;
      }
      handleDrillSelect(cur, flow);
    });

  g.append("circle")
    .attr("r", (d) => d.r)
    .attr("fill", (d) => { let a = d; while (a.depth > 1) a = a.parent; const idx = (sub.children || []).indexOf(a); return PALETTE[Math.max(0, idx) % PALETTE.length]; })
    .attr("fill-opacity", (d) => (d.depth === 1 ? 0.25 : 0.78))
    .attr("stroke", (d) => { let a = d; while (a.depth > 1) a = a.parent; const idx = (sub.children || []).indexOf(a); return PALETTE[Math.max(0, idx) % PALETTE.length]; })
    .attr("stroke-width", (d) => (d.depth === 1 ? 1.8 : 0.8));

  g.filter((d) => d.depth === 1 && d.r > 26).append("text")
    .attr("text-anchor", "middle").attr("dy", "-0.2em").attr("fill", "#f8fafc")
    .style("font-size", "11px").style("font-weight", "700").style("pointer-events", "none")
    .text((d) => d.data.name.slice(0, Math.max(4, Math.floor(d.r / 3.8))));
  g.filter((d) => d.depth === 1 && d.r > 32).append("text")
    .attr("text-anchor", "middle").attr("dy", "1.1em").attr("fill", "#cbd5e1")
    .style("font-size", "10px").style("pointer-events", "none")
    .text((d) => fmtCompact(d.value));
}

async function renderGallery() {
  const g = await apiGet(`/api/d3-gallery?${queryParams()}`);
  drawStreamgraph(g.streamgraph || [], g.stream_keys || []);
  drawRadialSeasonality(g.radial || []);
  drawSlopegraph(g.slopegraph || [], g.slopegraph_periods || ["Prior 12M", "Recent 12M"]);
  drawCalendarGrid(g.calendar_year, g.calendar_days || []);
  drawChordDiagram(g.chord || {});
  drawDumbbellChart(g.dumbbell || []);
  document.getElementById("chart-calendar-grid").closest(".card").dataset.scopeNote = `Whole year ${g.calendar_year}`;
  document.getElementById("chart-dumbbell").closest(".card").dataset.scopeNote = state.month === "ALL" ? "" : `Last ${g.dumbbell_months} months`;
  if (window.updateScopeBadges) window.updateScopeBadges();
  drawNormalizedShareChart(g.streamgraph || [], g.stream_keys || []);
  drawYearlyBoxplots(g.boxplots || []);
}

function drawStreamgraph(rows, keys) {
  const el = document.getElementById("chart-streamgraph");
  if (!el) return;
  el.innerHTML = "";
  if (!rows.length || !keys.length) return;

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(350);
  const m = { top: 32, right: 20, bottom: 32, left: 20 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const stack = d3.stack().keys(keys).offset(d3.stackOffsetWiggle).order(d3.stackOrderInsideOut);
  const series = stack(rows);

  const x = d3.scalePoint().domain(rows.map((r) => String(r.year))).range([m.left, width - m.right]);
  const y = d3.scaleLinear()
    .domain([d3.min(series, (s) => d3.min(s, (d) => d[0])) || 0, d3.max(series, (s) => d3.max(s, (d) => d[1])) || 1])
    .range([height - m.bottom, m.top]);

  const area = d3.area().x((d) => x(String(d.data.year))).y0((d) => y(d[0])).y1((d) => y(d[1])).curve(d3.curveBasis);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "11px");

  svg.append("g").selectAll("path").data(series).join("path")
    .attr("d", area).attr("fill", (_, i) => PALETTE[i % PALETTE.length]).attr("fill-opacity", 0.84)
    .style("cursor", "pointer")
    .on("mouseenter", function () { d3.select(this).attr("fill-opacity", 1); })
    .on("mousemove", (evt, s) => {
      const tot = d3.sum(s, (d) => d.data[s.key] || 0);
      showTip(evt, `<strong>${escapeHtml(s.key)}</strong><br/>All-Time Total: ${fmtINR(tot)}<br/><em style="color:#8fa1c2">Click to drill down</em>`);
    })
    .on("mouseleave", function () { d3.select(this).attr("fill-opacity", 0.84); hideTip(); })
    .on("click", (_, s) => jumpToCategoryDrilldown(s.key));

  const lg = svg.append("g").attr("transform", `translate(${m.left}, 14)`);
  keys.forEach((k, i) => {
    const g = lg.append("g").attr("transform", `translate(${i * 118}, 0)`).style("cursor", "pointer").on("click", () => jumpToCategoryDrilldown(k));
    g.append("rect").attr("width", 9).attr("height", 9).attr("y", -7).attr("fill", PALETTE[i % PALETTE.length]).attr("rx", 2);
    g.append("text").attr("x", 13).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "10px").text(k.length > 13 ? k.slice(0, 12) + "…" : k);
  });
}

function drawRadialSeasonality(radial) {
  const el = document.getElementById("chart-radial");
  if (!el) return;
  el.innerHTML = "";
  if (!radial.length) return;

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(600);
  const legendH = 24;
  const maxR = Math.max(70, Math.min(width, height - legendH) / 2 - 34);
  const innerR = Math.min(26, maxR * 0.2);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  // In-SVG legend so exported PDFs, PNGs, and SVGs remain self-explanatory.
  const lgItems = [
    { label: "Min–Max Spend", color: "#f43f5e", opacity: 0.18, kind: "band" },
    { label: "Typical (Q25–Q75)", color: "#f43f5e", opacity: 0.36, kind: "band" },
    { label: "Avg Spend", color: "#f43f5e", opacity: 1, kind: "line" },
    { label: "Avg Income", color: "#10b981", opacity: 1, kind: "line" },
  ];
  const lg = svg.append("g").attr("transform", `translate(${width / 2}, 14)`);
  const itemW = Math.min(112, Math.floor((width - 20) / lgItems.length));
  const startX = -((lgItems.length * itemW) / 2) + 4;
  lgItems.forEach((it, idx) => {
    const gx = lg.append("g").attr("transform", `translate(${startX + idx * itemW}, 0)`);
    if (it.kind === "band") {
      gx.append("rect").attr("x", 0).attr("y", -8).attr("width", 11).attr("height", 9).attr("rx", 2).attr("fill", it.color).attr("fill-opacity", it.opacity);
    } else {
      gx.append("line").attr("x1", 0).attr("x2", 11).attr("y1", -3.5).attr("y2", -3.5).attr("stroke", it.color).attr("stroke-width", 2.4);
    }
    gx.append("text").attr("x", 15).attr("y", 0).attr("fill", "#94a3b8").style("font-size", "10px").text(it.label);
  });

  const g = svg.append("g").attr("transform", `translate(${width / 2},${legendH + (height - legendH) / 2})`);
  const hasBands = radial.some((d) => (d.max_expense ?? 0) > (d.min_expense ?? 0));
  const maxV = d3.max(radial, (d) => Math.max(d.max_expense ?? d.avg_expense, d.avg_expense, d.avg_income)) || 1;
  const r = d3.scaleLinear().domain([0, maxV * 1.08]).range([innerR, maxR]);
  const angle = (i) => (i / 12) * Math.PI * 2;

  // Concentric scale rings with compact currency labels along the 12 o'clock spoke.
  const ticks = r.ticks(4).filter((v) => v > 0 && v <= maxV * 1.05);
  ticks.forEach((v) => {
    const rv = r(v);
    g.append("circle").attr("r", rv).attr("fill", "none").attr("stroke", "#243152").attr("stroke-dasharray", "3,3");
    g.append("text").attr("x", 4).attr("y", -rv + 3).attr("fill", "#94a3b8").style("font-size", "9.5px").text(fmtCompact(v));
  });
  g.append("circle").attr("r", innerR).attr("fill", "none").attr("stroke", "#243152");

  // 12 month spokes & labels
  radial.forEach((d, i) => {
    const a = angle(i) - Math.PI / 2;
    g.append("line").attr("x1", Math.cos(a) * innerR).attr("y1", Math.sin(a) * innerR).attr("x2", Math.cos(a) * maxR).attr("y2", Math.sin(a) * maxR).attr("stroke", "#1e293b");
    g.append("text")
      .attr("x", Math.cos(a) * (maxR + 17)).attr("y", Math.sin(a) * (maxR + 17) + 4)
      .attr("text-anchor", "middle").attr("fill", "#cbd5e1").style("font-size", "11px").style("font-weight", "600").text(d.label);
  });

  // Observable-style nested radial area bands: Min–Max outer band + Q25–Q75 typical band.
  if (hasBands) {
    const outerBand = d3.areaRadial()
      .angle((_, i) => angle(i % 12))
      .innerRadius((d) => r(d.min_expense ?? d.avg_expense))
      .outerRadius((d) => r(d.max_expense ?? d.avg_expense))
      .curve(d3.curveLinearClosed);
    const innerBand = d3.areaRadial()
      .angle((_, i) => angle(i % 12))
      .innerRadius((d) => r(d.q25_expense ?? d.avg_expense))
      .outerRadius((d) => r(d.q75_expense ?? d.avg_expense))
      .curve(d3.curveLinearClosed);
    g.append("path").datum(radial).attr("d", outerBand).attr("fill", "#f43f5e").attr("fill-opacity", 0.14);
    g.append("path").datum(radial).attr("d", innerBand).attr("fill", "#f43f5e").attr("fill-opacity", 0.28);
  }

  const lineInc = d3.lineRadial().angle((_, i) => angle(i % 12)).radius((d) => r(d.avg_income)).curve(d3.curveLinearClosed);
  const lineExp = d3.lineRadial().angle((_, i) => angle(i % 12)).radius((d) => r(d.avg_expense)).curve(d3.curveLinearClosed);

  g.append("path").datum(radial).attr("d", lineInc).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 2.2);
  g.append("path").datum(radial).attr("d", lineExp).attr("fill", "none").attr("stroke", "#f43f5e").attr("stroke-width", 2.4);

  radial.forEach((d, i) => {
    const a = angle(i) - Math.PI / 2;
    const net = d.avg_income - d.avg_expense;
    const tipHtml = `<strong>${d.label}${d.years ? ` (${d.years} ${d.years === 1 ? "yr" : "yrs"})` : ""}</strong>` +
      `<br/>Avg Income: <span class="pos">${fmtINR(d.avg_income)}</span>` +
      `<br/>Avg Expense: <span class="neg">${fmtINR(d.avg_expense)}</span>` +
      `<br/>Avg Net: <span class="${net >= 0 ? "pos" : "neg"}">${fmtINR(net)}</span>` +
      (hasBands ? `<br/>Typical (Q25–Q75): ${fmtCompact(d.q25_expense)} – ${fmtCompact(d.q75_expense)} (Med ${fmtCompact(d.median_expense)})` +
        `<br/>Min–Max: ${fmtCompact(d.min_expense)} – ${fmtCompact(d.max_expense)}${d.peak_year ? ` (Peak ${d.peak_year})` : ""}` : "") +
      `<br/><em style="color:#8fa1c2">Click to inspect ${d.label} transactions</em>`;
    const onClick = () => openDrawer({ ...ALL_TIME, month: d.month }, `${d.label} — All Years`);
    g.append("circle").attr("cx", Math.cos(a) * r(d.avg_income)).attr("cy", Math.sin(a) * r(d.avg_income))
      .attr("r", 3.2).attr("fill", "#10b981").style("cursor", "pointer")
      .on("mousemove", (evt) => showTip(evt, tipHtml)).on("mouseleave", hideTip).on("click", onClick);
    g.append("circle").attr("cx", Math.cos(a) * r(d.avg_expense)).attr("cy", Math.sin(a) * r(d.avg_expense))
      .attr("r", 4.2).attr("fill", "#f43f5e").style("cursor", "pointer")
      .on("mousemove", (evt) => showTip(evt, tipHtml)).on("mouseleave", hideTip).on("click", onClick);
  });
}

function drawSlopegraph(items, periodLabels = ["Prior 12M", "Recent 12M"]) {
  const el = document.getElementById("chart-slope");
  if (!el) return;
  el.innerHTML = "";
  if (!items.length) return;

  const periodsOf = (d) => (Array.isArray(d.periods) && d.periods.length ? d.periods : [d.prior, d.recent]);
  const nCols = Math.max(2, periodsOf(items[0]).length);
  const labels = periodLabels.length === nCols ? periodLabels : [...Array(nCols - 2).fill("").map((_, i) => `${(nCols - i) * 12}M Ago`), "Prior 12M", "Recent 12M"];

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(440);
  const m = { top: 38, right: 185, bottom: 22, left: 185 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const maxV = d3.max(items, (d) => d3.max(periodsOf(d))) || 1;
  const y = d3.scaleLinear().domain([0, maxV * 1.08]).range([height - m.bottom, m.top]);
  const xs = labels.map((_, i) => m.left + ((width - m.left - m.right) * i) / (nCols - 1));

  xs.forEach((xPos, i) => {
    const isLatest = i === nCols - 1;
    svg.append("line").attr("x1", xPos).attr("x2", xPos).attr("y1", m.top).attr("y2", height - m.bottom)
      .attr("stroke", isLatest ? "#38bdf8" : "#334155").attr("stroke-dasharray", i > 0 && !isLatest ? "3,3" : null);
    svg.append("text").attr("x", xPos).attr("y", 20).attr("text-anchor", "middle")
      .attr("fill", isLatest ? "#38bdf8" : "#94a3b8").style("font-size", "11.5px").style("font-weight", "700").text(labels[i]);
  });

  const lineGen = d3.line().x((_, i) => xs[i]).y((v) => y(v));
  const rows = svg.append("g").selectAll("g").data(items).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => {
      const vals = periodsOf(d);
      const breakdown = vals.map((v, i) => `${labels[i]}: ${fmtINR(v)}`).join("<br/>");
      showTip(evt, `<strong>${escapeHtml(d.category)}</strong><br/>${breakdown}<br/>Latest YoY Change: <span class="${d.delta > 0 ? "neg" : "pos"}">${d.delta > 0 ? "+" : ""}${fmtINR(d.delta)}</span>`);
    })
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category));

  rows.append("path")
    .attr("d", (d) => lineGen(periodsOf(d)))
    .attr("fill", "none")
    .attr("stroke", (d) => (d.delta > 0 ? "#f43f5e" : "#10b981"))
    .attr("stroke-width", 2.3).attr("stroke-opacity", 0.85);

  rows.each(function (d) {
    const grp = d3.select(this), col = d.delta > 0 ? "#f43f5e" : "#10b981";
    periodsOf(d).forEach((v, i) => {
      grp.append("circle").attr("cx", xs[i]).attr("cy", y(v)).attr("r", i === nCols - 1 ? 4.2 : 3.5).attr("fill", col);
    });
  });

  const leftVals = items.map((d) => periodsOf(d)[0]);
  const rightVals = items.map((d) => periodsOf(d)[nCols - 1]);
  const leftY = spreadLabels(leftVals.map((v) => y(v)), 13, height - 8);
  const rightY = spreadLabels(rightVals.map((v) => y(v)), 13, height - 8);

  rows.append("text").attr("x", xs[0] - 10).attr("y", (_, i) => leftY[i] + 3).attr("text-anchor", "end")
    .attr("fill", "#cbd5e1").style("font-size", "10.5px").text((d, i) => `${d.category.slice(0, 19)} ${fmtCompact(leftVals[i])}`);
  rows.append("text").attr("x", xs[nCols - 1] + 10).attr("y", (_, i) => rightY[i] + 3).attr("text-anchor", "start")
    .attr("fill", (d) => (d.delta > 0 ? "#f43f5e" : "#10b981")).style("font-size", "10.5px").style("font-weight", "600")
    .text((d, i) => `${fmtCompact(rightVals[i])} ${d.category.slice(0, 19)}`);
}

function drawYearlyBoxplots(boxes) {
  const el = document.getElementById("chart-boxplot");
  if (!el) return;
  el.innerHTML = "";
  if (!boxes.length) return;

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(340);
  const m = { top: 20, right: 20, bottom: 34, left: 66 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x = d3.scaleBand().domain(boxes.map((d) => String(d.year))).range([m.left, width - m.right]).padding(0.35);
  const maxY = d3.quantile(boxes.map((d) => d.max).sort(d3.ascending), 0.95) || d3.max(boxes, (d) => d.max) || 1;
  const y = d3.scaleLinear().domain([0, maxY * 1.15]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  const g = svg.append("g").selectAll("g").data(boxes).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.year} (${d.months} mos)</strong><br/>Max: <span class="neg">${fmtINR(d.max)}</span><br/>Q75: ${fmtINR(d.q75)}<br/>Median: <span class="info">${fmtINR(d.median)}</span><br/>Q25: ${fmtINR(d.q25)}<br/>Min: <span class="pos">${fmtINR(d.min)}</span>`))
    .on("mouseleave", hideTip);

  g.append("line")
    .attr("x1", (d) => x(String(d.year)) + x.bandwidth() / 2).attr("x2", (d) => x(String(d.year)) + x.bandwidth() / 2)
    .attr("y1", (d) => y(Math.min(d.max, y.domain()[1]))).attr("y2", (d) => y(d.min))
    .attr("stroke", "#64748b").attr("stroke-width", 1.5);

  g.append("rect")
    .attr("x", (d) => x(String(d.year))).attr("y", (d) => y(Math.min(d.q75, y.domain()[1])))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(3, y(d.q25) - y(Math.min(d.q75, y.domain()[1]))))
    .attr("fill", "#38bdf8").attr("fill-opacity", 0.55).attr("stroke", "#38bdf8").attr("rx", 4);

  g.append("line")
    .attr("x1", (d) => x(String(d.year))).attr("x2", (d) => x(String(d.year)) + x.bandwidth())
    .attr("y1", (d) => y(Math.min(d.median, y.domain()[1]))).attr("y2", (d) => y(Math.min(d.median, y.domain()[1])))
    .attr("stroke", "#f59e0b").attr("stroke-width", 2.8);
}

function drawIcicle(focusNode, containerId = "chart-drilldown", flow = "expense") {
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  const kids = focusNode.children || [];
  if (!kids.length) { el.innerHTML = "<p class='card-hint'>No items at this level.</p>"; return; }

  const width = Math.max(el.clientWidth, 620);
  const height = chartH(470);
  const sub = d3.hierarchy({ name: focusNode.data.name, children: kids.map((c) => c.data) })
    .sum((d) => d.value || 0).sort((a, b) => b.value - a.value);
  d3.partition().size([height, width]).padding(2)(sub);

  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const cells = svg.selectAll("g").data(sub.descendants().filter((d) => d.depth > 0 && d.depth <= 3)).join("g")
    .attr("transform", (d) => `translate(${d.y0},${d.x0})`).style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.data.name)}</strong><br/>${fmtINR(d.value)}<br/><em style="color:#8fa1c2">Click to drill down</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => {
      const path = d.ancestors().reverse().slice(1).map((x) => x.data.name);
      let cur = focusNode;
      for (const nm of path) {
        const nxt = (cur.children || []).find((c) => c.data.name === nm);
        if (nxt) cur = nxt;
      }
      handleDrillSelect(cur, flow);
    });

  cells.append("rect")
    .attr("width", (d) => Math.max(0, d.y1 - d.y0))
    .attr("height", (d) => Math.max(0, d.x1 - d.x0))
    .attr("fill", (d) => { let a = d; while (a.depth > 1) a = a.parent; const idx = (sub.children || []).indexOf(a); return PALETTE[Math.max(0, idx) % PALETTE.length]; })
    .attr("fill-opacity", (d) => (d.depth === 1 ? 0.88 : d.depth === 2 ? 0.65 : 0.45)).attr("rx", 3);

  cells.append("text").attr("x", 6).attr("y", 14).attr("fill", "#f8fafc").style("font-size", "10px").style("font-weight", "600")
    .text((d) => (d.x1 - d.x0 > 16 && d.y1 - d.y0 > 55 ? `${d.data.name.slice(0, 14)} (${fmtCompact(d.value)})` : ""));
}

function drawCalendarGrid(calYear, days) {
  const el = document.getElementById("chart-calendar-grid");
  if (!el) return;
  el.innerHTML = "";
  const titleEl = document.getElementById("cal-grid-title");
  if (titleEl) titleEl.textContent = `365-Day Daily Expense Calendar — ${calYear} (D3 Calendar View)`;

  const byDate = new Map(days.map((d) => [d.date, d]));
  const start = new Date(calYear, 0, 1);
  const end = new Date(calYear, 11, 31);
  const allDays = d3.timeDays(start, new Date(calYear + 1, 0, 1));
  const vals = days.map((d) => d.expense).sort(d3.ascending);
  const cap = d3.quantile(vals, 0.94) || 1;
  const color = d3.scaleSequential(d3.interpolateYlOrRd).domain([0, cap]);

  const width = Math.max(el.clientWidth, 820);
  const left = 36, top = 24;
  const cell = Math.max(10, Math.min(26, Math.floor((width - left - 16) / 54)));
  const height = top + cell * 7 + 14;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  ["Mon", "Wed", "Fri"].forEach((lbl, idx) => {
    svg.append("text").attr("x", 4).attr("y", top + (idx * 2 + 1) * cell + cell * 0.75)
      .attr("fill", "#8fa1c2").style("font-size", "10px").text(lbl);
  });
  d3.timeMonths(start, end).forEach((dt) => {
    const wk = d3.timeWeek.count(d3.timeYear(dt), dt);
    svg.append("text").attr("x", left + wk * cell).attr("y", 14)
      .attr("fill", "#94a3b8").style("font-size", "10px").text(MONTH_NAMES[dt.getMonth() + 1]);
  });

  const fmtIso = d3.timeFormat("%Y-%m-%d");
  svg.append("g").selectAll("rect").data(allDays).join("rect")
    .attr("x", (d) => left + d3.timeWeek.count(d3.timeYear(d), d) * cell)
    .attr("y", (d) => top + d.getDay() * cell)
    .attr("width", cell - 2).attr("height", cell - 2).attr("rx", 2.5)
    .attr("fill", (d) => { const rec = byDate.get(fmtIso(d)); return rec && rec.expense > 0 ? color(Math.min(rec.expense, cap)) : "#1e293b"; })
    .style("cursor", (d) => (byDate.has(fmtIso(d)) ? "pointer" : "default"))
    .on("mousemove", (evt, d) => {
      const ds = fmtIso(d);
      const rec = byDate.get(ds);
      showTip(evt, rec ? `<strong>${ds}</strong><br/>Expense: <span class="neg">${fmtINR(rec.expense)}</span> (${rec.count} txns)<br/><em style="color:#8fa1c2">Click to inspect</em>` : `<strong>${ds}</strong><br/>No expenses`);
    })
    .on("mouseleave", hideTip)
    .on("click", (_, d) => { const ds = fmtIso(d); if (byDate.has(ds)) openDrawer({ date: ds, flow: "expense" }, `Expenses — ${ds}`); });
}

function drawChordDiagram(chordData) {
  const el = document.getElementById("chart-chord");
  if (!el) return;
  el.innerHTML = "";
  const accounts = chordData.accounts || [];
  const matrix = chordData.matrix || [];
  if (!accounts.length || !matrix.length) { el.innerHTML = "<p class='card-hint'>No transfer flows found.</p>"; return; }

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(640);
  const outerR = Math.max(80, Math.min(width / 2 - 130, height / 2 - 90));
  const innerR = outerR - 20;
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2})`);

  const chord = d3.chord().padAngle(0.05).sortSubgroups(d3.descending)(matrix);
  const arc = d3.arc().innerRadius(innerR).outerRadius(outerR);
  const ribbon = d3.ribbon().radius(innerR - 2);

  g.append("g").selectAll("path").data(chord).join("path")
    .attr("d", ribbon).attr("fill", (d) => PALETTE[d.source.index % PALETTE.length]).attr("fill-opacity", 0.45)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(accounts[d.source.index])} → ${escapeHtml(accounts[d.target.index])}</strong><br/>${fmtINR(d.source.value)}`))
    .on("mouseleave", hideTip);

  const grp = g.append("g").selectAll("g").data(chord.groups).join("g").style("cursor", "pointer")
    .on("click", (_, d) => openDrawer({ ...ALL_TIME, account: accounts[d.index], exclude_transfers: "false", exclude_loans: "false" }, `Account — ${accounts[d.index]}`));

  grp.append("path").attr("d", arc).attr("fill", (d) => PALETTE[d.index % PALETTE.length])
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(accounts[d.index])}</strong><br/>Outgoing Transfers: ${fmtINR(d.value)}<br/><em style="color:#8fa1c2">Click to inspect account</em>`))
    .on("mouseleave", hideTip);

  grp.append("text").each((d) => { d.angle = (d.startAngle + d.endAngle) / 2; })
    .attr("dy", "0.35em")
    .attr("transform", (d) => `rotate(${(d.angle * 180) / Math.PI - 90}) translate(${outerR + 8}) ${d.angle > Math.PI ? "rotate(180)" : ""}`)
    .attr("text-anchor", (d) => (d.angle > Math.PI ? "end" : "start"))
    .attr("fill", "#cbd5e1").style("font-size", "11px").text((d) => `${accounts[d.index].slice(0, 22)} (${fmtCompact(d.value)})`);
}

function drawDumbbellChart(items) {
  const el = document.getElementById("chart-dumbbell");
  if (!el) return;
  el.innerHTML = "";
  if (!items.length) return;

  const width = Math.max(el.clientWidth, 440);
  const height = chartH(390);
  const m = { top: 18, right: 24, bottom: 32, left: 145 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const y = d3.scaleBand().domain(items.map((d) => d.category)).range([m.top, height - m.bottom]).padding(0.32);
  const maxX = d3.max(items, (d) => d.peak_month) || 1;
  const x = d3.scaleLog().domain([Math.max(100, d3.min(items, (d) => d.avg_month) || 100), maxX * 1.15]).range([m.left, width - m.right]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(logTicks(x)).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
  svg.append("g").attr("transform", `translate(${m.left - 4},0)`).call(d3.axisLeft(y).tickSize(0)).call((g) => g.select(".domain").remove())
    .selectAll("text").attr("fill", "#cbd5e1").style("font-size", "10px").text((t) => (t.length > 18 ? t.slice(0, 17) + "…" : t));

  const g = svg.append("g").selectAll("g").data(items).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.category)}</strong> (${d.months} active mos)<br/>Avg Active Month: <span class="info">${fmtINR(d.avg_month)}</span><br/>Worst Peak Month: <span class="neg">${fmtINR(d.peak_month)}</span><br/>Spike Ratio: <strong>${(d.peak_month / Math.max(1, d.avg_month)).toFixed(1)}×</strong>`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category));

  g.append("line")
    .attr("x1", (d) => x(Math.max(100, d.avg_month))).attr("x2", (d) => x(Math.max(100, d.peak_month)))
    .attr("y1", (d) => y(d.category) + y.bandwidth() / 2).attr("y2", (d) => y(d.category) + y.bandwidth() / 2)
    .attr("stroke", "#475569").attr("stroke-width", 2.5);
  g.append("circle").attr("cx", (d) => x(Math.max(100, d.avg_month))).attr("cy", (d) => y(d.category) + y.bandwidth() / 2).attr("r", 5).attr("fill", "#38bdf8");
  g.append("circle").attr("cx", (d) => x(Math.max(100, d.peak_month))).attr("cy", (d) => y(d.category) + y.bandwidth() / 2).attr("r", 5.5).attr("fill", "#f43f5e");
}

function drawNormalizedShareChart(rows, keys) {
  const el = document.getElementById("chart-norm-share");
  if (!el) return;
  el.innerHTML = "";
  if (!rows.length || !keys.length) return;

  const width = Math.max(el.clientWidth, 720);
  const height = chartH(320);
  const m = { top: 30, right: 20, bottom: 32, left: 52 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  wrapLegend(svg, keys.map((k, i) => ({ name: k, color: PALETTE[i % PALETTE.length] })), m.left, 13, width - m.left);

  const stack = d3.stack().keys(keys).offset(d3.stackOffsetExpand);
  const series = stack(rows);
  const x = d3.scalePoint().domain(rows.map((r) => String(r.year))).range([m.left, width - m.right]);
  const y = d3.scaleLinear().domain([0, 1]).range([height - m.bottom, m.top]);
  const area = d3.area().x((d) => x(String(d.data.year))).y0((d) => y(isNaN(d[0]) ? 0 : d[0])).y1((d) => y(isNaN(d[1]) ? 0 : d[1])).curve(d3.curveMonotoneX);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${Math.round(v * 100)}%`)).selectAll("text").attr("fill", "#94a3b8");

  svg.append("g").selectAll("path").data(series).join("path")
    .attr("d", area).attr("fill", (_, i) => PALETTE[i % PALETTE.length]).attr("fill-opacity", 0.82).style("cursor", "pointer")
    .on("mousemove", (evt, s) => showTip(evt, `<strong>${escapeHtml(s.key)}</strong><br/>100% Share of Top-8 Wallet<br/><em style="color:#8fa1c2">Click to drill down</em>`))
    .on("mouseleave", hideTip)
    .on("click", (_, s) => jumpToCategoryDrilldown(s.key));
}

function renderBehavioralInsights(behav) {
  if (!behav || !behav.luxury_audit) return;
  const lux = behav.luxury_audit;
  const dl = behav.debt_loyalty || {};
  const badge = document.getElementById("lux-badge");
  if (badge) badge.textContent = `${behav.scope_label || "Scope"} · Luxury: ${lux.luxury_pct_income}% of income · Unreturned Loans: ${fmtCompact(dl.total_pending_top)}`;
  const splitTitle = document.getElementById("lux-split-title");
  if (splitTitle) splitTitle.textContent = `${behav.scope_label || "Period"} Spending Split: Needs vs. Wealth vs. Obligations vs. Luxury vs. Leaks`;

  const vEl = document.getElementById("lux-verdict");
  if (vEl) {
    vEl.className = `issue-card ${lux.luxury_pct_income > 25 ? "high" : lux.luxury_pct_income > 15 ? "medium" : ""}`;
    vEl.innerHTML = `<strong>Luxury Audit Verdict:</strong> ${escapeHtml(lux.verdict)}`;
  }

  const leaksEl = document.getElementById("money-leaks-list");
  if (leaksEl) {
    leaksEl.innerHTML = (behav.money_leaks || [])
      .map((lk) => `
        <div class="issue-card medium">
          <div style="display:flex;justify-content:space-between;gap:8px;">
            <strong>${escapeHtml(lk.source)}</strong>
            <strong class="neg">${fmtINR(lk.amount)}</strong>
          </div>
          <div class="kpi-sub">${escapeHtml(lk.detail)}</div>
        </div>`)
      .join("");
  }

  // D3 horizontal bar split for Needs vs Wealth vs Obligations vs Luxury vs Leaks
  const splitEl = document.getElementById("chart-luxury-split");
  if (splitEl) {
    splitEl.innerHTML = "";
    const bks = lux.buckets_r12 || [];
    if (bks.length) {
      const width = Math.max(splitEl.clientWidth, 400);
      const height = chartH(270);
      const m = { top: 10, right: 98, bottom: 20, left: 165 };
      const svg = d3.select(splitEl).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
      const y = d3.scaleBand().domain(bks.map((d) => d.bucket)).range([m.top, height - m.bottom]).padding(0.28);
      const x = d3.scaleLinear().domain([0, (d3.max(bks, (d) => d.amount) || 1) * 1.08]).range([m.left, width - m.right]);
      const colMap = {
        "Essential Needs & Family": "#38bdf8",
        "Wealth & Assets": "#10b981",
        "Debt & Major Obligations": "#f59e0b",
        "Luxury & Discretionary": "#a78bfa",
        "Giving & Spiritual": "#22d3ee",
        "Pure Money Leaks": "#f43f5e",
      };
      svg.append("g").attr("transform", `translate(${m.left - 4},0)`).call(d3.axisLeft(y).tickSize(0))
        .call((g) => g.select(".domain").remove()).selectAll("text").attr("fill", "#cbd5e1").style("font-size", "11px");
      const g = svg.append("g").selectAll("g").data(bks).join("g");
      g.append("rect").attr("x", m.left).attr("y", (d) => y(d.bucket))
        .attr("width", (d) => Math.max(2, x(d.amount) - m.left)).attr("height", y.bandwidth())
        .attr("fill", (d) => colMap[d.bucket] || "#38bdf8").attr("rx", 5);
      g.append("text").attr("x", (d) => x(d.amount) + 6).attr("y", (d) => y(d.bucket) + y.bandwidth() / 2 + 4)
        .attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "600")
        .text((d) => `${fmtCompact(d.amount)} (${d.pct}%)`);
    }
  }

  const lBody = document.querySelector("#table-loyal tbody");
  if (lBody) {
    lBody.innerHTML = (dl.most_loyal || [])
      .map((b) => `<tr class="clickable" data-p="${escapeHtml(b.person)}"><td><strong>${escapeHtml(b.person)}</strong>${countedHint(b)}</td><td class="num">${fmtINR(b.lent)}</td><td class="num pos">${fmtINR(b.returned)}</td><td class="num pos">${b.return_rate}%</td></tr>`)
      .join("");
    lBody.querySelectorAll("tr.clickable").forEach((tr) =>
      tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, counterparty: tr.dataset.p, kind: "loan", exclude_loans: "false", exclude_transfers: "true" }, `Loan Ledger — ${tr.dataset.p}`))
    );
  }

  const pBody = document.querySelector("#table-pending tbody");
  if (pBody) {
    pBody.innerHTML = (dl.highest_pending || [])
      .map((b) => `<tr class="clickable" data-p="${escapeHtml(b.person)}"><td><strong>${escapeHtml(b.person)}</strong>${countedHint(b)}</td><td class="num">${fmtINR(b.lent)}</td><td class="num neg"><strong>${fmtINR(b.net_pending)}</strong></td><td class="num warn">${b.return_rate}%</td><td>${escapeHtml(b.status)}</td></tr>`)
      .join("");
    pBody.querySelectorAll("tr.clickable").forEach((tr) =>
      tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, counterparty: tr.dataset.p, kind: "loan", exclude_loans: "false", exclude_transfers: "true" }, `Loan Ledger — ${tr.dataset.p}`))
    );
  }
}

const BUCKET_COLORS = { Needs: "#38bdf8", Wants: "#f59e0b", Luxury: "#a78bfa", Savings: "#10b981" };
let _lastBucketCats = [];
let _bucketFilter = "ALL";

async function renderBuckets() {
  const data = await apiGet(`/api/budget-buckets?${queryParams()}`);
  _lastBucketCats = data.categories || [];

  document.getElementById("bucket-kpis").innerHTML = (data.summary || [])
    .map((s) => `
      <div class="kpi" style="border-top: 3px solid ${BUCKET_COLORS[s.bucket] || "#38bdf8"}">
        <div class="kpi-label">${escapeHtml(s.bucket)}</div>
        <div class="kpi-value">${fmtINR(s.amount)}</div>
        <div class="kpi-sub">${s.pct_outflow}% of outflow · ${s.pct_income}% of income</div>
      </div>`)
    .join("");

  drawBucketDonut(data.summary || [], data.total_outflow || 1);
  drawBenchmarkBars(data.benchmark || []);
  drawBucketYearlyStacked(data.yearly || []);
  renderBucketTable();

  document.querySelectorAll("#bucket-filter-pills .viz-pill").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll("#bucket-filter-pills .viz-pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      _bucketFilter = btn.dataset.bk;
      renderBucketTable();
    };
  });
  if (window.renderBucketsUtilizationExtras) await window.renderBucketsUtilizationExtras();
}

function renderBucketTable() {
  const tbody = document.querySelector("#table-bucket-cats tbody");
  if (!tbody) return;
  const rows = _bucketFilter === "ALL" ? _lastBucketCats : _lastBucketCats.filter((r) => r.bucket === _bucketFilter);
  tbody.innerHTML = rows
    .map((r) => `
      <tr class="clickable" data-cat="${escapeHtml(r.category)}">
        <td><span class="swatch" style="display:inline-block;margin-right:6px;background:${BUCKET_COLORS[r.bucket]}"></span><strong>${escapeHtml(r.bucket)}</strong></td>
        <td>${escapeHtml(r.category)}</td>
        <td class="num">${fmtINR(r.amount)}</td>
        <td class="num">${r.pct_outflow}%</td>
        <td class="num">${r.tx_count.toLocaleString()}</td>
      </tr>`)
    .join("");
  tbody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => jumpToCategoryDrilldown(tr.dataset.cat, "expense"))
  );
}

function drawBucketDonut(summary, total) {
  const el = document.getElementById("chart-bucket-donut");
  if (!el) return;
  el.innerHTML = "";
  const data = summary.filter((s) => s.amount > 0);
  if (!data.length) return;

  const width = Math.max(el.clientWidth, 400);
  const height = chartH(330);
  const r = donutRadius(width, height, 22);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const cx = donutLegend(svg, width, height, r, data.map((d) => ({ name: d.bucket, value: d.amount, color: BUCKET_COLORS[d.bucket] })));
  const g = svg.append("g").attr("transform", `translate(${cx},${height / 2})`);

  const pie = d3.pie().value((d) => d.amount).sort(null).padAngle(0.02);
  const arc = d3.arc().innerRadius(r * 0.56).outerRadius(r).cornerRadius(6);
  const arcH = d3.arc().innerRadius(r * 0.56).outerRadius(r + 8).cornerRadius(6);

  g.append("text").attr("text-anchor", "middle").attr("dy", "-0.9em").attr("fill", "#8fa1c2").style("font-size", "11px").text("TOTAL OUTFLOW");
  g.append("text").attr("text-anchor", "middle").attr("dy", "0.9em").attr("fill", "#e6edf7").style("font-size", "19px").style("font-weight", "700").text(fmtCompact(total));

  g.selectAll("path").data(pie(data)).join("path")
    .attr("d", arc).attr("fill", (d) => BUCKET_COLORS[d.data.bucket]).style("cursor", "pointer")
    .on("mouseenter", function () { d3.select(this).transition().duration(120).attr("d", arcH); })
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.data.bucket}</strong><br/>${fmtINR(d.data.amount)} (${d.data.pct_outflow}%)<br/><em style="color:#8fa1c2">Click to filter table</em>`))
    .on("mouseleave", function () { d3.select(this).transition().duration(120).attr("d", arc); hideTip(); })
    .on("click", (_, d) => {
      _bucketFilter = d.data.bucket;
      document.querySelectorAll("#bucket-filter-pills .viz-pill").forEach((b) => b.classList.toggle("active", b.dataset.bk === _bucketFilter));
      renderBucketTable();
    });
}

function drawBenchmarkBars(bench) {
  const el = document.getElementById("chart-bucket-bench");
  if (!el) return;
  el.innerHTML = "";
  if (!bench.length) return;

  const width = Math.max(el.clientWidth, 420);
  const height = chartH(330);
  const m = { top: 24, right: 20, bottom: 34, left: 48 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const x0 = d3.scaleBand().domain(bench.map((d) => d.label)).range([m.left, width - m.right]).padding(0.28);
  const x1 = d3.scaleBand().domain(["actual", "target"]).range([0, x0.bandwidth()]).padding(0.12);
  const y = d3.scaleLinear().domain([0, Math.max(60, (d3.max(bench, (d) => Math.max(d.actual, d.target)) || 50) * 1.12)]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x0)).selectAll("text").attr("fill", "#cbd5e1");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");

  const grp = svg.append("g").selectAll("g").data(bench).join("g").attr("transform", (d) => `translate(${x0(d.label)},0)`);
  grp.append("rect").attr("x", x1("actual")).attr("y", (d) => y(d.actual)).attr("width", x1.bandwidth())
    .attr("height", (d) => Math.max(0, y(0) - y(d.actual))).attr("fill", (d) => BUCKET_COLORS[d.label]).attr("rx", 4)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.label}</strong><br/>Your Actual: <strong>${d.actual}%</strong><br/>Target: ${d.target}%`))
    .on("mouseleave", hideTip);
  grp.append("rect").attr("x", x1("target")).attr("y", (d) => y(d.target)).attr("width", x1.bandwidth())
    .attr("height", (d) => Math.max(0, y(0) - y(d.target))).attr("fill", "#475569").attr("fill-opacity", 0.7).attr("rx", 4)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.label} Target</strong>: ${d.target}%`))
    .on("mouseleave", hideTip);
}

function drawBucketYearlyStacked(yearly) {
  const el = document.getElementById("chart-bucket-yearly");
  if (!el) return;
  el.innerHTML = "";
  if (!yearly.length) return;

  const keys = ["Needs", "Wants", "Luxury", "Savings"];
  const width = Math.max(el.clientWidth, 700);
  const height = chartH(330);
  const m = { top: 26, right: 20, bottom: 34, left: 66 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");

  const stack = d3.stack().keys(keys)(yearly);
  const x = d3.scaleBand().domain(yearly.map((d) => String(d.year))).range([m.left, width - m.right]).padding(0.24);
  const y = d3.scaleLinear().domain([0, (d3.max(stack, (s) => d3.max(s, (d) => d[1])) || 1) * 1.08]).nice().range([height - m.bottom, m.top]);

  svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");

  svg.append("g").selectAll("g").data(stack).join("g").attr("fill", (d) => BUCKET_COLORS[d.key])
    .selectAll("rect").data((d) => d.map((pt) => ({ ...pt, key: d.key }))).join("rect")
    .attr("x", (d) => x(String(d.data.year))).attr("y", (d) => y(d[1]))
    .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(d[0]) - y(d[1]))).attr("rx", 2)
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.data.year} · ${d.key}</strong><br/>${fmtINR(d.data[d.key])}`))
    .on("mouseleave", hideTip);

  const lg = svg.append("g").attr("transform", `translate(${m.left}, 12)`);
  keys.forEach((k, i) => {
    const g = lg.append("g").attr("transform", `translate(${i * 105}, 0)`);
    g.append("rect").attr("width", 9).attr("height", 9).attr("y", -7).attr("fill", BUCKET_COLORS[k]).attr("rx", 2);
    g.append("text").attr("x", 13).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "11px").text(k);
  });
}

/** Everything the report needs to repeat the current filters and settings. */
function reportQuery(extra = {}) {
  return new URLSearchParams({
    year: state.year,
    month: state.month,
    account: state.account,
    exclude_transfers: String(state.excludeTransfers),
    exclude_loans: String(state.excludeLoans),
    drill_viz: state.drillViz,
    drill_inc_viz: state.drillIncViz,
    drill_flow: state.drillFlow,
    horizon: String(state.fcHorizon),
    expense_delta_pct: String(state.fcExpDelta),
    income_delta_pct: String(state.fcIncDelta),
    robust_outliers: String(state.fcRobust),
    theme: state.theme,
    table_sorts: window.getActiveTableSortsParam ? window.getActiveTableSortsParam() : "",
    ...extra,
  }).toString();
}

async function exportFullPdf() {
  const qs = reportQuery();
  if (!state.canExportPdf) {
    // No Chrome-family browser on this computer (common on a Mac): open the same pages for the browser's own print window.
    window.open(`/?print_mode=1&browser_print=1&${qs}`, "_blank");
    return;
  }
  const btn = document.getElementById("btn-pdf");
  const lbl = btn.querySelector("span");
  btn.disabled = true;
  if (lbl) lbl.textContent = "Generating PDF...";
  try {
    const res = await fetch(`/api/export-pdf?${qs}`);
    if (!res.ok) throw new Error(await readError(res));
    window.downloadBlob(await res.blob(), `budgetpulse_report_${new Date().toISOString().slice(0, 10)}.pdf`);
  } catch (err) {
    alert(`PDF export failed: ${err.message}`);
  } finally {
    btn.disabled = false;
    if (lbl) lbl.textContent = "Export Full PDF";
  }
}

function syncTopbarHeight() {
  const tb = document.querySelector(".topbar");
  if (tb) document.documentElement.style.setProperty("--topbar-h", `${tb.offsetHeight}px`);
}

window.addEventListener("resize", () => {
  if (state.isPrintMode) return;
  syncTopbarHeight();
  clearTimeout(window.__bpResize);
  window.__bpResize = setTimeout(redrawCharts, 180);
});

window.addEventListener("DOMContentLoaded", () => {
  syncTopbarHeight();
  if (window.ResizeObserver) {
    const tb = document.querySelector(".topbar");
    if (tb) new ResizeObserver(syncTopbarHeight).observe(tb);
  }
  init();
});

