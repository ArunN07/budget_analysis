/* "Investment Review" page. Uses vizCanvas(), label(), axisText(), wrapLegend() from predict_tab.js and
   kpiTile() and renderStepCards() from separation_tab.js. */
window.renderInvestingTab = async function renderInvestingTab() {
  const d = await apiGet("/api/investing");
  if (!d.available) {
    ["inv-kpis", "inv-verdict", "inv-steps"].forEach((id) => { document.getElementById(id).innerHTML = `<p class="card-hint">${escapeHtml(d.reason)}</p>`; });
    ["chart-inv-years", "chart-inv-built", "chart-inv-returns", "chart-inv-mix", "chart-inv-pulse", "chart-inv-sales", "chart-inv-people", "chart-inv-habits", "chart-inv-lenders", "chart-inv-path"].forEach((id) => vizCanvas(id, 0, { empty: d.reason }));
    ["holdings", "mistakes", "people"].forEach((t) => { document.querySelector(`#table-inv-${t} tbody`).innerHTML = `<tr><td colspan="8" class="card-hint">${escapeHtml(d.reason)}</td></tr>`; });
    return;
  }
  const planned = d.people.find((p) => p.plan);
  document.getElementById("inv-kpis").innerHTML = [
    kpiTile("Put In Over the Years", fmtINR(d.put), "info", `${d.by_emi ? `${fmtCompact(d.by_emi)} of it through EMIs · ` : ""}${fmtCompact(d.back)} came back`),
    kpiTile("Still Inside", fmtINR(d.total_inside), "info", "Yours after loans, at cost or at your value"),
    kpiTile("Measured Return a Year", d.pooled_rate === null ? "Unknown" : `${d.pooled_rate.toFixed(1)}%`, d.pooled_rate > d.benchmark ? "pos" : "warn", `A plain deposit: about ${d.benchmark}%`),
    kpiTile("Lent to People", fmtINR(d.lending.outstanding), "neg", planned ? `${planned.person} pays ${fmtCompact(planned.plan.monthly)} a month` : `${fmtCompact(d.lending.expected)} expected back in 12 months`),
    kpiTile("Interest on Finished Loans", fmtINR(d.interest.total), "neg", `${d.interest.loans.length} loans`),
    ...d.waiting.map((w) => kpiTile("Paid, Not Received", fmtINR(w.put), "neg", w.name)),
    kpiTile("EMIs for Land", fmtINR(d.land.emi), "warn", `${d.land.share}% of income, every month`),
  ].join("");
  renderInvVerdict(d);
  drawInvYears(d);
  drawInvBuilt(d);
  drawInvReturns(d);
  drawInvMix(d);
  drawInvPulse(d);
  drawInvSales(d);
  drawInvPeople(d);
  drawInvHabits(d);
  drawInvLenders(d);
  drawInvPath(d);
  renderInvTables(d);
  renderStepCards("inv-steps", d.steps, "General guidance from your own records. It is not licensed advice and names no products.");
};

function renderInvVerdict(d) {
  const list = (items) => `<ul>${items.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>`, high = d.mistakes.filter((m) => m.weight === "High"), rest = d.mistakes.filter((m) => m.weight !== "High" && m.weight !== "On track");
  document.getElementById("inv-verdict").innerHTML = `
    <blockquote class="purpose-quote">${!high.length ? "No serious mistake stands out in your records." : d.waiting.length && d.pooled_rate > d.benchmark ? "What can be measured did well. What you paid on trust is still waiting for you." : d.pooled_rate > d.benchmark ? "You did not fail at choosing investments. You had no wall between your investments and everything else." : "The order was the problem: investing, borrowing, and lending happened at the same time."}</blockquote>
    <div class="purpose-cols">
      <div><h3>What hurt most</h3>${list(high.map((m) => `${m.title}. ${m.evidence}`))}</div>
      <div><h3>What also cost you</h3>${list(rest.map((m) => `${m.title}. ${m.evidence}`))}</div>
      <div><h3>What you did well</h3>${d.wins.length ? list(d.wins) : "<p class='card-hint'>Nothing can be measured yet. Enter today's values in Settings.</p>"}</div>
    </div>`;
}

/* In and Out: money put in above the line, money taken out below it. */
function drawInvYears(d) {
  const { svg, width, height } = vizCanvas("chart-inv-years", chartH(340), { minWidth: 600 }), m = { top: 52, right: 16, bottom: 28, left: 62 }, kinds = Object.keys(d.colors).filter((k) => d.years.some((y) => y.in[k] || y.out[k]));
  const sum = (o) => d3.sum(Object.values(o)), x = d3.scaleBand().domain(d.years.map((y) => y.year)).range([m.left, width - m.right]).padding(0.28);
  const y = d3.scaleLinear().domain([-d3.max(d.years, (r) => sum(r.out)) * 1.1, d3.max(d.years, (r) => sum(r.in)) * 1.08]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat((v) => fmtCompact(Math.abs(v)))));
  d.years.forEach((r) => {
    [["in", 1], ["out", -1]].forEach(([side, sign]) => {
      let at = 0;
      kinds.forEach((k) => {
        const v = r[side][k] || 0;
        if (!v) return;
        const a = y(sign * at), b = y(sign * (at + v));
        svg.append("rect").attr("x", x(r.year)).attr("width", x.bandwidth()).attr("y", Math.min(a, b)).attr("height", Math.abs(a - b)).attr("fill", d.colors[k]).attr("fill-opacity", sign > 0 ? 0.88 : 0.5)
          .on("mousemove", (evt) => showTip(evt, `<strong>${r.year} · ${escapeHtml(k)}</strong><br/>${sign > 0 ? "Put in" : "Taken out"} ${fmtINR(v)}`)).on("mouseleave", hideTip);
        at += v;
      });
      if (at > 0) label(svg, x(r.year) + x.bandwidth() / 2, y(sign * at) + (sign > 0 ? -5 : 13), fmtCompact(at), { anchor: "middle", size: 9.5, weight: 700 });
    });
    label(svg, x(r.year) + x.bandwidth() / 2, height - 9, String(r.year), { anchor: "middle", size: 10.5, fill: "#94a3b8" });
  });
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#94a3b8").attr("stroke-width", 1.5);
  wrapLegend(svg, kinds.map((name) => ({ name, color: d.colors[name] })), m.left, 13, width - m.left - 10);
}

/* What Your EMIs Build: the price of each property, split into what you paid at once, what the EMIs paid off, and what is still owed. */
function drawInvBuilt(d) {
  const rows = d.built.filter((b) => b.known), c = vizCanvas("chart-inv-built", chartH(58 + Math.max(1, rows.length) * 84), { minWidth: 560, empty: rows.length ? null : "No loan with a known balance paid for an investment. Enter the tenure in Settings, under Loans." });
  if (!c) return;
  const { svg, width } = c, m = { left: 14, right: 14, top: 34 }, parts = [["own", "#10b981", "Paid by you at once"], ["principal", "#38bdf8", "Paid off by EMIs"], ["left", "#475569", "Still owed"]];
  // When the loan came through your own account, the first payment already contains it.
  const data = rows.map((b) => { const price = Math.max(b.direct + (b.received ? 0 : b.principal + b.left), b.left + b.principal, 1), own = Math.max(0, price - b.principal - b.left); return { ...b, price, seg: { own, principal: b.principal, left: b.left } }; });
  const x = d3.scaleLinear().domain([0, d3.max(data, (b) => b.price)]).range([m.left, width - m.right]);
  wrapLegend(svg, parts.map(([, color, name]) => ({ name, color })), m.left, 14, width - m.left);
  data.forEach((b, i) => {
    const g = svg.append("g"), top = m.top + 24 + i * 84, h = 24;
    let at = 0;
    label(g, m.left, top - 8, `${b.name} · ${fmtCompact(b.price)}`, { size: 12.5, weight: 700 });
    parts.forEach(([k, color]) => {
      const v = b.seg[k];
      if (v <= 0) return;
      const w = x(at + v) - x(at);
      g.append("rect").attr("x", x(at)).attr("width", Math.max(1, w)).attr("y", top).attr("height", h).attr("fill", color).attr("fill-opacity", 0.88);
      if (w > 62) label(g, x(at) + 8, top + h / 2 + 4, fmtCompact(v), { size: 11.5, weight: 700, fill: k === "left" ? "#e2e8f0" : "#0b1020" });
      at += v;
    });
    const share = Math.round((b.builds / (b.emi || 1)) * 100);
    label(g, m.left, top + h + 17, clip(`${b.count} EMIs of ${fmtCompact(b.paid)}: ${fmtCompact(b.principal)} is yours, ${fmtCompact(b.interest)} was interest${b.emi ? ` · the next one adds ${fmtINR(b.builds)} (${share}%)` : " · paid off"}`, Math.floor((width - 28) / 5.7)), { size: 11, fill: "#94a3b8" });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", top - 22).attr("height", 74).attr("fill", "transparent");
    g.style("cursor", "pointer").on("click", () => openDrawer({ search: b.loans[0], ...ALL_TIME }, b.loans.join(", "))).on("mouseleave", hideTip)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(b.name)}</strong><br/>Paid directly ${fmtINR(b.direct_paid)}<br/>${b.count} EMIs ${fmtINR(b.paid)}<br/>of which yours ${fmtINR(b.principal)}<br/>of which interest ${fmtINR(b.interest)}<br/>Still owed ${fmtINR(b.left)}<br/>Yours at cost ${fmtINR(b.own)}`));
  });
}

/* Race Against a Deposit: yearly return of everything that can be measured. */
function drawInvReturns(d) {
  const rows = d.holdings.filter((h) => h.rate !== null).sort((a, b) => b.rate - a.rate);
  const c = vizCanvas("chart-inv-returns", chartH(84 + Math.max(2, rows.length) * 40), { empty: rows.length ? null : "No investment has a measurable result yet. Enter today's values in Settings." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 42, right: 86, bottom: 28, left: 168 }, cap = Math.max(20, d3.max(rows.filter((r) => !r.check), (r) => r.rate) * 1.35 || 20);
  const x = d3.scaleLinear().domain([Math.min(0, d3.min(rows, (r) => r.rate)), cap]).range([m.left, width - m.right]), y = d3.scaleBand().domain(rows.map((r) => r.name)).range([m.top, height - m.bottom]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => `${v}%`)));
  rows.forEach((r) => {
    const cy = y(r.name) + y.bandwidth() / 2, end = x(Math.min(cap, r.rate)), col = r.check ? "#94a3b8" : r.rate >= d.benchmark ? "#10b981" : "#f43f5e";
    const g = svg.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(r.name)}</strong><br/>${fmtINR(r.put)} in, ${fmtINR(r.back)} back<br/>${r.status === "At least" ? "At least " : ""}${r.rate}% a year${r.check ? "<br/>Unusually high: check that every payment is recorded" : ""}`)).on("mouseleave", hideTip);
    g.append("line").attr("x1", x(0)).attr("x2", end).attr("y1", cy).attr("y2", cy).attr("stroke", col).attr("stroke-width", 6).attr("stroke-opacity", 0.55).attr("stroke-dasharray", r.check ? "6,4" : null);
    g.append("circle").attr("cx", end).attr("cy", cy).attr("r", 8).attr("fill", col);
    label(g, m.left - 12, cy + 4, clip(r.name, 25), { anchor: "end", size: 11.5, weight: 700 });
    label(g, end + 14, cy + 4, `${r.status === "At least" ? "≥ " : ""}${r.rate.toFixed(0)}%${r.check ? " check" : ""}`, { size: 12, weight: 700, fill: "#e2e8f0" });
  });
  svg.append("line").attr("x1", x(d.benchmark)).attr("x2", x(d.benchmark)).attr("y1", m.top - 8).attr("y2", height - m.bottom).attr("stroke", "#f59e0b").attr("stroke-width", 2).attr("stroke-dasharray", "5,4");
  label(svg, x(d.benchmark), m.top - 13, `Deposit, about ${d.benchmark}%`, { anchor: "middle", size: 10.5, weight: 700 });
}

/* Where the Money Sits: what is still inside, by kind. */
function drawInvMix(d) {
  const c = vizCanvas("chart-inv-mix", chartH(340), { empty: d.inside.length ? null : "Nothing is invested at the moment." });
  if (!c) return;
  const { svg, width, height } = c, root = d3.treemap().size([width, height]).paddingInner(4).round(true)(d3.hierarchy({ children: d.inside }).sum((x) => x.amount));
  root.leaves().forEach((n) => {
    const w = n.x1 - n.x0, h = n.y1 - n.y0, k = n.data, share = (k.amount / d.total_inside) * 100, g = svg.append("g").attr("transform", `translate(${n.x0},${n.y0})`)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(k.kind)}</strong><br/>${fmtINR(k.amount)} · ${share.toFixed(1)}%`)).on("mouseleave", hideTip);
    g.append("rect").attr("width", w).attr("height", h).attr("rx", 8).attr("fill", k.color).attr("fill-opacity", 0.9);
    const fit = Math.floor((w - 16) / 6.8);
    if (fit >= 4 && h > 24) label(g, 10, 20, clip(k.kind, fit), { size: 12, weight: 700, fill: "#0b1020" });
    if (fit >= 4 && h > 44) label(g, 10, 37, clip(w > 118 ? `${fmtCompact(k.amount)} · ${share.toFixed(0)}%` : `${share.toFixed(0)}%`, fit), { size: 11.5, fill: "#0b1020" });
  });
}

/* Pulse of Your Funds: buying above the line, selling below it. Square-root scale, so that small months stay visible. */
function drawInvPulse(d) {
  const c = vizCanvas("chart-inv-pulse", chartH(300), { minWidth: 600, empty: d.pulse.length ? null : "No fund purchases are recorded." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 34, right: 16, bottom: 30, left: 62 }, mid = m.top + (height - m.top - m.bottom) * 0.46;
  const x = d3.scaleBand().domain(d.pulse.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.18), top = d3.max(d.pulse, (p) => Math.max(p.bought, p.sold));
  const up = d3.scaleSqrt().domain([0, d3.max(d.pulse, (p) => p.bought) || 1]).range([0, mid - m.top]), down = d3.scaleSqrt().domain([0, d3.max(d.pulse, (p) => p.sold) || 1]).range([0, height - m.bottom - mid]);
  d.pulse.forEach((p) => {
    const g = svg.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Bought ${fmtINR(p.bought)}<br/>Sold ${fmtINR(p.sold)}`)).on("mouseleave", hideTip);
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "#94a3b8").attr("fill-opacity", 0);
    if (p.bought) g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", mid - up(p.bought)).attr("height", up(p.bought)).attr("rx", 2).attr("fill", "#10b981").attr("fill-opacity", 0.85);
    if (p.sold) g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", mid).attr("height", down(p.sold)).attr("rx", 2).attr("fill", "#f43f5e").attr("fill-opacity", 0.85);
  });
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", mid).attr("y2", mid).attr("stroke", "#94a3b8");
  d.pulse.filter((p) => p.ym.endsWith("-01")).forEach((p) => label(svg, x(p.ym), height - 10, p.ym.slice(0, 4), { size: 10.5, fill: "#94a3b8" }));
  const big = d.pulse.reduce((a, b) => (b.sold > a.sold ? b : a)), best = d.pulse.reduce((a, b) => (b.bought > a.bought ? b : a));
  if (top && big.sold) label(svg, x(big.ym) - 6, mid + down(big.sold) - 4, `${fmtCompact(big.sold)} sold in ${MONTH_LABEL(big.ym)}`, { anchor: "end", size: 11, weight: 700, fill: "#e2e8f0" });
  if (top && best.bought) label(svg, x(best.ym) - 6, mid - up(best.bought) - 5, `${fmtCompact(best.bought)} bought in ${MONTH_LABEL(best.ym)}`, { anchor: "end", size: 11, weight: 700, fill: "#e2e8f0" });
  label(svg, m.left - 8, mid - 8, "Bought", { anchor: "end", size: 10.5 });
  label(svg, m.left - 8, mid + 16, "Sold", { anchor: "end", size: 10.5 });
  wrapLegend(svg, [{ name: "Funds bought", color: "#10b981" }, { name: "Funds sold", color: "#f43f5e" }], m.left, 14, width - m.left);
}

/* Where Sold Funds Went: fund sales next to money paid back, newly lent, and returned in the same quarter. */
function drawInvSales(d) {
  const c = vizCanvas("chart-inv-sales", chartH(300), { empty: d.sales.length ? null : "No larger fund sales are recorded." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 36, right: 14, bottom: 34, left: 58 }, keys = [["sold", "Funds sold", "#38bdf8"], ["repaid", "You paid back", "#f59e0b"], ["lent", "Newly lent", "#f43f5e"], ["returned", "Returned by people", "#10b981"]];
  const x = d3.scaleBand().domain(d.sales.map((s) => s.quarter)).range([m.left, width - m.right]).padding(0.24), xi = d3.scaleBand().domain(keys.map((k) => k[0])).range([0, x.bandwidth()]).padding(0.08);
  const y = d3.scaleLinear().domain([0, d3.max(d.sales, (s) => Math.max(s.sold, s.repaid, s.lent, s.returned)) * 1.06]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  d.sales.forEach((s) => {
    keys.forEach(([k, name, col]) => svg.append("rect").attr("x", x(s.quarter) + xi(k)).attr("width", xi.bandwidth()).attr("y", y(s[k])).attr("height", y(0) - y(s[k])).attr("rx", 2).attr("fill", col).attr("fill-opacity", 0.85)
      .on("mousemove", (evt) => showTip(evt, `<strong>${s.quarter}</strong><br/>${name} ${fmtINR(s[k])}`)).on("mouseleave", hideTip));
    label(svg, x(s.quarter) + x.bandwidth() / 2, height - 19, s.quarter.slice(5), { anchor: "middle", size: 10 });
    label(svg, x(s.quarter) + x.bandwidth() / 2, height - 7, s.quarter.slice(0, 4), { anchor: "middle", size: 10, fill: "#94a3b8" });
  });
  wrapLegend(svg, keys.map(([, name, color]) => ({ name, color })), m.left, 14, width - m.left);
}

/* Family Ledger: the balance with each person over time. Above the line they owe you, below it you owe them. */
function drawInvPeople(d) {
  const folk = d.people.filter((p) => p.series.length > 1).slice(0, 5);
  const c = vizCanvas("chart-inv-people", chartH(340), { minWidth: 600, empty: folk.length ? null : "No money between you and other people is recorded." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 38, right: 120, bottom: 30, left: 64 }, parse = d3.timeParse("%Y-%m"), colors = ["#38bdf8", "#f43f5e", "#f59e0b", "#a78bfa", "#10b981"];
  const now = parse(d.as_of.slice(0, 7)), start = d3.timeYear.offset(now, -6), plan = folk.find((p) => p.plan), end = plan ? parse(plan.plan.clear_by) : now;
  const rows = folk.map((p) => {
    const pts = p.series.map((s) => ({ x: parse(s.ym), y: s.balance })), old = pts.filter((s) => s.x < start), recent = pts.filter((s) => s.x >= start);
    return { ...p, pts: [{ x: start, y: old.length ? old[old.length - 1].y : 0 }, ...recent, { x: now, y: p.balance }] };
  });
  const x = d3.scaleTime().domain([start, end]).range([m.left, width - m.right]), y = d3.scaleLinear().domain([Math.min(0, d3.min(rows, (r) => d3.min(r.pts, (s) => s.y))), Math.max(1, d3.max(rows, (r) => d3.max(r.pts, (s) => s.y)))]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(8).tickFormat(d3.timeFormat("%Y"))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat(fmtCompact)));
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#94a3b8").attr("stroke-width", 1.4);
  label(svg, m.left + 6, y(0) - 6, "they owe you", { size: 10, fill: "#94a3b8" });
  label(svg, m.left + 6, y(0) + 14, "you owe them", { size: 10, fill: "#94a3b8" });
  rows.forEach((r, i) => {
    svg.append("path").datum(r.pts).attr("fill", "none").attr("stroke", colors[i]).attr("stroke-width", 2.4).attr("d", d3.line().curve(d3.curveStepAfter).x((s) => x(s.x)).y((s) => y(s.y)));
    svg.append("circle").attr("cx", x(now)).attr("cy", y(r.balance)).attr("r", 4.5).attr("fill", colors[i])
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(r.person)}</strong><br/>${r.balance >= 0 ? "Owes you" : "You owe"} ${fmtINR(Math.abs(r.balance))}`)).on("mouseleave", hideTip);
  });
  if (plan) {
    const i = folk.indexOf(plan);
    svg.append("line").attr("x1", x(now)).attr("y1", y(plan.balance)).attr("x2", x(end)).attr("y2", y(0)).attr("stroke", colors[i]).attr("stroke-width", 2.2).attr("stroke-dasharray", "6,5");
    label(svg, (x(now) + x(end)) / 2 + 8, y(plan.balance / 2) - 6, `${fmtCompact(plan.plan.monthly)} a month, until ${plan.plan.clear_by}`, { size: 11, weight: 700 });
  }
  wrapLegend(svg, folk.map((p, i) => ({ name: p.person, color: colors[i] })), m.left, 14, width - m.left);
}

/* Investor Habit Rings: one ring per habit; a full circle is 100. */
function drawInvHabits(d) {
  const { svg, width, height } = vizCanvas("chart-inv-habits", chartH(340)), n = d.habits.length, R = Math.min(height / 2 - 14, width / 2 - 100), cx = Math.max(R + 14, width * 0.32), band = (R * 0.78) / n;
  const g = svg.append("g").attr("transform", `translate(${cx},${height / 2})`), color = (s) => (s >= 70 ? "#10b981" : s >= 40 ? "#f59e0b" : "#f43f5e"), left = cx + R + 26, step = Math.min(44, (height - 20) / n), y0 = height / 2 - (step * (n - 1)) / 2;
  d.habits.forEach((h, i) => {
    const outer = R - i * band, arc = (a) => d3.arc()({ innerRadius: outer - band * 0.7, outerRadius: outer, startAngle: 0, endAngle: a });
    const node = g.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(h.name)}: ${h.score}</strong><br/>${escapeHtml(h.formula)}<br/>${escapeHtml(h.evidence)}`)).on("mouseleave", hideTip);
    node.append("path").attr("d", arc(2 * Math.PI)).attr("fill", "#94a3b8").attr("fill-opacity", 0.18);
    node.append("path").attr("d", arc((Math.max(1, h.score) / 100) * 2 * Math.PI)).attr("fill", color(h.score)).attr("fill-opacity", 0.9);
    svg.append("circle").attr("cx", left).attr("cy", y0 + i * step - 4).attr("r", 5).attr("fill", color(h.score));
    label(svg, left + 13, y0 + i * step, `${h.name}: ${h.score}`, { size: 12, weight: 700 });
    label(svg, left + 13, y0 + i * step + 14, i === 0 ? "outer ring" : i === n - 1 ? "inner ring" : `ring ${i + 1}`, { size: 9.5, fill: "#94a3b8" });
  });
}

/* Who Gets Your Income First: share for lenders against share for your own future. Capped, because loans can pay for investments. */
function drawInvLenders(d) {
  const { svg, width, height } = vizCanvas("chart-inv-lenders", chartH(300)), m = { top: 38, right: 54, bottom: 30, left: 46 }, cap = 70;
  const x = d3.scaleLinear().domain(d3.extent(d.shares, (s) => s.year)).range([m.left, width - m.right]), y = d3.scaleLinear().domain([0, cap]).range([height - m.bottom, m.top]), at = (v) => y(Math.min(cap, v));
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(Math.min(d.shares.length, 9)).tickFormat(d3.format("d"))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)));
  [["invested", "#10b981", "Into your future"], ["emis", "#f43f5e", "To lenders (EMIs)"]].forEach(([k, col]) => {
    svg.append("path").datum(d.shares).attr("fill", col).attr("fill-opacity", 0.12).attr("d", d3.area().curve(d3.curveMonotoneX).x((s) => x(s.year)).y0(y(0)).y1((s) => at(s[k])));
    svg.append("path").datum(d.shares).attr("fill", "none").attr("stroke", col).attr("stroke-width", 2.8).attr("d", d3.line().curve(d3.curveMonotoneX).x((s) => x(s.year)).y((s) => at(s[k])));
    d.shares.forEach((s) => {
      svg.append("circle").attr("cx", x(s.year)).attr("cy", at(s[k])).attr("r", 4).attr("fill", col).on("mousemove", (evt) => showTip(evt, `<strong>${s.year}</strong><br/>${s[k]}% of income`)).on("mouseleave", hideTip);
      if (s[k] > cap) label(svg, x(s.year), at(s[k]) - 7, `${s[k].toFixed(0)}%`, { anchor: "middle", size: 10.5, weight: 700 });
    });
    const last = d.shares[d.shares.length - 1];
    label(svg, x(last.year) + 9, at(last[k]) + 4, `${last[k].toFixed(0)}%`, { size: 12, weight: 700, fill: "#e2e8f0" });
  });
  wrapLegend(svg, [{ name: "Into your future", color: "#10b981" }, { name: "To lenders (EMIs)", color: "#f43f5e" }], m.left, 14, width - m.left);
}

/* Ten Years, Two Habits: buying as now, or putting every finished EMI to work. */
function drawInvPath(d) {
  const p = d.path, c = vizCanvas("chart-inv-path", chartH(330), { minWidth: 560, empty: p.ends.length ? null : "No running loan has a known end date, so no path can be drawn." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 38, right: 78, bottom: 30, left: 62 }, x = d3.scaleLinear().domain(d3.extent(p.years)).range([m.left, width - m.right]);
  const y = d3.scaleLinear().domain([0, d3.max([...p.high, ...p.now]) * 1.05]).nice().range([height - m.bottom, m.top]), idx = d3.range(p.years.length), line = (vals) => d3.line().x((i) => x(p.years[i])).y((i) => y(vals[i]))(idx);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(10).tickFormat(d3.format("d"))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  svg.append("path").attr("fill", "#10b981").attr("fill-opacity", 0.18).attr("d", d3.area().x((i) => x(p.years[i])).y0((i) => y(p.low[i])).y1((i) => y(p.high[i]))(idx));
  svg.append("path").attr("d", line(p.plan)).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 3);
  svg.append("path").attr("d", line(p.now)).attr("fill", "none").attr("stroke", "#94a3b8").attr("stroke-width", 2.6).attr("stroke-dasharray", "6,4");
  p.ends.forEach((e) => {
    const ex = x(Number(e.end.slice(0, 4)) + (Number(e.end.slice(5)) - 1) / 12);
    if (ex > width - m.right) return;
    svg.append("line").attr("x1", ex).attr("x2", ex).attr("y1", m.top + 14).attr("y2", height - m.bottom).attr("stroke", "#f59e0b").attr("stroke-dasharray", "3,4");
    label(svg, ex + 5, m.top + 22, clip(`${e.loan} ends`, 28), { size: 10.5, weight: 700 });
    label(svg, ex + 5, m.top + 35, `+${fmtCompact(e.emi)} a month`, { size: 10.5, fill: "#94a3b8" });
  });
  const last = p.years.length - 1;
  label(svg, x(p.years[last]) + 8, y(p.plan[last]) + 4, fmtCompact(p.plan[last]), { size: 13, weight: 700, fill: "#e2e8f0" });
  label(svg, x(p.years[last]) + 8, y(p.now[last]) + 4, fmtCompact(p.now[last]), { size: 12, weight: 700 });
  wrapLegend(svg, [{ name: "Every finished EMI goes into investments", color: "#10b981" }, { name: "Buying as in the last 12 months", color: "#94a3b8" }], m.left, 14, width - m.left);
}

function renderInvTables(d) {
  const rate = (h) => (h.rate === null ? "Unknown" : `${h.status === "At least" ? "≥ " : ""}${h.rate.toFixed(1)}%`);
  document.querySelector("#table-inv-holdings tbody").innerHTML = d.holdings.map((h) => `<tr><td><strong>${escapeHtml(h.name)}</strong><br/><span class="card-hint">${escapeHtml(h.kind)} · ${h.first.slice(0, 7)} to ${h.last.slice(0, 7)}</span></td><td class="num">${fmtINR(h.paid)}${h.loan && h.paid > h.put ? `<br/><span class="card-hint">${fmtCompact(h.put)} and ${h.loan.count} EMIs</span>` : ""}</td><td class="num">${fmtINR(h.back)}</td><td class="num">${!h.loan ? "—" : h.loan.known ? fmtINR(h.loan.left) : "Not known"}</td><td class="num">${fmtINR(h.inside)}<br/><span class="card-hint">${h.value_now !== null ? `at your value of ${fmtCompact(h.value_now)}` : h.inside ? `at cost${h.loan?.builds ? `, +${fmtINR(h.loan.builds)} a month` : ""}` : ""}</span></td><td class="num ${h.rate === null || h.check ? "" : h.rate >= d.benchmark ? "pos" : "neg"}">${rate(h)}</td><td class="num">${h.against_deposit === null ? "Unknown" : fmtINR(h.against_deposit)}</td><td class="${h.status === "Not received yet" ? "neg" : ""}">${escapeHtml(h.status)}${h.check ? " · check records" : ""}</td></tr>`).join("");
  document.querySelector("#table-inv-mistakes tbody").innerHTML = d.mistakes.map((m) => `<tr><td><strong>${escapeHtml(m.title)}</strong></td><td class="${m.weight === "High" ? "neg" : m.weight === "Low" ? "info" : m.weight === "On track" ? "pos" : "warn"}">${escapeHtml(m.weight)}</td><td>${escapeHtml(m.evidence)}</td><td>${escapeHtml(m.cost)}</td><td>${escapeHtml(m.fix)}</td></tr>`).join("");
  document.querySelector("#table-inv-people tbody").innerHTML = d.people.map((p) => `<tr><td><strong>${escapeHtml(p.person)}</strong></td><td class="num ${p.balance > 0 ? "pos" : p.balance < 0 ? "neg" : ""}">${Math.abs(p.balance) < 1 ? "Settled" : `${p.balance > 0 ? "Owes you" : "You owe"} ${fmtINR(Math.abs(p.balance))}`}</td><td class="num">${p.plan ? `${fmtINR(p.plan.monthly)} a month` : "None"}</td><td>${p.plan ? `Around ${p.plan.clear_by}` : p.balance > 0 ? "Open" : ""}</td><td class="num">${fmtINR(p.lent_12m)}</td><td>${p.passed.length ? p.passed.map((x) => `${escapeHtml(x.what)}: ${fmtINR(x.back)} of ${fmtINR(x.paid)}`).join("<br/>") : "Nothing recent"}</td></tr>`).join("") || `<tr><td colspan="6" class="card-hint">No money between you and other people is recorded.</td></tr>`;
}
