/* Economist's View: the ledger as a time series. Solid fills only, so that Safari and every export look the same. */
const ECO = { spend: "#38bdf8", trend: "#f59e0b", good: "#10b981", bad: "#f43f5e", calm: "#64748b", violet: "#a78bfa", ink: "#cbd5e1", soft: "#94a3b8" };
const ECO_PHASES = { Building: "#10b981", Stretching: "#f59e0b", Trimming: "#38bdf8", Squeezed: "#f43f5e" };
const ECO_CHARTS = ["signal", "vitals", "clock", "response", "movers", "prices", "income", "stress", "elasticity", "memory", "ridges"];
const signed = (v, digits = 1) => `${v > 0 ? "+" : ""}${Number(v).toFixed(digits)}%`;

window.renderEconomicsTab = async function renderEconomicsTab() {
  const d = await apiGet("/api/economics");
  document.getElementById("eco-movers-path").innerHTML = "";
  if (!d.available) {
    const text = `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
    document.getElementById("eco-kpis").innerHTML = text;
    document.getElementById("eco-reading").innerHTML = text;
    ECO_CHARTS.forEach((id) => vizCanvas(`chart-eco-${id}`, 0, { empty: d.reason }));
    document.querySelector("#table-eco-stats tbody").innerHTML = `<tr><td colspan="8" class="card-hint">${escapeHtml(d.reason)}</td></tr>`;
    return;
  }
  ecoKpis(d);
  ecoReading(d.reading);
  drawEcoSignal(d.signal);
  drawEcoVitals(d.vitals);
  drawEcoClock(d.clock);
  drawEcoResponse(d.response);
  drawEcoMovers(d.movers);
  drawEcoPrices(d.prices);
  drawEcoIncome(d.income);
  drawEcoStress(d.stress);
  drawEcoElasticity(d.elasticity);
  drawEcoMemory(d.memory);
  drawEcoRidges(d.ridges);
  ecoTable(d.table);
};

const clickable = (g, open, tip) => g.style("cursor", "pointer").on("click", open).on("mousemove", (evt) => showTip(evt, tip())).on("mouseleave", hideTip);

function ecoKpis(d) {
  const card = (title, value, cls, sub) => `<div class="kpi"><div class="kpi-label">${title}</div><div class="kpi-value ${cls}">${value}</div><div class="kpi-sub">${sub}</div></div>`;
  const s = d.signal, p = d.prices, i = d.income, c = d.clock, parts = [];
  const move = s.trend_year_ago ? (s.trend_now / s.trend_year_ago - 1) * 100 : 0;
  parts.push(card("Underlying Monthly Cost", fmtINR(s.trend_now), "info", `${signed(move)} in a year, without surprises`));
  if (p.available && p.latest_pct !== null) parts.push(card("Your Own Price Change", signed(p.latest_pct), p.clear && p.latest_pct > 0 ? "neg" : "info", `Give or take ${p.error_pct} points · ${p.years[p.years.length - 1].items} payees`));
  if (i.available && i.real_raise_pct !== null) parts.push(card("Raise After Prices", signed(i.real_raise_pct), i.real_raise_pct >= 0 ? "pos" : "neg", `${signed(i.raise_pct)} before prices`));
  if (c.available) parts.push(card("Phase of Your Cycle", c.phase, c.phase === "Building" ? "pos" : c.phase === "Squeezed" ? "neg" : "warn", `For ${c.streak} quarter${c.streak > 1 ? "s" : ""}`));
  if (d.vitals.signs.length) parts.push(card("Healthy Vital Signs", `${d.vitals.healthy} of ${d.vitals.signs.length}`, d.vitals.healthy * 2 >= d.vitals.signs.length ? "pos" : "warn", "Six ratios of a financial adviser"));
  document.getElementById("eco-kpis").innerHTML = parts.join("");
}

function ecoReading(rows) {
  document.getElementById("eco-reading").innerHTML = `<div class="eco-answers">${rows.map((r) => `
    <div class="eco-answer sure-${r.sure === "Clear" ? "yes" : r.sure === "Likely" ? "maybe" : "no"}">
      <div class="eco-q">${escapeHtml(r.question)}<span class="eco-sure">${escapeHtml(r.sure)}</span></div>
      <div class="eco-a">${escapeHtml(r.answer)}</div>
      <div class="eco-e">${escapeHtml(r.evidence)}</div>
    </div>`).join("")}</div>`;
}

/* Three strips share one time axis: the month and its trend, the yearly pattern, and what is left. */
function drawEcoSignal(d) {
  const { svg, width, height } = vizCanvas("chart-eco-signal", chartH(520), { minWidth: 640 }), m = { left: 70, right: 16, top: 34, bottom: 30 };
  const inner = height - m.top - m.bottom, strip = [[0, 0.5], [0.57, 0.71], [0.78, 1]].map(([a, b]) => [m.top + inner * a, m.top + inner * b]);
  const x = d3.scaleBand().domain(d.points.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.2), cx = (p) => x(p.ym) + x.bandwidth() / 2;
  const top = d3.quantile(d.points.map((p) => p.value).sort(d3.ascending), 0.97) * 1.25;
  const y1 = d3.scaleLinear().domain([0, Math.min(top, d3.max(d.points, (p) => p.value) * 1.05)]).nice().range([strip[0][1], strip[0][0]]).clamp(true);
  const big = Math.max(d.limit * 1.6, d3.quantile(d.points.map((p) => Math.abs(p.rest)).sort(d3.ascending), 0.96)) || 1;
  const s = d3.max(d.points, (p) => Math.abs(p.season)) || 1;
  const y2 = d3.scaleLinear().domain([-s, s]).range([strip[1][1], strip[1][0]]), y3 = d3.scaleLinear().domain([-big, big]).range([strip[2][1], strip[2][0]]).clamp(true);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  [[y1, 5], [y2, 3], [y3, 3]].forEach(([y, n]) => axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(n).tickFormat(fmtCompact))));
  ["Your real months and the slow trend", "The part that returns every year", "Surprises: what is left"].forEach((t, i) => label(svg, m.left + 6, strip[i][0] - 7, t, { size: 11, weight: 700 }));
  wrapLegend(svg, [{ name: "Real month", color: ECO.spend }, { name: "Trend", color: ECO.trend }, { name: "Yearly pattern", color: ECO.violet }, { name: "Usual scatter", color: ECO.calm }, { name: "True surprise", color: ECO.bad }], m.left + 6, 11, width - m.left - 20);
  svg.append("rect").attr("x", m.left).attr("width", width - m.left - m.right).attr("y", y3(d.limit)).attr("height", y3(-d.limit) - y3(d.limit)).attr("fill", ECO.calm).attr("fill-opacity", 0.16);
  [y2, y3].forEach((y) => svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", ECO.calm));
  d.points.forEach((p) => {
    const g = svg.append("g");
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", y1(p.value)).attr("height", y1(0) - y1(p.value)).attr("rx", 2).attr("fill", ECO.spend).attr("fill-opacity", 0.5);
    if (p.value > y1.domain()[1]) label(g, cx(p), strip[0][0] + 9, "▲", { size: 9, anchor: "middle", fill: ECO.trend });
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", Math.min(y2(0), y2(p.season))).attr("height", Math.abs(y2(p.season) - y2(0))).attr("fill", ECO.violet).attr("fill-opacity", 0.75);
    g.append("line").attr("x1", cx(p)).attr("x2", cx(p)).attr("y1", y3(0)).attr("y2", y3(p.rest)).attr("stroke", p.surprise ? ECO.bad : ECO.calm).attr("stroke-width", p.surprise ? 2.6 : 1.4);
    g.append("circle").attr("cx", cx(p)).attr("cy", y3(p.rest)).attr("r", p.surprise ? 5 : 2.4).attr("fill", p.surprise ? ECO.bad : ECO.calm);
    g.append("rect").attr("x", x(p.ym)).attr("width", x.step()).attr("y", m.top).attr("height", inner).attr("fill", "transparent");
    clickable(g, () => openDrawer({ ym: p.ym, flow: "expense" }, `Payments — ${MONTH_LABEL(p.ym)}`), () =>
      `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Cost of living ${fmtINR(p.value)}<br/>Trend ${fmtINR(p.trend)}<br/>Yearly pattern ${fmtINR(p.season)}<br/>Left over ${fmtINR(p.rest)}${p.why ? `<br/>Mostly ${escapeHtml(p.why)}` : ""}`);
  });
  svg.append("path").datum(d.points).attr("fill", "none").attr("stroke", ECO.trend).attr("stroke-width", 2.6).style("pointer-events", "none").attr("d", d3.line().x(cx).y((p) => y1(p.trend)).curve(d3.curveMonotoneX));
}

/* Six small charts, each with its healthy zone. */
function drawEcoVitals(d) {
  const none = d.signs.length ? null : "No income is recorded, so there is nothing to compare with.";
  const c = vizCanvas("chart-eco-vitals", chartH(430), { minWidth: 640, empty: none });
  if (!c) return;
  const { svg, width, height } = c, cols = width < 760 ? 2 : 3, rows = Math.ceil(d.signs.length / cols), w = width / cols, h = height / rows;
  const show = (v, s) => (s.unit === "%" ? `${Math.round(v)}%` : v.toFixed(s.key === "card" ? 2 : 1));
  d.signs.forEach((s, i) => {
    const g = svg.append("g").attr("transform", `translate(${(i % cols) * w},${Math.floor(i / cols) * h})`), m = { left: 40, right: 48, top: 40, bottom: 26 };
    const pts = d.points.filter((p) => p[s.key] !== null), x = d3.scalePoint().domain(d.points.map((p) => p.ym)).range([m.left, w - m.right]);
    const goal = s.low ?? s.high, all = [...pts.map((p) => p[s.key]), goal, 0], span = d3.extent(all), pad = (span[1] - span[0]) * 0.12 || 1;
    const y = d3.scaleLinear().domain([Math.max(-120, span[0] - (span[0] < 0 ? pad : 0)), Math.min(s.unit === "%" ? 200 : 1e6, span[1] + pad)]).range([h - m.bottom, m.top]).clamp(true);
    const zone = s.low !== null ? [y.range()[1], y(s.low)] : [y(s.high), y(Math.max(0, y.domain()[0]))];
    g.append("rect").attr("x", m.left).attr("width", w - m.left - m.right).attr("y", zone[0]).attr("height", Math.max(0, zone[1] - zone[0])).attr("fill", ECO.good).attr("fill-opacity", 0.14);
    g.append("line").attr("x1", m.left).attr("x2", w - m.right).attr("y1", y(goal)).attr("y2", y(goal)).attr("stroke", ECO.good).attr("stroke-dasharray", "4,3");
    axisText(g.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(4).tickFormat((v) => show(v, s))), ECO.soft, "9px");
    axisText(g.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((_, k) => k % 12 === 5)).tickFormat(MONTH_LABEL)), ECO.soft, "9px");
    const color = s.healthy ? ECO.good : ECO.bad, last = pts[pts.length - 1];
    g.append("path").datum(pts).attr("fill", "none").attr("stroke", color).attr("stroke-width", 2.4).attr("d", d3.line().x((p) => x(p.ym)).y((p) => y(p[s.key])).curve(d3.curveMonotoneX));
    g.append("circle").attr("cx", x(last.ym)).attr("cy", y(last[s.key])).attr("r", 5).attr("fill", color);
    label(g, x(last.ym) + 9, y(last[s.key]) + 4, show(last[s.key], s), { size: 13, weight: 700, fill: color });
    label(g, m.left - 26, 16, s.name, { size: 12, weight: 700 });
    label(g, m.left - 26, 30, `${s.low !== null ? "Healthy from" : "Healthy up to"} ${show(goal, s)}${s.unit === "%" ? "" : " months"}${s.better === null ? "" : s.better ? " · better than a year ago" : " · worse than a year ago"}`, { size: 10, fill: ECO.soft });
    pts.forEach((p) => clickable(g.append("rect").attr("x", x(p.ym) - x.step() / 2).attr("width", x.step()).attr("y", m.top).attr("height", h - m.top - m.bottom).attr("fill", "transparent"),
      () => openDrawer({ ym: p.ym }, `Transactions — ${MONTH_LABEL(p.ym)}`), () => `<strong>${s.name}</strong><br/>12 months to ${MONTH_LABEL(p.ym)}: ${show(p[s.key], s)}${s.unit === "%" ? " of income" : " months"}`));
  });
}

function drawEcoClock(d) {
  const c = vizCanvas("chart-eco-clock", chartH(400), { empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 54, right: 20, top: 16, bottom: 42 };
  const fit = (key) => { const v = d.rows.map((r) => Math.max(-100, Math.min(100, r[key]))), e = d3.extent([...v, -12, 12]), pad = (e[1] - e[0]) * 0.1; return [e[0] - pad, e[1] + pad]; };
  const x = d3.scaleLinear().domain(fit("income")).range([m.left, width - m.right]).clamp(true), y = d3.scaleLinear().domain(fit("spend")).range([height - m.bottom, m.top]).clamp(true);
  const lo = Math.max(x.domain()[0], y.domain()[0]), hi = Math.min(x.domain()[1], y.domain()[1]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat((v) => `${v}%`)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat((v) => `${v}%`)));
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top).attr("y2", height - m.bottom).attr("stroke", ECO.calm);
  svg.append("line").attr("x1", x(lo)).attr("y1", y(lo)).attr("x2", x(hi)).attr("y2", y(hi)).attr("stroke", ECO.soft).attr("stroke-dasharray", "5,4");
  label(svg, width - m.right, height - 8, "Income growth in a year →", { size: 11, anchor: "end", fill: ECO.soft });
  svg.append("text").attr("transform", `translate(13,${m.top + 6}) rotate(-90)`).attr("text-anchor", "end").attr("fill", ECO.soft).style("font-size", "11px").text("Spending growth in a year →");
  label(svg, width - m.right - 4, height - m.bottom - 10, "Building", { size: 13, weight: 700, anchor: "end", fill: ECO_PHASES.Building });
  label(svg, width - m.right - 4, m.top + 14, "Stretching", { size: 13, weight: 700, anchor: "end", fill: ECO_PHASES.Stretching });
  if (x(0) - m.left > 80) {
    label(svg, m.left + 8, m.top + 14, "Squeezed", { size: 13, weight: 700, fill: ECO_PHASES.Squeezed });
    label(svg, m.left + 8, height - m.bottom - 10, "Trimming", { size: 13, weight: 700, fill: ECO_PHASES.Trimming });
  }
  const px = (r) => x(r.income), py = (r) => y(r.spend), n = d.rows.length;
  d.rows.slice(1).forEach((r, i) => svg.append("line").attr("x1", px(d.rows[i])).attr("y1", py(d.rows[i])).attr("x2", px(r)).attr("y2", py(r)).attr("stroke", ECO.ink).attr("stroke-opacity", 0.2 + 0.6 * (i / n)).attr("stroke-width", 1.6));
  d.rows.forEach((r, i) => {
    const last = i === n - 1, g = svg.append("g");
    g.append("circle").attr("cx", px(r)).attr("cy", py(r)).attr("r", last ? 10 : 5.5).attr("fill", ECO_PHASES[r.phase]).attr("fill-opacity", 0.35 + 0.65 * ((i + 1) / n)).attr("stroke", last ? ECO.ink : "none").attr("stroke-width", 2);
    clickable(g, () => openDrawer({ ym: r.ym }, `Transactions — ${MONTH_LABEL(r.ym)}`), () => `<strong>12 months to ${MONTH_LABEL(r.ym)}</strong><br/>Income ${signed(r.income, 0)}<br/>Spending ${signed(r.spend, 0)}<br/>${r.phase}`);
  });
  [d.rows[0], d.rows[n - 1]].forEach((r) => { const left = px(r) > width - 120; label(svg, px(r) + (left ? -14 : 14), py(r) + 4, MONTH_LABEL(r.ym), { size: 11, weight: 700, anchor: left ? "end" : "start" }); });
}

function drawEcoResponse(d) {
  const c = vizCanvas("chart-eco-response", chartH(400), { empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 48, right: 24, top: 46, bottom: 42 }, sets = [["Spent", d.spent, ECO.trend], ["Put into savings", d.invested, ECO.good]].filter(([, s]) => s.length);
  const x = d3.scalePoint().domain(d3.range(7)).range([m.left + 14, width - m.right - 14]), all = sets.flatMap(([, s]) => s.flatMap((p) => [p.lo, p.hi]));
  const y = d3.scaleLinear().domain([Math.max(-120, Math.min(-10, d3.min(all))), Math.min(220, Math.max(100, d3.max(all)))]).nice().range([height - m.bottom, m.top]).clamp(true);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickFormat((h) => (h ? `+${h}` : "Same"))));
  label(svg, width - m.right, height - 6, "Months after the extra income →", { size: 11, anchor: "end", fill: ECO.soft });
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6)));
  [0, 100].forEach((v) => svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(v)).attr("y2", y(v)).attr("stroke", ECO.calm).attr("stroke-dasharray", v ? "4,3" : null));
  label(svg, width - m.right, y(100) - 5, "All of it", { size: 10, anchor: "end", fill: ECO.soft });
  wrapLegend(svg, sets.map(([name, , color]) => ({ name: `${name}, with its likely range`, color })), m.left, 14, width - m.left - 10);
  sets.forEach(([, s, color]) => svg.append("path").datum(s).attr("fill", color).attr("fill-opacity", 0.14).attr("d", d3.area().x((p) => x(p.h)).y0((p) => y(p.lo)).y1((p) => y(p.hi)).curve(d3.curveMonotoneX)));
  sets.forEach(([, s, color]) => {
    svg.append("path").datum(s).attr("fill", "none").attr("stroke", color).attr("stroke-width", 2.6).attr("d", d3.line().x((p) => x(p.h)).y((p) => y(p.share)).curve(d3.curveMonotoneX));
    svg.append("g").selectAll("circle").data(s).join("circle").attr("cx", (p) => x(p.h)).attr("cy", (p) => y(p.share)).attr("r", 4.5).attr("fill", (p) => (p.lo > 0 || p.hi < 0 ? color : ECO.calm)).attr("stroke", color).attr("stroke-width", 1.6);
  });
  d3.range(7).forEach((h) => svg.append("rect").attr("x", x(h) - x.step() / 2).attr("width", x.step()).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "transparent")
    .on("mousemove", (evt) => showTip(evt, `<strong>${h ? `After ${h} month${h > 1 ? "s" : ""}` : "Same month"}</strong>${sets.map(([name, s]) => `<br/>${name}: ${Math.round(s[h].share)} of 100 (${Math.round(s[h].lo)} to ${Math.round(s[h].hi)})`).join("")}`)).on("mouseleave", hideTip));
}

/* Two levels: categories first, then the payees of one category. A payee opens its payments. */
function drawEcoMovers(d, category = null) {
  const path = document.getElementById("eco-movers-path");
  path.innerHTML = category ? `<button type="button" class="btn btn-ghost">‹ All categories</button><strong>${escapeHtml(category)}</strong>` : "";
  path.querySelector("button")?.addEventListener("click", () => refreshEcoMovers(null));
  const rows = d.rows.filter((r) => Math.abs(r.change) >= 1), c = vizCanvas("chart-eco-movers", chartH(Math.max(200, 74 + rows.length * 27)), { minWidth: 560, empty: rows.length ? null : "Nothing changed between the two years." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: Math.min(190, width * 0.27), right: 74, top: 34, bottom: 28 }, name = (r) => r.category;
  const y = d3.scaleBand().domain(rows.map(name)).range([m.top, height - m.bottom]).padding(0.28);
  const ends = rows.flatMap((r) => [Math.max(0, r.volume) + Math.max(0, r.size), Math.min(0, r.volume) + Math.min(0, r.size)]), e = d3.extent([...ends, 0]), pad = (e[1] - e[0]) * 0.08;
  const x = d3.scaleLinear().domain([e[0] < 0 ? e[0] - pad : 0, e[1] + pad]).range([m.left, width - m.right]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat(fmtCompact)));
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top).attr("y2", height - m.bottom).attr("stroke", ECO.soft);
  wrapLegend(svg, [{ name: "More or fewer payments", color: ECO.spend }, { name: "Larger or smaller payments", color: ECO.trend }, { name: "Both together", color: ECO.soft }], m.left, 14, width - m.left);
  rows.forEach((r) => {
    const g = svg.append("g"), mid = y(name(r)) + y.bandwidth() / 2;
    let up = 0, down = 0;
    [[r.volume, ECO.spend], [r.size, ECO.trend]].forEach(([v, color]) => {
      const a = v >= 0 ? up : down + v, b = v >= 0 ? up + v : down;
      if (v >= 0) up += v; else down += v;
      g.append("rect").attr("x", x(a)).attr("width", Math.max(0, x(b) - x(a))).attr("y", y(name(r))).attr("height", y.bandwidth()).attr("fill", color).attr("fill-opacity", 0.8);
    });
    g.append("line").attr("x1", x(r.change)).attr("x2", x(r.change)).attr("y1", y(name(r)) - 3).attr("y2", y(name(r)) + y.bandwidth() + 3).attr("stroke", ECO.ink).attr("stroke-width", 3);
    label(g, m.left - 8, mid + 4, clip(name(r), Math.floor(m.left / 6.4)), { anchor: "end", size: 11 });
    label(g, x(Math.max(up, 0)) + 7, mid + 4, `${r.change > 0 ? "+" : ""}${fmtCompact(r.change)}`, { size: 11, weight: 700, fill: r.change > 0 ? ECO.bad : ECO.good });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", y(name(r))).attr("height", y.bandwidth()).attr("fill", "transparent");
    const open = category ? () => openDrawer({ category, counterparty: r.category, flow: "expense", ...ALL_TIME }, `${category} — ${r.category}`) : () => refreshEcoMovers(r.category);
    clickable(g, open, () => `<strong>${escapeHtml(name(r))}</strong><br/>${fmtINR(r.before)} → ${fmtINR(r.now)}<br/>Payments: ${r.n_before} → ${r.n_now}<br/>From the number of payments: ${fmtINR(r.volume)}<br/>From their size: ${fmtINR(r.size)}${r.one_payment ? "<br/>Mostly one payment" : ""}`);
  });
}

async function refreshEcoMovers(category) {
  hideTip();
  try {
    drawEcoMovers(category ? await apiGet(`/api/economics/movers?category=${encodeURIComponent(category)}`) : (await apiGet("/api/economics")).movers, category);
  } catch (err) {
    if (err.name !== "AbortError") document.getElementById("eco-movers-path").textContent = `Couldn't load the payees: ${err.message}`;
  }
}

function drawEcoPrices(d) {
  const c = vizCanvas("chart-eco-prices", chartH(400), { minWidth: 640, empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, split = width * 0.46, m = { left: 48, top: 44, bottom: 30 }, bars = d.years.slice(1).filter((r) => r.change_pct !== null);
  const x = d3.scaleBand().domain(bars.map((r) => r.label)).range([m.left, split - 26]).padding(0.35), lim = d3.max(bars, (r) => Math.abs(r.change_pct) + r.error_pct) || 1;
  const y = d3.scaleLinear().domain([-lim, lim]).nice().range([height - m.bottom, m.top]);
  label(svg, m.left - 30, 16, "Change per year, with its likely range", { size: 12, weight: 700 });
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat((v) => `${v}%`)));
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickFormat((v) => v.slice(0, 4))));
  svg.append("line").attr("x1", m.left).attr("x2", split - 26).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", ECO.soft);
  bars.forEach((r) => {
    const sure = Math.abs(r.change_pct) > r.error_pct, color = !sure ? ECO.calm : r.change_pct > 0 ? ECO.bad : ECO.good, mid = x(r.label) + x.bandwidth() / 2, g = svg.append("g");
    g.append("rect").attr("x", x(r.label)).attr("width", x.bandwidth()).attr("y", Math.min(y(0), y(r.change_pct))).attr("height", Math.max(2, Math.abs(y(0) - y(r.change_pct)))).attr("rx", 3).attr("fill", color).attr("fill-opacity", 0.75);
    g.append("line").attr("x1", mid).attr("x2", mid).attr("y1", y(r.change_pct - r.error_pct)).attr("y2", y(r.change_pct + r.error_pct)).attr("stroke", ECO.ink).attr("stroke-width", 1.6);
    label(g, mid, y(r.change_pct + r.error_pct) - 6, signed(r.change_pct), { anchor: "middle", size: 10.5, weight: 700 });
    g.on("mousemove", (evt) => showTip(evt, `<strong>12 months to ${MONTH_LABEL(r.label)}</strong><br/>Same payees: ${signed(r.change_pct)} (give or take ${r.error_pct})<br/>${r.items} payees, ${Math.round(r.coverage_pct)}% of spending<br/>${sure ? "" : "Within the usual scatter"}`)).on("mouseleave", hideTip);
  });
  const items = d.items.slice(0, 10), L = split + Math.min(130, width * 0.15), yy = d3.scaleBand().domain(items.map((_, i) => i)).range([m.top, height - m.bottom]).padding(0.3);
  const xx = d3.scaleLog().domain([Math.max(1, d3.min(items, (r) => Math.min(r.old, r.new)) * 0.8), d3.max(items, (r) => Math.max(r.old, r.new)) * 1.25]).range([L, width - 62]);
  label(svg, split, 16, "Typical payment: last year → this year", { size: 12, weight: 700 });
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(xx).tickValues(logTicks(xx)).tickFormat(fmtCompact)));
  items.forEach((r, i) => {
    const g = svg.append("g"), mid = yy(i) + yy.bandwidth() / 2, color = r.change_pct > 0.5 ? ECO.bad : r.change_pct < -0.5 ? ECO.good : ECO.calm;
    label(g, L - 10, mid + 4, clip(r.payee, Math.max(8, Math.floor((L - split) / 6.6))), { anchor: "end", size: 11 });
    g.append("line").attr("x1", xx(r.old)).attr("x2", xx(r.new)).attr("y1", mid).attr("y2", mid).attr("stroke", color).attr("stroke-width", 3).attr("stroke-opacity", 0.6);
    g.append("circle").attr("cx", xx(r.old)).attr("cy", mid).attr("r", 4.5).attr("fill", "none").attr("stroke", color).attr("stroke-width", 2);
    g.append("circle").attr("cx", xx(r.new)).attr("cy", mid).attr("r", 5.5).attr("fill", color);
    label(g, width - 4, mid + 4, signed(r.change_pct, 0), { anchor: "end", size: 11, weight: 700, fill: color });
    g.append("rect").attr("x", split).attr("width", width - split).attr("y", yy(i)).attr("height", yy.bandwidth()).attr("fill", "transparent");
    clickable(g, () => openDrawer({ category: r.category, counterparty: r.payee, flow: "expense", ...ALL_TIME }, `${r.payee} — ${r.category}`), () => `<strong>${escapeHtml(r.payee)}</strong> (${escapeHtml(r.category)})<br/>Typical payment ${fmtINR(r.old)} → ${fmtINR(r.new)}<br/>Effect on your year: ${fmtINR(r.effect)}`);
  });
}

function drawEcoIncome(d) {
  const c = vizCanvas("chart-eco-income", chartH(360), { empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 58, right: 12, top: 40, bottom: 30 };
  const x = d3.scaleBand().domain(d.rows.map((r) => r.label)).range([m.left, width - m.right]).padding(0.25), y = d3.scaleLinear().domain([0, d3.max(d.rows, (r) => Math.max(r.real, r.nominal)) * 1.12]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickFormat((v) => v.slice(0, 4))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  wrapLegend(svg, [{ name: "Amount received", color: ECO.calm }, { name: "In today's money", color: ECO.good }], m.left, 14, width - m.left);
  d.rows.forEach((r) => {
    const g = svg.append("g"), w = x.bandwidth();
    g.append("rect").attr("x", x(r.label)).attr("width", w * 0.42).attr("y", y(r.nominal)).attr("height", y(0) - y(r.nominal)).attr("rx", 2).attr("fill", ECO.calm).attr("fill-opacity", 0.7);
    g.append("rect").attr("x", x(r.label) + w * 0.46).attr("width", w * 0.54).attr("y", y(r.real)).attr("height", y(0) - y(r.real)).attr("rx", 2).attr("fill", ECO.good).attr("fill-opacity", 0.8);
    if (w > 34) label(g, x(r.label) + w * 0.73, y(r.real) - 5, fmtCompact(r.real), { anchor: "middle", size: 10, weight: 700 });
    clickable(g, () => openDrawer({ year: r.label.slice(0, 4), month: "ALL", flow: "income" }, `Income — ${r.label.slice(0, 4)}`), () => `<strong>${MONTH_LABEL(r.from)} to ${MONTH_LABEL(r.label)}</strong><br/>Received ${fmtINR(r.nominal)}<br/>In today's money ${fmtINR(r.real)}`);
  });
}

function drawEcoStress(d) {
  const c = vizCanvas("chart-eco-stress", chartH(360), { empty: d.events.length ? null : "There is not enough history for a stress test." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 12, right: 78, top: 40, bottom: 14 }, y = d3.scaleBand().domain(d.events.map((e) => e.name)).range([m.top, height - m.bottom]).padding(0.12);
  const x = d3.scaleLinear().domain([0, Math.max(d3.max(d.events, (e) => e.cost), d.cash)]).range([m.left, width - m.right]);
  wrapLegend(svg, [{ name: `Covered by your cash (${fmtCompact(d.cash)})`, color: ECO.good }, { name: "Not covered", color: ECO.bad }], m.left, 14, width - m.left);
  d.events.forEach((e) => {
    const g = svg.append("g"), h = Math.min(26, y.bandwidth() * 0.46), top = y(e.name) + y.bandwidth() * 0.44, covered = Math.min(d.cash, e.cost);
    label(g, m.left, top - 6, e.name, { size: 11.5, weight: 700 });
    g.append("rect").attr("x", x(0)).attr("width", x(e.cost) - x(0)).attr("y", top).attr("height", h).attr("rx", 4).attr("fill", ECO.bad).attr("fill-opacity", 0.32);
    g.append("rect").attr("x", x(0)).attr("width", Math.max(2, x(covered) - x(0))).attr("y", top).attr("height", h).attr("rx", 4).attr("fill", ECO.good).attr("fill-opacity", 0.9);
    label(g, x(e.cost) + 8, top + h / 2 + 4, fmtCompact(e.cost), { size: 12, weight: 700, fill: e.covered_pct >= 100 ? ECO.good : ECO.bad });
    g.on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(e.name)}</strong><br/>${escapeHtml(e.how)}<br/>Cost ${fmtINR(e.cost)} · covered ${Math.round(e.covered_pct)}%`)).on("mouseleave", hideTip);
  });
}

function drawEcoElasticity(d) {
  const c = vizCanvas("chart-eco-elasticity", chartH(460), { empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { left: Math.min(170, width * 0.3), right: 44, top: 52, bottom: 30 }, colors = { Luxury: ECO.trend, Need: ECO.good, "Rises with income": ECO.spend, "Falls when income rises": ECO.violet, "No clear link": ECO.calm };
  const y = d3.scaleBand().domain(d.rows.map((r) => r.category)).range([m.top, height - m.bottom]).padding(0.3), r = d3.scaleSqrt().domain([0, d3.max(d.rows, (q) => q.yearly)]).range([3, 9]);
  const x = d3.scaleLinear().domain([Math.max(-6, Math.min(-1, d3.min(d.rows, (q) => q.e) - 0.8)), Math.min(7, Math.max(2.5, d3.max(d.rows, (q) => q.e) + 0.8))]).range([m.left, width - m.right]).clamp(true);
  svg.append("rect").attr("x", x(0)).attr("width", x(1) - x(0)).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", ECO.good).attr("fill-opacity", 0.12);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(7)));
  [0, 1].forEach((v) => svg.append("line").attr("x1", x(v)).attr("x2", x(v)).attr("y1", m.top).attr("y2", height - m.bottom).attr("stroke", ECO.soft).attr("stroke-dasharray", v ? "4,3" : null));
  const used = new Set(d.rows.map((q) => q.kind));
  wrapLegend(svg, Object.entries(colors).filter(([k]) => used.has(k)).map(([name, color]) => ({ name, color })), 8, 14, width - 16);
  d.rows.forEach((q) => {
    const g = svg.append("g"), mid = y(q.category) + y.bandwidth() / 2, color = colors[q.kind], faint = q.kind === "No clear link";
    label(g, m.left - 8, mid + 4, clip(q.category, Math.floor(m.left / 6.6)), { anchor: "end", size: 11 });
    g.append("line").attr("x1", x(q.lo)).attr("x2", x(q.hi)).attr("y1", mid).attr("y2", mid).attr("stroke", color).attr("stroke-width", faint ? 1.4 : 2.6).attr("stroke-opacity", faint ? 0.55 : 0.9);
    g.append("circle").attr("cx", x(q.e)).attr("cy", mid).attr("r", r(q.yearly)).attr("fill", color).attr("fill-opacity", faint ? 0.45 : 1);
    label(g, width - 4, mid + 4, q.e.toFixed(1), { anchor: "end", size: 11, weight: faint ? 400 : 700, fill: faint ? ECO.soft : color });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", y(q.category)).attr("height", y.bandwidth()).attr("fill", "transparent");
    clickable(g, () => openDrawer({ category: q.category, flow: "expense", ...ALL_TIME }, `${q.category} — all payments`), () => `<strong>${escapeHtml(q.category)}</strong><br/>If income grows 10%, it changes by about ${signed(q.e * 10, 0)}<br/>Likely range ${q.lo} to ${q.hi}<br/>${q.kind} · ${fmtINR(q.yearly)} in 12 months`);
  });
}

function drawEcoMemory(d) {
  const c = vizCanvas("chart-eco-memory", chartH(460), { empty: d.lags.length ? null : "There are too few months." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 44, right: 12, top: 44, bottom: 42 }, x = d3.scaleBand().domain(d.lags.map((l) => l.lag)).range([m.left, width - m.right]).padding(0.2);
  const lim = Math.max(0.3, d3.max(d.lags, (l) => Math.max(Math.abs(l.r), l.hi, -l.lo))) * 1.1, y = d3.scaleLinear().domain([-lim, lim]).range([height - m.bottom, m.top]), cx = (l) => x(l.lag) + x.bandwidth() / 2;
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((v) => v % 3 === 0 || v === 1))));
  label(svg, width - m.right, height - 6, "Months in between →", { size: 11, anchor: "end", fill: ECO.soft });
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6)));
  svg.append("path").datum(d.lags).attr("fill", ECO.calm).attr("fill-opacity", 0.2).attr("d", d3.area().x(cx).y0((l) => y(l.lo)).y1((l) => y(l.hi)).curve(d3.curveStep));
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", ECO.soft);
  wrapLegend(svg, [{ name: "Counts", color: ECO.trend }, { name: "Could be chance", color: ECO.calm }], m.left, 14, width - m.left);
  d.lags.forEach((l) => {
    const color = l.clear ? ECO.trend : ECO.calm, g = svg.append("g");
    g.append("line").attr("x1", cx(l)).attr("x2", cx(l)).attr("y1", y(0)).attr("y2", y(l.r)).attr("stroke", color).attr("stroke-width", l.clear ? 4 : 2.4);
    g.append("circle").attr("cx", cx(l)).attr("cy", y(l.r)).attr("r", l.clear ? 6.5 : 4).attr("fill", color);
    g.append("rect").attr("x", x(l.lag)).attr("width", x.bandwidth()).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "transparent");
    g.on("mousemove", (evt) => showTip(evt, `<strong>${l.lag} month${l.lag > 1 ? "s" : ""} apart</strong><br/>Similarity ${l.r.toFixed(2)} on a scale from −1 to 1<br/>By chance: ${l.lo.toFixed(2)} to ${l.hi.toFixed(2)}`)).on("mouseleave", hideTip);
  });
}

function drawEcoRidges(d) {
  const c = vizCanvas("chart-eco-ridges", chartH(d.available ? 120 + d.rows.length * 34 : 0), { minWidth: 560, empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 54, right: 150, top: 62, bottom: 30 }, n = d.rows.length, x = d3.scaleLog().domain(d3.extent(d.grid)).range([m.left, width - m.right]);
  const y = d3.scalePoint().domain(d.rows.map((r) => r.year)).range([m.top + 14, height - m.bottom - 2]), rise = (y.step() || 60) * 2.1, h = d3.scaleLinear().domain([0, d3.max(d.rows, (r) => d3.max(r.curve))]).range([0, Math.min(rise, m.top + 6)]);
  const shade = d3.interpolateRgb("#38bdf8", "#a78bfa");
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(logTicks(x)).tickFormat(fmtCompact)));
  label(svg, width - m.right + 14, 16, "Middle payment", { size: 11, weight: 700 });
  d.rows.forEach((r, i) => {
    const g = svg.append("g"), base = y(r.year), color = shade(n > 1 ? i / (n - 1) : 0), pts = d.grid.map((v, k) => [x(v), base - h(r.curve[k])]);
    g.append("path").attr("d", d3.area().x((p) => p[0]).y0(base).y1((p) => p[1]).curve(d3.curveBasis)(pts)).attr("fill", color).attr("fill-opacity", 0.42);
    g.append("path").attr("d", d3.line().curve(d3.curveBasis)(pts)).attr("fill", "none").attr("stroke", color).attr("stroke-width", 1.8);
    g.append("circle").attr("cx", x(Math.max(d.grid[0], r.median))).attr("cy", base).attr("r", 4.5).attr("fill", ECO.trend);
    label(g, m.left - 10, base + 1, r.year, { anchor: "end", size: 12, weight: 700 });
    label(g, width - m.right + 14, base + 1, `${fmtINR(r.median)} · ${r.n.toLocaleString()} payments`, { size: 10.5 });
    clickable(g, () => openDrawer({ year: String(r.year), month: "ALL", flow: "expense" }, `Payments — ${r.year}`), () => `<strong>${r.year}</strong><br/>${r.n.toLocaleString()} payments<br/>Half are below ${fmtINR(r.median)}<br/>One in twenty is above ${fmtINR(r.big)}`);
  });
}

function ecoTable(rows) {
  const tbody = document.querySelector("#table-eco-stats tbody");
  tbody.innerHTML = rows.length ? rows.map((r) => `<tr data-category="${escapeHtml(r.category)}" style="cursor:pointer"><td><strong>${escapeHtml(r.category)}</strong></td><td class="num">${fmtINR(r.monthly)}</td>
    <td class="num ${r.steady ? (r.trend_pct > 0 ? "neg" : "pos") : ""}">${signed(r.trend_pct)}</td><td>${r.steady ? "Yes" : "No"}</td><td class="num">${r.swing_pct}%</td><td class="num">${r.used_pct}%</td>
    <td>${r.peak_month ? MONTH_NAMES[r.peak_month] : "—"}</td><td class="num">${r.elasticity === null ? "—" : r.elasticity.toFixed(1)}${r.link && r.link !== "No clear link" ? "" : r.elasticity === null ? "" : " (not clear)"}</td></tr>`).join("")
    : `<tr><td colspan="8" class="card-hint">No category has enough months yet.</td></tr>`;
  tbody.querySelectorAll("tr[data-category]").forEach((tr) => tr.addEventListener("click", () => openDrawer({ category: tr.dataset.category, flow: "expense", ...ALL_TIME }, `${tr.dataset.category} — all payments`)));
}
