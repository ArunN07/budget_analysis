/* Deep Insights Tabs (Loan ML, Category Pros & Cons, EQ & Values, Self-Improvement) + Universal Panel Summaries */

function _drawSimpleHBar(containerId, items, { labelKey, valueKey, color = "#38bdf8", height = 320, onClick }) {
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
    const w = Math.max(uEl.clientWidth || 440, 400), h = 330, r = Math.min(w, h) / 2 - 22;
    const svg = d3.select(uEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const g = svg.append("g").attr("transform", `translate(${w / 2},${h / 2})`);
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
    const w = Math.max(dEl.clientWidth || 480, 440), h = 320, m = { top: 20, right: 48, bottom: 34, left: 62 };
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
    const w = Math.max(cEl.clientWidth || 480, 440), h = 320, m = { top: 20, right: 20, bottom: 38, left: 56 };
    const svg = d3.select(cEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scaleLog().domain([Math.max(5000, d3.min(bc, (d) => d.lent) || 5000), (d3.max(bc, (d) => d.lent) || 100000) * 1.3]).range([m.left, w - m.right]);
    const y = d3.scaleLinear().domain([0, 105]).range([h - m.bottom, m.top]);
    const r = d3.scaleSqrt().domain([0, d3.max(bc, (d) => d.lent) || 1]).range([5, 18]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).ticks(4, "~s").tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)).selectAll("text").attr("fill", "#94a3b8");
    svg.selectAll("circle").data(bc).join("circle")
      .attr("cx", (d) => x(Math.max(5000, d.lent))).attr("cy", (d) => y(d.return_rate)).attr("r", (d) => r(d.lent))
      .attr("fill", (d) => d.color).attr("fill-opacity", 0.82).attr("stroke", "#0b1020").style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.person)}</strong><br/>${escapeHtml(d.cluster)}<br/>Lent: ${fmtINR(d.lent)} · Return: ${d.return_rate}%<br/>Pending: ${fmtINR(d.net_pending)}`))
      .on("mouseleave", hideTip)
      .on("click", (_, d) => openDrawer({ payee: d.person, kind: "loan", exclude_loans: "false", exclude_transfers: "true" }, `Loan Ledger — ${d.person}`));
  }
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
  const w = Math.max(el.clientWidth || 480, 440), h = 350, m = { top: 20, right: 20, bottom: 40, left: 56 };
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
    <div class="kpi"><div class="kpi-label">EQ &amp; Purpose Score</div><div class="kpi-value info">${data.eq_score} / 100</div><div class="kpi-sub">5-pillar balance</div></div>
  `;
  document.getElementById("eq-verdicts").innerHTML = `
    <div class="issue-card" style="border-left-color:#10b981"><strong class="pos">Salary Worth Verdict:</strong> ${escapeHtml(data.worth_verdict)}</div>
    <div class="issue-card" style="border-left-color:#38bdf8"><strong class="info">Taking Care of Your People:</strong> ${escapeHtml(data.people_verdict)}</div>
  `;

  // 1) 5-Pillar Polar Radar
  const rEl = document.getElementById("chart-eq-radar");
  rEl.innerHTML = "";
  const pil = data.eq_pillars || [];
  if (pil.length) {
    const w = Math.max(rEl.clientWidth || 440, 400), h = 350, maxR = Math.min(w, h) / 2 - 48;
    const svg = d3.select(rEl).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const g = svg.append("g").attr("transform", `translate(${w / 2},${h / 2})`);
    const r = d3.scaleLinear().domain([0, 100]).range([16, maxR]);
    const ang = (i) => (i / pil.length) * Math.PI * 2;
    [25, 50, 75, 100].forEach((lv) => g.append("circle").attr("r", r(lv)).attr("fill", "none").attr("stroke", "#243152").attr("stroke-dasharray", "3,3"));
    pil.forEach((p, i) => {
      const a = ang(i) - Math.PI / 2;
      g.append("line").attr("x1", 0).attr("y1", 0).attr("x2", Math.cos(a) * maxR).attr("y2", Math.sin(a) * maxR).attr("stroke", "#1e293b");
      g.append("text").attr("x", Math.cos(a) * (maxR + 18)).attr("y", Math.sin(a) * (maxR + 18) + 4)
        .attr("text-anchor", "middle").attr("fill", "#cbd5e1").style("font-size", "11px").text(`${p.axis} (${p.score})`);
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
    const w = Math.max(yEl.clientWidth || 480, 440), h = 310, m = { top: 24, right: 16, bottom: 32, left: 62 };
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
    const w = Math.max(nEl.clientWidth || 480, 440), h = 330, m = { top: 20, right: 20, bottom: 36, left: 66 };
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
    const w = Math.max(mEl.clientWidth || 480, 440), h = 330, m = { top: 20, right: 24, bottom: 40, left: 66 };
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
const _PANEL_SUMMARIES = {
  "Financial Support & Loan Transparency": "Separates non-returnable direct expenses from internal transfers (excluded) and personal loans so every figure is verifiable.",
  "Family Care Share by Member": "Proportional breakdown of direct financial care across your profile-configured family members in the selected period.",
  "Category Breakdown (Direct Care": "Ranked direct expense categories for the primary focus family member — click any bar for exact ledger records.",
  "Top Descriptions & Notes Breakdown": "Exact top descriptions and notes matched across Account, Category, Description, Payee, and Note fields — click any bar to inspect.",
  "Monthly & Cumulative Care Trajectory": "All-time monthly spend bars (net of returns) and cumulative support line demonstrating continuous financial care over time.",
  "Loan To vs. Loan From Timeline": "All-time monthly Loan To (money lent) vs. Loan From (money returned) and cumulative net balance between you and the primary member.",
  "Aggregated Summary (Account": "Strictly primary-member transactions grouped by Account and Category with an enriched Kind & Insight tag (Medical, Essential Needs, Luxury, Savings, Loan status) and Exclude Loans toggle.",
  "Multi-Year Family Care Timeline": "All-time annual financial support trajectory comparing all configured family members across every year.",
  "Direct Care Breakdown": "Top expense categories supporting other configured family members in the active scope.",
  "Verifiable Family Support Evidence Ledger": "Date-stamped, account-tagged transaction evidence table (exported unclipped in PDF reports) with dynamic member filter pills and keyword search.",
  "Monthly Money Utilization by Week-of-Month": "Reveals whether your spending spikes in Week 1 (Payday Rush) or later in the month, stacked by Needs, Wants, Luxury, and Savings.",
  "24-Month Income Utilization Split": "100% stacked monthly allocation showing exactly what percentage of each month's salary went to Needs, Wants, Luxury, Savings, and Unspent Cash.",
  "IT Job Uncertainty Shield": "Measures your liquid cash buffer against 3M, 6M, and 12M essential-only survival burn targets designed for IT layoff/transition resilience.",
  "Pay-Yourself-First Monthly Salary Blueprint": "Compares your actual 12-month spending split against an IT-safe 30% Day-1 Save / 50% Needs / 12% Wants / 8% Luxury rule.",
  "Becoming a Saver: 24-Month": "Simulates how increasing your savings rate by +2% every quarter builds a 12-month layoff-proof liquid safety net over 24 months.",
  "Expense Share": "Shows what % of your total spending goes into each major category so you can spot top cost drivers at a glance.",
  "Top Categories": "Ranks your largest expense categories by ₹ spent; click any bar to drill down via Category → Description → Payee → Note.",
  "Income Share": "Displays the proportional mix of your income sources to show how diversified or salary-dependent your earnings are.",
  "Top Income Sources": "Ranks your highest-earning income categories by ₹ amount; click any bar to trace individual deposits.",
  "Monthly Cash Flow": "Compares monthly income (green) vs. expense (red), 3-month rolling average spend (amber), and running Net Worth (blue dashed line).",
  "Yearly Income vs Expense": "Tracks your 14-year financial evolution (2013–2026) alongside your annual Savings Rate % curve.",
  "Monthly Surplus vs Deficit": "Highlights months where you saved money (green above ₹0) vs. overspent (red below ₹0) to reveal saving or burn streaks.",
  "Cash Flow Sankey": "Visualizes how money flows from each income source into your central cash pool and out into expense categories and net savings.",
  "Expense Drilldown": "Multi-level visual explorer for your Expenses: drill step-by-step from Category → Description → Payee → Note → transactions across 7 D3 chart styles.",
  "Income Drilldown": "Multi-level visual explorer for your Income streams: drill step-by-step from Category → Description → Payee → Note → exact deposits across 7 D3 chart styles.",
  "Interactive Category": "Multi-level visual explorer letting you drill step-by-step from Category → Description → Payee → Note → transactions across 7 D3 chart styles.",
  "Top 6 Categories Multi-Year": "Tracks how your 6 biggest categories grew or shrank each year so you can separate steady lifestyle inflation from one-off spikes.",
  "4-Pillar Outflow Mix": "Segregates every category into Needs, Wants, Luxury, and Savings & Investments (including LIC Premium) to show your true budget balance.",
  "Benchmark": "Compares your actual Needs/Wants/Luxury/Savings % directly against the 50% / 20% / 10% / 20% personal finance benchmark.",
  "Multi-Year Evolution: Needs": "Shows how your allocation across Needs, Wants, Luxury, and Savings changed year by year over your entire history.",
  "Category Segregation Table": "Lists every category with its assigned pillar (Needs, Wants, Luxury, Savings), total spend, and share % — click any row to drill down.",
  "Highest-Expense Dates": "Pinpoints the exact calendar dates with your highest total spending (or every day 1–31 when filtered to a single month).",
  "Day-of-Month": "Reveals which dates of the month (1st–31st) consistently see the highest spending, such as payday bills or mid-month spikes.",
  "Top High-Expense Dates": "Detailed table of your biggest spending days showing weekday, transaction count, and the #1 expense driving each spike.",
  "Year × Month": "Color-coded calendar matrix across all years and months so seasonal peaks and unusually expensive months stand out visually.",
  "Day-of-Week": "Dual-axis chart comparing total spending (bars) and average transaction size (amber line) from Monday through Sunday.",
  "Financial Health Diagnosis": "Combines 5 financial pillars into a 0–100 Health Score and flags concrete red flags with actionable monthly savings fixes.",
  "Credit Card Health": "Auto-recalculated credit risk report tracking debt vs. liquid cash, repayment discipline, lending on cards, peak utilization, and fees.",
  "Holt-Winters": "Auto-tuned seasonal time-series ML forecast projecting future monthly income and expenses with 500-path Monte Carlo P10–P90 bands.",
  "Monte Carlo Future Net Worth": "Simulates 500 future paths to show your pessimistic (P10), median (P50), and optimistic (P90) Net Worth trajectory.",
  "K-Means++ Monthly": "Unsupervised ML clustering grouping every month into 4 spending regimes (Lean, Balanced, High Lifestyle, or Major Spike).",
  "K-Means++ Category": "Clusters categories by average monthly spend vs. volatility (CV%) to distinguish predictable fixed costs from erratic discretionary spending.",
  "Correlation Matrix": "Pearson correlation heatmap (-1 to +1) showing which expense categories tend to rise and fall together in the same months.",
  "Statistical Profile": "Summarizes median, volatility, Pareto concentration, and categories growing >20% faster than the prior 12 months (lifestyle creep).",
  "Debt Return Loyalty": "Audits personal loans (excluding gifts & net lenders), identifies top money leaks, and tests whether luxury spending is hurting your finances.",
  "Pareto 80/20": "Shows how few categories drive 80% of your total expenses, helping you focus budgeting effort where it matters most.",
  "Transaction Size Distribution": "Buckets expenses from ≤₹100 to >₹2L comparing transaction frequency (bars) vs. total ₹ spent (amber line) to expose micro-spend leakage.",
  "Liquid Assets vs. Credit Card": "Compares your liquid bank/cash buffer (green) against credit card liabilities (red) across the last 48 months.",
  "Spending Anomalies": "Automatically flags statistically unusual high-spend months (or high-spend days when viewing a single month) along with their top drivers.",
  "Top Recurring Payees": "Identifies merchants and payees you pay repeatedly across your selected period so you can audit recurring commitments.",
  "Account Balances & Net Worth Bridge": "Waterfall bridge showing each liquid asset stepping up, each credit card stepping down, and your exact live Net Worth alongside a summary table.",
  "Account Initial Balances": "Full reconciliation table verifying Opening Balance + Transactions Net against BudgetPulse's live account balances.",
  "How Loan Funds Were Utilized": "Shows which major life and capital categories (property, family, business, medical, living) coincided with your active loan months.",
  "EMI / Loan Repayments": "Breaks down your Bank/EMI loan outflows by specific loan description so you can see which loans consumed the most cash.",
  "Yearly EMI Burden": "Tracks total annual EMI payments (bars) alongside your Debt-to-Income % curve (purple line) across all years.",
  "Borrower Risk Clusters": "K-Means++ ML clustering of personal loan counterparties by amount lent vs. return rate % into Reliable, Moderate, and High-Risk tiers.",
  "Expense Category Risk Quadrant": "Plots every expense category by YoY growth % vs. volatility (CV%) and grades each A/B/C so you spot risky categories fast.",
  "Income Streams Stability": "Ranks all income categories so you can evaluate your core salary anchor vs. supplementary income streams.",
  "Per-Category Pros & Cons": "Automated ML pros and cons scorecard grading every Expense and Income category on growth, predictability, and wealth impact.",
  "Did You Prove the Worth": "Synthesizes your career income into a clear verdict on how effectively your earnings supported family, wealth, and purpose.",
  "5-Pillar Emotional Quotient": "Polar radar scoring your life-money balance across Family Care, Social/Dharma giving, Spiritual devotion, Wealth building, and Self-care.",
  "Taking Care of Your People": "Breaks down every family-focused category showing exactly how much you invested in supporting parents, spouse, and loved ones.",
  "Social Service, Dharma": "Quantifies your charitable giving, gifts, temple, pooja, and pilgrimage expenditures in one dedicated view.",
  "Values & Purpose Over Time": "Multi-year stacked area showing how your commitment to family, wealth, social giving, and spirituality evolved from 2013–2026.",
  "12-Month Net Worth: Current Path": "Projects your Net Worth over the next 12 months on your current trajectory (red dashed) vs. applying the improvement roadmap (green).",
  "Action Priority Matrix": "Plots each recommended improvement by Effort (1–10) vs. Annual ₹ Impact so you can tackle the highest-return quick wins first.",
  "Step-by-Step Personalized Action Plan": "Prioritized 30-day, 90-day, and 12-month financial roadmap dynamically recalculated from your latest synced data.",
  "Streamgraph": "Organic flowing streamgraph showing how your top 8 expense categories expanded and contracted across 2013–2026.",
  "Seasonality Polar Radar": "12-month Jan–Dec polar clock comparing average monthly Income vs. Expense to reveal seasonal spending cycles.",
  "Slopegraph": "Direct slope comparison from Prior 12M to Recent 12M: green downward lines are categories you cut; red upward lines are rising costs.",
  "365-Day Daily Expense Calendar": "GitHub-style daily intensity grid covering all 365 days of the selected year; click any square to inspect that day's expenses.",
  "Chord Diagram": "Circular transfer network showing how money moves between your bank accounts, wallets, and credit cards.",
  "Dumbbell": "Compares each category's typical monthly average (blue dot) against its worst single-month spike (red dot).",
  "100% Share of Wallet": "Normalized 0–100% stacked area showing how your budget proportions shifted over 14 years regardless of income growth.",
  "Time-Series Financial Management": "Tracks your smoothed 12-month rolling savings rate (removing single-month noise) alongside your Day 1–31 payday cash depletion velocity.",
  "Expense Momentum Crossover": "Compares your 3-month vs. 12-month moving average spend: red dots warn of accelerating burn above your 12M trend, green dots confirm spending discipline.",
  "Emergency Fund Runway": "Measures how many months of essential living expenses your liquid cash covers against the Certified Financial Planner (CFP) 3-month and 6-month safety benchmarks.",
  "5-Year Wealth Compounding": "Projects your cumulative wealth over 5 years comparing Status Quo (6% passive) vs. the CFP Plan (automated Day-1 SIP + leak recovery compounding at 12% CAGR).",
  "Executive Memo": "Three calm, prioritized CFP recommendations covering emergency liquidity, fixed commitment ratio, and long-term Financial Independence (FI) compounding.",
  "Box-and-Whisker": "Statistical distribution per year showing Min, Q25, Median (amber bar), Q75, and Max monthly spend.",
};

window.renderCfpTab = async function renderCfpTab() {
  const data = await apiGet("/api/cfp-advisory");
  const k = data.kpis || {};
  document.getElementById("cfp-kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Emergency Runway</div><div class="kpi-value ${k.runway_months >= 6 ? "pos" : k.runway_months >= 3 ? "warn" : "neg"}">${k.runway_months} mos</div><div class="kpi-sub">Cash ${fmtCompact(k.liquid_cash)} · Target 6M ${fmtCompact(k.target_6m)}</div></div>
    <div class="kpi"><div class="kpi-label">Fixed Commitment Ratio</div><div class="kpi-value ${k.fixed_ratio_pct > 65 ? "neg" : k.fixed_ratio_pct > 55 ? "warn" : "pos"}">${k.fixed_ratio_pct}%</div><div class="kpi-sub">Healthy CFP target: &le; 55%</div></div>
    <div class="kpi"><div class="kpi-label">Cumulative Wealth Built</div><div class="kpi-value pos">${fmtINR(k.cum_wealth_built)}</div><div class="kpi-sub">Investments + LIC + Chits + Ornaments</div></div>
    <div class="kpi"><div class="kpi-label">FI Progress (25× Rule)</div><div class="kpi-value info">${k.fi_progress_pct}%</div><div class="kpi-sub">FI Target: ${fmtCompact(k.fi_number)}</div></div>
    <div class="kpi"><div class="kpi-label">Primary Income Dependency</div><div class="kpi-value warn">${k.primary_income_share}%</div><div class="kpi-sub">${escapeHtml(k.primary_income_name)}</div></div>
  `;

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
      const w = Math.max(el.clientWidth || 460, 420), h = 275, m = { top: 20, right: 20, bottom: 34, left: 68 };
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
      const w = Math.max(rEl.clientWidth || 460, 420), h = 280, m = { top: 18, right: 18, bottom: 36, left: 52 };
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
      const w = Math.max(dEl.clientWidth || 460, 420), h = 280, m = { top: 18, right: 18, bottom: 36, left: 48 };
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
      const w = Math.max(mEl.clientWidth || 720, 660), h = 300, m = { top: 20, right: 20, bottom: 38, left: 66 };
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
  "Yearly Income vs Expense",
  "Top 6 Categories Multi-Year",
  "Multi-Year Evolution: Needs",
  "Financial Health Diagnosis",
  "Credit Card Health",
  "Holt-Winters",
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
  "IT Job Uncertainty Shield",
  "Pay-Yourself-First Monthly Salary Blueprint",
  "Becoming a Saver: 24-Month",
];

function _formatFilteredScope() {
  const yr = state.year === "ALL" ? "All Years" : state.year;
  const mo = state.month === "ALL" ? "All Mos" : (MONTH_NAMES[Number(state.month)] || state.month);
  const acc = state.account === "ALL" ? "" : ` · ${state.account}`;
  return `Filtered: ${yr} · ${mo}${acc}`;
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
    if (isOverall) {
      badge.className = "scope-badge scope-overall";
      badge.textContent = "Overall Data";
      badge.title = "Constructed on your full multi-year history or live account snapshot";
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

document.querySelectorAll(".card").forEach((card) => {
  if (card.querySelector(".panel-summary")) return;
  const h2 = card.querySelector(".card-title");
  if (!h2) return;
  const title = h2.textContent.trim();
  const matchKey = Object.keys(_PANEL_SUMMARIES).find((k) => title.includes(k));
  const text = matchKey
    ? _PANEL_SUMMARIES[matchKey]
    : `Summarizes "${title}" based on your currently selected Year, Month, Account, and filter toggles.`;
  const div = document.createElement("div");
  div.className = "panel-summary";
  div.innerHTML = `<strong>Summary:</strong> ${text}`;
  card.appendChild(div);
});
