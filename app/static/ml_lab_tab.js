/* ML Lab: twenty methods of machine learning on this ledger. Above every chart stands what it means for the money (d.says). Solid fills only, so that Safari and every export look the same. */
const LAB_HINT = { yes: ECO.bad, no: ECO.spend }, LAB_LINES = ["#38bdf8", "#f59e0b", "#10b981", "#a78bfa", "#f472b6"];
const LAB_USE = { yes: "You can use this", no: "Only to look at", how: "How it works" };
let LAB = null; // The last answer of the server: every month explains itself in the same way in all charts.
const LAB_CHARTS = ["causes", "contest", "folds", "roc", "importance", "line", "logistic", "descent", "shrink", "balance", "neighbours", "tree", "forest", "boosting", "svm", "network", "lstm", "attention", "states", "pca", "policy"];
const labWhole = (v) => Math.round(v) - (Math.abs(v % 1) === 0.5 && Math.round(v) % 2 ? 1 : 0); // Halves go to the even number, as in the notes.
const labPct = (v) => `${labWhole(v)}%`;
const labLow = (s) => (s === "LSTM" ? "the LSTM" : s[0].toLowerCase() + s.slice(1));
const labOver = (v) => `${v > 0 ? "+" : ""}${labWhole(v)}%`;
/** A month in every tooltip: what it cost, how unusual that was, and why. */
const labTip = (ym, ...more) => {
  const m = LAB.months[ym], why = m.why.map((w) => `${escapeHtml(w.category)} (+${fmtCompact(w.extra)})`).join(", ");
  return [`<strong>${MONTH_LABEL(ym)}</strong>${m.costly ? " · costly month" : ""}`, `Cost ${fmtINR(m.cost)}, ${labOver(m.over_pct)} against usual`, why ? `Above average: ${why}` : "Nothing stood out", ...more].join("<br/>");
};
const labMonth = (ym) => () => openDrawer({ ym, flow: "expense" }, `Payments — ${MONTH_LABEL(ym)}`);

window.renderMlLabTab = async function renderMlLabTab() {
  const d = await apiGet("/api/ml-lab");
  LAB = d;
  document.querySelectorAll("#tab-mlab .lab-says").forEach((el) => {
    const say = d.available ? d.says[el.dataset.says] : null;
    el.hidden = !say;
    el.className = `lab-says ${say?.use || ""}`;
    el.innerHTML = say ? `<span>${LAB_USE[say.use]}</span>${escapeHtml(say.text)}` : "";
  });
  if (!d.available) {
    document.getElementById("lab-kpis").innerHTML = `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
    document.querySelector("#table-lab-map tbody").innerHTML = `<tr><td colspan="5" class="card-hint">${escapeHtml(d.reason)}</td></tr>`;
    LAB_CHARTS.forEach((id) => vizCanvas(`chart-lab-${id}`, 0, { empty: d.reason }));
    return;
  }
  labKpis(d);
  labMap(d.map);
  const draw = { causes: drawLabCauses, contest: drawLabContest, folds: drawLabFolds, roc: drawLabRoc, importance: drawLabImportance, line: drawLabLine, logistic: drawLabLogistic, descent: drawLabDescent, shrink: drawLabShrink, balance: drawLabBalance, neighbours: drawLabNeighbours, tree: drawLabTree, forest: drawLabForest,
    boosting: drawLabBoosting, svm: drawLabSvm, network: drawLabNetwork, lstm: drawLabLstm, attention: drawLabAttention, states: drawLabStates, pca: drawLabPca, policy: drawLabPolicy };
  LAB_CHARTS.forEach((id) => {
    const part = d[{ folds: "contest", roc: "contest" }[id] || id];
    if (part.available === false) vizCanvas(`chart-lab-${id}`, 0, { empty: part.reason || "There are not enough months for this." });
    else draw[id](part);
  });
};

function labKpis(d) {
  const card = (title, value, cls, sub) => `<div class="kpi"><div class="kpi-label">${title}</div><div class="kpi-value ${cls}">${value}</div><div class="kpi-sub">${sub}</div></div>`;
  const c = d.contest, s = d.states, l = d.line, p = d.policy, won = c.rows.filter((r) => r.passed).length;
  const parts = [
    card("Chance of a Costly Month Next", labPct(d.risk.probability_pct), "warn", d.risk.useful ? "From the tested model" : "Your plain share of costly months"),
    card("Methods That Beat Chance", `${won} of 9`, won ? "pos" : "neg", `Tested on ${c.tested} unseen months`),
    ...(d.causes.available ? [card("A Costly Month Adds", fmtINR(d.causes.extra), "neg", `Costly means above ${fmtCompact(d.risk.threshold)}`)] : []),
  ];
  if (l.available) parts.push(card("Monthly Cost, Change per Year", `${l.per_year > 0 ? "+" : ""}${fmtINR(l.per_year)}`, !l.clear ? "info" : l.per_year > 0 ? "neg" : "pos", l.clear ? `Give or take ${fmtCompact(l.error)}` : "No clear direction"));
  parts.push(card("Phase", !s.clear ? "None" : s.now === "calm" ? "Calm" : "Costly", !s.clear ? "info" : s.now === "calm" ? "pos" : "neg", s.clear ? `For ${s.streak} month${s.streak > 1 ? "s" : ""}` : "Months go up and down one by one"));
  if (p.available) parts.push(card("Wants to Pause Now", labPct(p.pause_now_pct), p.pause_now_pct ? "warn" : "pos", `With ${p.now < 0 ? "a debt" : "a reserve"} of ${Math.abs(p.now)} months of needs`));
  document.getElementById("lab-kpis").innerHTML = parts.join("");
}

function labMap(rows) {
  const body = document.querySelector("#table-lab-map tbody"), good = ["Clear", "Beats chance"], bad = ["Not clear", "Not better than chance", "Not enough data"];
  body.innerHTML = rows.map((r) => `<tr data-open="${r.open}" style="cursor:pointer"><td class="num">${r.no}</td><td><strong>${escapeHtml(r.method)}</strong></td><td>${escapeHtml(r.what)}</td><td>${escapeHtml(r.answer)}</td><td><span class="lab-verdict ${good.includes(r.verdict) ? "yes" : bad.includes(r.verdict) ? "no" : ""}">${escapeHtml(r.verdict)}</span></td></tr>`).join("");
  body.onclick = (e) => {
    const open = e.target.closest("tr")?.dataset.open;
    if (!open) return;
    const panel = document.getElementById(open);
    if (panel) panel.closest(".card").scrollIntoView({ behavior: "smooth", block: "center" });
    else openTab(open);
  };
}

/* ---------- what makes a month costly ---------- */
function drawLabCauses(d) {
  const { svg, width, height } = vizCanvas("chart-lab-causes", chartH(400)), rows = [...d.rows, ...(d.rest > 0.02 * d.extra ? [{ category: "Everything else", extra: d.rest, rest: true }] : [])], m = { left: 158, right: 118, top: 32, bottom: 12 };
  const x = d3.scaleLinear().domain([0, d3.max(rows, (r) => r.extra)]).range([m.left, width - m.right]), y = d3.scaleBand().domain(rows.map((r) => r.category)).range([m.top, height - m.bottom]).padding(0.34);
  wrapLegend(svg, [{ name: "Single large purchases", color: ECO.trend }, { name: "Everyday spending above average", color: ECO.spend }], 6, 13, width - 12);
  rows.forEach((r) => {
    const g = svg.append("g"), mid = y(r.category) + y.bandwidth() / 2, single = r.rest ? 0 : (x(r.extra) - m.left) * r.single_pct / 100;
    label(g, m.left - 10, mid + 4, clip(r.category, 24), { size: 11.5, anchor: "end" });
    g.append("rect").attr("x", m.left).attr("width", Math.max(2, x(r.extra) - m.left)).attr("y", y(r.category)).attr("height", y.bandwidth()).attr("rx", 3).attr("fill", r.rest ? ECO.calm : ECO.spend).attr("fill-opacity", 0.85);
    if (single > 0) g.append("rect").attr("x", m.left).attr("width", single).attr("y", y(r.category)).attr("height", y.bandwidth()).attr("rx", 3).attr("fill", ECO.trend);
    label(g, x(r.extra) + 8, mid + (r.rest ? 4 : -1), `+${fmtCompact(r.extra)}`, { size: 12, weight: 700 });
    if (r.rest) return;
    label(g, x(r.extra) + 8, mid + 12, `in ${r.months} of ${d.costly}`, { size: 10, fill: ECO.soft });
    clickable(g, () => openDrawer({ category: r.category, flow: "expense", ...ALL_TIME }, `Payments — ${r.category}`), () => `<strong>${escapeHtml(r.category)}</strong><br/>${fmtINR(r.extra)} above its average in a costly month<br/>One of the two main reasons in ${r.months} of ${d.costly} costly months<br/>${r.single_pct}% of it in single large purchases`);
  });
}

/* ---------- the contest ---------- */
function drawLabContest(d) {
  const { svg, width, height } = vizCanvas("chart-lab-contest", chartH(370)), m = { left: 168, right: 52, top: 34, bottom: 34 };
  const top = Math.max(0.8, d.limit, d.rows[0].auc) + 0.03, x = d3.scaleLinear().domain([Math.min(0.35, d3.min(d.rows, (r) => r.auc)) - 0.03, top]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(d.rows.map((r) => r.name)).range([m.top, height - m.bottom]).padding(0.32);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat((v) => Math.round(v * 100))));
  svg.append("rect").attr("x", x.range()[0]).attr("width", x(d.limit) - x.range()[0]).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", ECO.calm).attr("fill-opacity", 0.12);
  [[0.5, "Coin toss", ECO.soft], [d.limit, "Best luck of nine", ECO.trend]].forEach(([v, text, color]) => {
    svg.append("line").attr("x1", x(v)).attr("x2", x(v)).attr("y1", m.top - 4).attr("y2", height - m.bottom).attr("stroke", color).attr("stroke-dasharray", "5,4").attr("stroke-width", 1.6);
    label(svg, x(v), m.top - 9, text, { size: 11, anchor: "middle", fill: color, weight: 700 });
  });
  label(svg, width - m.right, height - 5, "Pairs of months ranked in the right order, out of 100 →", { size: 10.5, anchor: "end", fill: ECO.soft });
  d.rows.forEach((r) => {
    const mid = y(r.name) + y.bandwidth() / 2, color = r.passed ? ECO.good : ECO.spend, g = svg.append("g");
    label(g, m.left - 10, mid + 4, r.name, { size: 11.5, anchor: "end" });
    g.append("line").attr("x1", x(0.5)).attr("x2", x(r.auc)).attr("y1", mid).attr("y2", mid).attr("stroke", color).attr("stroke-width", 5).attr("stroke-opacity", 0.55);
    g.append("circle").attr("cx", x(r.auc)).attr("cy", mid).attr("r", 7).attr("fill", color);
    label(g, x(r.auc) + (r.auc < 0.5 ? -13 : 13), mid + 4, Math.round(r.auc * 100), { size: 12, weight: 700, anchor: r.auc < 0.5 ? "end" : "start" });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", y(r.name)).attr("height", y.bandwidth()).attr("fill", "transparent")
      .on("mousemove", (evt) => showTip(evt, `<strong>${r.name}</strong><br/>${r.passed ? "Beats chance" : "Not better than chance"}<br/>Error ${Math.abs(r.skill_pct).toFixed(1)}% ${r.skill_pct > 0 ? "smaller" : "larger"} than the plain share<br/>Next month: ${labPct(r.next_pct)}`)).on("mouseleave", hideTip);
  });
}

function drawLabFolds(d) {
  const { svg, width, height } = vizCanvas("chart-lab-folds", chartH(60 + d.folds.length * 30), { minWidth: 640 }), m = { left: 12, right: 12, top: 34, bottom: 24 };
  const last = d.folds[d.folds.length - 1], total = last.known + last.months.length, x = d3.scaleLinear().domain([0, total]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(d3.range(d.folds.length)).range([m.top, height - m.bottom]).padding(0.28), unit = x(1) - x(0), h = y.bandwidth();
  wrapLegend(svg, [{ name: "Months it learned from", color: ECO.calm }, { name: "Tested months: darker means a higher chance", color: ECO.trend }, { name: "Ring: really costly", color: ECO.bad }], m.left, 13, width - 30);
  d.folds.forEach((f, i) => {
    svg.append("rect").attr("x", x(0)).attr("width", x(f.known) - x(0) - 3).attr("y", y(i)).attr("height", h).attr("rx", 3).attr("fill", ECO.calm).attr("fill-opacity", 0.45);
    label(svg, x(0) + 8, y(i) + h / 2 + 4, `Learned from ${f.known} months, to ${MONTH_LABEL(f.to)}`, { size: 10.5 });
    f.months.forEach((p, k) => {
      const g = svg.append("g");
      g.append("rect").attr("x", x(f.known + k) + 0.5).attr("width", Math.max(1, unit - 1.5)).attr("y", y(i)).attr("height", h).attr("rx", 2).attr("fill", ECO.trend).attr("fill-opacity", 0.12 + 0.88 * Math.min(1, p.chance / 0.7));
      if (p.costly) g.append("circle").attr("cx", x(f.known + k) + unit / 2).attr("cy", y(i) + h / 2).attr("r", Math.min(unit / 2 - 0.5, h / 2 - 2, 6)).attr("fill", "none").attr("stroke", ECO.bad).attr("stroke-width", 2.2);
      clickable(g, labMonth(p.ym), () => labTip(p.ym, `Predicted chance ${labPct(p.chance * 100)}`));
    });
  });
  label(svg, width - m.right, height - 6, `Predictions of ${labLow(d.best)}, ${d.passed ? "the best method that passed the test" : "the best of the nine"}`, { size: 10.5, anchor: "end", fill: ECO.soft });
}

function drawLabRoc(d) {
  const { svg, width, height } = vizCanvas("chart-lab-roc", chartH(370)), side = Math.min(width * 0.58, height - 62), left = 48, top = 14;
  const x = d3.scaleLinear().range([left, left + side]), y = d3.scaleLinear().range([top + side, top]), path = d3.line().x((p) => x(p[0])).y((p) => y(p[1]));
  axisText(svg.append("g").attr("transform", `translate(0,${y(0)})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => labPct(v * 100))));
  axisText(svg.append("g").attr("transform", `translate(${left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => labPct(v * 100))));
  label(svg, left + side, y(0) + 34, "False alarms in normal months →", { size: 10.5, anchor: "end", fill: ECO.soft });
  svg.append("text").attr("transform", `translate(12,${top + 4}) rotate(-90)`).attr("text-anchor", "end").attr("fill", ECO.soft).style("font-size", "10.5px").text("Costly months caught →");
  svg.append("path").attr("d", `${path(d.rows[0].roc)}L${x(1)},${y(0)}L${x(0)},${y(0)}Z`).attr("fill", LAB_LINES[0]).attr("fill-opacity", 0.12);
  svg.append("line").attr("x1", x(0)).attr("y1", y(0)).attr("x2", x(1)).attr("y2", y(1)).attr("stroke", ECO.soft).attr("stroke-dasharray", "5,4");
  d.rows.slice().reverse().forEach((r) => {
    const rank = d.rows.indexOf(r), top3 = rank < 3;
    svg.append("path").attr("d", path(r.roc)).attr("fill", "none").attr("stroke", top3 ? LAB_LINES[rank] : ECO.calm).attr("stroke-width", rank === 0 ? 3 : top3 ? 2 : 1).attr("stroke-opacity", top3 ? 1 : 0.55);
  });
  const lx = left + side + 22;
  label(svg, lx, top + 12, "Area under the curve", { size: 11, weight: 700 });
  d.rows.forEach((r, i) => {
    svg.append("line").attr("x1", lx).attr("x2", lx + 16).attr("y1", top + 33 + i * 20).attr("y2", top + 33 + i * 20).attr("stroke", i < 3 ? LAB_LINES[i] : ECO.calm).attr("stroke-width", i < 3 ? 3 : 1.5);
    label(svg, lx + 22, top + 37 + i * 20, clip(`${Math.round(r.auc * 100)}%  ${r.name}`, Math.max(12, Math.floor((width - lx - 24) / 5.9))), { size: 11 });
  });
  label(svg, lx, top + 46 + d.rows.length * 20, "Dashed: guessing, 50%", { size: 10.5, fill: ECO.soft });
}

function drawLabImportance(d) {
  const { svg, width, height } = vizCanvas("chart-lab-importance", chartH(330)), m = { left: 142, right: 30, top: 26, bottom: 38 };
  const span = Math.max(0.05, d3.max(d.rows, (r) => Math.max(Math.abs(r.low), Math.abs(r.high)))) * 108, x = d3.scaleLinear().domain([-span, span]).range([m.left, width - m.right]);
  const y = d3.scaleBand().domain(d.rows.map((r) => r.fact)).range([m.top, height - m.bottom]).padding(0.62);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6)));
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top - 6).attr("y2", height - m.bottom).attr("stroke", ECO.soft);
  label(svg, x(0) - 8, 13, "← does not help", { size: 10.5, anchor: "end", fill: ECO.soft });
  label(svg, x(0) + 8, 13, "helps to predict →", { size: 10.5, fill: ECO.soft });
  label(svg, width - m.right, height - 5, "Right answers lost, out of 100, without this fact", { size: 10.5, anchor: "end", fill: ECO.soft });
  d.rows.forEach((r) => {
    const mid = y(r.fact) + y.bandwidth() / 2, color = r.helps ? ECO.good : ECO.calm;
    label(svg, m.left - 10, mid + 4, r.fact, { size: 11.5, anchor: "end", weight: 700 });
    svg.append("rect").attr("x", Math.min(x(0), x(r.drop * 100))).attr("width", Math.abs(x(r.drop * 100) - x(0))).attr("y", y(r.fact)).attr("height", y.bandwidth()).attr("rx", 3).attr("fill", color).attr("fill-opacity", 0.55);
    svg.append("line").attr("x1", x(r.low * 100)).attr("x2", x(r.high * 100)).attr("y1", mid).attr("y2", mid).attr("stroke", ECO.ink).attr("stroke-width", 2);
    [r.low, r.high].forEach((v) => svg.append("line").attr("x1", x(v * 100)).attr("x2", x(v * 100)).attr("y1", mid - 5).attr("y2", mid + 5).attr("stroke", ECO.ink).attr("stroke-width", 2));
    label(svg, (m.left + width - m.right) / 2, y(r.fact) + y.bandwidth() + 17, r.plain, { size: 10.5, anchor: "middle", fill: ECO.soft });
  });
}

/* ---------- how learning works ---------- */
function drawLabLine(d) {
  const { svg, width, height } = vizCanvas("chart-lab-line", chartH(340), { minWidth: 640 }), m = { left: 62, right: 84, top: 44, bottom: 30 }, n = d.points.length, step = d.per_year / 12;
  const ahead = d3.range(0, 13).map((k) => ({ i: n - 1 + k, fit: d.now + step * k })), high = d3.quantile(d.points.map((p) => p.value).sort(d3.ascending), 0.95) * 1.25;
  const x = d3.scaleLinear().domain([0, n + 11]).range([m.left + 8, width - m.right]), y = d3.scaleLinear().domain([0, Math.max(ahead[12].fit * 1.05, Math.min(high, d3.max(d.points, (p) => p.value) * 1.06))]).nice().range([height - m.bottom, m.top]).clamp(true), wide = x(1) - x(0);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(d3.range(0, n, 5)).tickFormat((i) => MONTH_LABEL(d.points[i].ym))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  wrapLegend(svg, [{ name: "Real month", color: ECO.spend }, { name: "Costly month", color: ECO.bad }, { name: `Line: ${d.per_year > 0 ? "+" : ""}${fmtCompact(d.per_year)} a year`, color: ECO.trend }], m.left + 6, 13, width - 90);
  svg.append("rect").attr("x", x(n - 0.5)).attr("width", x(n + 11) - x(n - 0.5)).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", ECO.calm).attr("fill-opacity", 0.1);
  label(svg, (x(n - 0.5) + x(n + 11)) / 2, height - m.bottom - 8, "Next 12 months", { size: 10.5, anchor: "middle", fill: ECO.soft });
  const named = [...d.points].sort((a, b) => (b.value - b.fit) - (a.value - a.fit)).slice(0, 3).map((p) => p.ym); // The furthest months say what pulled them up.
  let last = -Infinity, level = 0;
  d.points.forEach((p, i) => {
    const g = svg.append("g"), costly = LAB.months[p.ym].costly, top = p.value > y.domain()[1];
    g.append("line").attr("x1", x(i)).attr("x2", x(i)).attr("y1", y(p.value)).attr("y2", y(p.fit)).attr("stroke", costly ? ECO.bad : ECO.calm).attr("stroke-width", 1.6).attr("stroke-opacity", 0.75);
    g.append("circle").attr("cx", x(i)).attr("cy", y(p.value)).attr("r", 4.5).attr("fill", costly ? ECO.bad : ECO.spend);
    if (named.includes(p.ym)) {
      level = x(i) - last < 150 ? level + 1 : 0;
      last = x(i);
      label(g, x(i), Math.max(m.top - 6, y(p.value) - 10) + level * 13, `${top ? "▲ " : ""}${p.why ? clip(p.why, 18) : MONTH_LABEL(p.ym)} ${fmtCompact(p.value)}`, { size: 10.5, anchor: i > n - 5 ? "end" : i < 4 ? "start" : "middle", weight: 700 });
    }
    g.append("rect").attr("x", x(i) - wide / 2).attr("width", wide).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "transparent");
    clickable(g, labMonth(p.ym), () => labTip(p.ym, `On the line: ${fmtINR(p.fit)}`));
  });
  const line = d3.line().x((p) => x(p.i)).y((p) => y(p.fit));
  svg.append("path").datum(d.points.map((p, i) => ({ i, fit: p.fit }))).attr("fill", "none").attr("stroke", ECO.trend).attr("stroke-width", 3).style("pointer-events", "none").attr("d", line);
  svg.append("path").datum(ahead).attr("fill", "none").attr("stroke", ECO.trend).attr("stroke-width", 2.4).attr("stroke-dasharray", "6,5").attr("d", line);
  svg.append("circle").attr("cx", x(n + 11)).attr("cy", y(ahead[12].fit)).attr("r", 6).attr("fill", ECO.trend);
  label(svg, x(n + 11) + 10, y(ahead[12].fit) + 4, fmtCompact(ahead[12].fit), { size: 13, weight: 700 });
  label(svg, x(n + 11) + 10, y(ahead[12].fit) + 18, "in a year", { size: 10, fill: ECO.soft });
}

function drawLabLogistic(d) {
  const { svg, width, height } = vizCanvas("chart-lab-logistic", chartH(330)), m = { left: 46, right: 18, top: 34, bottom: 40 };
  const reach = Math.max(3, d3.max(d.points, (p) => Math.abs(p.z)) * 1.08), x = d3.scaleLinear().domain([-reach, reach]).range([m.left, width - m.right]), y = d3.scaleLinear().domain([-0.06, 1.06]).range([height - m.bottom, m.top]);
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", height - m.bottom).attr("y2", height - m.bottom).attr("stroke", ECO.calm);
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).tickValues([0, 0.25, 0.5, 0.75, 1]).tickFormat((v) => labPct(v * 100))));
  wrapLegend(svg, [{ name: "Costly month", color: LAB_HINT.yes }, { name: "Normal month", color: LAB_HINT.no }, { name: "Chance", color: ECO.good }, { name: "Next month", color: ECO.trend }, { name: "What really happened", color: ECO.violet }], m.left, 13, width - 60);
  svg.append("path").datum(d3.range(-reach, reach + 0.01, reach / 60)).attr("fill", "none").attr("stroke", ECO.good).attr("stroke-width", 3).attr("d", d3.line().x((v) => x(v)).y((v) => y(1 / (1 + Math.exp(-v)))));
  d.points.forEach((p) => clickable(svg.append("circle").attr("cx", x(p.z)).attr("cy", y(p.costly)).attr("r", 4.5).attr("fill", p.costly ? LAB_HINT.yes : LAB_HINT.no).attr("fill-opacity", 0.5), labMonth(p.ym), () => labTip(p.ym, `Chance ${labPct(p.p * 100)}`)));
  // Months sorted into fifths by their chance. If the model knew something, these squares would climb along the curve.
  d.fifths.forEach((f, i) => {
    const share = f.costly / f.n, near = Math.abs(x(f.z) - x(d.next.z)) < 34 && share > d.next.p;
    if (i) svg.append("line").attr("x1", x(d.fifths[i - 1].z)).attr("y1", y(d.fifths[i - 1].costly / d.fifths[i - 1].n)).attr("x2", x(f.z)).attr("y2", y(share)).attr("stroke", ECO.violet).attr("stroke-width", 1.6).attr("stroke-dasharray", "4,3");
    svg.append("rect").attr("x", x(f.z) - 6).attr("y", y(share) - 6).attr("width", 12).attr("height", 12).attr("rx", 2).attr("fill", ECO.violet).on("mousemove", (evt) => showTip(evt, `<strong>${["Lowest", "Second", "Middle", "Fourth", "Highest"][i]} fifth of the chances</strong><br/>${f.costly} of ${f.n} months were really costly`)).on("mouseleave", hideTip);
    label(svg, x(f.z), y(share) + (near ? -11 : 20), labPct(share * 100), { size: 10.5, weight: 700, anchor: "middle" });
  });
  svg.append("line").attr("x1", x(d.next.z)).attr("x2", x(d.next.z)).attr("y1", y(0)).attr("y2", y(d.next.p)).attr("stroke", ECO.trend).attr("stroke-dasharray", "4,3").attr("stroke-width", 1.6);
  svg.append("circle").attr("cx", x(d.next.z)).attr("cy", y(d.next.p)).attr("r", 8).attr("fill", ECO.trend);
  label(svg, x(d.next.z) - 13, y(d.next.p) - 8, `Next month ${labPct(d.next.p * 100)}`, { size: 12, weight: 700, anchor: x(d.next.z) > 170 ? "end" : "start" });
  label(svg, m.left, height - 14, "← few signs of a costly month", { size: 10.5, fill: ECO.soft });
  label(svg, width - m.right, height - 14, "many signs of a costly month →", { size: 10.5, anchor: "end", fill: ECO.soft });
}

function drawLabDescent(d) {
  const { svg, width, height } = vizCanvas("chart-lab-descent", chartH(330)), m = { left: 56, right: 18, top: 20, bottom: 40 };
  const x = d3.scaleLinear().domain(d3.extent(d.curve, (p) => p.weight)).range([m.left, width - m.right]), y = d3.scaleLinear().domain(d3.extent(d.curve, (p) => p.loss)).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5)));
  const line = d3.line().x((p) => x(p.weight)).y((p) => y(p.loss));
  svg.append("path").datum(d.curve).attr("fill", "none").attr("stroke", ECO.violet).attr("stroke-width", 3).attr("d", line.curve(d3.curveMonotoneX));
  svg.append("path").datum(d.path).attr("fill", "none").attr("stroke", ECO.trend).attr("stroke-width", 2).attr("d", d3.line().x((p) => x(p.weight)).y((p) => y(p.loss)));
  d.path.forEach((p, i) => svg.append("circle").attr("cx", x(p.weight)).attr("cy", y(p.loss)).attr("r", i === d.path.length - 1 ? 8 : 4.5).attr("fill", i === d.path.length - 1 ? ECO.good : ECO.trend)
    .on("mousemove", (evt) => showTip(evt, `<strong>${i ? `After step ${i}` : "Start"}</strong><br/>Weight ${p.weight.toFixed(2)}<br/>Error ${p.loss.toFixed(4)}`)).on("mouseleave", hideTip));
  label(svg, x(d.path[0].weight) + 12, y(d.path[0].loss) + 4, "Start", { size: 12, weight: 700 });
  const end = d.path[d.path.length - 1];
  label(svg, x(end.weight), y(end.loss) - 16, "Lowest error", { size: 12, weight: 700, anchor: "middle" });
  label(svg, width - m.right, height - 6, `Weight of "${labLow(d.name)}" →`, { size: 10.5, anchor: "end", fill: ECO.soft });
  svg.append("text").attr("transform", `translate(12,${m.top}) rotate(-90)`).attr("text-anchor", "end").attr("fill", ECO.soft).style("font-size", "10.5px").text("Error →");
}

function drawLabShrink(d) {
  const { svg, width, height } = vizCanvas("chart-lab-shrink", chartH(330)), m = { left: 46, right: 18, top: 48, bottom: 40 };
  const x = d3.scalePoint().domain(d.steps.map((s) => s.lam)).range([m.left + 14, width - m.right - 14]), all = d.steps.flatMap((s) => s.weights), y = d3.scaleLinear().domain(d3.extent([...all, 0])).nice().range([height - m.bottom, m.top]);
  wrapLegend(svg, d.names.map((name, i) => ({ name, color: LAB_LINES[i] })), m.left, 13, width - 60);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5)));
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", ECO.soft);
  svg.append("line").attr("x1", x(d.best)).attr("x2", x(d.best)).attr("y1", m.top).attr("y2", height - m.bottom).attr("stroke", ECO.good).attr("stroke-width", 2).attr("stroke-dasharray", "5,4");
  label(svg, x(d.best), m.top - 5, "Best on unseen months", { size: 11, weight: 700, fill: ECO.good, anchor: x(d.best) > width * 0.65 ? "end" : x(d.best) < width * 0.35 ? "start" : "middle" });
  d.names.forEach((_, i) => {
    svg.append("path").datum(d.steps).attr("fill", "none").attr("stroke", LAB_LINES[i]).attr("stroke-width", 2.4).attr("d", d3.line().x((s) => x(s.lam)).y((s) => y(s.weights[i])).curve(d3.curveMonotoneX));
    d.steps.forEach((s) => svg.append("circle").attr("cx", x(s.lam)).attr("cy", y(s.weights[i])).attr("r", 3.6).attr("fill", LAB_LINES[i]));
  });
  label(svg, width - m.right, height - 6, "Strength of the brake →", { size: 10.5, anchor: "end", fill: ECO.soft });
}

function drawLabBalance(d) {
  const { svg, width, height } = vizCanvas("chart-lab-balance", chartH(330)), m = { left: 52, right: 104, top: 20, bottom: 40 };
  const x = d3.scalePoint().domain(d.rows.map((r) => r.depth)).range([m.left + 10, width - m.right]), y = d3.scaleLinear().domain(d3.extent(d.rows.flatMap((r) => [r.known, r.new]))).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5)));
  [["known", ECO.spend, "Known months"], ["new", ECO.trend, "Unseen months"]].forEach(([key, color, name]) => {
    svg.append("path").datum(d.rows).attr("fill", "none").attr("stroke", color).attr("stroke-width", 3).attr("d", d3.line().x((r) => x(r.depth)).y((r) => y(r[key])).curve(d3.curveMonotoneX));
    d.rows.forEach((r) => svg.append("circle").attr("cx", x(r.depth)).attr("cy", y(r[key])).attr("r", 4).attr("fill", color));
    label(svg, width - m.right + 9, y(d.rows[d.rows.length - 1][key]) + 4, name, { size: 11, weight: 700, fill: color });
  });
  const best = d.rows.find((r) => r.depth === d.best);
  svg.append("circle").attr("cx", x(best.depth)).attr("cy", y(best.new)).attr("r", 9).attr("fill", "none").attr("stroke", ECO.good).attr("stroke-width", 3);
  label(svg, x(best.depth) + 14, y(best.new) + (d.best === 0 ? 18 : -10), "Best", { size: 12, weight: 700, fill: ECO.good });
  label(svg, width - m.right, height - 6, "Questions in a row →", { size: 10.5, anchor: "end", fill: ECO.soft });
  svg.append("text").attr("transform", `translate(12,${m.top}) rotate(-90)`).attr("text-anchor", "end").attr("fill", ECO.soft).style("font-size", "10.5px").text("Error →");
}

/* ---------- nine answers to one question ---------- */
function drawLabNeighbours(d) {
  const { svg, width, height } = vizCanvas("chart-lab-neighbours", chartH(390)), list = 196, R = Math.min((width - list) / 2 - 34, height / 2 - 34), cx = R + 34, cy = height / 2 + 12;
  const r = d3.scaleSqrt().domain([0, d3.quantile(d.rows.map((p) => p.far).sort(d3.ascending), 0.97)]).range([14, R]).clamp(true), at = (p) => { const a = (Number(p.ym.slice(5)) - 1) * Math.PI / 6 - Math.PI / 2 + (Number(p.ym.slice(2, 4)) % 5 - 2) * 0.075; return [cx + Math.cos(a) * r(p.far), cy + Math.sin(a) * r(p.far)]; };
  wrapLegend(svg, [{ name: "Costly month", color: LAB_HINT.yes }, { name: "Normal month", color: LAB_HINT.no }, { name: "Linked: most like the coming one", color: ECO.trend }], 6, 13, width - 12);
  [0.4, 0.7, 1].forEach((f) => svg.append("circle").attr("cx", cx).attr("cy", cy).attr("r", R * f).attr("fill", "none").attr("stroke", ECO.calm).attr("stroke-opacity", 0.35));
  d3.range(12).forEach((i) => { const a = i * Math.PI / 6 - Math.PI / 2; label(svg, cx + Math.cos(a) * (R + 16), cy + Math.sin(a) * (R + 14) + 4, MONTH_NAMES[i + 1], { size: 10, anchor: "middle", fill: ECO.soft }); });
  const near = d.rows.filter((p) => p.near).sort((a, b) => a.far - b.far), dot = (g, x, y, p, size, on = 1) => g.append("circle").attr("cx", x).attr("cy", y).attr("r", size).attr("fill", p.costly ? LAB_HINT.yes : LAB_HINT.no).attr("fill-opacity", on);
  near.forEach((p) => { const [x, y] = at(p); svg.append("line").attr("x1", cx).attr("y1", cy).attr("x2", x).attr("y2", y).attr("stroke", ECO.trend).attr("stroke-width", 1.8); });
  d.rows.slice().sort((a, b) => a.near - b.near).forEach((p) => clickable(dot(svg, ...at(p), p, p.near ? 6.5 : 3.6, p.near ? 1 : 0.4), labMonth(p.ym), () => labTip(p.ym, p.near ? "One of the most similar months" : "Less similar")));
  svg.append("circle").attr("cx", cx).attr("cy", cy).attr("r", 11).attr("fill", ECO.trend);
  label(svg, cx, cy + 25, "Next month", { size: 11, weight: 700, anchor: "middle" });
  const lx = width - list + 34, row = Math.min(23, (height - 92) / near.length), top = Math.max(62, cy - row * near.length / 2);
  label(svg, lx - 8, top - 22, "They would cost today", { size: 11.5, weight: 700 });
  near.forEach((p, i) => {
    const g = svg.append("g"), y = top + i * row;
    dot(g, lx - 3, y, p, 4.5);
    label(g, lx + 8, y + 4, MONTH_LABEL(p.ym), { size: 11 });
    label(g, width - 12, y + 4, fmtCompact(p.today), { size: 11.5, weight: 700, anchor: "end" });
    clickable(g, labMonth(p.ym), () => labTip(p.ym));
  });
  label(svg, lx - 8, top + near.length * row + 6, `Usual now: ${fmtCompact(LAB.usual)}`, { size: 11, fill: ECO.soft });
}

function drawLabTree(d) {
  const { svg, width, height } = vizCanvas("chart-lab-tree", chartH(400), { minWidth: 860 }), root = d3.hierarchy(d.root, (n) => (n.ask ? [n.yes, n.no] : null));
  d3.tree().size([width - 40, height - 128]).separation(() => 1)(root);
  const X = (n) => n.x + 20, Y = (n) => n.y + 44, leaves = root.leaves().length, wide = Math.min(178, (width - 40) / Math.max(2, leaves) * 1.5);
  wrapLegend(svg, [{ name: "Way of the coming month", color: ECO.trend }, { name: "Group with more costly months than usual", color: LAB_HINT.yes }, { name: "Group with fewer", color: LAB_HINT.no }], 10, 13, width - 20);
  root.links().forEach((l) => {
    const on = l.target.data.on;
    svg.append("line").attr("x1", X(l.source)).attr("y1", Y(l.source)).attr("x2", X(l.target)).attr("y2", Y(l.target)).attr("stroke", on ? ECO.trend : ECO.calm).attr("stroke-width", on ? 4 : 1.6);
    label(svg, X(l.source) * 0.42 + X(l.target) * 0.58 + (X(l.target) < X(l.source) ? -7 : 7), Y(l.source) * 0.42 + Y(l.target) * 0.58, l.target === l.source.children[0] ? "yes" : "no", { size: 11, weight: 700, fill: on ? ECO.trend : ECO.soft, anchor: X(l.target) < X(l.source) ? "end" : "start" });
  });
  root.descendants().forEach((n) => {
    const g = svg.append("g").attr("transform", `translate(${X(n)},${Y(n)})`), color = n.data.chance_pct > d.base_pct ? LAB_HINT.yes : LAB_HINT.no;
    if (n.data.ask) {
      const words = n.data.ask.split(" "), lines = [""];
      words.forEach((w) => { if ((lines[lines.length - 1] + w).length > wide / 6.1) lines.push(""); lines[lines.length - 1] += `${w} `; });
      g.append("rect").attr("x", -wide / 2).attr("width", wide).attr("y", -17).attr("height", lines.length * 14 + 10).attr("rx", 8).attr("fill", "#1e293b").attr("stroke", n.data.on ? ECO.trend : ECO.calm).attr("stroke-width", n.data.on ? 2.6 : 1);
      lines.forEach((t, i) => label(g, 0, -1 + i * 14, t.trim(), { size: 11, anchor: "middle" }));
    } else {
      g.append("circle").attr("r", 21).attr("fill", color).attr("fill-opacity", n.data.on ? 0.9 : 0.4).attr("stroke", n.data.on ? ECO.trend : "none").attr("stroke-width", 3.5);
      label(g, 0, 4.5, labPct(n.data.chance_pct), { size: 12, weight: 700, anchor: "middle", fill: n.data.on ? "#ffffff" : "#e2e8f0" });
      label(g, 0, 36, `about ${fmtCompact(n.data.today)}`, { size: 11, weight: 700, anchor: "middle" });
      label(g, 0, 50, `${n.data.costly} of ${n.data.n} costly`, { size: 10, anchor: "middle", fill: ECO.soft });
    }
  });
}

function drawLabForest(d) {
  const { svg, width, height } = vizCanvas("chart-lab-forest", chartH(330)), cols = 12, rows = Math.ceil(d.votes.length / cols), top = 34, w = width / cols, h = (height - top - 30) / rows;
  wrapLegend(svg, [{ name: "Sees a higher risk than usual", color: LAB_HINT.yes }, { name: "Sees a lower one", color: LAB_HINT.no }], 6, 13, width - 12);
  d.votes.forEach((v, i) => {
    const color = v > d.base_pct ? LAB_HINT.yes : LAB_HINT.no, g = svg.append("g").attr("transform", `translate(${(i % cols + 0.5) * w},${top + Math.floor(i / cols) * h})`), s = Math.min(w * 0.3, h * 0.26);
    [[0, 5, -s, s + 5], [0, 5, s, s + 5], [-s, s + 5, -s * 1.5, 2 * s + 5], [-s, s + 5, -s * 0.5, 2 * s + 5], [s, s + 5, s * 0.5, 2 * s + 5], [s, s + 5, s * 1.5, 2 * s + 5]].forEach(([a, b, c, e]) => g.append("line").attr("x1", a).attr("y1", b).attr("x2", c).attr("y2", e).attr("stroke", color).attr("stroke-width", 1.4).attr("stroke-opacity", 0.7));
    [[0, 5], [-s, s + 5], [s, s + 5], [-s * 1.5, 2 * s + 5], [-s * 0.5, 2 * s + 5], [s * 0.5, 2 * s + 5], [s * 1.5, 2 * s + 5]].forEach(([a, b], k) => g.append("circle").attr("cx", a).attr("cy", b).attr("r", k ? 2.6 : 3.6).attr("fill", color));
    label(g, 0, 2 * s + 18, labPct(v), { size: 9.5, anchor: "middle", fill: ECO.soft });
  });
  label(svg, width / 2, height - 7, `Average of all ${d.votes.length} trees: ${labPct(d.average_pct)} · of all your months: ${labPct(d.base_pct)}`, { size: 12.5, weight: 700, anchor: "middle" });
}

function drawLabBoosting(d) {
  const { svg, width, height } = vizCanvas("chart-lab-boosting", chartH(330)), m = { left: 46, right: 56, top: 34, bottom: 40 }, facts = [...new Set(d.rounds.map((r) => r.fact))], all = [d.start_pct, ...d.rounds.map((r) => r.chance_pct)];
  const pad = Math.max(3, (d3.max(all) - d3.min(all)) * 0.15), x = d3.scaleLinear().domain([0, d.rounds.length || 1]).range([m.left, width - m.right]), y = d3.scaleLinear().domain([Math.max(0, d3.min(all) - pad), Math.min(100, d3.max(all) + pad)]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => `${v}%`)));
  wrapLegend(svg, facts.map((name, i) => ({ name, color: LAB_LINES[i] })), m.left, 13, width - 60);
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(d.start_pct)).attr("y2", y(d.start_pct)).attr("stroke", ECO.soft).attr("stroke-dasharray", "5,4");
  d.rounds.forEach((r, i) => {
    const color = LAB_LINES[facts.indexOf(r.fact)], g = svg.append("g");
    g.append("path").attr("d", `M${x(i)},${y(all[i])}V${y(r.chance_pct)}H${x(i + 1)}`).attr("fill", "none").attr("stroke", color).attr("stroke-width", 3.4);
    g.append("rect").attr("x", x(i)).attr("width", x(1) - x(0)).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "transparent")
      .on("mousemove", (evt) => showTip(evt, `<strong>Round ${i + 1}</strong><br/>Asked about: ${labLow(r.fact)}<br/>Chance now ${r.chance_pct.toFixed(1)}%`)).on("mouseleave", hideTip);
  });
  label(svg, width - m.right + 7, y(d.end_pct) + 4, labPct(d.end_pct), { size: 13, weight: 700 });
  label(svg, m.left + 6, y(d.start_pct) - 6, `Start: ${labPct(d.start_pct)} of all your months`, { size: 10.5, fill: ECO.soft });
  label(svg, width - m.right, height - 6, "Rounds: each one repairs a little →", { size: 10.5, anchor: "end", fill: ECO.soft });
}

function drawLabSvm(d) {
  const { svg, width, height } = vizCanvas("chart-lab-svm", chartH(370)), m = { left: 52, right: 26, top: 34, bottom: 42 };
  const span = (k) => { const v = [...d.points.map((p) => p[k]), d.now[k]].sort(d3.ascending); return [Math.min(d3.quantile(v, 0.01), d.now[k]) - 8, Math.max(d3.quantile(v, 0.98), d.now[k]) + 8]; };
  const x = d3.scaleLinear().domain(span("x")).nice().range([m.left, width - m.right]).clamp(true), y = d3.scaleLinear().domain(span("y")).nice().range([height - m.bottom, m.top]).clamp(true), [a, b, c] = d.line;
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat(labOver)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat(labOver)));
  wrapLegend(svg, [{ name: "Costly month", color: LAB_HINT.yes }, { name: "Normal month", color: LAB_HINT.no }, { name: "Next month", color: ECO.trend }, { name: "Line and gap", color: ECO.violet }], m.left, 13, width - 60);
  const [x0, x1] = x.domain(), [y0, y1] = y.domain(), inside = (v, lo, hi) => v >= lo - 1e-6 && v <= hi + 1e-6;
  [0, 1, -1].forEach((k) => { // Where the line crosses the frame.
    const ends = [...[x0, x1].map((v) => [v, (k - a - b * v) / c]).filter((p) => inside(p[1], y0, y1)), ...[y0, y1].map((v) => [(k - a - c * v) / b, v]).filter((p) => inside(p[0], x0, x1))];
    if (ends.length < 2) return;
    const [p, q] = [ends[0], ends[ends.length - 1]];
    svg.append("line").attr("x1", x(p[0])).attr("y1", y(p[1])).attr("x2", x(q[0])).attr("y2", y(q[1])).attr("stroke", ECO.violet).attr("stroke-width", k ? 1.4 : 3).attr("stroke-dasharray", k ? "5,4" : null);
  });
  d.points.forEach((p) => clickable(svg.append("circle").attr("cx", x(p.x)).attr("cy", y(p.y)).attr("r", 4.6).attr("fill", p.costly ? LAB_HINT.yes : LAB_HINT.no).attr("fill-opacity", p.support ? 0.8 : 0.35), labMonth(p.ym), () => labTip(p.ym, `The month before: ${labOver(p.x)}`, `A year earlier: ${labOver(p.y)}`)));
  svg.append("circle").attr("cx", x(d.now.x)).attr("cy", y(d.now.y)).attr("r", 9).attr("fill", ECO.trend);
  label(svg, x(d.now.x) + 13, y(d.now.y) + 4, "Next month", { size: 11.5, weight: 700 });
  label(svg, width - m.right, height - 6, "The month before cost more than usual →", { size: 10.5, anchor: "end", fill: ECO.soft });
  svg.append("text").attr("transform", `translate(11,${m.top}) rotate(-90)`).attr("text-anchor", "end").attr("fill", ECO.soft).style("font-size", "10.5px").text("A year earlier: more than usual →");
}

function drawLabNetwork(d) {
  const { svg, width, height } = vizCanvas("chart-lab-network", chartH(350)), top = 38, tall = height - top - 24, col = [Math.min(176, width * 0.33), width * 0.62, width - 62];
  const y = (i, n) => top + tall * (i + 0.5) / n, thick = d3.scaleLinear().domain([0, d3.max([...d.into.flat(), ...d.out], Math.abs) || 1]).range([0.4, 8]), tone = (v) => (v > 0 ? LAB_HINT.yes : LAB_HINT.no);
  wrapLegend(svg, [{ name: "Raises the chance", color: LAB_HINT.yes }, { name: "Lowers it", color: LAB_HINT.no }, { name: "Thicker: more weight", color: ECO.calm }], 6, 13, width - 12);
  d.into.forEach((w, j) => w.forEach((v, i) => svg.append("line").attr("x1", col[0]).attr("y1", y(i, w.length)).attr("x2", col[1]).attr("y2", y(j, d.into.length)).attr("stroke", tone(v)).attr("stroke-width", thick(Math.abs(v))).attr("stroke-opacity", 0.55)));
  d.out.forEach((v, j) => svg.append("line").attr("x1", col[1]).attr("y1", y(j, d.out.length)).attr("x2", col[2]).attr("y2", y(0, 1)).attr("stroke", tone(v)).attr("stroke-width", thick(Math.abs(v))).attr("stroke-opacity", 0.55));
  d.inputs.forEach((n, i) => {
    svg.append("circle").attr("cx", col[0]).attr("cy", y(i, d.inputs.length)).attr("r", 13).attr("fill", ECO.violet);
    label(svg, col[0] - 20, y(i, d.inputs.length) - 1, n.name, { size: 11, anchor: "end" });
    label(svg, col[0] - 20, y(i, d.inputs.length) + 13, `now: ${n.now}`, { size: 11, weight: 700, anchor: "end" });
  });
  d.hidden.forEach((v, j) => {
    svg.append("circle").attr("cx", col[1]).attr("cy", y(j, d.hidden.length)).attr("r", 17).attr("fill", "#334155").attr("stroke", ECO.violet).attr("stroke-width", 1.5 + 3 * Math.abs(v));
    label(svg, col[1], y(j, d.hidden.length) + 4, v.toFixed(1), { size: 11, weight: 700, anchor: "middle", fill: "#ffffff" });
  });
  svg.append("circle").attr("cx", col[2]).attr("cy", y(0, 1)).attr("r", 29).attr("fill", ECO.trend);
  label(svg, col[2], y(0, 1) + 5, labPct(d.chance_pct), { size: 15, weight: 700, anchor: "middle", fill: "#0f172a" });
  label(svg, col[2], y(0, 1) + 47, "Next month", { size: 10.5, anchor: "middle", fill: ECO.soft });
}

function drawLabLstm(d) {
  const { svg, width, height } = vizCanvas("chart-lab-lstm", chartH(300), { minWidth: 640 }), months = [...d.months, { ...d.next, ym: "next" }], m = { left: 108, right: 12, top: 14, bottom: 30 };
  const rows = [["p", "Chance", ECO.trend], ["cell", "Memory", ECO.violet], ["keep", "Keeps", ECO.good], ["store", "Stores", ECO.spend], ["show", "Shows", "#f472b6"]], x = d3.scaleBand().domain(months.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.12), h = (height - m.top - m.bottom) / rows.length;
  rows.forEach(([key, name, color], r) => {
    const top = m.top + r * h, most = d3.max(months, (p) => p[key]) || 1;
    label(svg, m.left - 10, top + h / 2 + 4, name, { size: 11.5, weight: 700, anchor: "end", fill: color });
    months.forEach((p) => svg.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", top + h - 5 - (h - 10) * p[key] / most).attr("height", (h - 10) * p[key] / most).attr("rx", 1.5).attr("fill", color).attr("fill-opacity", p.ym === "next" ? 1 : 0.6));
  });
  months.forEach((p) => {
    const g = svg.append("g");
    if (p.costly) g.append("circle").attr("cx", x(p.ym) + x.bandwidth() / 2).attr("cy", height - m.bottom + 7).attr("r", 4).attr("fill", LAB_HINT.yes);
    g.append("rect").attr("x", x(p.ym)).attr("width", x.step()).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", "transparent");
    const inside = [`Chance ${labPct(p.p * 100)}`, `Keeps ${labPct(p.keep * 100)} · stores ${labPct(p.store * 100)} · shows ${labPct(p.show * 100)}`], tip = () => (p.ym === "next" ? ["<strong>Next month</strong>", ...inside].join("<br/>") : labTip(p.ym, ...inside));
    if (p.ym === "next") g.on("mousemove", (evt) => showTip(evt, tip())).on("mouseleave", hideTip);
    else clickable(g, labMonth(p.ym), tip);
  });
  label(svg, m.left - 10, height - m.bottom + 11, "Really costly", { size: 10.5, anchor: "end", fill: ECO.soft });
  [d.months[0], d.months[Math.floor(d.months.length / 2)]].forEach((p) => label(svg, x(p.ym), height - 5, MONTH_LABEL(p.ym), { size: 10, fill: ECO.soft }));
  label(svg, width - m.right, height - 5, "Next month", { size: 10.5, anchor: "end", weight: 700 });
}

function drawLabAttention(d) {
  const { svg, width, height } = vizCanvas("chart-lab-attention", chartH(290), { minWidth: 640 }), m = { left: 16, right: 48, top: 34, bottom: 34 }, base = height - m.bottom;
  const x = d3.scaleLinear().domain([0, d.rows.length]).range([m.left, width - m.right]), most = d3.max(d.rows, (r) => r.weight_pct) || 1, tall = base - m.top;
  wrapLegend(svg, [{ name: "Costly month", color: LAB_HINT.yes }, { name: "Normal month", color: LAB_HINT.no }, { name: "Thicker arc: more attention", color: ECO.good }], m.left, 13, width - 40);
  d.rows.forEach((r, i) => {
    const a = x(i), b = x(d.rows.length), up = tall * (0.2 + 0.8 * (b - a) / (x(d.rows.length) - x(0)));
    svg.append("path").attr("d", `M${a},${base}C${a},${base - up * 1.3} ${b},${base - up * 1.3} ${b},${base}`).attr("fill", "none").attr("stroke", ECO.good).attr("stroke-width", 0.3 + 5 * (r.weight_pct / most) ** 2).attr("stroke-opacity", 0.06 + 0.8 * (r.weight_pct / most) ** 2);
  });
  d.rows.forEach((r, i) => clickable(svg.append("circle").attr("cx", x(i)).attr("cy", base).attr("r", 2.2 + 3.2 * r.weight_pct / most).attr("fill", r.costly ? LAB_HINT.yes : LAB_HINT.no), labMonth(r.ym), () => labTip(r.ym, `${r.weight_pct.toFixed(1)}% of the attention`)));
  let end = -Infinity, level = 0; // Name the months that count most, and what each would cost today.
  d.rows.map((r, i) => ({ ...r, i })).sort((a, b) => b.weight_pct - a.weight_pct).slice(0, 5).sort((a, b) => a.i - b.i).forEach((r) => {
    const at = Math.max(m.left + 32, Math.min(x(r.i), x(d.rows.length) - 70));
    level = at - 50 < end ? level + 1 : 0;
    end = at + 50;
    label(svg, at, base - 14 - level * 14, `${MONTH_LABEL(r.ym)}: ${fmtCompact(r.today)}`, { size: 10.5, weight: 700, anchor: "middle" });
  });
  svg.append("circle").attr("cx", x(d.rows.length)).attr("cy", base).attr("r", 10).attr("fill", ECO.trend);
  label(svg, x(d.rows.length), base + 25, "Next month", { size: 11, weight: 700, anchor: "middle" });
  d.rows.forEach((r, i) => { if (r.ym.endsWith("-01") && x(d.rows.length) - x(i) > 60) label(svg, x(i), base + 20, r.ym.slice(0, 4), { size: 10, anchor: "middle", fill: ECO.soft }); });
}

/* ---------- other views of the money ---------- */
function drawLabStates(d) {
  const { svg, width, height } = vizCanvas("chart-lab-states", chartH(390), { minWidth: 640 }), m = { left: 52, right: 14, top: 142, bottom: 30 }, tone = { calm: ECO.good, costly: ECO.bad };
  const cx = [width / 2 - 120, width / 2 + 120], arrow = (from, to, dy, color, text) => {
    const s = Math.sign(to - from), a = from + s * 36, b = to - s * 40;
    svg.append("line").attr("x1", a).attr("x2", b).attr("y1", 50 + dy).attr("y2", 50 + dy).attr("stroke", color).attr("stroke-width", 2.4);
    svg.append("path").attr("d", `M${b + s * 8},${50 + dy}L${b - s * 2},${44 + dy}V${56 + dy}Z`).attr("fill", color);
    label(svg, (a + b) / 2, 50 + dy + (dy < 0 ? -7 : 17), text, { size: 11, anchor: "middle" });
  };
  ["calm", "costly"].forEach((k, i) => {
    svg.append("circle").attr("cx", cx[i]).attr("cy", 50).attr("r", 32).attr("fill", tone[k]).attr("fill-opacity", d.now === k ? 0.95 : 0.4).attr("stroke", d.now === k ? ECO.trend : "none").attr("stroke-width", 4);
    label(svg, cx[i], 48, k === "calm" ? "Calm" : "Costly", { size: 12.5, weight: 700, anchor: "middle", fill: "#ffffff" });
    label(svg, cx[i], 63, labOver(d.level_pct[i]), { size: 10.5, anchor: "middle", fill: "#ffffff" });
    label(svg, cx[i] + (i ? 42 : -42), 46, `Stays ${labPct(d.stay_pct[i])}`, { size: 11.5, weight: 700, anchor: i ? "start" : "end" });
    label(svg, cx[i] + (i ? 42 : -42), 61, `about ${d.lasts[i]} months`, { size: 10.5, anchor: i ? "start" : "end", fill: ECO.soft });
  });
  arrow(cx[0], cx[1], -11, ECO.bad, labPct(100 - d.stay_pct[0]));
  arrow(cx[1], cx[0], 11, ECO.good, labPct(100 - d.stay_pct[1]));
  const x = d3.scaleBand().domain(d.months.map((p) => p.ym)).range([m.left, width - m.right]).padding(0.15), v = d.months.map((p) => p.over_pct).sort(d3.ascending);
  const y = d3.scaleLinear().domain([Math.min(-20, d3.quantile(v, 0.02)), Math.max(20, d3.quantile(v, 0.97))]).nice().range([height - m.bottom, m.top]).clamp(true);
  d.months.forEach((p) => {
    const g = svg.append("g"), color = p.high > 0.5 ? tone.costly : tone.calm;
    g.append("rect").attr("x", x(p.ym) - 0.5).attr("width", x.step()).attr("y", m.top).attr("height", height - m.top - m.bottom).attr("fill", color).attr("fill-opacity", 0.05 + 0.17 * Math.abs(p.high - 0.5) * 2);
    g.append("rect").attr("x", x(p.ym)).attr("width", x.bandwidth()).attr("y", Math.min(y(0), y(p.over_pct))).attr("height", Math.max(1, Math.abs(y(p.over_pct) - y(0)))).attr("fill", color).attr("fill-opacity", 0.85);
    clickable(g, labMonth(p.ym), () => labTip(p.ym, `Costly phase: ${labPct(p.high * 100)} sure`));
  });
  let end = -Infinity, level = 0;
  d.phases.filter((f) => x(f.from) !== undefined).forEach((f) => { // Each costly phase with its main reason.
    const a = x(f.from), b = x(f.to) + x.bandwidth(), text = `${f.why ? clip(f.why, 20) : MONTH_LABEL(f.from)} · ${f.months} months`, half = text.length * 3, at = Math.max(m.left + half, Math.min(width - m.right - half, (a + b) / 2));
    level = at - half < end ? (level + 1) % 2 : 0;
    end = at + half + 6;
    svg.append("line").attr("x1", a).attr("x2", b).attr("y1", m.top - 4).attr("y2", m.top - 4).attr("stroke", tone.costly).attr("stroke-width", 3);
    label(svg, at, m.top - 10 - level * 13, text, { size: 10.5, anchor: "middle", weight: 700 });
  });
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", ECO.soft);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((_, i) => i % 6 === 0)).tickFormat(MONTH_LABEL)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(labOver)));
}

function drawLabPca(d) {
  const { svg, width, height } = vizCanvas("chart-lab-pca", chartH(400)), cx = width / 2, cy = height / 2 - 6, R = Math.min(width / 2 - 158, height / 2 - 42), far = d3.max(d.months, (p) => Math.hypot(p.x, p.y)) || 1, big = d3.max(d.arrows, (a) => Math.hypot(a.x, a.y)) || 1;
  svg.append("line").attr("x1", cx - R - 20).attr("x2", cx + R + 20).attr("y1", cy).attr("y2", cy).attr("stroke", ECO.calm);
  svg.append("line").attr("x1", cx).attr("x2", cx).attr("y1", cy - R - 10).attr("y2", cy + R + 10).attr("stroke", ECO.calm);
  d.months.forEach((p) => clickable(svg.append("circle").attr("cx", cx + p.x / far * R).attr("cy", cy - p.y / far * R).attr("r", 3.6).attr("fill", ECO.good).attr("fill-opacity", 0.5), labMonth(p.ym), () => labTip(p.ym)));
  const ends = d.arrows.map((a) => ({ ...a, px: cx + a.x / big * R, py: cy - a.y / big * R }));
  [true, false].forEach((right) => { // The names stand in a column on each side, so that they never sit on each other or on a dot.
    const side = ends.filter((a) => (a.px >= cx) === right).sort((a, b) => a.py - b.py), first = Math.max(12, Math.min(d3.mean(side, (a) => a.py) - side.length * 8, height - 36 - side.length * 16));
    side.forEach((a, i) => { a.ly = Math.max(a.py, i ? side[i - 1].ly + 16 : first); });
    const over = (side.length ? side[side.length - 1].ly : 0) - (height - 34);
    if (over > 0) side.forEach((a, i) => { a.ly = Math.min(a.ly, height - 34 - (side.length - 1 - i) * 16); });
  });
  ends.forEach((a) => {
    const color = d.together.includes(a.category) ? ECO.trend : ECO.soft, side = a.px >= cx ? 1 : -1, g = svg.append("g");
    g.append("line").attr("x1", cx).attr("y1", cy).attr("x2", a.px).attr("y2", a.py).attr("stroke", color).attr("stroke-width", 2.2);
    g.append("circle").attr("cx", a.px).attr("cy", a.py).attr("r", 4).attr("fill", color);
    g.append("line").attr("x1", a.px).attr("y1", a.py).attr("x2", cx + side * (R + 26)).attr("y2", a.ly).attr("stroke", ECO.calm).attr("stroke-dasharray", "2,3");
    label(g, cx + side * (R + 31), a.ly + 4, clip(a.category, Math.max(8, Math.floor((width / 2 - R - 34) / 6))), { size: 11, anchor: side > 0 ? "start" : "end" });
    clickable(g, () => openDrawer({ category: a.category }, `Payments — ${a.category}`), () => `<strong>${escapeHtml(a.category)}</strong><br/>First direction ${a.x.toFixed(2)}<br/>Second direction ${a.y.toFixed(2)}`);
  });
  label(svg, width / 2, height - 6, `First direction holds ${labPct(d.share_pct[0])} of all movement, the second ${labPct(d.share_pct[1])} · luck reaches ${labPct(d.luck_pct)}`, { size: 11, weight: 700, anchor: "middle", fill: d.clear ? ECO.good : ECO.soft });
}

function drawLabPolicy(d) {
  const { svg, width, height } = vizCanvas("chart-lab-policy", chartH(400), { minWidth: 640 }), m = { left: 56, right: 14, top: 40, bottom: 142 }, x = d3.scaleBand().domain(d.levels.map((l) => l.months)).range([m.left, width - m.right]).padding(0.14), y = d3.scaleLinear().domain([0, 100]).range([height - m.bottom, m.top]);
  const tone = (p) => (p === 100 ? ECO.bad : p === 50 ? ECO.trend : ECO.good), mid = (v) => x(v) + x.bandwidth() / 2;
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(x.domain().filter((v) => v % 1 === 0))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).tickValues([0, 50, 100]).tickFormat((v) => `${v}%`)));
  wrapLegend(svg, [{ name: "Pause all wants", color: ECO.bad }, { name: "Pause half", color: ECO.trend }, { name: "Spend freely", color: ECO.good }], m.left, 13, width - 80);
  d.levels.forEach((l) => svg.append("rect").attr("x", x(l.months)).attr("width", x.bandwidth()).attr("y", y(Math.max(4, l.pause_pct))).attr("height", y(0) - y(Math.max(4, l.pause_pct))).attr("rx", 3).attr("fill", tone(l.pause_pct)).attr("fill-opacity", l.months === d.now ? 1 : 0.5)
    .on("mousemove", (evt) => showTip(evt, `<strong>${l.months < 0 ? "Debt" : "Reserve"} of ${Math.abs(l.months)} months of needs</strong><br/>Pause ${l.pause_pct}% of your wants`)).on("mouseleave", hideTip));
  label(svg, mid(d.now), m.top - 7, "▼ You", { size: 12, weight: 700, anchor: mid(d.now) > width - 90 ? "end" : mid(d.now) < m.left + 40 ? "start" : "middle" });
  svg.append("line").attr("x1", x(0) - x.step() * 0.07).attr("x2", x(0) - x.step() * 0.07).attr("y1", m.top).attr("y2", y(0)).attr("stroke", ECO.soft).attr("stroke-dasharray", "4,3");
  label(svg, width - m.right, height - m.bottom + 32, `Reserve in months of needs, ${fmtCompact(d.need)} each · below zero: owed →`, { size: 10.5, anchor: "end", fill: ECO.soft });
  const top = height - 90, bar = d3.scaleLinear().domain([0, 24]).range([0, width - 390]);
  label(svg, 170, top, "Months in debt, out of the next 24", { size: 10.5, fill: ECO.soft });
  label(svg, width - m.right, top, "Wants kept", { size: 10.5, anchor: "end", fill: ECO.soft });
  d.rules.forEach((r, i) => {
    const ry = top + 12 + i * 24, mine = i === 2;
    label(svg, 160, ry + 12, r.name, { size: 11.5, anchor: "end", weight: mine ? 700 : 400 });
    svg.append("rect").attr("x", 170).attr("width", Math.max(2, bar(r.short_months))).attr("y", ry).attr("height", 15).attr("rx", 3).attr("fill", mine ? ECO.good : ECO.calm);
    label(svg, 178 + bar(r.short_months), ry + 12, r.short_months, { size: 11.5, weight: 700 });
    label(svg, width - m.right, ry + 12, `${r.kept_pct}%`, { size: 11.5, anchor: "end", weight: mine ? 700 : 400 });
  });
}
