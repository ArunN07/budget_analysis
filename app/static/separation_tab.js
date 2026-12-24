/* "Life Since the Separation" page. Compares two periods; it never says that one event caused a change.
   Uses vizCanvas(), label(), axisText(), and wrapLegend() from predict_tab.js. */
const SEP_BEFORE = "#94a3b8", SEP_AFTER = "#38bdf8", SEP_EVENT = "#f43f5e";

const kpiTile = (title, value, cls, sub) =>
  `<div class="kpi"><div class="kpi-label">${escapeHtml(title)}</div><div class="kpi-value ${cls}">${escapeHtml(value)}</div><div class="kpi-sub">${escapeHtml(sub)}</div></div>`;

/** Ranked steps, used by the separation and the investing page. */
function renderStepCards(id, steps, note) {
  const tone = { "This week": "critical", "This month": "high", "Next 3 months": "medium", "Next 12 months": "low", Always: "low" };
  document.getElementById(id).innerHTML = `<div class="plan-grid">${steps.map((s, i) => `
    <div class="issue-card ${tone[s.when]}">
      <div class="plan-head"><strong>${i + 1}. ${escapeHtml(s.title)}</strong><span class="sev-tag sev-${tone[s.when]}">${escapeHtml(s.when)}</span></div>
      <div class="plan-why">${escapeHtml(s.why)}</div>
      <div class="plan-do"><strong>Do this:</strong> ${escapeHtml(s.do)}</div>
    </div>`).join("")}</div><div class="card-hint">${escapeHtml(note)}</div>`;
}

/** Save private settings to the profile and draw the page again. */
async function savePrivateProfile(patch, btn, msg) {
  btn.disabled = true;
  msg.textContent = "Saving…";
  try {
    const res = await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
    if (!res.ok) throw new Error(await readError(res));
    applyMetaState((await res.json()).meta);
    await refreshActiveTab();
  } catch (err) {
    msg.textContent = `Couldn't save: ${err.message}`;
    btn.disabled = false;
  }
}

window.renderSeparationTab = async function renderSeparationTab() {
  const d = await apiGet("/api/separation");
  renderSepLetter(d);
  if (!d.available) {
    document.getElementById("sep-kpis").innerHTML = `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
    ["chart-sep-line", "chart-sep-shift", "chart-sep-health", "chart-sep-wheel", "chart-sep-recovery", "chart-sep-rides", "chart-sep-money", "chart-sep-legal"].forEach((id) => vizCanvas(id, 0, { empty: d.reason }));
    document.querySelector("#table-sep-cats tbody").innerHTML = `<tr><td colspan="6" class="card-hint">${escapeHtml(d.reason)}</td></tr>`;
    document.getElementById("sep-steps").innerHTML = `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
    return;
  }
  const area = (key) => d.areas.find((a) => a.key === key) || { before: 0, after: 0 };
  const fam = area("Family's health"), body = area("Your own health"), mind = area("Care for your mind"), own = { before: body.before + mind.before, after: body.after + mind.after };
  document.getElementById("sep-kpis").innerHTML = [
    kpiTile("Time Since Then", `${Math.floor(d.days / 365.25)} y ${Math.floor((d.days % 365.25) / 30.44)} m`, "info", `${d.months_after} full months to compare`),
    kpiTile("Living Cost a Month, Now", fmtINR(d.living.now), d.living.now > d.living.before ? "warn" : "pos", `Before ${fmtCompact(d.living.before)} · without the case and EMIs`),
    kpiTile("Family's Health a Month", fmtINR(fam.after), "warn", `Before ${fmtCompact(fam.before)}`),
    kpiTile("Your Own Health a Month", fmtINR(own.after), "info", `Before ${fmtCompact(own.before)}${mind.after ? " · body and mind" : ""}`),
    kpiTile("Paid for the Case", fmtINR(d.legal.total), "neg", d.legal.total ? `Recently ${fmtCompact(d.legal.pace)} a month` : "Nothing recorded"),
  ].join("");
  drawSepLine(d);
  drawSepShift(d);
  drawSepHealth(d);
  drawSepWheel(d);
  drawSepRecovery(d);
  drawSepRides(d);
  drawSepMoney(d);
  drawSepLegal(d);
  const tone = (r) => (r.includes("igher") ? "neg" : r.includes("ower") ? "pos" : "info");
  document.querySelector("#table-sep-cats tbody").innerHTML = [...d.ups, ...d.downs].map((c) => `<tr><td><strong>${escapeHtml(c.name)}</strong></td><td class="num">${fmtINR(c.before)}</td><td class="num">${fmtINR(c.after)}</td><td class="num">${fmtINR(c.now)}</td><td class="${tone(c.reading)}">${escapeHtml(c.reading)}</td><td>${c.largest ? `${fmtINR(c.largest)} · ${escapeHtml(c.largest_text)}` : "None"}</td></tr>`).join("");
  renderStepCards("sep-steps", d.steps, "Legal questions belong to your lawyer and health questions to your doctor.");
};

function renderSepLetter(d) {
  const list = (items) => `<ul>${items.filter(Boolean).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>`;
  document.getElementById("sep-letter").innerHTML = `
    ${d.available ? `<blockquote class="purpose-quote">${escapeHtml(d.letter.statement)}</blockquote>
      <div class="purpose-cols">${d.letter.columns.map(([title, items]) => `<div><h3>${escapeHtml(title)}</h3>${list(items)}</div>`).join("")}</div>
      <div class="issue-card" style="border-left-color:var(--green)">${escapeHtml(d.letter.support)}</div>` : `<p class="card-hint">${escapeHtml(d.reason)}</p>`}
    <div class="purpose-picker"><label>Date <input id="sep-date" type="date" value="${escapeHtml(d.event.date || "")}"></label>
      <label>Person <select id="sep-person"><option value="">Not listed</option>${d.people.map((p) => `<option${p === d.event.person ? " selected" : ""}>${escapeHtml(p)}</option>`).join("")}</select></label>
      <button id="sep-save" type="button" class="btn">Save</button> <span id="sep-msg" class="card-hint">Stored only in your private profile file.</span></div>`;
  const btn = document.getElementById("sep-save"), msg = document.getElementById("sep-msg");
  btn.addEventListener("click", () => savePrivateProfile({ life_event: { date: document.getElementById("sep-date").value, person: document.getElementById("sep-person").value } }, btn, msg));
}

/* Two Lives, One Line: monthly living cost with the average of each period. */
function drawSepLine(d) {
  const { svg, width, height } = vizCanvas("chart-sep-line", chartH(350), { minWidth: 640 }), m = { top: 48, right: 20, bottom: 34, left: 62 };
  const x = d3.scaleBand().domain(d.line.map((r) => r.ym)).range([m.left, width - m.right]).padding(0.22);
  const y = d3.scaleLinear().domain([0, d3.max(d.line, (r) => Math.max(0, r.living) + Math.max(0, r.divorce)) * 1.06]).nice().range([height - m.bottom, m.top]);
  const cx = (ym) => x(ym) + x.bandwidth() / 2;
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  d.line.forEach((r) => {
    const g = svg.append("g").style("cursor", "pointer").on("click", () => openDrawer({ ym: r.ym }, `Transactions — ${r.ym}`))
      .on("mousemove", (evt) => showTip(evt, `<strong>${MONTH_LABEL(r.ym)}</strong><br/>Living ${fmtINR(r.living)}<br/>The case ${fmtINR(r.divorce)}<br/>EMIs, not in the bar ${fmtINR(r.emis)}`)).on("mouseleave", hideTip);
    const base = Math.max(0, r.living), extra = Math.max(0, r.divorce);
    g.append("rect").attr("x", x(r.ym)).attr("width", x.bandwidth()).attr("y", y(base)).attr("height", y(0) - y(base)).attr("rx", 2).attr("fill", r.ym < d.month ? SEP_BEFORE : SEP_AFTER).attr("fill-opacity", 0.55);
    if (extra) g.append("rect").attr("x", x(r.ym)).attr("width", x.bandwidth()).attr("y", y(base + extra)).attr("height", y(base) - y(base + extra)).attr("fill", SEP_EVENT).attr("fill-opacity", 0.85);
  });
  [[d.period_before, d.living.before, SEP_BEFORE], [d.period_after, d.living.after, SEP_AFTER]].forEach(([[a, b], v, col]) => {
    svg.append("line").attr("x1", x(a)).attr("x2", x(b) + x.bandwidth()).attr("y1", y(v)).attr("y2", y(v)).attr("stroke", col).attr("stroke-width", 3);
    const text = `Average ${fmtCompact(v)}`, w = text.length * 6.6 + 10;
    svg.append("rect").attr("x", x(a) + 2).attr("y", y(v) - 21).attr("width", w).attr("height", 17).attr("rx", 4).attr("fill", "#475569");
    label(svg, x(a) + 7, y(v) - 8.5, text, { size: 11, weight: 700, fill: "#fdfdff" });
  });
  svg.append("line").attr("x1", cx(d.month)).attr("x2", cx(d.month)).attr("y1", m.top - 12).attr("y2", height - m.bottom).attr("stroke", SEP_EVENT).attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4");
  label(svg, cx(d.month), m.top - 17, d.event.date, { anchor: "middle", size: 10.5, weight: 700 });
  wrapLegend(svg, [{ name: "Living cost before", color: SEP_BEFORE }, { name: "Living cost after", color: SEP_AFTER }, { name: "The case", color: SEP_EVENT }], m.left, 14, width - m.left);
}

/* Where Life Moved: one arrow per area, from the monthly average before to the average after. */
function drawSepShift(d) {
  const rows = d.areas.filter((a) => a.key !== "Loan EMIs").sort((a, b) => b.after - b.before - (a.after - a.before));
  const { svg, width, height } = vizCanvas("chart-sep-shift", chartH(70 + rows.length * 31)), m = { top: 40, right: 74, bottom: 28, left: 142 };
  const x = d3.scaleSqrt().domain([0, d3.max(rows, (r) => Math.max(r.before, r.after)) * 1.05]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(rows.map((r) => r.name)).range([m.top, height - m.bottom]);
  const ticks = x.ticks(6).reduce((kept, t) => (!kept.length || x(t) - x(kept[kept.length - 1]) > 46 ? [...kept, t] : kept), []); // The compressed scale crowds large values.
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(ticks).tickFormat(fmtCompact)));
  rows.forEach((r) => {
    const cy = y(r.name) + y.bandwidth() / 2, a = x(Math.max(0, r.before)), b = x(Math.max(0, r.after)), up = b >= a, col = r.reading === "No clear change" ? "#94a3b8" : up ? "#f59e0b" : "#10b981";
    const g = svg.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(r.name)}</strong><br/>Before ${fmtINR(r.before)} a month<br/>After ${fmtINR(r.after)}<br/>Latest 12 months ${fmtINR(r.now)}<br/>${escapeHtml(r.reading)}`)).on("mouseleave", hideTip);
    g.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", cy).attr("y2", cy).attr("stroke", "#94a3b8").attr("stroke-opacity", 0.18);
    g.append("line").attr("x1", a).attr("x2", b).attr("y1", cy).attr("y2", cy).attr("stroke", col).attr("stroke-width", 5).attr("stroke-opacity", 0.7);
    if (Math.abs(b - a) > 12) g.append("path").attr("d", up ? `M${b - 9},${cy - 8}L${b + 3},${cy}L${b - 9},${cy + 8}Z` : `M${b + 9},${cy - 8}L${b - 3},${cy}L${b + 9},${cy + 8}Z`).attr("fill", col);
    else g.append("circle").attr("cx", b).attr("cy", cy).attr("r", 5.5).attr("fill", col);
    g.append("circle").attr("cx", a).attr("cy", cy).attr("r", 4).attr("fill", "#cbd5e1").attr("stroke", "#475569");
    label(g, m.left - 12, cy + 4, clip(r.name, 22), { anchor: "end", size: 11 });
    label(g, Math.max(a, b) + 12, cy + 4, `${r.after >= r.before ? "+" : "-"}${fmtCompact(Math.abs(r.after - r.before))}`, { size: 11, weight: 700, fill: "#e2e8f0" });
  });
  wrapLegend(svg, [{ name: "Before", color: "#cbd5e1" }, { name: "Higher after", color: "#f59e0b" }, { name: "Lower after", color: "#10b981" }, { name: "No clear change", color: "#94a3b8" }], 12, 16, width - 20);
}

/* Health Heartbeat: one line per person; every beat is a month with medical payments, its height is the amount. */
function drawSepHealth(d) {
  const lanes = d.health.lanes.filter((l) => l.months.length);
  const c = vizCanvas("chart-sep-health", chartH(66 + Math.max(1, lanes.length) * 66), { minWidth: 640, empty: lanes.length ? null : "No medical payments are recorded in these years." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 26, right: 132, bottom: 30, left: 104 }, months = d.line.map((r) => r.ym);
  const x = d3.scalePoint().domain(months).range([m.left, width - m.right]), band = (height - m.top - m.bottom) / lanes.length, step = x.step();
  const top = d3.max(lanes, (l) => d3.max(l.months, (p) => p.amount)), h = d3.scaleSqrt().domain([0, top]).range([3, band * 0.78]), colors = ["#10b981", "#38bdf8", "#f59e0b", "#a78bfa", "#f472b6", "#84cc16"];
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(months.filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  lanes.forEach((l, i) => {
    const base = m.top + band * (i + 0.84), by = new Map(l.months.map((p) => [p.ym, p.amount])), col = colors[i % colors.length];
    const path = d3.path();
    path.moveTo(m.left, base);
    months.forEach((ym) => {
      const v = by.get(ym), cx = x(ym);
      if (!v) return;
      path.lineTo(cx - step * 0.45, base);
      path.lineTo(cx - step * 0.22, base + Math.min(5, h(v) * 0.14));
      path.lineTo(cx, base - h(v));
      path.lineTo(cx + step * 0.24, base + Math.min(8, h(v) * 0.2));
      path.lineTo(cx + step * 0.45, base);
    });
    path.lineTo(width - m.right, base);
    svg.append("path").attr("d", path.toString()).attr("fill", "none").attr("stroke", col).attr("stroke-width", 1.8).attr("stroke-linejoin", "round");
    l.months.forEach((p) => svg.append("rect").attr("x", x(p.ym) - step / 2).attr("width", step).attr("y", base - band * 0.8).attr("height", band * 0.9).attr("fill", col).attr("fill-opacity", 0)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(l.name)} · ${MONTH_LABEL(p.ym)}</strong><br/>${fmtINR(p.amount)}`)).on("mouseleave", hideTip));
    label(svg, m.left - 12, base - 2, clip(l.name, 15), { anchor: "end", size: 11.5, weight: 700 });
    label(svg, width - m.right + 10, base - 14, `Before ${fmtCompact(l.before)}/month`, { size: 10, fill: "#94a3b8" });
    label(svg, width - m.right + 10, base, `After ${fmtCompact(l.after)}/month`, { size: 10.5, weight: 700 });
  });
  svg.append("line").attr("x1", x(d.month)).attr("x2", x(d.month)).attr("y1", m.top - 8).attr("y2", height - m.bottom).attr("stroke", SEP_EVENT).attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4");
  label(svg, x(d.month), m.top - 12, d.event.date, { anchor: "middle", size: 10.5, weight: 700 });
}

/* Life Rose: share of living money per area. The outline is before, the filled petals are the latest 12 months. */
function drawSepWheel(d) {
  const rows = d.areas.filter((a) => a.key !== "Loan EMIs"), sum = (k) => d3.sum(rows, (r) => Math.max(0, r[k])) || 1;
  const petals = rows.map((r) => ({ ...r, was: Math.max(0, r.before) / sum("before"), is: Math.max(0, r.now) / sum("now") }));
  const { svg, width, height } = vizCanvas("chart-sep-wheel", chartH(430)), R = Math.min(width / 2 - 112, height / 2 - 48);
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2 - 6})`), r = d3.scaleSqrt().domain([0, d3.max(petals, (p) => Math.max(p.was, p.is))]).range([R * 0.14, R]), step = (2 * Math.PI) / petals.length;
  const arc = (from, to, i) => d3.arc()({ innerRadius: from, outerRadius: to, startAngle: i * step + 0.03, endAngle: (i + 1) * step - 0.03 });
  petals.forEach((p, i) => {
    const node = g.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(p.name)}</strong><br/>Before ${(p.was * 100).toFixed(1)}% · ${fmtINR(p.before)} a month<br/>Now ${(p.is * 100).toFixed(1)}% · ${fmtINR(p.now)} a month`)).on("mouseleave", hideTip);
    if (p.is > 0) node.append("path").attr("d", arc(R * 0.14, r(p.is), i)).attr("fill", p.color).attr("fill-opacity", 0.78);
    if (p.was > 0) node.append("path").attr("d", arc(R * 0.14, r(p.was), i)).attr("fill", "none").attr("stroke", "#94a3b8").attr("stroke-width", 1.8).attr("stroke-dasharray", "4,3");
    const a = (i + 0.5) * step - Math.PI / 2, side = Math.cos(a), reach = (k) => { const q = petals[(k + petals.length) % petals.length]; return Math.max(r(q.is), r(q.was)); };
    // Labels at the top and bottom are wide, so they must also clear the petals next to them.
    const far = Math.max(reach(i), R * 0.55, ...(Math.abs(side) < 0.6 ? [reach(i - 1), reach(i + 1)] : [])) + 12;
    label(g, side * far, Math.sin(a) * far + 2, clip(p.name, 19), { anchor: side > 0.25 ? "start" : side < -0.25 ? "end" : "middle", size: 10.5, weight: 700 });
    label(g, side * far, Math.sin(a) * far + 15, `${(p.was * 100).toFixed(0)}% → ${(p.is * 100).toFixed(0)}%`, { anchor: side > 0.25 ? "start" : side < -0.25 ? "end" : "middle", size: 10, fill: "#94a3b8" });
  });
  wrapLegend(svg, [{ name: "Dashed outline: before", color: "#94a3b8" }, { name: "Filled: latest 12 months", color: SEP_AFTER }], 12, height - 8, width - 20);
}

/* What Carried You: a bubble per quarter for the number of days with that activity. */
function drawSepRecovery(d) {
  const { svg, width, height } = vizCanvas("chart-sep-recovery", chartH(74 + d.recovery.length * 45), { minWidth: 560 }), m = { top: 34, right: 20, bottom: 40, left: 138 };
  const qs = d.recovery[0].cells.map((c) => c.q), x = d3.scalePoint().domain(qs).range([m.left, width - m.right]).padding(0.5), y = d3.scaleBand().domain(d.recovery.map((r) => r.theme)).range([m.top, height - m.bottom]);
  const colors = { "Moving your body": "#10b981", "Other trips": "#f472b6", Faith: "#a78bfa", "Care for your mind": "#2dd4bf", "Outings with family": "#38bdf8", Learning: "#84cc16" };
  const size = d3.scaleSqrt().domain([0, d3.max(d.recovery, (r) => d3.max(r.cells, (c) => c.count)) || 1]).range([0, Math.min(x.step() * 0.56, y.bandwidth() * 0.46)]);
  const line = (x(-1) + x(0)) / 2;
  d.recovery.forEach((r) => {
    const cy = y(r.theme) + y.bandwidth() / 2;
    label(svg, m.left - 12, cy + 4, r.theme, { anchor: "end", size: 11.5, weight: 700 });
    r.cells.forEach((c) => {
      if (!c.count) { svg.append("circle").attr("cx", x(c.q)).attr("cy", cy).attr("r", 1.8).attr("fill", "#94a3b8").attr("fill-opacity", 0.7); return; }
      svg.append("circle").attr("cx", x(c.q)).attr("cy", cy).attr("r", Math.max(3, size(c.count))).attr("fill", colors[r.theme]).attr("fill-opacity", c.q < 0 ? 0.42 : 0.85)
        .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(r.theme)}</strong><br/>${c.count} days · ${fmtINR(c.amount)}`)).on("mouseleave", hideTip);
    });
  });
  svg.append("line").attr("x1", line).attr("x2", line).attr("y1", m.top - 8).attr("y2", height - m.bottom).attr("stroke", SEP_EVENT).attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4");
  label(svg, line, m.top - 14, d.event.date, { anchor: "middle", size: 10.5, weight: 700 });
  qs.filter((q) => q % 4 === 0).forEach((q) => label(svg, x(q), height - m.bottom + 18, q === 0 ? "first quarter" : `${Math.abs(q) / 4} year${Math.abs(q) > 4 ? "s" : ""} ${q < 0 ? "before" : "after"}`, { anchor: "middle", size: 10, fill: "#94a3b8" }));
}

/* Getting Around: city rides per month. Cabs and autos point up, public transport points down. */
function drawSepRides(d) {
  const r = d.rides, c = vizCanvas("chart-sep-rides", chartH(320), { minWidth: 640, empty: r.available ? null : "No city rides are recorded in these years." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 48, right: 20, bottom: 32, left: 58 }, cab = "#f59e0b", bus = "#38bdf8";
  const x = d3.scaleBand().domain(r.months.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.2), up = d3.max(r.months, (p) => p.cab_n) || 1, down = d3.max(r.months, (p) => p.public_n) || 1;
  const y = d3.scaleLinear().domain([-down * 1.1, up * 1.08]).range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(7).tickFormat((v) => Math.abs(v))));
  r.months.forEach((p) => {
    const g = svg.append("g").on("mousemove", (evt) => showTip(evt, `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Cab and auto: ${p.cab_n} rides, ${fmtINR(p.cab_spend)}<br/>Public transport: ${p.public_n} payments, ${fmtINR(p.public_spend)}`)).on("mouseleave", hideTip), light = p.ym < d.month ? 0.5 : 0.9;
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", y(p.cab_n)).attr("height", y(0) - y(p.cab_n)).attr("rx", 2).attr("fill", cab).attr("fill-opacity", light);
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", y(0)).attr("height", y(-p.public_n) - y(0)).attr("rx", 2).attr("fill", bus).attr("fill-opacity", light);
  });
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", "#94a3b8").attr("stroke-width", 1.4);
  [[d.period_before, r.before], [d.period_after, r.after]].forEach(([[a, b], v]) => {
    svg.append("line").attr("x1", x(a)).attr("x2", x(b) + x.bandwidth()).attr("y1", y(v.cab_n)).attr("y2", y(v.cab_n)).attr("stroke", "#b45309").attr("stroke-width", 2.6);
    const text = `Average ${v.cab_n.toFixed(0)} rides`;
    svg.append("rect").attr("x", x(a) + 2).attr("y", y(v.cab_n) - 21).attr("width", text.length * 6.4 + 10).attr("height", 17).attr("rx", 4).attr("fill", "#475569");
    label(svg, x(a) + 7, y(v.cab_n) - 8.5, text, { size: 11, weight: 700, fill: "#fdfdff" });
  });
  const ex = x(d.month) + x.bandwidth() / 2;
  svg.append("line").attr("x1", ex).attr("x2", ex).attr("y1", m.top - 12).attr("y2", height - m.bottom).attr("stroke", SEP_EVENT).attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4");
  label(svg, ex, m.top - 17, d.event.date, { anchor: "middle", size: 10.5, weight: 700 });
  wrapLegend(svg, [{ name: "Cab and auto rides (up)", color: cab }, { name: "Public transport payments (down)", color: bus }], m.left, 14, width - m.left);
}

/* Where a Month Goes: income against living cost, EMIs, and the case in three periods. */
function drawSepMoney(d) {
  const parts = [["living", "Living cost", SEP_AFTER], ["emis", "Loan EMIs", "#ef4444"], ["divorce", "The case", "#f472b6"]];
  const { svg, width, height } = vizCanvas("chart-sep-money", chartH(300)), m = { top: 42, right: 26, bottom: 28, left: 112 };
  const x = d3.scaleLinear().domain([0, d3.max(d.periods, (p) => Math.max(p.income, p.living + p.emis + p.divorce)) * 1.08]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(d.periods.map((p) => p.name)).range([m.top, height - m.bottom]).padding(0.3);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat(fmtCompact)));
  d.periods.forEach((p) => {
    const top = y(p.name), half = y.bandwidth() / 2;
    svg.append("rect").attr("x", x(0)).attr("y", top).attr("width", x(p.income) - x(0)).attr("height", half - 3).attr("rx", 3).attr("fill", "#10b981").attr("fill-opacity", 0.8);
    label(svg, x(0) + 7, top + half / 2 + 2.5, `Income ${fmtCompact(p.income)}`, { size: 11, weight: 700, fill: "#0b1020" });
    let at = 0;
    parts.forEach(([key, name, col]) => {
      const v = Math.max(0, p[key]), w = x(at + v) - x(at);
      svg.append("rect").attr("x", x(at)).attr("y", top + half).attr("width", Math.max(0, w - 1)).attr("height", half - 3).attr("fill", col).attr("fill-opacity", 0.85)
        .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(p.name)}</strong><br/>${name} ${fmtINR(v)} a month`)).on("mouseleave", hideTip);
      if (w > 46) label(svg, x(at) + 7, top + half + half / 2 + 2.5, fmtCompact(v), { size: 11, weight: 700, fill: "#0b1020" });
      at += v;
    });
    label(svg, m.left - 12, top + half + 4, p.name, { anchor: "end", size: 11.5, weight: 700 });
  });
  wrapLegend(svg, [{ name: "Income", color: "#10b981" }, ...parts.map(([, name, color]) => ({ name, color }))], m.left, 16, width - m.left);
}

/* The Case, Step by Step: everything paid so far, and one more year at the recent pace. */
function drawSepLegal(d) {
  const has = d.legal.total > 0, c = vizCanvas("chart-sep-legal", chartH(300), { empty: has ? null : "No payments for a case are recorded." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 34, right: 66, bottom: 32, left: 60 }, curve = d.legal.curve, last = curve[curve.length - 1], parse = d3.timeParse("%Y-%m");
  const end = d3.timeMonth.offset(parse(last.ym), 12), x = d3.scaleTime().domain([parse(curve[0].ym), end]).range([m.left, width - m.right]), future = d.legal.total + d.legal.next_year;
  const y = d3.scaleLinear().domain([0, future * 1.06]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat(d3.timeFormat("%b %y"))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  svg.append("path").datum(curve).attr("fill", SEP_EVENT).attr("fill-opacity", 0.2).attr("d", d3.area().curve(d3.curveStepAfter).x((p) => x(parse(p.ym))).y0(y(0)).y1((p) => y(p.total)));
  svg.append("path").datum(curve).attr("fill", "none").attr("stroke", SEP_EVENT).attr("stroke-width", 2.6).attr("d", d3.line().curve(d3.curveStepAfter).x((p) => x(parse(p.ym))).y((p) => y(p.total)));
  curve.filter((p) => p.paid > 0).forEach((p) => svg.append("circle").attr("cx", x(parse(p.ym))).attr("cy", y(p.total)).attr("r", 3.6).attr("fill", SEP_EVENT).on("mousemove", (evt) => showTip(evt, `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Paid ${fmtINR(p.paid)}<br/>So far ${fmtINR(p.total)}`)).on("mouseleave", hideTip));
  svg.append("line").attr("x1", x(parse(last.ym))).attr("y1", y(d.legal.total)).attr("x2", x(end)).attr("y2", y(future)).attr("stroke", SEP_EVENT).attr("stroke-width", 2).attr("stroke-dasharray", "5,5");
  label(svg, x(parse(last.ym)), y(d.legal.total) - 12, fmtCompact(d.legal.total), { anchor: "end", size: 12.5, weight: 700, fill: "#e2e8f0" });
  label(svg, x(end) + 6, y(future) + 4, fmtCompact(future), { size: 11.5, weight: 700 });
  wrapLegend(svg, [{ name: "Paid so far", color: SEP_EVENT }, { name: "Dashed: one more year at the recent pace", color: "#94a3b8" }], m.left, 14, width - m.left);
}
