/* Values, purpose, life chapters, and Circle of Care. Uses vizCanvas(), label(), and wrapLegend() from predict_tab.js. */
let _lifeValues = null;

window.renderLifeValues = async function renderLifeValues() {
  _lifeValues = await apiGet("/api/life-values");
  renderPurposeText(_lifeValues.purpose);
  drawValuesConstellation(_lifeValues.values);
  drawHundredTiles(_lifeValues.hundred);
  drawLifeRiver(_lifeValues.chapters);
  drawLifeSpiral(_lifeValues.spiral);
  drawValueRhythm(_lifeValues.values);
};

function renderEqSkills(pillars) {
  const body = document.querySelector("#table-eq-skills tbody");
  if (!body) return;
  body.innerHTML = pillars.length
    ? pillars.map((p) => `<tr><td><strong>${escapeHtml(p.axis)}</strong><br/><span class="card-hint">${escapeHtml(p.formula)}</span></td><td class="num ${p.score >= 75 ? "pos" : p.score >= 50 ? "warn" : "neg"}">${p.score}</td><td>${escapeHtml(p.evidence)}</td><td>${escapeHtml(p.step)}</td></tr>`).join("")
    : `<tr><td colspan="4" class="card-hint">Six complete months are needed to measure these skills.</td></tr>`;
}

function renderPurposeText(p) {
  const box = document.getElementById("purpose-text");
  if (!p.available) { box.innerHTML = `<p class="card-hint">Six complete months are needed for a reflection.</p>`; return; }
  const list = (items) => `<ul>${items.filter(Boolean).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>`;
  const pick = (i) => `<select class="purpose-pick" aria-label="Value ${i + 1}"><option value="">Choose…</option>${p.choices.map((v) => `<option value="${escapeHtml(v)}"${p.declared[i] === v ? " selected" : ""}>${escapeHtml(v)}</option>`).join("")}</select>`;
  box.innerHTML = `
    <blockquote class="purpose-quote">${escapeHtml(p.statement)}</blockquote>
    <div class="purpose-cols">
      <div><h3>What shows it</h3>${list(p.evidence)}</div>
      ${p.tensions.length ? `<div><h3>Where it pulls against itself</h3>${list(p.tensions)}</div>` : ""}
      <div><h3>Questions worth an evening</h3>${list(p.questions)}</div>
    </div>
    <div class="issue-card" style="border-left-color:var(--green)"><strong>One small practice:</strong> ${escapeHtml(p.practice)}</div>
    ${p.alignment ? `<div class="issue-card" style="border-left-color:var(--violet)"><strong>Intention and money match ${p.alignment.score}%.</strong> You chose ${p.declared.map(escapeHtml).join(", ")}. ${escapeHtml(p.alignment.gap_value)} currently ranks ${p.alignment.gap_rank ?? "last"} of ${p.alignment.of} in what you fund.</div>` : ""}
    <div class="purpose-picker"><strong>What matters most to you?</strong> ${[0, 1, 2].map(pick).join("")} <button id="purpose-save" type="button" class="btn">Save</button> <span id="purpose-msg" class="card-hint"></span></div>
    <div class="card-hint">${escapeHtml(p.limits)}</div>`;
  document.getElementById("purpose-save").addEventListener("click", savePurposeValues);
}

async function savePurposeValues() {
  const msg = document.getElementById("purpose-msg"), btn = document.getElementById("purpose-save");
  const chosen = [...document.querySelectorAll(".purpose-pick")].map((s) => s.value).filter(Boolean);
  if (new Set(chosen).size !== chosen.length) { msg.textContent = "Choose three different values."; return; }
  btn.disabled = true;
  try {
    const res = await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ life_values: chosen }) });
    if (!res.ok) throw new Error(await readError(res));
    applyMetaState((await res.json()).meta);
    await refreshActiveTab();
  } catch (err) {
    msg.textContent = `Couldn't save: ${err.message}`;
    btn.disabled = false;
  }
}

/* Values Constellation: star size = share of chosen money, halo = how many months it was active, lines = move together. */
function drawValuesConstellation(d) {
  const c = vizCanvas("chart-values-sky", chartH(400), { empty: d.available ? null : "Six complete months are needed to see your values." });
  if (!c) return;
  const { svg, width, height } = c, white = "#fdfdff";
  svg.append("rect").attr("width", width).attr("height", height).attr("rx", 12).attr("fill", "#0a1128");
  const rnd = d3.randomLcg(0.42);
  for (let i = 0; i < 90; i++) svg.append("circle").attr("cx", rnd() * width).attr("cy", rnd() * height).attr("r", 0.4 + rnd() * 0.9).attr("fill", white).attr("fill-opacity", 0.25 + rnd() * 0.4);
  const size = d3.scaleSqrt().domain([0, d3.max(d.values, (v) => v.share_12m)]).range([5, 27]);
  const golden = Math.PI * (3 - Math.sqrt(5));
  const nodes = d.values.map((v, i) => ({ ...v, id: v.value, r: size(v.share_12m), x: width / 2 + Math.sqrt(i + 0.4) * 62 * Math.cos(i * golden), y: height / 2 + Math.sqrt(i + 0.4) * 46 * Math.sin(i * golden) }));
  const links = d.links.map((l) => ({ source: l.a, target: l.b, r: l.r }));
  const sim = d3.forceSimulation(nodes).force("link", d3.forceLink(links).id((n) => n.id).distance(130).strength(0.15)).force("hit", d3.forceCollide((n) => Math.max(54, n.r + 34)))
    .force("x", d3.forceX(width / 2).strength(0.03)).force("y", d3.forceY(height / 2).strength(0.07)).stop();
  for (let i = 0; i < 220; i++) sim.tick();
  nodes.forEach((n) => { n.x = Math.max(70, Math.min(width - 70, n.x)); n.y = Math.max(n.r + 18, Math.min(height - n.r - 38, n.y)); });
  svg.append("g").selectAll("line").data(links).join("line").attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y).attr("x2", (l) => l.target.x).attr("y2", (l) => l.target.y).attr("stroke", white).attr("stroke-opacity", 0.5).attr("stroke-width", (l) => l.r * 4).attr("stroke-dasharray", "3,5");
  const g = svg.append("g").selectAll("g").data(nodes).join("g").attr("transform", (n) => `translate(${n.x},${n.y})`)
    .on("mousemove", (evt, n) => showTip(evt, `<strong>${escapeHtml(n.value)}</strong><br/>${fmtINR(n.amount_12m)} in 12 months (${n.share_12m}% of chosen money)<br/>Active in ${n.months_active} of ${n.months} months<br/>Lifetime share: ${n.share_all}%`)).on("mouseleave", hideTip);
  [2.1, 1.6].forEach((k) => g.append("circle").attr("r", (n) => n.r * k).attr("fill", (n) => n.color).attr("fill-opacity", (n) => 0.02 + 0.13 * (n.consistency_pct / 100)));
  g.append("path").attr("d", (n) => d3.symbol(d3.symbolStar, n.r * n.r * 1.9)()).attr("fill", (n) => n.color).attr("stroke", white).attr("stroke-width", 0.8);
  g.append("text").attr("y", (n) => n.r + 16).attr("text-anchor", "middle").attr("fill", white).style("font-size", "11px").style("font-weight", 700).text((n) => n.value);
  g.append("text").attr("y", (n) => n.r + 29).attr("text-anchor", "middle").attr("fill", "#b9c6e4").style("font-size", "10px").text((n) => `${n.share_12m}% · ${n.months_active}/${n.months} months`);
}

/* One tile per 1% of income. Tiles past 100 were paid for by something other than income. */
function drawHundredTiles(d) {
  const tiles = d.available ? d.parts.flatMap((p) => d3.range(p.tiles).map(() => p)).slice(0, 150) : [];
  const rows = Math.max(10, Math.ceil(tiles.length / 10)), cell = state.isPrintMode ? 20 : 26;
  const c = vizCanvas("chart-hundred", Math.max(chartH(400), 34 + rows * cell + 60), { empty: d.available ? null : "No income is recorded for the last 12 months." });
  if (!c) return;
  const { svg, width } = c, x0 = 14, y0 = 34, gapRow = 16;
  const pos = (i) => ({ x: x0 + (i % 10) * cell, y: y0 + Math.floor(i / 10) * cell + (i >= 100 ? gapRow : 0) });
  label(svg, x0, 20, "Each tile is 1 of every 100 earned", { size: 11, fill: "#94a3b8" });
  d3.range(Math.max(100, tiles.length)).forEach((i) => {
    const p = tiles[i], at = pos(i);
    svg.append("rect").attr("x", at.x + 1.5).attr("y", at.y + 1.5).attr("width", cell - 3).attr("height", cell - 3).attr("rx", 4)
      .attr("fill", p ? p.color : "none").attr("fill-opacity", i >= 100 ? 0.55 : 0.9).attr("stroke", i >= 100 ? "#f43f5e" : p ? "none" : "#94a3b8").attr("stroke-width", i >= 100 ? 1.6 : 1).attr("stroke-dasharray", p ? null : "2,2")
      .on("mousemove", (evt) => showTip(evt, p ? `<strong>${escapeHtml(p.value)}</strong><br/>${p.pct}% of income · ${fmtINR(p.amount)}` : "Left with you")).on("mouseleave", hideTip);
  });
  const lx = x0 + cell * 10 + 22;
  if (d.over) {
    svg.append("line").attr("x1", x0).attr("x2", x0 + cell * 10).attr("y1", y0 + cell * 10 + gapRow / 2).attr("y2", y0 + cell * 10 + gapRow / 2).attr("stroke", "#f43f5e").attr("stroke-width", 1.6);
    label(svg, x0, pos(tiles.length - 1).y + cell + 18, `${d.over} tiles were not covered by income`, { size: 11.5, weight: 700, fill: "#f43f5e" });
  }
  d.parts.filter((p) => p.tiles).forEach((p, i) => {
    const y = y0 + 10 + i * 27;
    svg.append("rect").attr("x", lx).attr("y", y - 10).attr("width", 12).attr("height", 12).attr("rx", 3).attr("fill", p.color);
    label(svg, lx + 19, y, clip(p.value, Math.floor((width - lx - 60) / 6)), { size: 11.5 });
    label(svg, width - 10, y, String(p.tiles), { anchor: "end", size: 13, weight: 700, fill: "#e2e8f0" });
  });
}

/* Life Chapters River: the stream is where money went; the bands are the chapters the data splits into. */
function drawLifeRiver(d) {
  const c = vizCanvas("chart-life-river", chartH(420), { minWidth: 720, empty: d.available ? null : "Four years of history are needed to find chapters." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 92, right: 16, bottom: 58, left: 16 }, keys = Object.keys(d.colors);
  const x = d3.scaleLinear().domain([d.years[0].year - 0.5, d.years[d.years.length - 1].year + 0.5]).range([m.left, width - m.right]);
  const stack = d3.stack().keys(keys).offset(d3.stackOffsetSilhouette).order(d3.stackOrderInsideOut)(d.years);
  const y = d3.scaleLinear().domain([d3.min(stack, (s) => d3.min(s, (v) => v[0])), d3.max(stack, (s) => d3.max(s, (v) => v[1]))]).range([height - m.bottom, m.top]);
  d.chapters.forEach((ch, i) => {
    const x1 = x(ch.start - 0.5) + 3, x2 = x(ch.end + 0.5) - 3, room = Math.floor((x2 - x1 - 12) / 5.6);
    svg.append("rect").attr("x", x1).attr("y", 6).attr("width", x2 - x1).attr("height", height - m.bottom + 4).attr("rx", 10).attr("fill", ch.color).attr("fill-opacity", 0.09).attr("stroke", ch.color).attr("stroke-opacity", 0.5);
    label(svg, x1 + 9, 24, `Chapter ${i + 1} · ${ch.start}–${ch.end}`, { size: 10, fill: "#94a3b8" });
    label(svg, x1 + 9, 41, clip(ch.title, Math.floor(room * 0.86)), { size: 12.5, weight: 700, fill: "#e6edf7" });
    ch.landmarks.slice(0, 2).forEach((l, k) => label(svg, x1 + 9, 57 + k * 13, clip(`${l.category} ${fmtCompact(l.amount)}`, room), { size: 10 }));
  });
  const area = d3.area().x((v) => x(v.data.year)).y0((v) => y(v[0])).y1((v) => y(v[1])).curve(d3.curveCatmullRom.alpha(0.5));
  svg.append("g").selectAll("path").data(stack).join("path").attr("d", area).attr("fill", (s) => d.colors[s.key]).attr("fill-opacity", 0.86).attr("stroke", "#0b1020").attr("stroke-width", 0.6)
    .on("mousemove", (evt, s) => {
      const yr = Math.round(x.invert(d3.pointer(evt)[0])), row = d.years.find((r) => r.year === yr);
      if (row) showTip(evt, `<strong>${escapeHtml(s.key)}</strong><br/>${yr}: ${fmtINR(row[s.key])}`);
    }).on("mouseleave", hideTip);
  d.years.forEach((r) => label(svg, x(r.year), height - m.bottom + 22, r.year, { anchor: "middle", size: 11, fill: "#94a3b8" }));
  wrapLegend(svg, keys.map((k) => ({ name: k, color: d.colors[k] })), m.left + 4, height - 18, width - m.left * 2);
}

/* Life Spiral: one turn per year from the centre outwards. Thickness = busier than usual, colour = leading value. */
function drawLifeSpiral(d) {
  const c = vizCanvas("chart-life-spiral", chartH(440), { empty: d.available ? null : "No months to show yet." });
  if (!c) return;
  const { svg, width, height } = c, first = Number(d.months[0].ym.slice(0, 4)), last = Number(d.months[d.months.length - 1].ym.slice(0, 4));
  const R = Math.min(width, height - 34) / 2 - 22, inner = R * 0.14, turn = (R - inner) / (last - first + 1), step = (2 * Math.PI) / 12;
  const g = svg.append("g").attr("transform", `translate(${width / 2},${(height - 34) / 2 + 2})`);
  const base = (ym) => inner + (Number(ym.slice(0, 4)) - first + (Number(ym.slice(5)) - 1) / 12) * turn;
  for (let i = 0; i < 12; i++) {
    const a = (i + 0.5) * step - Math.PI / 2;
    label(g, Math.cos(a) * (R + 13), Math.sin(a) * (R + 13) + 4, MONTH_NAMES[i + 1], { anchor: "middle", size: 10, fill: "#94a3b8" });
  }
  g.selectAll("path").data(d.months).join("path")
    .attr("d", (p) => { const i = Number(p.ym.slice(5)) - 1, r0 = base(p.ym); return d3.arc()({ innerRadius: r0, outerRadius: r0 + turn * (0.22 + 0.7 * Math.min(1, p.intensity / 2)), startAngle: i * step + 0.012, endAngle: (i + 1) * step - 0.012 }); })
    .attr("fill", (p) => p.color).attr("fill-opacity", (p) => 0.5 + 0.45 * Math.min(1, p.intensity / 2)).style("cursor", "pointer")
    .on("mousemove", (evt, p) => showTip(evt, `<strong>${MONTH_LABEL(p.ym)}</strong><br/>Led by ${escapeHtml(p.lead)}<br/>Spent ${fmtINR(p.spend)}, ${p.intensity}× that period's usual month<br/>Income ${fmtINR(p.income)}`)).on("mouseleave", hideTip)
    .on("click", (_, p) => openDrawer({ ym: p.ym, flow: "expense" }, `Spending in ${p.ym}`));
  d3.range(first, last + 1).filter((yr) => (yr - first) % 3 === 0 || yr === last).forEach((yr) => label(g, 3, -(inner + (yr - first) * turn) - turn * 0.18, `'${String(yr).slice(2)}`, { size: 9, weight: 700, fill: "#e6edf7" }));
  const leads = [...new Map(d.months.map((p) => [p.lead, p.color]))].map(([name, color]) => ({ name, color }));
  wrapLegend(svg, leads, 10, height - 20, width - 16);
}

/* Rhythm: a dot for every month a value received something, sized within its own row. */
function drawValueRhythm(d) {
  const c = vizCanvas("chart-value-rhythm", chartH(440), { empty: d.available ? null : "Six complete months are needed to see a rhythm." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 20, right: 14, bottom: 40, left: 132 };
  const months = [...new Set(d.rhythm.map((r) => r.ym))], rows = d.values.map((v) => v.value), color = Object.fromEntries(d.values.map((v) => [v.value, v.color]));
  const x = d3.scalePoint().domain(months).range([m.left + 10, width - m.right - 8]), y = d3.scalePoint().domain(rows).range([m.top + 16, height - m.bottom - 16]);
  const top = d3.rollup(d.rhythm, (v) => d3.max(v, (r) => r.amount) || 1, (r) => r.value), maxR = Math.min(11, x.step() * 0.62);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(months.filter((_, i) => i % 4 === 0)).tickFormat(MONTH_LABEL)));
  rows.forEach((v) => {
    svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(v)).attr("y2", y(v)).attr("stroke", "#334155").attr("stroke-opacity", 0.6);
    label(svg, m.left - 10, y(v) + 4, v, { anchor: "end", size: 11 });
  });
  svg.append("g").selectAll("circle").data(d.rhythm).join("circle").attr("cx", (r) => x(r.ym)).attr("cy", (r) => y(r.value))
    .attr("r", (r) => (r.amount > 0 ? 2.5 + (maxR - 2.5) * Math.sqrt(r.amount / top.get(r.value)) : 1.4)).attr("fill", (r) => (r.amount > 0 ? color[r.value] : "#94a3b8")).attr("fill-opacity", (r) => (r.amount > 0 ? 0.85 : 0.5))
    .on("mousemove", (evt, r) => showTip(evt, `<strong>${escapeHtml(r.value)}</strong><br/>${MONTH_LABEL(r.ym)}: ${r.amount > 0 ? fmtINR(r.amount) : "nothing recorded"}`)).on("mouseleave", hideTip);
}

/* ---------- Family tab ---------- */
window.renderFamilyOutlook = async function renderFamilyOutlook() {
  const d = await apiGet("/api/family-outlook");
  drawCircleOfCare(d);
  drawCareOutlook(d);
};

/* Circle of Care: closer = supported more recently, bigger = more support, lit ticks = months supported.
   People whose last recorded support is older than the window stand on the outer ring with a dashed outline. */
function drawCircleOfCare(d) {
  const has = d.available && d.members.length;
  const c = vizCanvas("chart-care-circle", Math.max(390, chartH(430)), { empty: has ? null : "No family support is recorded yet." });
  if (!c) return;
  const { svg, width, height } = c, R = Math.min(width / 2 - 80, height / 2 - 56);
  const g = svg.append("g").attr("transform", `translate(${width / 2},${height / 2 - 8})`);
  const dist = d3.scaleSqrt().domain([0, 90]).range([R * 0.5, R * 0.8]).clamp(true), size = d3.scaleSqrt().domain([0, d3.max(d.members, (p) => p.amount_12m) || 1]).range([13, 36]);
  [[dist(0), "today"], [dist(30), "30 days"], [dist(90), "90+ days"], [R, "before the last 12 months"]].forEach(([r, name]) => {
    g.append("circle").attr("r", r).attr("fill", "none").attr("stroke", "#334155").attr("stroke-dasharray", "3,5");
    label(g, 0, r - 4, name, { anchor: "middle", size: 9, fill: "#94a3b8" });
  });
  g.append("circle").attr("r", 25).attr("fill", "#38bdf8").attr("fill-opacity", 0.22).attr("stroke", "#38bdf8").attr("stroke-width", 2);
  label(g, 0, 5, "You", { anchor: "middle", size: 14, weight: 700, fill: "#e6edf7" });
  const step = (2 * Math.PI) / d.members.length;
  d.members.forEach((p, i) => {
    // The bottom stays free for the ring names.
    const a = Math.PI / 2 + step * (i + 0.5), earlier = p.months === 0, far = earlier ? R : dist(p.days_since), r = earlier ? 20 : size(p.amount_12m);
    const px = Math.cos(a) * far, py = Math.sin(a) * far;
    g.append("line").attr("x1", Math.cos(a) * 26).attr("y1", Math.sin(a) * 26).attr("x2", px).attr("y2", py).attr("stroke", p.color).attr("stroke-opacity", earlier ? 0.35 : 0.55)
      .attr("stroke-width", earlier ? 1.2 : 1 + (p.months / d.window) * 5).attr("stroke-dasharray", earlier ? "4,5" : null);
    const node = g.append("g").attr("transform", `translate(${px},${py})`)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(p.name)}</strong><br/>${fmtINR(p.amount_12m)} in the last 12 months, in ${p.months} of ${d.window} months<br/>Last recorded support: ${MONTH_LABEL(p.last_month)}<br/>All years: ${fmtINR(p.amount_all)}`)).on("mouseleave", hideTip);
    node.append("circle").attr("r", r).attr("fill", p.color).attr("fill-opacity", earlier ? 0.16 : 0.82).attr("stroke", earlier ? p.color : "none").attr("stroke-width", 2).attr("stroke-dasharray", earlier ? "5,4" : null);
    if (earlier) {
      label(node, 0, 4, MONTH_LABEL(p.last_month), { anchor: "middle", size: 10, weight: 700, fill: "#e2e8f0" });
    } else {
      d3.range(d.window).forEach((k) => node.append("path").attr("d", d3.arc()({ innerRadius: r + 3, outerRadius: r + 7, startAngle: (k / d.window) * 2 * Math.PI + 0.05, endAngle: ((k + 1) / d.window) * 2 * Math.PI - 0.05 })).attr("fill", k < p.months ? p.color : "#94a3b8").attr("fill-opacity", k < p.months ? 1 : 0.3));
      label(node, 0, 4, fmtCompact(p.amount_12m), { anchor: "middle", size: 10, weight: 700, fill: "#ffffff" });
    }
    const above = py < -Math.abs(px); // The name of somebody straight above must not cover "You".
    label(node, 0, above ? -r - (earlier ? 23 : 13) : r + 20, clip(p.name, 26), { anchor: "middle", size: 11, weight: 700, fill: "#e2e8f0" });
    if (earlier) label(node, 0, above ? -r - 10 : r + 33, `${fmtCompact(p.amount_all)} over all years`, { anchor: "middle", size: 10, fill: "#94a3b8" });
  });
}

function drawCareOutlook(d) {
  const c = vizCanvas("chart-care-outlook", chartH(390), { empty: d.available ? null : "Not enough family records for an outlook." });
  if (!c) return;
  const { svg, width, height } = c, m = { top: 44, right: 16, bottom: 36, left: 58 }, all = [...d.history.map((r) => r.ym), ...d.forecast.map((r) => r.ym)];
  const x = d3.scaleBand().domain(all).range([m.left, width - m.right]).padding(0.2), mid = (ym) => x(ym) + x.bandwidth() / 2;
  const y = d3.scaleLinear().domain([0, Math.max(d3.max(d.history, (r) => r.value), d3.max(d.forecast, (r) => r.high)) * 1.05]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(all.filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  svg.append("g").selectAll("rect").data(d.history).join("rect").attr("x", (r) => x(r.ym)).attr("width", x.bandwidth()).attr("y", (r) => y(r.value)).attr("height", (r) => y(0) - y(r.value)).attr("rx", 3).attr("fill", "#38bdf8").attr("fill-opacity", 0.75)
    .on("mousemove", (evt, r) => showTip(evt, `<strong>${MONTH_LABEL(r.ym)}</strong><br/>${fmtINR(r.value)}`)).on("mouseleave", hideTip);
  svg.append("path").datum(d.forecast).attr("fill", "#f472b6").attr("fill-opacity", 0.22).attr("d", d3.area().x((r) => mid(r.ym)).y0((r) => y(r.low)).y1((r) => y(r.high)));
  svg.append("path").datum(d.forecast).attr("fill", "none").attr("stroke", "#f472b6").attr("stroke-width", 2.6).attr("stroke-dasharray", "6,4").attr("d", d3.line().x((r) => mid(r.ym)).y((r) => y(r.mid)));
  wrapLegend(svg, [{ name: "Family support so far", color: "#38bdf8" }, { name: "Expected, with likely range", color: "#f472b6" }], m.left, 16, width - m.left);
}
