/* Predictions & Early Warnings tab, loan outlook, adviser plan, and gap bridge.
   Charts use solid fills only: SVG filters and gradients render differently in Safari and in PDF export. */
const MONTH_LABEL = (ym) => `${MONTH_NAMES[Number(ym.slice(5))]} ${ym.slice(2, 4)}`;

/** Clear a container and return a sized SVG, or null (with a message) when there is nothing to draw. */
function vizCanvas(id, height, { minWidth = 440, empty = null } = {}) {
  const el = document.getElementById(id);
  if (!el) return null;
  el.innerHTML = "";
  if (empty) {
    el.innerHTML = `<p class="card-hint">${escapeHtml(empty)}</p>`;
    return null;
  }
  const width = Math.max(el.clientWidth || minWidth, minWidth);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  return { el, svg, width, height };
}

const axisText = (g, color = "#94a3b8", size = "10px") => g.selectAll("text").attr("fill", color).style("font-size", size);
const label = (g, x, y, text, { fill = "#cbd5e1", size = 11, anchor = "start", weight = 400 } = {}) =>
  g.append("text").attr("x", x).attr("y", y).attr("fill", fill).attr("text-anchor", anchor).style("font-size", `${size}px`).style("font-weight", weight).text(text);
const clip = (s, n) => (String(s).length > n ? `${String(s).slice(0, n - 1)}…` : String(s));

/** Legend that wraps to new lines instead of overlapping. Returns the height used. */
function wrapLegend(svg, items, x0, y0, maxWidth) {
  let x = x0, y = y0;
  items.forEach(({ name, color }) => {
    const w = 22 + name.length * 5.9;
    if (x > x0 && x + w > x0 + maxWidth) { x = x0; y += 15; }
    svg.append("circle").attr("cx", x + 4).attr("cy", y - 3.5).attr("r", 4).attr("fill", color);
    label(svg, x + 12, y, name, { size: 10 });
    x += w;
  });
  return y - y0 + 15;
}

window.renderPredictTab = async function renderPredictTab() {
  const p = await apiGet("/api/predictions");
  renderPredictKpis(p);
  drawLandingCone(p.landing);
  drawBillOrbit(p.bills);
  drawGapForecast(p.forecast);
  drawSpendingEras(p.eras);
  drawPayeeGalaxy(p.payees);
  drawMonthRiskClock(p.month_risk);
  renderModelTable(p.forecast);
  renderBillTable(p.bills);
  renderUnusualTable(p.unusual);
  renderSinkingTable(p.sinking_fund);
};

function renderPredictKpis(p) {
  const f = p.forecast, l = p.landing, b = p.bills, r = p.month_risk;
  const card = (title, value, cls, sub) =>
    `<div class="kpi"><div class="kpi-label">${title}</div><div class="kpi-value ${cls}">${value}</div><div class="kpi-sub">${sub}</div></div>`;
  const parts = [];
  if (f.available) {
    parts.push(card("Next 12 Months, If Nothing Changes", fmtINR(f.total_gap), f.total_gap < 0 ? "neg" : "pos", `Likely between ${fmtCompact(f.total_low)} and ${fmtCompact(f.total_high)}`));
    parts.push(card(`Expected in ${MONTH_LABEL(f.months[0].ym)}`, fmtINR(f.months[0].gap), f.months[0].gap < 0 ? "neg" : "pos", `${f.months[0].deficit_prob_pct}% chance of overspending`));
  }
  if (l.available) parts.push(card("This Month Lands Near", fmtINR(l.spend.mid), "warn", `Spent so far ${fmtCompact(l.spend.booked)} by day ${l.day}`));
  if (b.available) parts.push(card(`Bills in ${b.days_ahead} Days`, fmtINR(b.upcoming_total), "info", `${b.upcoming.length} payments · ${b.accuracy.hit_rate_pct ?? "–"}% of past bills found`));
  if (r.available) parts.push(card("High-Spend Month Risk", `${r.probability_pct}%`, "warn", r.useful ? "From the model" : "From history: not predictable"));
  document.getElementById("predict-kpis").innerHTML = parts.join("");
}

/* Landing Cone: this month so far, what is typical, and where it is likely to end. */
function drawLandingCone(d) {
  const c = vizCanvas("chart-landing", chartH(330), { empty: d.available ? null : d.reason });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 40, right: 74, bottom: 34, left: 60 };
  const x = d3.scaleLinear().domain([1, d.days_in_month]).range([m.left, width - m.right]);
  const y = d3.scaleLinear().domain([0, Math.max(d.spend.high, d3.max(d.curve, (p) => p.typical)) * 1.08]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(8).tickFormat((v) => `Day ${v}`)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  const past = d.curve.filter((p) => p.actual !== null), future = d.curve.filter((p) => p.mid !== undefined);
  svg.append("path").datum(future).attr("fill", "#f59e0b").attr("fill-opacity", 0.22).attr("d", d3.area().x((p) => x(p.day)).y0((p) => y(p.low)).y1((p) => y(p.high)));
  svg.append("path").datum(past).attr("fill", "#38bdf8").attr("fill-opacity", 0.16).attr("d", d3.area().x((p) => x(p.day)).y0(y(0)).y1((p) => y(p.actual)).curve(d3.curveStepAfter));
  svg.append("path").datum(d.curve).attr("fill", "none").attr("stroke", "#94a3b8").attr("stroke-width", 1.6).attr("stroke-dasharray", "4,4").attr("d", d3.line().x((p) => x(p.day)).y((p) => y(p.typical)));
  svg.append("path").datum(past).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2.6).attr("d", d3.line().x((p) => x(p.day)).y((p) => y(p.actual)).curve(d3.curveStepAfter));
  svg.append("path").datum(future).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.4).attr("stroke-dasharray", "6,4").attr("d", d3.line().x((p) => x(p.day)).y((p) => y(p.mid)));
  const end = future[future.length - 1];
  svg.append("circle").attr("cx", x(end.day)).attr("cy", y(end.mid)).attr("r", 6).attr("fill", "#f59e0b");
  label(svg, x(end.day) + 10, y(end.mid) + 4, fmtCompact(end.mid), { fill: "#f59e0b", size: 13, weight: 700 });
  wrapLegend(svg, [{ name: "This month", color: "#38bdf8" }, { name: "Typical month", color: "#94a3b8" }, { name: "Expected landing and range", color: "#f59e0b" }], m.left, 16, width - m.left - 10);
  svg.append("rect").attr("x", m.left).attr("y", m.top).attr("width", width - m.left - m.right).attr("height", height - m.top - m.bottom).attr("fill", "transparent")
    .on("mousemove", (evt) => {
      const p = d.curve[Math.max(0, Math.min(d.curve.length - 1, Math.round(x.invert(d3.pointer(evt)[0])) - 1))];
      showTip(evt, `<strong>Day ${p.day}</strong><br/>Typical: ${fmtINR(p.typical)}${p.actual !== null ? `<br/>This month: ${fmtINR(p.actual)}` : ""}${p.mid !== undefined ? `<br/>Expected: ${fmtINR(p.mid)} (${fmtCompact(p.low)}–${fmtCompact(p.high)})` : ""}`);
    }).on("mouseleave", hideTip);
}

/* Bill Orbit: today is at twelve o'clock and the days run clockwise. */
function drawBillOrbit(d) {
  const has = d.available && d.upcoming.length;
  const c = vizCanvas("chart-bill-orbit", Math.max(360, chartH(380)), { empty: has ? null : "No regular bills were found in your history." });
  if (!c) return;
  const { svg, width, height } = c, R = Math.min(width, height) / 2 - 34;
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2})`);
  const start = new Date(`${d.as_of}T00:00:00`);
  const dayOf = (iso) => Math.round((new Date(`${iso}T00:00:00`) - start) / 864e5);
  const angle = (day) => (day / (d.days_ahead + 1)) * 2 * Math.PI - Math.PI / 2;
  const size = d3.scaleSqrt().domain([0, d3.max(d.upcoming, (b) => b.amount)]).range([4, 30]);
  [0.5, 0.75, 1].forEach((k) => g.append("circle").attr("r", R * k).attr("fill", "none").attr("stroke", "#334155").attr("stroke-dasharray", "2,5"));
  for (let day = 0; day <= d.days_ahead; day += 7) {
    const a = angle(day), when = new Date(start.getTime() + day * 864e5);
    g.append("line").attr("x1", Math.cos(a) * R * 0.42).attr("y1", Math.sin(a) * R * 0.42).attr("x2", Math.cos(a) * R).attr("y2", Math.sin(a) * R).attr("stroke", "#334155");
    label(g, Math.cos(a) * (R + 17), Math.sin(a) * (R + 17) + 4, day === 0 ? "Today" : `${when.getDate()} ${MONTH_NAMES[when.getMonth() + 1]}`, { anchor: "middle", size: 10, fill: day === 0 ? "#38bdf8" : "#94a3b8", weight: day === 0 ? 700 : 400 });
  }
  const color = { Loan: "#f43f5e" };
  const lanes = {};
  const dots = d.upcoming.map((b) => {
    const day = dayOf(b.due), lane = (lanes[day] = (lanes[day] ?? -1) + 1);
    return { ...b, x: Math.cos(angle(day)) * R * (0.86 - lane * 0.2), y: Math.sin(angle(day)) * R * (0.86 - lane * 0.2), r: size(b.amount) };
  }).sort((a, b) => b.r - a.r);
  const nodes = g.selectAll("g.bill").data(dots).join("g").attr("class", "bill").style("cursor", "pointer")
    .on("mousemove", (evt, b) => showTip(evt, `<strong>${escapeHtml(b.description)}</strong><br/>${escapeHtml(b.payee)} · ${escapeHtml(b.category)}<br/>${escapeHtml(b.due)}: <strong>${fmtINR(b.amount)}</strong><br/>${escapeHtml(b.cycle)} · ${escapeHtml(b.confidence)} confidence`))
    .on("mouseleave", hideTip)
    .on("click", (_, b) => openDrawer({ ...ALL_TIME, category: b.category, description: b.description, payee: b.payee }, `${b.description}: past payments`));
  nodes.append("circle").attr("cx", (b) => b.x).attr("cy", (b) => b.y).attr("r", (b) => b.r).attr("fill", (b) => color[b.category] || "#38bdf8").attr("fill-opacity", 0.78).attr("stroke", "#0b1020");
  nodes.filter((b) => b.r > 13).append("text").attr("x", (b) => b.x).attr("y", (b) => b.y + 4).attr("text-anchor", "middle").attr("fill", "#ffffff").style("font-size", "10px").style("font-weight", 700).text((b) => fmtCompact(b.amount));
  label(g, 0, -6, fmtCompact(d.upcoming_total), { anchor: "middle", size: 20, weight: 700, fill: "#e6edf7" });
  label(g, 0, 13, `due in ${d.days_ahead} days`, { anchor: "middle", size: 11, fill: "#94a3b8" });
}

/* 12-month gap: each stem is one month; the band is the likely range. */
function drawGapForecast(f) {
  const c = vizCanvas("chart-gap-forecast", chartH(320), { minWidth: 640, empty: f.available ? null : "At least four complete months are needed for a forecast." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 44, right: 20, bottom: 36, left: 66 }, data = f.months;
  const x = d3.scalePoint().domain(data.map((d) => d.ym)).range([m.left + 20, width - m.right - 20]);
  const y = d3.scaleLinear().domain([Math.min(0, d3.min(data, (d) => d.gap_low)) * 1.05, Math.max(0, d3.max(data, (d) => d.gap_high)) * 1.15 || 1]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickFormat(MONTH_LABEL)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat(fmtCompact)));
  svg.append("path").datum(data).attr("fill", "#a78bfa").attr("fill-opacity", 0.18).attr("d", d3.area().x((d) => x(d.ym)).y0((d) => y(d.gap_low)).y1((d) => y(d.gap_high)).curve(d3.curveMonotoneX));
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#94a3b8").attr("stroke-width", 1.4);
  label(svg, width - m.right, y(0) - 5, "break-even", { anchor: "end", size: 10, fill: "#94a3b8" });
  const g = svg.append("g").selectAll("g").data(data).join("g")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${MONTH_LABEL(d.ym)}</strong><br/>Income: ${fmtINR(d.income)}<br/>Spending: ${fmtINR(d.expense)}<br/>Gap: <strong>${fmtINR(d.gap)}</strong> (${fmtCompact(d.gap_low)} to ${fmtCompact(d.gap_high)})<br/>Chance of overspending: ${d.deficit_prob_pct}%<br/>${Object.entries(d.components).map(([k, v]) => `${k}: ${fmtCompact(v)}`).join(" · ")}`))
    .on("mouseleave", hideTip);
  const col = (d) => (d.gap < 0 ? "#f43f5e" : "#10b981");
  g.append("line").attr("x1", (d) => x(d.ym)).attr("x2", (d) => x(d.ym)).attr("y1", y(0)).attr("y2", (d) => y(d.gap)).attr("stroke", col).attr("stroke-width", 5).attr("stroke-linecap", "round");
  g.append("circle").attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.gap)).attr("r", 8).attr("fill", col);
  g.append("text").attr("x", (d) => x(d.ym)).attr("y", (d) => y(d.gap) + (d.gap < 0 ? 23 : -14)).attr("text-anchor", "middle").attr("fill", "#e2e8f0").style("font-size", "10px").style("font-weight", 700).text((d) => fmtCompact(d.gap));
  wrapLegend(svg, [{ name: "Overspent month", color: "#f43f5e" }, { name: "Month with money left", color: "#10b981" }, { name: "Likely range (8 in 10)", color: "#a78bfa" }], m.left, 16, width - m.left);
}

/* Spending Eras: a staircase of the levels your monthly cost settled at. */
function drawSpendingEras(d) {
  const c = vizCanvas("chart-eras", chartH(330), { minWidth: 640, empty: d.available ? null : "At least 18 complete months are needed to find eras." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 44, right: 20, bottom: 34, left: 62 }, s = d.series;
  const cap = Math.max(d3.quantile(s.map((p) => p.value).sort(d3.ascending), 0.97), d3.max(d.eras, (e) => e.typical_spend) * 1.35);
  const x = d3.scaleBand().domain(s.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.15);
  const y = d3.scaleLinear().domain([0, cap]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(s.filter((p) => p.ym.endsWith("-01")).map((p) => p.ym)).tickFormat((v) => v.slice(0, 4))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  const tone = ["#38bdf8", "#10b981", "#f59e0b", "#f43f5e", "#a78bfa", "#22d3ee"];
  const eraOf = (ym) => d.eras.findIndex((e) => ym >= e.start && ym <= e.end);
  svg.append("g").selectAll("rect").data(s).join("rect").attr("x", (p) => x(p.ym)).attr("width", x.bandwidth()).attr("y", (p) => y(Math.min(p.value, cap))).attr("height", (p) => y(0) - y(Math.min(p.value, cap)))
    .attr("fill", (p) => tone[eraOf(p.ym) % tone.length]).attr("fill-opacity", 0.32).style("cursor", "pointer")
    .on("mousemove", (evt, p) => showTip(evt, `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Living cost: ${fmtINR(p.value)}<br/>Income: ${fmtINR(p.income)}`)).on("mouseleave", hideTip)
    .on("click", (_, p) => openDrawer({ ym: p.ym, flow: "expense" }, `Spending in ${p.ym}`));
  d.eras.forEach((e, i) => {
    const x1 = x(e.start), x2 = x(e.end) + x.bandwidth(), col = tone[i % tone.length];
    svg.append("line").attr("x1", x1).attr("x2", x2).attr("y1", y(e.typical_spend)).attr("y2", y(e.typical_spend)).attr("stroke", col).attr("stroke-width", 4).attr("stroke-linecap", "round");
    svg.append("line").attr("x1", x1).attr("x2", x2).attr("y1", y(e.typical_income)).attr("y2", y(e.typical_income)).attr("stroke", "#e2e8f0").attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4");
    const mid = (x1 + x2) / 2, top = Math.min(y(e.typical_spend), y(e.typical_income)) - 24;
    label(svg, mid, top, `${fmtCompact(e.typical_spend)} / mo`, { anchor: "middle", size: 12, weight: 700, fill: col });
    label(svg, mid, top + 13, e.change_pct === null ? `from ${MONTH_LABEL(e.start)}` : `${e.change_pct > 0 ? "+" : ""}${Math.round(e.change_pct)}% from ${MONTH_LABEL(e.start)}`, { anchor: "middle", size: 10, fill: "#94a3b8" });
  });
  wrapLegend(svg, [{ name: "Solid step: typical monthly living cost (without savings)", color: "#38bdf8" }, { name: "Dashed: typical income", color: "#94a3b8" }], m.left, 14, width - m.left);
}

/* Payee Galaxy: right = paid recently, up = paid in more months, size = total paid. */
function drawPayeeGalaxy(d) {
  const c = vizCanvas("chart-payees", chartH(380), { empty: d.available ? null : "Not enough named payees to group." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 50, right: 20, bottom: 40, left: 46 };
  const x = d3.scaleSymlog().constant(20).domain([d3.max(d.payees, (p) => p.days_since), 0]).range([m.left + 10, width - m.right - 20]);
  const y = d3.scaleLinear().domain([0, d.months * 1.12]).range([height - m.bottom, m.top]);
  const r = d3.scaleSqrt().domain([0, d3.max(d.payees, (p) => p.total)]).range([2.5, 24]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues([0, 30, 90, 180, 365, 700].filter((v) => v <= x.domain()[0])).tickFormat((v) => (v === 0 ? "today" : `${v}d ago`))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5)));
  label(svg, m.left - 36, m.top - 8, "Months active", { size: 10, fill: "#94a3b8" });
  const pts = d.payees.map((p) => ({ ...p, x: x(p.days_since), y: y(p.months_active), r: r(p.total) }));
  const sim = d3.forceSimulation(pts).force("x", d3.forceX((p) => x(p.days_since)).strength(0.5)).force("y", d3.forceY((p) => y(p.months_active)).strength(0.5)).force("hit", d3.forceCollide((p) => p.r + 0.6)).stop();
  const inside = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  for (let i = 0; i < 200; i++) {
    sim.tick();
    pts.forEach((p) => { p.x = inside(p.x, m.left + p.r, width - 6 - p.r); p.y = inside(p.y, m.top - 8 + p.r, height - m.bottom - p.r); });
  }
  const g = svg.append("g").selectAll("g").data(pts).join("g").style("cursor", "pointer")
    .on("mousemove", (evt, p) => showTip(evt, `<strong>${escapeHtml(p.payee)}</strong><br/>${escapeHtml(p.segment)} · ${escapeHtml(p.category)}<br/>${p.count} payments, ${fmtINR(p.total)} in total<br/>Average ${fmtINR(p.avg)} · last ${p.days_since} days ago`)).on("mouseleave", hideTip)
    .on("click", (_, p) => openDrawer({ ...ALL_TIME, payee: p.payee, flow: "expense" }, `Payments to ${p.payee}`));
  g.append("circle").attr("cx", (p) => p.x).attr("cy", (p) => p.y).attr("r", (p) => p.r).attr("fill", (p) => p.color).attr("fill-opacity", 0.76).attr("stroke", "#0b1020");
  g.filter((p) => p.r > 15).append("text").attr("x", (p) => p.x).attr("y", (p) => p.y + 3.5).attr("text-anchor", "middle").attr("fill", "#ffffff").style("font-size", "9.5px").style("font-weight", 700).text((p) => clip(p.payee, Math.floor(p.r / 2.6)));
  wrapLegend(svg, d.segments.map((s) => ({ name: `${s.name} (${s.payees}, ${Math.round(s.share_pct)}%)`, color: s.color })), m.left, 14, width - m.left - 6);
}

/* High-Spend Month Clock: how often each calendar month ran 20%+ above normal. */
function drawMonthRiskClock(d) {
  const c = vizCanvas("chart-month-risk", chartH(380), { empty: d.available ? null : "Five years of history are needed for this view." });
  if (!c) return;
  const { svg, width, height } = c, R = Math.min(width, height) / 2 - 36, inner = R * 0.4;
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2 + 2})`);
  const rad = d3.scaleLinear().domain([0, Math.max(50, d3.max(d.by_calendar_month, (m) => m.rate_pct))]).range([inner, R]);
  const step = (2 * Math.PI) / 12, tone = d3.scaleLinear().domain([0, 25, 50]).range(["#10b981", "#f59e0b", "#f43f5e"]).clamp(true);
  [25, 50].forEach((v) => {
    g.append("circle").attr("r", rad(v)).attr("fill", "none").attr("stroke", "#334155").attr("stroke-dasharray", "3,4");
    label(g, 3, -rad(v) - 3, `${v}%`, { size: 9, fill: "#94a3b8" });
  });
  g.append("circle").attr("r", inner).attr("fill", "none").attr("stroke", "#334155");
  g.selectAll("path").data(d.by_calendar_month).join("path")
    .attr("d", (m) => d3.arc()({ innerRadius: inner, outerRadius: Math.max(inner + 3, rad(m.rate_pct)), startAngle: (m.month - 1) * step + 0.03, endAngle: m.month * step - 0.03, cornerRadius: 4 }))
    .attr("fill", (m) => tone(m.rate_pct)).attr("fill-opacity", 0.85)
    .on("mousemove", (evt, m) => showTip(evt, `<strong>${m.label}</strong><br/>High-spend in ${m.rate_pct}% of ${m.years} years`)).on("mouseleave", hideTip);
  d.by_calendar_month.forEach((m) => {
    const a = (m.month - 0.5) * step - Math.PI / 2;
    label(g, Math.cos(a) * (R + 16), Math.sin(a) * (R + 16) + 4, m.label, { anchor: "middle", size: 11 });
  });
  label(g, 0, 0, `${Math.round(d.probability_pct)}%`, { anchor: "middle", size: 26, weight: 700, fill: "#e6edf7" });
  label(g, 0, 17, `for ${MONTH_LABEL(d.month)}`, { anchor: "middle", size: 10, fill: "#94a3b8" });
}

const emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="card-hint">${escapeHtml(text)}</td></tr>`;

function renderModelTable(f) {
  const body = document.querySelector("#table-models tbody");
  if (!f.available || !f.expense_scores.length) { body.innerHTML = emptyRow(5, "At least 18 complete months are needed to compare models."); return; }
  const inc = Object.fromEntries(f.income_scores.map((r) => [r.model, r]));
  const cell = (r) => `<td class="num">${fmtINR(r.mae)}</td><td class="num ${r.skill_pct > 0 ? "pos" : "neg"}">${r.skill_pct > 0 ? "+" : ""}${r.skill_pct}%</td>`;
  body.innerHTML = f.expense_scores.map((r) => `<tr><td>${r.model.startsWith("Blend") ? `<strong>${escapeHtml(r.model)}</strong>` : escapeHtml(r.model)}${r.used ? ' <span class="pill" data-not-in-sheet>used</span>' : ""}</td>${cell(r)}${inc[r.model] ? cell(inc[r.model]) : "<td></td><td></td>"}</tr>`).join("");
}

function renderBillTable(b) {
  const body = document.querySelector("#table-bills tbody");
  body.innerHTML = b.available && b.upcoming.length
    ? b.upcoming.map((r) => `<tr><td class="nowrap">${escapeHtml(r.due)}</td><td><strong>${escapeHtml(r.description)}</strong><br/><span class="card-hint">${escapeHtml(r.payee)}</span></td><td>${escapeHtml(r.cycle)}</td><td>${escapeHtml(r.confidence)}</td><td class="num neg">${fmtINR(r.amount)}</td></tr>`).join("")
    : emptyRow(5, "No regular bills were found in your history.");
}

function renderSinkingTable(s) {
  const body = document.querySelector("#table-sinking tbody");
  body.innerHTML = s.available && s.items.length
    ? s.items.map((i) => `<tr><td>${escapeHtml(i.category)}${i.example ? `<br/><span class="card-hint">Largest: ${escapeHtml(i.example)}</span>` : ""}</td><td class="num pos">${fmtINR(i.per_month)}</td><td class="num">${fmtINR(i.yearly)}</td><td>${MONTH_LABEL(i.peak_month)}</td><td class="num">${fmtINR(i.peak_amount)}</td></tr>`).join("") + `<tr style="font-weight:700"><td>Total</td><td class="num pos">${fmtINR(s.per_month)}</td><td class="num">${fmtINR(s.per_month * 12)}</td><td></td><td></td></tr>`
    : emptyRow(5, "No large irregular costs were found.");
}

function renderUnusualTable(u) {
  const body = document.querySelector("#table-unusual tbody");
  if (!u.available || !u.items.length) { body.innerHTML = emptyRow(5, "Not enough payments to compare."); return; }
  body.innerHTML = u.items.map((i) => `<tr class="clickable" data-date="${escapeHtml(i.date)}" data-cat="${escapeHtml(i.category)}"><td class="nowrap">${escapeHtml(i.date)}</td><td><strong>${escapeHtml(i.category)}</strong><br/><span class="card-hint">${escapeHtml(i.description)} · ${escapeHtml(i.payee)}</span></td><td>${escapeHtml(i.why)}</td><td class="num">${i.score}</td><td class="num neg">${fmtINR(i.amount)}</td></tr>`).join("");
  body.querySelectorAll("tr.clickable").forEach((tr) => tr.addEventListener("click", () => openDrawer({ date: tr.dataset.date, category: tr.dataset.cat }, `${tr.dataset.cat} on ${tr.dataset.date}`)));
}

/* ---------- Loans tab: EMIs and money lent ---------- */
window.renderLoanOutlook = async function renderLoanOutlook() {
  const { lending, emi, owed } = await apiGet("/api/lending-emi");
  const body = document.querySelector("#table-emi tbody");
  const ends = (e) => (!e.latest_end ? "Not known" : e.earliest_end === e.latest_end ? MONTH_LABEL(e.latest_end) : `${MONTH_LABEL(e.earliest_end)} – ${MONTH_LABEL(e.latest_end)}`);
  const rows = emi.available ? [...emi.active.map((e) => ({ ...e, state: "Active", end: ends(e) })), ...emi.finished.map((e) => ({ ...e, state: "Finished", end: MONTH_LABEL(e.last.slice(0, 7)), basis: "This EMI has ended." }))] : [];
  body.innerHTML = rows.length
    ? rows.map((e) => `<tr><td><strong>${escapeHtml(e.loan)}</strong><br/><span class="card-hint">${escapeHtml(e.basis)}</span></td><td>${e.state}</td><td class="num">${fmtINR(e.emi)}</td><td class="num">${e.state === "Active" && e.to_go !== null ? `${e.made} of ${e.tenure}` : e.recorded ?? e.payments}</td><td class="num">${fmtINR(e.paid)}</td><td class="num">${e.state !== "Active" ? "—" : e.left === null ? "Not known" : `${e.source === "you" ? "" : "about "}${fmtINR(e.left)}`}</td><td>${e.end}</td></tr>`).join("")
    : emptyRow(7, "No EMIs were found.");
  window.drawLoanTracker(emi.active, emi.as_of);
  window.drawLoanSplit(emi.active);

  const people = document.querySelector("#table-lending tbody");
  people.innerHTML = lending.available && lending.people.length
    ? lending.people.slice(0, 10).map((p) => `<tr class="clickable" data-p="${escapeHtml(p.person)}"><td><strong>${escapeHtml(p.person)}</strong>${countedHint(p)}</td><td class="num neg">${fmtINR(p.outstanding)}</td><td class="num">${p.oldest_days}</td><td class="num">${p.chance_365d_pct}%</td><td class="num pos">${fmtINR(p.expected_12m)}</td></tr>`).join("")
    : emptyRow(5, "No money is recorded as still out.");
  const sum = (k) => fmtINR(owed.reduce((n, p) => n + p[k], 0)), lenders = document.querySelector("#table-owed tbody");
  lenders.innerHTML = owed.length
    ? owed.map((p) => `<tr class="clickable" data-p="${escapeHtml(p.person)}"><td><strong>${escapeHtml(p.person)}</strong>${p.what ? `<br/><span class="card-hint">for ${escapeHtml(p.what)}</span>` : ""}${countedHint(p)}</td><td class="num neg">${fmtINR(p.owed)}</td><td class="num">${fmtINR(p.borrowed)}</td><td class="num pos">${fmtINR(p.paid)}</td><td class="nowrap">${p.since}</td><td class="nowrap">${p.last_paid || "Nothing yet"}</td></tr>`).join("") + `<tr style="font-weight:700"><td>Total</td><td class="num neg">${sum("owed")}</td><td class="num">${sum("borrowed")}</td><td class="num pos">${sum("paid")}</td><td></td><td></td></tr>`
    : emptyRow(6, "By your records, you owe nobody money.");
  [people, lenders].forEach((body) => body.querySelectorAll("tr.clickable").forEach((tr) => tr.addEventListener("click", () => openDrawer({ ...ALL_TIME, counterparty: tr.dataset.p, kind: "loan", exclude_loans: "false" }, `Loans with ${tr.dataset.p}`))));
  drawLendingTide(lending);
};

/* Lending Tide: how the money you lent flowed back over time. */
function drawLendingTide(d) {
  const c = vizCanvas("chart-lending", chartH(300), { empty: d.available ? null : "Too few personal loans to learn from." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 26, right: 22, bottom: 36, left: 48 };
  const x = d3.scaleSqrt().domain([0, 730]).range([m.left, width - m.right]), y = d3.scaleLinear().domain([0, 100]).range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues([0, 30, 90, 180, 365, 730]).tickFormat((v) => (v === 365 ? "1 yr" : v === 730 ? "2 yrs" : `${v}d`))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)));
  const path = (gen) => gen.x((p) => x(p.day)).curve(d3.curveMonotoneX);
  svg.append("path").datum(d.curve).attr("fill", "#22d3ee").attr("fill-opacity", 0.2).attr("d", path(d3.area().y0(y(0)).y1((p) => y(p.returned_pct))));
  svg.append("path").datum(d.curve).attr("fill", "none").attr("stroke", "#22d3ee").attr("stroke-width", 3).attr("d", path(d3.line().y((p) => y(p.returned_pct))));
  svg.selectAll("circle").data(d.curve.filter((p) => [30, 90, 365, 730].includes(p.day))).join("circle").attr("cx", (p) => x(p.day)).attr("cy", (p) => y(p.returned_pct)).attr("r", 5).attr("fill", "#22d3ee")
    .on("mousemove", (evt, p) => showTip(evt, `${p.returned_pct}% was back within ${p.day} days`)).on("mouseleave", hideTip);
  d.curve.filter((p) => [30, 90, 365, 730].includes(p.day)).forEach((p) => label(svg, x(p.day), y(p.returned_pct) - 11, `${Math.round(p.returned_pct)}%`, { anchor: "middle", size: 11, weight: 700, fill: "#e2e8f0" }));
  label(svg, m.left, 14, "Share of lent money that was back after this long", { size: 10, fill: "#94a3b8" });
}

/* ---------- CFP tab: adviser plan and gap bridge ---------- */
window.renderAdvisorPlan = async function renderAdvisorPlan() {
  const { plan, bridge } = await apiGet("/api/advisor-plan");
  const box = document.getElementById("advisor-plan");
  const tone = { "This week": "critical", "This month": "high", "Next 3 months": "medium", "Next 12 months": "low" };
  box.innerHTML = plan.available
    ? `<div class="issue-card" style="border-left-color:var(--green)"><strong>${escapeHtml(plan.headline)}</strong></div>
       <div class="plan-grid">${plan.moves.map((m) => `
        <div class="issue-card ${tone[m.when]}">
          <div class="plan-head"><strong>${m.rank}. ${escapeHtml(m.title)}</strong><span class="sev-tag sev-${tone[m.when]}">${escapeHtml(m.when)}</span></div>
          <div class="plan-why">${escapeHtml(m.why)}</div>
          <div class="plan-do"><strong>Do this:</strong> ${escapeHtml(m.do)}</div>
          <div class="card-hint">${m.monthly_impact ? `Worth about ${fmtINR(m.monthly_impact)} a month · ` : ""}${escapeHtml(m.confidence)} confidence</div>
        </div>`).join("")}</div>
       <div class="card-hint">${escapeHtml(plan.disclaimer)}</div>`
    : `<p class="card-hint">At least 12 complete months are needed for a plan.</p>`;
  drawGapBridge(bridge);
};

function drawGapBridge(b) {
  const ok = b.available && b.steps.length;
  const c = vizCanvas("chart-gap-bridge", ok ? chartH(96 + (b.steps.length + 2) * 36) : 100, { minWidth: 640, empty: ok ? null : "No gap to close, or not enough history to compare with." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 26, right: 90, bottom: 40, left: 290 };
  let run = b.start;
  const rows = [{ name: "Expected gap each month", from: 0, to: b.start, total: true }, ...b.steps.map((s) => { const r = { name: s.label, from: run, to: run + s.amount, amount: s.amount }; run += s.amount; return r; }), { name: b.end < 0 ? "Still to find" : "Left over each month", from: 0, to: b.end, total: true }];
  const lo = Math.min(0, d3.min(rows, (r) => Math.min(r.from, r.to))), hi = Math.max(0, d3.max(rows, (r) => Math.max(r.from, r.to)));
  const x = d3.scaleLinear().domain([lo * 1.05, hi * 1.05 || 1]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(rows.map((_, i) => i)).range([m.top, height - m.bottom]).padding(0.28);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat(fmtCompact)));
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top - 8).attr("y2", height - m.bottom).attr("stroke", "#94a3b8").attr("stroke-width", 1.4);
  label(svg, x(0), m.top - 12, "break-even", { anchor: "middle", size: 10, fill: "#94a3b8" });
  rows.forEach((r, i) => {
    const col = r.total ? (r.to < 0 ? "#f43f5e" : "#10b981") : "#38bdf8";
    svg.append("rect").attr("x", x(Math.min(r.from, r.to))).attr("width", Math.max(2, Math.abs(x(r.to) - x(r.from)))).attr("y", y(i)).attr("height", y.bandwidth()).attr("rx", 4).attr("fill", col).attr("fill-opacity", 0.86);
    if (i < rows.length - 1) svg.append("line").attr("x1", x(r.to)).attr("x2", x(r.to)).attr("y1", y(i) + y.bandwidth()).attr("y2", y(i + 1)).attr("stroke", "#94a3b8").attr("stroke-dasharray", "2,2");
    label(svg, m.left - 10, y(i) + y.bandwidth() / 2 + 4, clip(r.name, 46), { anchor: "end", size: 11.5, weight: r.total ? 700 : 400 });
    label(svg, x(Math.max(r.from, r.to)) + 7, y(i) + y.bandwidth() / 2 + 4, `${r.total ? "" : "+"}${fmtCompact(r.total ? r.to : r.amount)}`, { size: 11.5, weight: 700, fill: "#e2e8f0" });
  });
}
