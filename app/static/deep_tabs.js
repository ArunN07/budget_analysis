/* Deep Insights Tabs (Loan ML, Category Pros & Cons, EQ & Values, Self-Improvement) + Universal Panel Summaries */

function _drawSimpleHBar(containerId, items, { labelKey, valueKey, color = "#38bdf8", height: fullHeight = 320, onClick }) {
  const height = chartH(fullHeight);
  const el = document.getElementById(containerId);
  if (!el) return;
  el.innerHTML = "";
  if (!items || !items.length) { el.innerHTML = "<p class='card-hint'>No data in current filter.</p>"; return; }

  const width = Math.max(el.clientWidth || 460, 420);
  const m = { top: 10, right: 86, bottom: 20, left: 155 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${width} ${height}`).style("width", "100%");
  const y = d3.scaleBand().domain(items.map((d) => d[labelKey])).range([m.top, height - m.bottom]).padding(0.24);
  const x = d3.scaleLinear().domain([0, (d3.max(items, (d) => d[valueKey]) || 1) * 1.08]).range([m.left, width - m.right]);

  svg.append("g").attr("transform", `translate(${m.left - 4},0)`).call(d3.axisLeft(y).tickSize(0))
    .call((g) => g.select(".domain").remove()).selectAll("text").attr("fill", "#cbd5e1").style("font-size", "11px")
    .text((t) => (String(t).length > 19 ? String(t).slice(0, 18) + "…" : t));

  const g = svg.append("g").selectAll("g").data(items).join("g")
    .style("cursor", onClick ? "pointer" : "default")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d[labelKey])}</strong><br/>${fmtINR(d[valueKey])}`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => onClick && onClick(d));

  g.append("rect").attr("x", m.left).attr("y", (d) => y(d[labelKey]))
    .attr("width", (d) => Math.max(2, x(d[valueKey]) - m.left)).attr("height", y.bandwidth())
    .attr("fill", (_, i) => (typeof color === "function" ? color(i) : color)).attr("fill-opacity", 0.86).attr("rx", 4);
  g.append("text").attr("x", (d) => x(d[valueKey]) + 6).attr("y", (d) => y(d[labelKey]) + y.bandwidth() / 2 + 4)
    .attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "600").text((d) => fmtCompact(d[valueKey]));
}

window.renderLoansTab = async function renderLoansTab() {
  const data = await apiGet(`/api/loan-analytics?${queryParams()}`);
  const k = data.kpis || {};
  document.getElementById("loan-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Bank / EMI Paid</div><div class="kpi-value neg">${fmtINR(k.emi_paid)}</div><div class="kpi-sub">Inflows: ${fmtCompact(k.emi_inflow)}</div></div>
    <div class="kpi"><div class="kpi-label">Debt-to-Income (DTI)</div><div class="kpi-value ${k.dti_pct > 35 ? "neg" : k.dti_pct > 20 ? "warn" : "pos"}">${k.dti_pct}%</div><div class="kpi-sub">Healthy target: &lt; 25%</div></div>
    <div class="kpi"><div class="kpi-label">Personal Lent</div><div class="kpi-value info">${fmtINR(k.personal_lent)}</div><div class="kpi-sub">Loan To (selected scope)</div></div>
    <div class="kpi"><div class="kpi-label">Personal Returned</div><div class="kpi-value pos">${fmtINR(k.personal_returned)}</div><div class="kpi-sub">Net Gap: ${fmtCompact(k.net_personal_gap)}</div></div>
  `;

  const uEl = document.getElementById("chart-loan-util");
  uEl.innerHTML = "";
  const util = (data.utilization || []).filter((d) => d.amount > 0);
  if (util.length) {
    const w = Math.max(uEl.clientWidth || 440, 400), h = chartH(330), r = donutRadius(w, h, 22);
    const svg = d3.select(uEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const cx = donutLegend(svg, w, h, r, util.map((d, i) => ({ name: d.purpose, value: d.amount, color: PALETTE[i % PALETTE.length] })));
    const g = svg.append("g").attr("transform", `translate(${cx},${h / 2})`);
    const pie = d3.pie().value((d) => d.amount).sort(null).padAngle(0.02);
    const arc = d3.arc().innerRadius(r * 0.55).outerRadius(r).cornerRadius(5);
    g.append("text").attr("text-anchor", "middle").attr("dy", "-0.3em").attr("fill", "#8fa1c2").style("font-size", "11px").text("LOAN-MONTH");
    g.append("text").attr("text-anchor", "middle").attr("dy", "1.0em").attr("fill", "#e6edf7").style("font-size", "14px").style("font-weight", "700").text("UTILIZATION");
    g.selectAll("path").data(pie(util)).join("path").attr("d", arc).attr("fill", (_, i) => PALETTE[i % PALETTE.length])
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.data.purpose)}</strong><br/>${fmtINR(d.data.amount)} (${d.data.pct}%)`))
      .on("mouseleave", hideTip);
  }

  _drawSimpleHBar("chart-loan-emi", data.emi_breakdown || [], {
    labelKey: "description", valueKey: "amount", color: (i) => PALETTE[i % PALETTE.length], height: 330,
    onClick: (d) => openDrawer({ category: "Loan", description: d.description, flow: "expense" }, `Loan — ${d.description}`),
  });
  const dEl = document.getElementById("chart-loan-dti");
  dEl.innerHTML = "";
  const yt = data.yearly_trend || [];
  if (yt.length) {
    const w = Math.max(dEl.clientWidth || 480, 440), h = chartH(320), m = { top: 20, right: 48, bottom: 34, left: 62 };
    const svg = d3.select(dEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scaleBand().domain(yt.map((d) => String(d.year))).range([m.left, w - m.right]).padding(0.26);
    const y = d3.scaleLinear().domain([0, (d3.max(yt, (d) => d.emi_paid) || 1) * 1.15]).nice().range([h - m.bottom, m.top]);
    const yD = d3.scaleLinear().domain([0, Math.max(50, (d3.max(yt, (d) => d.dti_pct) || 50) * 1.1)]).range([h - m.bottom, m.top]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#f43f5e");
    svg.append("g").attr("transform", `translate(${w - m.right},0)`).call(d3.axisRight(yD).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#a78bfa");
    svg.append("g").selectAll("rect").data(yt).join("rect").attr("x", (d) => x(String(d.year))).attr("y", (d) => y(d.emi_paid))
      .attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.emi_paid))).attr("fill", "#f43f5e").attr("fill-opacity", 0.78).attr("rx", 3)
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.year}</strong><br/>EMI Paid: ${fmtINR(d.emi_paid)}<br/>Income: ${fmtINR(d.income)}<br/>DTI: <strong>${d.dti_pct}%</strong>`))
      .on("mouseleave", hideTip);
    const ln = d3.line().x((d) => x(String(d.year)) + x.bandwidth() / 2).y((d) => yD(d.dti_pct)).curve(d3.curveMonotoneX);
    svg.append("path").datum(yt).attr("fill", "none").attr("stroke", "#a78bfa").attr("stroke-width", 2.3).attr("d", ln);
  }

  const cEl = document.getElementById("chart-loan-clusters");
  cEl.innerHTML = "";
  const bc = data.borrower_clusters || [];
  if (bc.length) {
    const w = Math.max(cEl.clientWidth || 480, 440), h = chartH(320), m = { top: 20, right: 20, bottom: 38, left: 56 };
    const svg = d3.select(cEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scaleLog().domain([Math.max(5000, d3.min(bc, (d) => d.lent) || 5000), (d3.max(bc, (d) => d.lent) || 100000) * 1.3]).range([m.left, w - m.right]);
    const y = d3.scaleLinear().domain([0, 105]).range([h - m.bottom, m.top]);
    const r = d3.scaleSqrt().domain([0, d3.max(bc, (d) => d.lent) || 1]).range([5, 18]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(logTicks(x)).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
    svg.selectAll("circle").data(bc).join("circle")
      .attr("cx", (d) => x(Math.max(5000, d.lent))).attr("cy", (d) => y(d.return_rate)).attr("r", (d) => r(d.lent))
      .attr("fill", (d) => d.color).attr("fill-opacity", 0.82).attr("stroke", "#0b1020").style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.person)}</strong><br/>${escapeHtml(d.cluster)}<br/>Lent: ${fmtINR(d.lent)} · Return: ${d.return_rate}%<br/>Pending: ${fmtINR(d.net_pending)}`))
      .on("mouseleave", hideTip)
      .on("click", (_, d) => openDrawer({ ...ALL_TIME, counterparty: d.person, kind: "loan", exclude_loans: "false", exclude_transfers: "true" }, `Loan Ledger — ${d.person}`));
  }
  await window.renderLoanOutlook();
};
let _pcCache = { expenses: [], incomes: [] };
let _pcFlow = "expenses";

window.renderProsConsTab = async function renderProsConsTab() {
  _pcCache = await apiGet(`/api/category-pros-cons?${queryParams()}`);
  drawPcQuadrant(_pcCache.expenses || []);
  _drawSimpleHBar("chart-pc-inc", (_pcCache.incomes || []).slice(0, 10), {
    labelKey: "category", valueKey: "total", color: "#10b981", height: 350,
    onClick: (d) => jumpToCategoryDrilldown(d.category, "income"),
  });
  renderPcTable();

  document.querySelectorAll("#pc-pills .viz-pill").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll("#pc-pills .viz-pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      _pcFlow = btn.dataset.flow;
      renderPcTable();
    };
  });
};

function drawPcQuadrant(rows) {
  const el = document.getElementById("chart-pc-quad");
  if (!el) return;
  el.innerHTML = "";
  const pts = rows.slice(0, 25);
  if (!pts.length) return;
  const w = Math.max(el.clientWidth || 480, 440), h = chartH(350), m = { top: 20, right: 20, bottom: 40, left: 56 };
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
  const x = d3.scaleLinear().domain([Math.min(-50, d3.min(pts, (d) => d.yoy_pct) || -50), Math.max(60, Math.min(200, d3.max(pts, (d) => d.yoy_pct) || 60))]).nice().range([m.left, w - m.right]);
  const y = d3.scaleLinear().domain([0, (d3.max(pts, (d) => d.cv) || 100) * 1.1]).nice().range([h - m.bottom, m.top]);
  const r = d3.scaleSqrt().domain([0, d3.max(pts, (d) => d.total) || 1]).range([5, 20]);

  svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top).attr("y2", h - m.bottom).attr("stroke", "#475569").attr("stroke-dasharray", "4,4");

  const gCol = { A: "#10b981", B: "#f59e0b", C: "#f43f5e" };
  svg.selectAll("circle").data(pts).join("circle")
    .attr("cx", (d) => x(Math.max(x.domain()[0], Math.min(x.domain()[1], d.yoy_pct)))).attr("cy", (d) => y(d.cv))
    .attr("r", (d) => r(d.total)).attr("fill", (d) => gCol[d.grade] || "#38bdf8").attr("fill-opacity", 0.8)
    .attr("stroke", "#0b1020").style("cursor", "pointer")
    .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.category)} (Grade ${d.grade})</strong><br/>Total: ${fmtINR(d.total)} · YoY: ${d.yoy_pct}% · CV: ${d.cv}%<br/><span class="pos">Pro:</span> ${escapeHtml(d.pro)}<br/><span class="neg">Con:</span> ${escapeHtml(d.con)}`))
    .on("mouseleave", hideTip)
    .on("click", (_, d) => jumpToCategoryDrilldown(d.category, "expense"));
}

function renderPcTable() {
  const tbody = document.querySelector("#table-proscons tbody");
  if (!tbody) return;
  const rows = _pcCache[_pcFlow] || [];
  const flowName = _pcFlow === "incomes" ? "income" : "expense";
  tbody.innerHTML = rows.map((r) => `
    <tr class="clickable" data-cat="${escapeHtml(r.category)}">
      <td class="grade-${r.grade}">${r.grade}</td>
      <td><strong>${escapeHtml(r.category)}</strong></td>
      <td class="num">${fmtINR(r.total)}</td>
      <td class="num">${r.share_pct}%</td>
      <td class="num ${r.yoy_pct > 15 ? "neg" : r.yoy_pct < -5 ? "pos" : ""}">${r.yoy_pct > 0 ? "+" : ""}${r.yoy_pct}%</td>
      <td class="num">${r.cv}%</td>
      <td style="color:var(--green)">${escapeHtml(r.pro)}</td>
      <td style="color:var(--red)">${escapeHtml(r.con)}</td>
    </tr>`).join("");
  tbody.querySelectorAll("tr.clickable").forEach((tr) =>
    tr.addEventListener("click", () => jumpToCategoryDrilldown(tr.dataset.cat, flowName))
  );
}
window.renderEqTab = async function renderEqTab() {
  const data = await apiGet(`/api/eq-report?${queryParams()}`);
  const k = data.kpis || {};
  document.getElementById("eq-score-badge").textContent = `EQ & Values Score: ${data.eq_score} / 100`;
  document.getElementById("eq-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Family &amp; People Care</div><div class="kpi-value info">${fmtINR(k.family_care)}</div><div class="kpi-sub">${k.family_pct}% of income</div></div>
    <div class="kpi"><div class="kpi-label">Social Service &amp; Dharma</div><div class="kpi-value pos">${fmtINR(k.social_service)}</div><div class="kpi-sub">${k.social_pct}% of income</div></div>
    <div class="kpi"><div class="kpi-label">Religious &amp; Spiritual</div><div class="kpi-value" style="color:var(--violet)">${fmtINR(k.religious_spend)}</div><div class="kpi-sub">${k.religious_pct}% of income</div></div>
    <div class="kpi"><div class="kpi-label">Wealth &amp; Protection</div><div class="kpi-value pos">${fmtINR(k.wealth_built)}</div><div class="kpi-sub">${k.wealth_pct}% of income</div></div>
    <div class="kpi"><div class="kpi-label">EQ &amp; Purpose Score</div><div class="kpi-value info">${data.eq_score} / 100</div><div class="kpi-sub">Average of five money skills</div></div>
  `;
  document.getElementById("eq-verdicts").innerHTML = `
    <div class="issue-card" style="border-left-color:#10b981"><strong class="pos">Salary Worth Verdict:</strong> ${escapeHtml(data.worth_verdict)}</div>
    <div class="issue-card" style="border-left-color:#38bdf8"><strong class="info">Taking Care of Your People:</strong> ${escapeHtml(data.people_verdict)}</div>
  `;

  renderEqSkills(data.eq_pillars || []);
  await window.renderLifeValues();

  // 1) Money EQ radar
  const rEl = document.getElementById("chart-eq-radar");
  rEl.innerHTML = "";
  const pil = data.eq_pillars || [];
  if (pil.length) {
    const w = Math.max(rEl.clientWidth || 440, 400), h = chartH(350), maxR = Math.min(h / 2 - 48, w / 2 - 130);
    const svg = d3.select(rEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const g = svg.append("g").attr("transform", `translate(${w / 2},${h / 2})`);
    const r = d3.scaleLinear().domain([0, 100]).range([16, maxR]);
    const ang = (i) => (i / pil.length) * Math.PI * 2;
    [25, 50, 75, 100].forEach((lv) => g.append("circle").attr("r", r(lv)).attr("fill", "none").attr("stroke", "#243152").attr("stroke-dasharray", "3,3"));
    pil.forEach((p, i) => {
      const a = ang(i) - Math.PI / 2;
      g.append("line").attr("x1", 0).attr("y1", 0).attr("x2", Math.cos(a) * maxR).attr("y2", Math.sin(a) * maxR).attr("stroke", "#1e293b");
      g.append("text").attr("x", Math.cos(a) * (maxR + 18)).attr("y", Math.sin(a) * (maxR + 18) + 4)
        .attr("text-anchor", Math.cos(a) > 0.3 ? "start" : Math.cos(a) < -0.3 ? "end" : "middle").attr("fill", "#cbd5e1").style("font-size", "11px").text(`${p.axis} (${p.score})`);
    });
    const poly = d3.lineRadial().angle((_, i) => ang(i % pil.length)).radius((d) => r(d.score)).curve(d3.curveLinearClosed);
    g.append("path").datum(pil).attr("d", poly).attr("fill", "#38bdf8").attr("fill-opacity", 0.28).attr("stroke", "#38bdf8").attr("stroke-width", 2.4);
  }

  _drawSimpleHBar("chart-eq-family", data.family_breakdown || [], {
    labelKey: "category", valueKey: "amount", color: "#38bdf8", height: 350,
    onClick: (d) => jumpToCategoryDrilldown(d.category, "expense"),
  });
  _drawSimpleHBar("chart-eq-social", data.social_religious_breakdown || [], {
    labelKey: "category", valueKey: "amount", color: "#a78bfa", height: 310,
    onClick: (d) => jumpToCategoryDrilldown(d.category, "expense"),
  });

  // 4) Yearly Values Stacked Area
  const yEl = document.getElementById("chart-eq-yearly");
  yEl.innerHTML = "";
  const yv = data.yearly_values || [];
  if (yv.length) {
    const keys = ["family", "wealth", "social", "religious"];
    const cols = { family: "#38bdf8", wealth: "#10b981", social: "#f59e0b", religious: "#a78bfa" };
    const w = Math.max(yEl.clientWidth || 480, 440), h = chartH(310), m = { top: 24, right: 16, bottom: 32, left: 62 };
    const svg = d3.select(yEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const stack = d3.stack().keys(keys)(yv);
    const x = d3.scalePoint().domain(yv.map((d) => String(d.year))).range([m.left, w - m.right]);
    const y = d3.scaleLinear().domain([0, (d3.max(stack, (s) => d3.max(s, (d) => d[1])) || 1) * 1.1]).nice().range([h - m.bottom, m.top]);
    const area = d3.area().x((d) => x(String(d.data.year))).y0((d) => y(d[0])).y1((d) => y(d[1])).curve(d3.curveMonotoneX);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("g").selectAll("path").data(stack).join("path").attr("d", area).attr("fill", (d) => cols[d.key]).attr("fill-opacity", 0.78)
      .on("mousemove", (evt, s) => showTip(evt, `<strong>${s.key.toUpperCase()}</strong><br/>Total: ${fmtINR(d3.sum(s, (d) => d.data[s.key]))}`))
      .on("mouseleave", hideTip);
    wrapLegend(svg, [{ name: "Family care", color: cols.family }, { name: "Savings & protection", color: cols.wealth }, { name: "Giving", color: cols.social }, { name: "Faith", color: cols.religious }], m.left, 13, w - m.left);
  }
};
window.renderCoachTab = async function renderCoachTab() {
  const data = await apiGet("/api/self-improvement");
  const s = data.summary || {};
  document.getElementById("coach-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Total Annual Potential</div><div class="kpi-value pos">${fmtINR(s.total_potential_annual_impact)}</div><div class="kpi-sub">Across ${s.action_count} concrete actions</div></div>
    <div class="kpi"><div class="kpi-label">Recurring Monthly Boost</div><div class="kpi-value info">+${fmtINR(s.recurring_monthly_boost)}/mo</div><div class="kpi-sub">From fee + micro + lifestyle fixes</div></div>
    <div class="kpi"><div class="kpi-label">Current 12M Projected NW</div><div class="kpi-value neg">${fmtINR(s.current_12m_nw)}</div><div class="kpi-sub">Without habit changes</div></div>
    <div class="kpi"><div class="kpi-label">Improved 12M Projected NW</div><div class="kpi-value pos">${fmtINR(s.improved_12m_nw)}</div><div class="kpi-sub">With recurring roadmap applied</div></div>
  `;

  const nEl = document.getElementById("chart-coach-nw");
  nEl.innerHTML = "";
  const tr = data.trajectory || [];
  if (tr.length) {
    const w = Math.max(nEl.clientWidth || 480, 440), h = chartH(330), m = { top: 20, right: 20, bottom: 36, left: 66 };
    const svg = d3.select(nEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scalePoint().domain(tr.map((d) => d.month)).range([m.left, w - m.right]);
    const ext = d3.extent(tr.flatMap((d) => [d.current_path, d.improved_path, 0]));
    const y = d3.scaleLinear().domain([ext[0] * 1.12, ext[1] * 1.12]).nice().range([h - m.bottom, m.top]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("line").attr("x1", m.left).attr("x2", w - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#475569").attr("stroke-dasharray", "3,3");

    const area = d3.area().x((d) => x(d.month)).y0((d) => y(d.current_path)).y1((d) => y(d.improved_path)).curve(d3.curveMonotoneX);
    svg.append("path").datum(tr).attr("fill", "#10b981").attr("fill-opacity", 0.16).attr("d", area);
    svg.append("path").datum(tr).attr("fill", "none").attr("stroke", "#f43f5e").attr("stroke-width", 2.2).attr("stroke-dasharray", "5,4")
      .attr("d", d3.line().x((d) => x(d.month)).y((d) => y(d.current_path)).curve(d3.curveMonotoneX));
    svg.append("path").datum(tr).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 2.6)
      .attr("d", d3.line().x((d) => x(d.month)).y((d) => y(d.improved_path)).curve(d3.curveMonotoneX));
    svg.selectAll("circle").data(tr).join("circle").attr("cx", (d) => x(d.month)).attr("cy", (d) => y(d.improved_path)).attr("r", 3.8).attr("fill", "#10b981")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.month}</strong><br/>Improved NW: <span class="pos">${fmtINR(d.improved_path)}</span><br/>Current Path: <span class="neg">${fmtINR(d.current_path)}</span><br/>Gain: <strong>+${fmtINR(d.gain)}</strong>`))
      .on("mouseleave", hideTip);
  }

  const mEl = document.getElementById("chart-coach-matrix");
  mEl.innerHTML = "";
  const acts = data.actions || [];
  if (acts.length) {
    const w = Math.max(mEl.clientWidth || 480, 440), h = chartH(330), m = { top: 20, right: 24, bottom: 40, left: 66 };
    const svg = d3.select(mEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scaleLinear().domain([1, 9]).range([m.left, w - m.right]);
    const y = d3.scaleLinear().domain([0, (d3.max(acts, (d) => d.annual_impact) || 1) * 1.18]).nice().range([h - m.bottom, m.top]);
    const r = d3.scaleSqrt().domain([0, d3.max(acts, (d) => d.annual_impact) || 1]).range([9, 24]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => `Effort ${v}/10`)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
    const g = svg.append("g").selectAll("g").data(acts).join("g");
    g.append("circle").attr("cx", (d) => x(d.effort)).attr("cy", (d) => y(d.annual_impact)).attr("r", (d) => r(d.annual_impact))
      .attr("fill", (_, i) => PALETTE[i % PALETTE.length]).attr("fill-opacity", 0.82).attr("stroke", "#0b1020")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.title)}</strong><br/>Horizon: ${escapeHtml(d.horizon)}<br/>Effort: ${d.effort}/10 · Impact: <span class="pos">${fmtINR(d.annual_impact)}/yr</span>`))
      .on("mouseleave", hideTip);
    g.append("text").attr("x", (d) => x(d.effort)).attr("y", (d) => y(d.annual_impact) - r(d.annual_impact) - 4)
      .attr("text-anchor", "middle").attr("fill", "#e2e8f0").style("font-size", "10px").text((d) => d.pillar);
  }

  document.getElementById("coach-actions").innerHTML = acts.map((a) => `
    <div class="issue-card" style="border-left-color:#10b981">
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;">
        <div><span class="pill">${escapeHtml(a.horizon)}</span><strong>${escapeHtml(a.title)}</strong></div>
        <strong class="pos">Impact: ${fmtINR(a.annual_impact)} / yr (Effort ${a.effort}/10)</strong>
      </div>
      <div style="margin-top:5px;color:var(--text);font-size:13px"><strong>Now:</strong> ${escapeHtml(a.current)} → <strong>Target:</strong> ${escapeHtml(a.target)}</div>
      <div style="margin-top:4px;color:var(--muted);font-size:12px">${escapeHtml(a.why)}</div>
    </div>`).join("");
  if (window.renderCoachItShieldExtras) await window.renderCoachItShieldExtras();
};
window.renderCfpTab = async function renderCfpTab() {
  const data = await apiGet("/api/cfp-advisory");
  const k = data.kpis || {};
  document.getElementById("cfp-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Emergency Runway</div><div class="kpi-value ${k.runway_months >= 6 ? "pos" : k.runway_months >= 3 ? "warn" : "neg"}">${k.runway_months} mos</div><div class="kpi-sub">Cash ${fmtCompact(k.liquid_cash)} · Target 6M ${fmtCompact(k.target_6m)}</div></div>
    <div class="kpi"><div class="kpi-label">Fixed Commitment Ratio</div><div class="kpi-value ${k.fixed_ratio_pct > 65 ? "neg" : k.fixed_ratio_pct > 55 ? "warn" : "pos"}">${k.fixed_ratio_pct}%</div><div class="kpi-sub">Healthy CFP target: &le; 55%</div></div>
    <div class="kpi"><div class="kpi-label">Net Wealth Deployed</div><div class="kpi-value pos">${fmtINR(k.cum_wealth_built)}</div><div class="kpi-sub">${fmtCompact(k.wealth_contributed)} paid in − ${fmtCompact(k.wealth_withdrawn)} withdrawn</div></div>
    <div class="kpi"><div class="kpi-label">FI Progress (25× Rule)</div><div class="kpi-value info">${k.fi_progress_pct}%</div><div class="kpi-sub">FI Target: ${fmtCompact(k.fi_number)}</div></div>
    <div class="kpi"><div class="kpi-label">Primary Income Dependency</div><div class="kpi-value warn">${k.primary_income_share}%</div><div class="kpi-sub">${escapeHtml(k.primary_income_name)}</div></div>
  `;

  await window.renderAdvisorPlan();

  // 1) Emergency Runway Bar Comparison
  _drawSimpleHBar("chart-cfp-runway", [
    { label: "Current Liquid Cash", amount: k.liquid_cash },
    { label: "3-Month Safety Target", amount: k.target_3m },
    { label: "6-Month CFP Target", amount: k.target_6m },
  ], { labelKey: "label", valueKey: "amount", color: (i) => ["#f43f5e", "#f59e0b", "#10b981"][i], height: 270 });

  // 2) 5-Year Wealth Compounding Chart
  const el = document.getElementById("chart-cfp-5y");
  if (el) {
    el.innerHTML = "";
    const fy = data.five_year || [];
    if (fy.length) {
      const w = Math.max(el.clientWidth || 460, 420), h = chartH(275), m = { top: 20, right: 20, bottom: 34, left: 68 };
      const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
      const x = d3.scalePoint().domain(fy.map((d) => d.year)).range([m.left, w - m.right]);
      const y = d3.scaleLinear().domain([0, (d3.max(fy, (d) => d.cfp_plan) || 1) * 1.12]).nice().range([h - m.bottom, m.top]);
      svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x)).selectAll("text").attr("fill", "#94a3b8");
      svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
      const area = d3.area().x((d) => x(d.year)).y0((d) => y(d.status_quo)).y1((d) => y(d.cfp_plan)).curve(d3.curveMonotoneX);
      svg.append("path").datum(fy).attr("fill", "#10b981").attr("fill-opacity", 0.18).attr("d", area);
      svg.append("path").datum(fy).attr("fill", "none").attr("stroke", "#94a3b8").attr("stroke-width", 2).attr("stroke-dasharray", "5,4")
        .attr("d", d3.line().x((d) => x(d.year)).y((d) => y(d.status_quo)).curve(d3.curveMonotoneX));
      svg.append("path").datum(fy).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 2.8)
        .attr("d", d3.line().x((d) => x(d.year)).y((d) => y(d.cfp_plan)).curve(d3.curveMonotoneX));
      svg.selectAll("circle").data(fy).join("circle").attr("cx", (d) => x(d.year)).attr("cy", (d) => y(d.cfp_plan)).attr("r", 4).attr("fill", "#10b981")
        .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.year}</strong><br/>CFP Plan (12% + SIP): <span class="pos">${fmtINR(d.cfp_plan)}</span><br/>Status Quo (6%): ${fmtINR(d.status_quo)}<br/>Extra Wealth: <strong>+${fmtINR(d.cfp_plan - d.status_quo)}</strong>`))
        .on("mouseleave", hideTip);
    }
  }

  document.getElementById("cfp-memo").innerHTML = (data.memo || []).map((m) => `
    <div class="issue-card ${m.status === "good" ? "" : m.status}" style="${m.status === "good" ? "border-left-color:#10b981" : ""}">
      <div><strong>${escapeHtml(m.pillar)}</strong></div>
      <div style="margin-top:4px;color:var(--text);font-size:13px">${escapeHtml(m.detail)}</div>
      <div style="margin-top:4px;color:var(--accent);font-size:12px"><strong>CFP Recommendation:</strong> ${escapeHtml(m.action)}</div>
    </div>`).join("");
};

window.renderTimeSeriesPanels = async function renderTimeSeriesPanels() {
  const ts = await apiGet(`/api/timeseries-management?${queryParams()}`);
  const strip = document.getElementById("ts-insights-strip");
  if (strip) {
    strip.innerHTML = (ts.insights || [])
      .map((t) => `<div class="issue-card" style="border-left-color:#38bdf8;margin-bottom:6px;">${escapeHtml(t)}</div>`)
      .join("");
  }

  const rEl = document.getElementById("chart-ts-rolling");
  if (rEl) {
    rEl.innerHTML = "";
    const rows = ts.rolling_12m || [];
    if (rows.length) {
      const w = Math.max(rEl.clientWidth || 460, 420), h = chartH(280), m = { top: 18, right: 18, bottom: 36, left: 52 };
      const svg = d3.select(rEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
      const x = d3.scalePoint().domain(rows.map((d) => d.ym)).range([m.left, w - m.right]);
      const ext = d3.extent(rows, (d) => d.rolling_savings_rate);
      const y = d3.scaleLinear().domain([Math.min(-25, ext[0] || -20), Math.max(35, ext[1] || 35)]).nice().range([h - m.bottom, m.top]);
      const step = Math.max(1, Math.ceil(rows.length / 8));
      svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(rows.filter((_, i) => i % step === 0).map((d) => d.ym))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
      svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
      svg.append("line").attr("x1", m.left).attr("x2", w - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#475569");
      svg.append("line").attr("x1", m.left).attr("x2", w - m.right).attr("y1", y(20)).attr("y2", y(20)).attr("stroke", "#10b981").attr("stroke-dasharray", "4,4");
      svg.append("path").datum(rows).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2.3)
        .attr("d", d3.line().x((d) => x(d.ym)).y((d) => y(d.rolling_savings_rate)).curve(d3.curveMonotoneX));
      svg.selectAll("circle").data(rows).join("circle").attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.rolling_savings_rate))
        .attr("r", 3).attr("fill", (d) => (d.rolling_savings_rate >= 20 ? "#10b981" : d.rolling_savings_rate >= 0 ? "#f59e0b" : "#f43f5e")).style("cursor", "pointer")
        .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym} (Rolling 12M)</strong><br/>Savings Rate: <strong>${d.rolling_savings_rate}%</strong><br/>Avg Burn: ${fmtINR(d.rolling_avg_burn)}/mo`))
        .on("mouseleave", hideTip)
        .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));
    }
  }
  const dEl = document.getElementById("chart-ts-depletion");
  if (dEl) {
    dEl.innerHTML = "";
    const dep = ts.depletion_curve || [];
    if (dep.length) {
      const w = Math.max(dEl.clientWidth || 460, 420), h = chartH(280), m = { top: 18, right: 18, bottom: 36, left: 48 };
      const svg = d3.select(dEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
      const x = d3.scaleLinear().domain([1, 31]).range([m.left, w - m.right]);
      const y = d3.scaleLinear().domain([0, 100]).range([h - m.bottom, m.top]);
      svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).ticks(8).tickFormat((d) => `D${d}`)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
      svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
      svg.append("line").attr("x1", x(1)).attr("y1", y(3)).attr("x2", x(31)).attr("y2", y(100)).attr("stroke", "#475569").attr("stroke-dasharray", "4,4");
      svg.append("path").datum(dep).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2).attr("stroke-dasharray", "3,3")
        .attr("d", d3.line().x((d) => x(d.day)).y((d) => y(d.all_time_pct)).curve(d3.curveMonotoneX));
      svg.append("path").datum(dep).attr("fill", "#f43f5e").attr("fill-opacity", 0.16).attr("stroke", "#f43f5e").attr("stroke-width", 2.4)
        .attr("d", d3.area().x((d) => x(d.day)).y0(y(0)).y1((d) => y(d.recent_12m_pct)).curve(d3.curveMonotoneX));
      svg.selectAll("circle").data(dep).join("circle").attr("cx", (d) => x(d.day)).attr("cy", (d) => y(d.recent_12m_pct)).attr("r", 3).attr("fill", "#f43f5e")
        .on("mousemove", (evt, d) => showTip(evt, `<strong>By Day ${d.day} of Month</strong><br/>Recent 12M Spent: <span class="neg">${d.recent_12m_pct}%</span><br/>All-Time Avg: <span class="info">${d.all_time_pct}%</span><br/>Steady Pace: ${(d.day / 31 * 100).toFixed(0)}%`))
        .on("mouseleave", hideTip);
    }
  }

  const mEl = document.getElementById("chart-ts-momentum");
  if (mEl) {
    mEl.innerHTML = "";
    const mom = ts.momentum || [];
    if (mom.length) {
      const w = Math.max(mEl.clientWidth || 720, 660), h = chartH(300), m = { top: 20, right: 20, bottom: 38, left: 66 };
      const svg = d3.select(mEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
      const x = d3.scalePoint().domain(mom.map((d) => d.ym)).range([m.left, w - m.right]);
      const maxY = d3.max(mom, (d) => Math.max(d.ma3, d.ma12)) || 1;
      const y = d3.scaleLinear().domain([0, maxY * 1.12]).nice().range([h - m.bottom, m.top]);
      const step = Math.max(1, Math.ceil(mom.length / 10));
      svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(mom.filter((_, i) => i % step === 0).map((d) => d.ym))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
      svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
      svg.append("path").datum(mom).attr("fill", "none").attr("stroke", "#38bdf8").attr("stroke-width", 2.2)
        .attr("d", d3.line().x((d) => x(d.ym)).y((d) => y(d.ma12)).curve(d3.curveMonotoneX));
      svg.append("path").datum(mom).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.5)
        .attr("d", d3.line().x((d) => x(d.ym)).y((d) => y(d.ma3)).curve(d3.curveMonotoneX));
      svg.selectAll("circle").data(mom).join("circle").attr("cx", (d) => x(d.ym)).attr("cy", (d) => y(d.ma3))
        .attr("r", 3.5).attr("fill", (d) => (d.regime === "accelerating" ? "#f43f5e" : "#10b981")).style("cursor", "pointer")
        .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym} (${d.regime.toUpperCase()})</strong><br/>3M Avg Burn: <span class="warn">${fmtINR(d.ma3)}</span><br/>12M Avg Trend: <span class="info">${fmtINR(d.ma12)}</span><br/>Actual Month: ${fmtINR(d.expense)}`))
        .on("mouseleave", hideTip)
        .on("click", (_, d) => openDrawer({ ym: d.ym }, `Transactions — ${d.ym}`));
    }
  }
};

const _OVERALL_PANEL_KEYS = [
  "Key Figures: Predictions",
  "Key Figures: Forecast",
  "Key Figures: Improvement Plan",
  "Key Figures: Wealth Advisory",
  "Yearly Income vs Expense",
  "Top 6 Categories Multi-Year",
  "Multi-Year Evolution: Needs",
  "Financial Health Diagnosis",
  "Credit Card Health",
  "Income & Spending Forecast",
  "Year × Month",
  "Next 12 Months: Money Left or Short",
  "Landing Cone",
  "High-Spend Month Clock",
  "Bill Orbit",
  "Spending Eras",
  "Payee Galaxy",
  "Unusual Payments",
  "Model Contest",
  "Monthly Set-Aside",
  "Your Adviser's Plan",
  "Closing the Monthly Gap",
  "What Your Money Says About Your Purpose",
  "Values Constellation",
  "100 Tiles of Your Income",
  "Life Chapters River",
  "Life Spiral",
  "Rhythm of Your Values",
  "Circle of Care",
  "Care Outlook",
  "EMI Countdown",
  "Lending Tide",
  "Money You Owe to People",
  "Monte Carlo Future Net Worth",
  "Time-Series Financial Management",
  "Expense Momentum Crossover",
  "K-Means++ Monthly",
  "K-Means++ Category",
  "Correlation Matrix",
  "Statistical Profile",
  "Liquid Assets vs. Credit Card",
  "Account Balances & Net Worth Bridge",
  "Account Initial Balances",
  "Yearly EMI Burden",
  "Borrower Risk Clusters",
  "How Loan Funds Were Utilized",
  "Values & Purpose Over Time",
  "12-Month Net Worth: Current Path",
  "Action Priority Matrix",
  "Step-by-Step Personalized Action Plan",
  "Emergency Fund Runway",
  "5-Year Wealth Compounding",
  "Executive Memo",
  "Streamgraph",
  "Seasonality Polar Radar",
  "Slopegraph",
  "Chord Diagram",
  "100% Share of Wallet",
  "Box-and-Whisker",
  "Multi-Year Family Care Timeline",
  "Monthly & Cumulative Care Trajectory",
  "Loan To vs. Loan From Timeline",
  "24-Month Income Utilization Split",
  "Job Uncertainty Shield",
  "Pay-Yourself-First Monthly Salary Blueprint",
  "Becoming a Saver: 24-Month",
  "Key Figures: Life Since the Separation",
  "Looking Back, Gently",
  "Two Lives, One Line: Monthly Living Cost",
  "Where Life Moved: Spending by Area",
  "Life Rose: What Your Money Is For",
  "Health Heartbeat: You and Your Family",
  "Where You Spend More, and Where Less",
  "What Carried You: Days of Strength",
  "Getting Around: Cab and Auto or Public Transport",
  "Where a Month Goes: Before and After",
  "The Case, Step by Step",
  "Next Steps for You and Your Family",
  "Key Figures: Investment Review",
  "An Honest Look at Your Investments",
  "In and Out: Every Year of Investing",
  "Race Against a Deposit: Yearly Returns",
  "Where the Money Sits",
  "Pulse of Your Funds: Buying and Selling",
  "Where Sold Funds Went",
  "Family Ledger: Who Owes Whom",
  "People, Instalments, and Payments You Passed On",
  "Who Gets Your Income First",
  "Investor Habit Rings",
  "Ten Years, Two Habits",
  "Every Investment and Its Result",
  "Mistakes and How to Fix Them",
  "Your Repair Plan",
  "Key Figures: ML Lab",
  "Twenty Methods and What They Say",
  "What Makes a Month Costly",
  "Contest: Who Can Predict a Costly Month?",
  "ROC Curve: Hits Against False Alarms",
  "Walk-Forward Test: Learned Before, Tested After",
  "Logistic Regression: From Facts to a Chance",
  "Feature Importance: Which Fact Helps?",
  "K-Nearest Neighbours: Months Like the Next One",
  "Support Vector Machine: The Widest Gap",
  "Decision Tree: Three Questions to an Answer",
  "Random Forest: 60 Trees Vote",
  "Gradient Boosting: Small Repairs Add Up",
  "Neural Network: Layers of Small Sums",
  "Attention: Which Past Months Matter Now?",
  "LSTM: A Network With a Memory",
  "Linear Regression: Where Your Cost of Living Is Heading",
  "Hidden Markov Model: Calm and Costly Phases",
  "PCA: Categories That Move Together",
  "Reinforcement Learning: When Should Wants Wait?",
  "Gradient Descent: Walking Down to the Lowest Error",
  "Regularisation: Putting a Brake on Weights",
  "Bias and Variance: Too Simple or Too Clever",
  "Key Figures: Economist's View",
  "The Economist's Reading",
  "Signal, Season, and Surprise",
  "Vital Signs: Six Ratios",
  "Money Cycle Clock",
  "Where Extra Income Goes",
  "What Moved Your Spending",
  "Your Own Prices",
  "Your Raise After Your Own Prices",
  "Stress Test: Can Your Cash",
  "Need or Luxury: How Categories",
  "Memory of Your Spending",
  "Ridgeline: How Your Payment",
  "Statistics for Every Category",
  "Loan Tracker",
  "Where Your EMIs Go",
  "Your Goal: Can You Reach It?",
  "Key Figures: Goal Planner",
  "Road to the Target",
  "What to Cut and What to Keep",
  "Your New Monthly Limits",
  "Where the Monthly Saving Comes From",
  "Your Loans on the Way",
  "How Much Is Worth Giving Up",
  "Years and Return: What Is Enough",
  "Other Ways to Reach It",
  "Your Solution, Step by Step",
];

// Cards that combine an all-time section with filtered sections: [title fragment, all-time section name].
const _MIXED_PANEL_KEYS = [["Debt Return Loyalty", "Personal loans"]];

function _formatFilteredScope() {
  const yr = state.year === "ALL" ? "All Years" : state.year;
  const mo = state.month === "ALL" ? "All Mos" : (MONTH_NAMES[Number(state.month)] || state.month);
  const acc = state.account === "ALL" ? "" : ` · ${state.account}`;
  const partial = state.month !== "ALL" && isPartialMonth(state.year, state.month) ? " (in progress)" : "";
  return `Filtered: ${yr} · ${mo}${partial}${acc}`;
}

window.updateScopeBadges = function updateScopeBadges() {
  const filteredText = _formatFilteredScope();
  document.querySelectorAll(".card").forEach((card) => {
    const h2 = card.querySelector(".card-title");
    const hdr = card.querySelector(".card-header");
    if (!h2 || !hdr) return;
    const title = h2.textContent.trim();
    const isOverall = _OVERALL_PANEL_KEYS.some((k) => title.includes(k));

    card.classList.toggle("is-overall", isOverall);
    card.classList.toggle("is-filtered", !isOverall);

    let badge = hdr.querySelector(".scope-badge");
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "scope-badge";
      hdr.appendChild(badge);
    }
    const mixed = _MIXED_PANEL_KEYS.find(([k]) => title.includes(k));
    if (mixed) {
      badge.className = "scope-badge scope-filtered";
      badge.textContent = `${mixed[1]}: All-Time · Rest ${filteredText}`;
      badge.title = `${mixed[1]} use your full history; the other sections follow the top-bar filters`;
    } else if (isOverall) {
      badge.className = "scope-badge scope-overall";
      badge.textContent = "Overall Data";
      badge.title = "Constructed on your full multi-year history or live account snapshot";
    } else if (card.dataset.scopeNote) {
      badge.className = "scope-badge scope-filtered";
      badge.textContent = card.dataset.scopeNote;
      badge.title = "One period alone cannot show a trend, so the months before it are included";
    } else {
      badge.className = "scope-badge scope-filtered";
      badge.textContent = filteredText;
      badge.title = "Dynamically filtered by the top-bar Year, Month & Account dropdowns";
    }
  });
};

// Add compact color legend at bottom of left sidebar
(function addSidebarLegend() {
  const sb = document.getElementById("nav-sidebar");
  if (!sb || sb.querySelector(".sidebar-legend")) return;
  const leg = document.createElement("div");
  leg.className = "sidebar-legend";
  leg.innerHTML = `
    <div><span class="scope-badge scope-filtered">Filtered</span> Uses Year / Month / Account</div>
    <div><span class="scope-badge scope-overall">Overall Data</span> Full Multi-Year / Live</div>
  `;
  sb.appendChild(leg);
  window.updateScopeBadges();
})();
