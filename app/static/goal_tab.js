/* Goal Planner: the inputs, the plan, and the strip that brings the solution to every other page. */
const GOAL = { plan: "#10b981", today: "#94a3b8", most: "#a78bfa", target: "#f59e0b", cut: "#f43f5e", stay: "#38bdf8", fixed: "#64748b", ink: "#cbd5e1" };
const GOAL_CHARTS = ["path", "cuts", "bridge", "loans", "frontier", "heat"];
let goalCategory = null, goalSent = null, goalData = null, goalPages = null, goalPagesKey = null, goalTimer = null;

const goalUnits = () => (state.currency.compactStyle === "indian" ? [["1", state.currency.symbol], ["1000", "Thousand"], ["100000", "Lakh"], ["10000000", "Crore"]] : [["1", state.currency.symbol], ["1000", "Thousand"], ["1000000", "Million"]]);
/** Largest unit that shows the amount without a long fraction. */
const unitFor = (v) => [...goalUnits()].reverse().find(([u]) => v >= Number(u) && Number.isInteger(Math.round((v / u) * 1e6) / 1e4)) || goalUnits()[0];

window.renderGoalTab = async function renderGoalTab() {
  goalSent = null;
  drawGoal(await apiGet("/api/goal"));
};

/** The part "Goal" of Settings: the form and the answer to it. */
window.renderGoalSettings = async function renderGoalSettings() {
  goalSent = null;
  delete document.getElementById("goal-form").dataset.ready;
  drawGoalSettings(await apiGet("/api/goal"));
};

function drawGoalSettings(d) {
  goalData = d;
  goalForm(d);
  document.getElementById("set-goal-answer").innerHTML = d.available ? `${verdict(d)}<div class="set-links"><button type="button" class="btn btn-ghost" id="set-goal-open">Open the whole plan</button></div>` : `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
  document.getElementById("set-goal-open")?.addEventListener("click", () => openTab("goal"));
}

function drawGoal(d) {
  goalData = d;
  if (!d.available) {
    const text = `<p class="card-hint">${escapeHtml(d.reason)}</p>`;
    ["goal-answer", "goal-kpis", "goal-ways", "goal-steps"].forEach((id) => { document.getElementById(id).innerHTML = text; });
    GOAL_CHARTS.forEach((id) => vizCanvas(`chart-goal-${id}`, 0, { empty: d.reason }));
    document.querySelector("#table-goal-cuts tbody").innerHTML = `<tr><td colspan="7" class="card-hint">${escapeHtml(d.reason)}</td></tr>`;
    return;
  }
  goalAnswer(d);
  goalKpis(d);
  drawGoalPath(d);
  drawGoalCuts(d);
  goalTable(d);
  drawGoalBridge(d);
  drawGoalLoans(d);
  drawGoalFrontier(d);
  drawGoalHeat(d);
  document.getElementById("goal-ways").innerHTML = `<div class="eco-answers">${d.ways.map((w) => `<div class="eco-answer"><div class="eco-q">${escapeHtml(w.title)}</div><div class="eco-a">${goalWay(w)}</div><div class="eco-e">${escapeHtml(w.text)}</div></div>`).join("")}</div>`;
  renderStepCards("goal-steps", d.steps, "Calculated from your records and the values above. For tax, insurance, or loan decisions, ask a qualified professional.");
}

const goalWay = (w) => (w.value === null ? "Not possible" : { time: `${w.value} years`, return: `${w.value}% a year`, income: `${fmtINR(w.value)} a month`, target: fmtINR(w.value) }[w.key]);

// ---------- inputs ----------
function goalForm(d) {
  const box = document.getElementById("goal-form"), g = d.goal, [unit] = unitFor(g.target), [startUnit] = g.start ? unitFor(g.start) : unitFor(g.target);
  if (box.contains(document.activeElement) && box.dataset.ready) { goalMessage(d); return; } // Do not take the field away while somebody types.
  const units = (id, value) => `<select id="${id}" aria-label="Unit">${goalUnits().map(([v, name]) => `<option value="${v}"${v === value ? " selected" : ""}>${escapeHtml(name)}</option>`).join("")}</select>`;
  const num = (id, text, value, attrs, title = "") => `<label title="${escapeHtml(title)}">${text}<input id="${id}" type="number" value="${value}" ${attrs}></label>`;
  const history = d.income_growth === null || d.income_growth === undefined ? "" : `Your income grew ${d.income_growth}% a year over the last ${d.income_growth_years} year${d.income_growth_years > 1 ? "s" : ""}.`;
  box.innerHTML = `
    <label>I want to save<span class="goal-two"><input id="goal-target" type="number" min="0" step="any" value="${+(g.target / unit).toFixed(4)}">${units("goal-target-unit", unit)}</span></label>
    ${num("goal-years", "In the next (years)", g.years, 'min="1" max="40" step="1"')}
    ${num("goal-return", "Return per year %", g.return_pct, 'min="0" max="25" step="0.5"', "What your savings may earn on average. Deposits earn less than funds, but vary less.")}
    ${num("goal-range", "Return may differ by ±%", g.return_range, 'min="0" max="10" step="0.5"')}
    ${num("goal-raise", "Income grows per year %", g.income_growth_pct, 'min="0" max="25" step="0.5"', history)}
    ${num("goal-price", "Prices rise per year %", g.price_rise_pct, 'min="0" max="20" step="0.5"')}
    <label>Already saved for this<span class="goal-two"><input id="goal-start" type="number" min="0" step="any" value="${+(g.start / startUnit).toFixed(4)}">${units("goal-start-unit", startUnit)}</span></label>
    <label title="Purchases that do not come back, such as a phone or jewellery. Every year has some, so the plan sets money aside for them.">One-time purchases a year<input id="goal-once" type="number" min="0" step="any" value="${g.one_time_year ?? ""}" placeholder="${d.one_time ? Math.round(d.one_time.usual_year) : ""}"></label>
    <label class="goal-check"><input id="goal-keep" type="checkbox"${g.keep_value ? " checked" : ""}> The target must keep today's buying power</label>
    <label class="goal-check"><input id="goal-people" type="checkbox"${g.count_people ? " checked" : ""}> Count instalments that people pay back</label>
    <button id="goal-use" type="button" class="btn">Use this goal on every page</button><button id="goal-remove" type="button" class="btn btn-ghost">Remove the goal</button>
    <span id="goal-msg" class="goal-msg" role="status"></span>`;
  box.dataset.ready = "1";
  box.querySelectorAll("input, select").forEach((el) => {
    el.addEventListener("change", () => { clearTimeout(goalTimer); saveGoal(); });
    if (el.type === "number") el.addEventListener("input", () => { clearTimeout(goalTimer); goalTimer = setTimeout(saveGoal, 900); });
  });
  document.getElementById("goal-use").addEventListener("click", () => saveGoal());
  document.getElementById("goal-remove").addEventListener("click", () => sendGoal({}));
  goalMessage(d, history);
}

function goalMessage(d, extra = "") {
  const msg = document.getElementById("goal-msg");
  msg.classList.remove("err");
  msg.textContent = `${d.is_set ? "Saved. Every page shows what this goal means there." : "An example until you change a value or use it."}${extra ? ` ${extra}` : ""}`;
  document.getElementById("goal-use").hidden = d.is_set;
  document.getElementById("goal-remove").hidden = !d.is_set;
}

function readGoal() {
  const v = (id) => (document.getElementById(id).value.trim() === "" ? NaN : Number(document.getElementById(id).value));
  const limits = [["goal-years", 1, 40, "Years"], ["goal-return", 0, 25, "The return"], ["goal-range", 0, 10, "The difference in return"], ["goal-raise", 0, 25, "Income growth"], ["goal-price", 0, 20, "The price rise"]];
  if (!(v("goal-target") > 0)) throw new Error("Enter a target above zero.");
  limits.forEach(([id, lo, hi, name]) => { if (!(v(id) >= lo && v(id) <= hi)) throw new Error(`${name} must be between ${lo} and ${hi}.`); });
  const { limits: _limits, one_time_year: _once, ...rest } = goalData.goal, once = v("goal-once"); // The limits belong to the categories.
  return {
    ...rest, ...(once >= 0 ? { one_time_year: once } : {}), target: v("goal-target") * Number(document.getElementById("goal-target-unit").value), years: Math.round(v("goal-years")), return_pct: v("goal-return"), return_range: v("goal-range"), income_growth_pct: v("goal-raise"), price_rise_pct: v("goal-price"),
    start: (v("goal-start") || 0) * Number(document.getElementById("goal-start-unit").value), keep_value: document.getElementById("goal-keep").checked, count_people: document.getElementById("goal-people").checked,
  };
}

function saveGoal() {
  try {
    return sendGoal(readGoal());
  } catch (err) {
    showGoalError(err);
    return null;
  }
}

function showGoalError(err) {
  const msg = document.getElementById("goal-msg");
  if (!msg || state.activeTab !== "setup") { alert(err.message); return; }
  msg.classList.add("err");
  msg.textContent = err.message;
}

let goalTurn = 0;
async function sendGoal(goal) {
  const same = JSON.stringify(goal);
  if (same === goalSent) return; // Typing saves after a pause, and leaving the field would save the same again.
  goalSent = same;
  const mine = ++goalTurn;
  const msg = document.getElementById("goal-msg"), here = state.activeTab === "goal";
  if (msg) msg.textContent = "Calculating…";
  try {
    const res = await fetch("/api/goal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(goal) });
    if (!res.ok) throw new Error(await readError(res));
    const d = await res.json();
    if (mine !== goalTurn) return; // A newer change is already on its way.
    goalPagesKey = null;
    if (!Object.keys(goal).length) delete document.getElementById("goal-form").dataset.ready;
    if (!here) { drawGoalSettings(d); return; }
    drawGoal(d);
    window.renderAdvisorNotes().catch((err) => { if (err.name !== "AbortError") console.error(err); });
  } catch (err) {
    goalSent = null;
    if (mine === goalTurn) showGoalError(err);
  }
}

// ---------- the answer ----------
function goalAnswer(d) {
  document.getElementById("goal-answer").innerHTML = verdict(d);
}

function verdict(d) {
  const g = d.goal, until = MONTH_LABEL(d.end);
  const words = d.reachable
    ? d.saved >= 1 ? `Spend ${fmtINR(d.saved)} a month less than now, and ${fmtINR(d.goal_amount)} is there by ${MONTH_LABEL(d.reached || d.end)}.${d.rule === "debt" ? " A smaller cut would mean new debt in the first years." : ""}` : `You reach ${fmtINR(d.goal_amount)} by ${until} without any cut.`
    : !d.no_debt ? "Even with every possible cut, some months would end with new debt. The loans have to change first." : `Even with every possible cut you reach ${fmtINR(Math.max(0, d.final_most))} of ${fmtINR(d.goal_amount)} by ${until}.`;
  return `<div class="goal-verdict ${d.reachable ? "yes" : "no"}"><span class="goal-word">${d.reachable ? "Yes" : "Not yet"}</span><p>${escapeHtml(words)}</p>
    <small>${escapeHtml(`Target ${fmtINR(g.target)}${g.keep_value ? ` in today's money, ${fmtINR(d.goal_amount)} then` : ""} · ${g.years} years · return ${g.return_pct}% (${d.returns[0]}% to ${d.returns[2]}%) · raises ${g.income_growth_pct}% · prices ${g.price_rise_pct}% · already saved ${fmtINR(g.start)} · one-time purchases ${fmtINR(g.one_time_year ?? d.one_time.usual_year)} a year`)}</small></div>`;
}

function goalKpis(d) {
  const card = (title, value, cls, sub) => `<div class="kpi"><div class="kpi-label">${title}</div><div class="kpi-value ${cls}">${value}</div><div class="kpi-sub">${sub}</div></div>`;
  document.getElementById("goal-kpis").innerHTML = [
    card("Left Over Today", fmtINR(d.flow_now), d.flow_now >= 0 ? "pos" : "neg", "A month, after EMIs and policies"),
    card("Cut Per Month", fmtINR(d.saved), "warn", `Of ${fmtINR(d.most_saved)} that could be cut`),
    card("Save From the Start", fmtINR(d.flow_plan), d.flow_plan >= 0 ? "pos" : "neg", `${fmtINR(d.average_plan)} a month on average`),
    card("Most You Can Save", fmtINR(d.flow_most), d.flow_most >= 0 ? "info" : "neg", "A month at the start, with every cut"),
    card("Expected Result", fmtCompact(d.final), d.reachable ? "pos" : "neg", `${fmtCompact(d.final_low)} to ${fmtCompact(d.final_high)}`),
    card("If Raises Are Smaller", fmtCompact(d.final_slow), d.final_slow >= d.goal_amount * 0.999 ? "pos" : "warn", `With ${d.slow_raise}% instead of ${d.goal.income_growth_pct}% a year`),
  ].join("");
}

// ---------- charts ----------
function drawGoalPath(d) {
  const { svg, width, height } = vizCanvas("chart-goal-path", chartH(400), { minWidth: 640 }), m = { left: 64, right: 92, top: 46, bottom: 30 };
  const pos = (ym) => (Number(ym.slice(0, 4)) - Number(d.start.slice(0, 4))) * 12 + Number(ym.slice(5)) - Number(d.start.slice(5)), rows = d.path;
  const x = d3.scaleLinear().domain([0, pos(d.end)]).range([m.left, width - m.right]);
  const top = Math.max(d.goal_amount, d.final_high, Math.min(d.final_most, d.goal_amount * 1.8)) * 1.06, low = Math.min(0, Math.max(-0.35 * top, d3.min(rows, (r) => Math.min(r.today, r.low))));
  const y = d3.scaleLinear().domain([low, top]).range([height - m.bottom, m.top]).clamp(true), line = (k) => d3.line().defined((r) => r[k] <= top && r[k] >= low).x((r) => x(pos(r.ym))).y((r) => y(r[k])).curve(d3.curveMonotoneX);
  const years = d3.range(0, d.goal.years + 1, Math.max(1, Math.ceil(d.goal.years / 10)));
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(years.map((v) => Math.min(v * 12, pos(d.end)))).tickFormat((v) => String(Math.floor((Number(d.start.slice(0, 4)) * 12 + Number(d.start.slice(5)) - 1 + v) / 12)))));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(6).tickFormat(fmtCompact)));
  wrapLegend(svg, [{ name: "Plan, with low and high return", color: GOAL.plan }, { name: "Without a change", color: GOAL.today }, { name: "Every possible cut", color: GOAL.most }, { name: "Target", color: GOAL.target }], m.left, 14, width - m.left - 10);
  svg.append("path").datum(rows).attr("fill", GOAL.plan).attr("fill-opacity", 0.16).attr("d", d3.area().x((r) => x(pos(r.ym))).y0((r) => y(r.low)).y1((r) => y(r.high)).curve(d3.curveMonotoneX));
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", GOAL.fixed);
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(d.goal_amount)).attr("y2", y(d.goal_amount)).attr("stroke", GOAL.target).attr("stroke-width", 2).attr("stroke-dasharray", "7,4");
  [["most", GOAL.most, 1.4, null], ["today", GOAL.today, 2, "5,4"], ["plan", GOAL.plan, 3, null]].forEach(([k, color, w, dash]) => svg.append("path").datum(rows).attr("fill", "none").attr("stroke", color).attr("stroke-width", w).attr("stroke-dasharray", dash).attr("d", line(k)));
  d.loans.filter((l) => l.end).forEach((l, i) => {
    const at = x(pos(l.end)), end = at > width - m.right - 150;
    svg.append("line").attr("x1", at).attr("x2", at).attr("y1", y(0) - 7).attr("y2", y(0) + 7).attr("stroke", GOAL.ink).attr("stroke-width", 2.4);
    label(svg, at + (end ? -6 : 6), y(0) - 12 - (i % 2) * 14, `${clip(l.loan, 24)} ends`, { size: 10, anchor: end ? "end" : "start" });
  });
  const last = rows[rows.length - 1], tags = [["plan", GOAL.plan], ["today", GOAL.today]].map(([k, color]) => ({ v: last[k], color })), ys = spreadLabels(tags.map((t) => y(t.v)), 15, height - m.bottom);
  tags.forEach((t, i) => label(svg, width - m.right + 8, ys[i] + 4, fmtCompact(t.v), { size: 12, weight: 700, fill: t.color }));
  label(svg, m.left + 6, y(d.goal_amount) - 6, `Target ${fmtCompact(d.goal_amount)}`, { size: 11, weight: 700, fill: GOAL.target });
  svg.append("rect").attr("x", m.left).attr("y", m.top).attr("width", width - m.left - m.right).attr("height", height - m.top - m.bottom).attr("fill", "transparent").on("mousemove", (evt) => {
    const at = x.invert(d3.pointer(evt)[0]), r = d3.least(rows, (q) => Math.abs(pos(q.ym) - at));
    showTip(evt, `<strong>${MONTH_LABEL(r.ym)}</strong><br/>Plan ${fmtINR(r.plan)}<br/>Range ${fmtINR(r.low)} to ${fmtINR(r.high)}<br/>Without a change ${fmtINR(r.today)}<br/>Every cut ${fmtINR(r.most)}`);
  }).on("mouseleave", hideTip);
}

/* Two levels: categories, then the payees of one category. */
function drawGoalCuts(d) {
  if (goalCategory && d.cuts.some((c) => c.category === goalCategory)) { openGoalCategory(goalCategory); return; } // Stay on the level that is open.
  document.getElementById("goal-cuts-path").innerHTML = "";
  const loans = d.loans.map((l) => ({ name: `EMI: ${l.loan}`, now: l.emi, fixed: l.emi, cut: 0, most: 0, tip: "A loan is never cut.", locked: true }));
  const rows = [...loans, ...d.cuts.map((c) => ({ name: c.category, now: c.now, fixed: c.keep ? c.now : c.fixed, cut: c.cut, most: c.most, tip: c.why, how: c.how, category: c.category, locked: c.keep }))].sort((a, b) => b.now - a.now).slice(0, 20);
  goalBars(rows, (r) => (r.category ? openGoalCategory(r.category) : openDrawer({ category: null, search: r.name.replace(/^EMI: /, ""), ...ALL_TIME }, r.name)));
}

async function openGoalCategory(category) {
  hideTip();
  goalCategory = category;
  const path = document.getElementById("goal-cuts-path");
  try {
    const d = await apiGet(`/api/goal/payees?category=${encodeURIComponent(category)}`);
    path.innerHTML = `<button type="button" class="btn btn-ghost">‹ All categories</button><strong>${escapeHtml(category)}</strong>`;
    path.querySelector("button").addEventListener("click", () => { goalCategory = null; drawGoalCuts(goalData); });
    if (d.one_time) {
      goalBars(d.rows.map((r) => ({ name: r.payee, now: r.now, fixed: 0, cut: 0, most: 0, text: `${fmtINR(r.now)} · ${MONTH_LABEL(r.date.slice(0, 7))}`, tipText: `<strong>${escapeHtml(r.payee)}</strong><br/>${fmtINR(r.now)} on ${r.date}<br/>Paid once. If it comes back, say so in Settings.`, row: r })), (r) => openDrawer({ category: r.row.real, search: r.row.what, ...ALL_TIME }, r.name));
      return;
    }
    goalBars(d.rows.map((r) => ({ name: r.payee, now: r.now, fixed: r.fixed ? r.now : 0, cut: r.cut, most: 0, locked: r.fixed, tip: r.fixed ? "The same amount every month: a contract or a fixed bill." : `${r.payments} payment${r.payments === 1 ? "" : "s"} in 12 months.` })),
      (r) => openDrawer({ category, counterparty: r.name, flow: "expense", ...ALL_TIME }, `${category} — ${r.name}`));
  } catch (err) {
    if (err.name !== "AbortError") path.textContent = `Couldn't load the payees: ${err.message}`;
  }
}

function goalBars(rows, open) {
  const c = vizCanvas("chart-goal-cuts", chartH(64 + rows.length * 26), { minWidth: 560, empty: rows.length ? null : "No payments in the last 12 months." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: Math.min(200, width * 0.28), right: 128, top: 34, bottom: 26 };
  const y = d3.scaleBand().domain(rows.map((_, i) => i)).range([m.top, height - m.bottom]).padding(0.26), x = d3.scaleLinear().domain([0, d3.max(rows, (r) => r.now)]).range([m.left, width - m.right]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat(fmtCompact)));
  wrapLegend(svg, [{ name: "Fixed or protected", color: GOAL.fixed }, { name: "Stays", color: GOAL.stay }, { name: "Cut", color: GOAL.cut }, { name: "Most that could be cut", color: GOAL.ink }], m.left, 14, width - m.left);
  rows.forEach((r, i) => {
    const g = svg.append("g"), top = y(i), h = y.bandwidth(), fixed = Math.min(r.fixed, r.now - r.cut), bar = (a, b, color) => g.append("rect").attr("x", x(a)).attr("width", Math.max(0, x(b) - x(a))).attr("y", top).attr("height", h).attr("fill", color).attr("fill-opacity", 0.8);
    bar(0, fixed, GOAL.fixed);
    bar(fixed, r.now - r.cut, GOAL.stay);
    bar(r.now - r.cut, r.now, GOAL.cut);
    if (r.most - r.cut > 1) g.append("line").attr("x1", x(r.now - r.most)).attr("x2", x(r.now - r.most)).attr("y1", top - 2).attr("y2", top + h + 2).attr("stroke", GOAL.ink).attr("stroke-width", 2);
    label(g, m.left - 8, top + h / 2 + 4, clip(r.name, Math.floor(m.left / 6.4)), { anchor: "end", size: 11 });
    label(g, x(r.now) + 8, top + h / 2 + 4, r.text || (r.cut >= 1 ? `−${fmtINR(r.cut)} (${Math.round((r.cut / r.now) * 100)}%)` : r.locked ? "keep" : "no cut needed"), { size: 11, weight: r.cut >= 1 ? 700 : 400, fill: r.cut >= 1 ? GOAL.cut : GOAL.today });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", top).attr("height", h).attr("fill", "transparent");
    g.style("cursor", "pointer").on("click", () => open(r)).on("mouseleave", hideTip).on("mousemove", (evt) => showTip(evt, r.tipText || `<strong>${escapeHtml(r.name)}</strong><br/>Now ${fmtINR(r.now)} a month<br/>New limit ${fmtINR(r.now - r.cut)}<br/>${escapeHtml(r.tip || "")}${r.how ? `<br/>${escapeHtml(r.how)}` : ""}`));
  });
}

function goalTable(d) {
  const tbody = document.querySelector("#table-goal-cuts tbody");
  tbody.innerHTML = d.cuts.map((c) => `<tr class="${c.keep ? "kept" : ""}" data-category="${escapeHtml(c.category)}"><td><strong>${escapeHtml(c.category)}</strong></td><td class="num">${fmtINR(c.now)}</td><td class="num"><strong>${fmtINR(c.new)}</strong></td><td class="num ${c.cut >= 1 ? "neg" : ""}">${c.cut >= 1 ? `−${fmtINR(c.cut)}` : "—"}</td>
    <td class="num"><span class="goal-most${c.own_limit === null ? "" : " own"}">${c.most_pct}%</span></td>
    <td>${escapeHtml(c.why)}</td><td>${escapeHtml(c.how)}</td></tr>`).join("");
}

function drawGoalBridge(d) {
  const rows = [];
  let at = 0;
  d.bridge.forEach((s) => {
    if (s.kind === "start" || s.kind === "total") { rows.push({ ...s, a: 0, b: s.amount }); at = s.amount; } else { rows.push({ ...s, a: at, b: at + s.amount }); at += s.amount; }
  });
  const { svg, width, height } = vizCanvas("chart-goal-bridge", chartH(50 + rows.length * 28), { minWidth: 560 }), m = { left: Math.min(230, width * 0.33), right: 92, top: 12, bottom: 26 };
  const y = d3.scaleBand().domain(rows.map((_, i) => i)).range([m.top, height - m.bottom]).padding(0.26), e = d3.extent(rows.flatMap((r) => [r.a, r.b, 0])), x = d3.scaleLinear().domain(e).nice().range([m.left, width - m.right]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(6).tickFormat(fmtCompact)));
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.top).attr("y2", height - m.bottom).attr("stroke", GOAL.today);
  rows.forEach((r, i) => {
    const g = svg.append("g"), total = r.kind === "start" || r.kind === "total", color = total ? (r.amount >= 0 ? GOAL.stay : GOAL.target) : r.amount >= 0 ? GOAL.plan : GOAL.cut, mid = y(i) + y.bandwidth() / 2 + 4;
    g.append("rect").attr("x", x(Math.min(r.a, r.b))).attr("width", Math.max(2, Math.abs(x(r.b) - x(r.a)))).attr("y", y(i)).attr("height", y.bandwidth()).attr("rx", 3).attr("fill", color).attr("fill-opacity", total ? 0.95 : 0.75);
    if (rows[i + 1]) g.append("line").attr("x1", x(r.b)).attr("x2", x(r.b)).attr("y1", y(i) + y.bandwidth()).attr("y2", y(i + 1)).attr("stroke", GOAL.today).attr("stroke-dasharray", "2,2");
    label(g, m.left - 8, mid, clip(`${r.name}${r.when ? ` (${MONTH_LABEL(r.when)})` : ""}`, Math.floor(m.left / 6.3)), { anchor: "end", size: 11, weight: total ? 700 : 400 });
    label(g, x(Math.max(r.a, r.b)) + 7, mid, `${!total && r.amount > 0 ? "+" : ""}${fmtINR(r.amount)}`, { size: 11, weight: 700, fill: color });
    g.on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(r.name)}</strong><br/>${fmtINR(r.amount)} a month${r.when ? `<br/>From ${MONTH_LABEL(r.when)}` : ""}`)).on("mouseleave", hideTip);
    if (r.category) g.style("cursor", "pointer").on("click", () => openDrawer({ category: r.category, flow: "expense", ...ALL_TIME }, `${r.category} — all payments`));
  });
}

function drawGoalLoans(d) {
  const c = vizCanvas("chart-goal-loans", chartH(84 + d.loans.length * 58), { empty: d.loans.length ? null : "You have no running EMI." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 12, right: 26, top: 12, bottom: 28 }, n = d.goal.years * 12, months = (ym) => (Number(ym.slice(0, 4)) - Number(d.start.slice(0, 4))) * 12 + Number(ym.slice(5)) - Number(d.start.slice(5)) + 1;
  const x = d3.scaleLinear().domain([0, n]).range([m.left, width - m.right]), y = d3.scaleBand().domain(d.loans.map((l) => l.loan)).range([m.top, height - m.bottom]).padding(0.14);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(d3.range(0, n + 1, 12 * Math.max(1, Math.ceil(d.goal.years / 8)))).tickFormat((v) => String(Math.floor((Number(d.start.slice(0, 4)) * 12 + Number(d.start.slice(5)) - 1 + v) / 12)))));
  d.loans.forEach((l) => {
    const g = svg.append("g"), top = y(l.loan) + y.bandwidth() * 0.42, h = Math.min(22, y.bandwidth() * 0.44), end = l.end ? months(l.end) : n;
    label(g, m.left, top - 7, `${clip(l.loan, Math.floor(width / 13))} · ${fmtINR(l.emi)} a month`, { size: 11.5, weight: 700 });
    if (l.end) g.append("rect").attr("x", x(end)).attr("width", x(n) - x(end)).attr("y", top).attr("height", h).attr("fill", GOAL.plan).attr("fill-opacity", 0.25);
    g.append("rect").attr("x", x(0)).attr("width", Math.max(3, x(end) - x(0))).attr("y", top).attr("height", h).attr("rx", 3).attr("fill", l.end ? GOAL.cut : GOAL.fixed).attr("fill-opacity", 0.8);
    if (!l.end) g.append("path").attr("d", `M${x(n)},${top - 3}l12,${h / 2 + 3}l-12,${h / 2 + 3}z`).attr("fill", GOAL.fixed);
    const text = l.end ? `ends ${MONTH_LABEL(l.end)}${l.source === "estimate" ? " (estimate)" : ""}` : "no known end", inside = x(end) - x(0) > 150;
    label(g, inside ? x(end) - 8 : x(end) + 8, top + h / 2 + 4, text, { size: 10.5, anchor: inside ? "end" : "start", weight: 700 });
    g.on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(l.loan)}</strong>${l.to_go === null ? "" : `<br/>${l.made} of ${l.tenure} EMIs paid`}<br/>Still owed: ${l.left === null ? "not in your records" : `${fmtINR(l.left)}${l.source === "estimate" ? " (estimate)" : ""}`}<br/>Interest ${l.rate}%${l.end ? `<br/>Frees ${fmtINR(l.emi)} a month for ${l.months_free} months` : ""}`)).on("mouseleave", hideTip)
      .style("cursor", "pointer").on("click", () => openDrawer({ search: l.loan, ...ALL_TIME }, l.loan));
  });
}

function drawGoalFrontier(d) {
  const f = d.frontier, { svg, width, height } = vizCanvas("chart-goal-frontier", chartH(340)), m = { left: 62, right: 22, top: 40, bottom: 42 };
  const x = d3.scaleLinear().domain([0, f.points[f.points.length - 1].cut || 1]).range([m.left, width - m.right]), y = d3.scaleLinear().domain([Math.min(0, f.points[0].final), Math.max(f.goal, f.points[f.points.length - 1].final) * 1.06]).nice().range([height - m.bottom, m.top]);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).ticks(5).tickFormat(fmtCompact)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)));
  label(svg, width - m.right, height - 6, "Cut per month →", { size: 11, anchor: "end", fill: GOAL.today });
  wrapLegend(svg, [{ name: `Result after ${d.goal.years} years`, color: GOAL.stay }, { name: "Your plan", color: GOAL.plan }, { name: "Target", color: GOAL.target }], m.left, 14, width - m.left);
  svg.append("line").attr("x1", m.left).attr("x2", width - m.right).attr("y1", y(f.goal)).attr("y2", y(f.goal)).attr("stroke", GOAL.target).attr("stroke-width", 2).attr("stroke-dasharray", "7,4");
  svg.append("path").datum(f.points).attr("fill", GOAL.stay).attr("fill-opacity", 0.12).attr("d", d3.area().x((p) => x(p.cut)).y0(y(Math.max(0, y.domain()[0]))).y1((p) => y(p.final)));
  svg.append("path").datum(f.points).attr("fill", "none").attr("stroke", GOAL.stay).attr("stroke-width", 2.8).attr("d", d3.line().x((p) => x(p.cut)).y((p) => y(p.final)));
  const px = x(f.plan.cut), right = px > width * 0.6;
  svg.append("circle").attr("cx", px).attr("cy", y(d.final)).attr("r", 8).attr("fill", GOAL.plan);
  label(svg, px + (right ? -14 : 14), y(d.final) + (right ? -10 : 18), `${fmtINR(f.plan.cut)} a month (${f.plan.cut_pct}%)`, { size: 11.5, weight: 700, anchor: right ? "end" : "start", fill: GOAL.plan });
  svg.append("rect").attr("x", m.left).attr("y", m.top).attr("width", width - m.left - m.right).attr("height", height - m.top - m.bottom).attr("fill", "transparent").on("mousemove", (evt) => {
    const p = d3.least(f.points, (q) => Math.abs(x(q.cut) - d3.pointer(evt)[0]));
    showTip(evt, `<strong>${fmtINR(p.cut)} a month less</strong><br/>${p.cut_pct}% of your spending<br/>Result ${fmtINR(p.final)}`);
  }).on("mouseleave", hideTip);
}

function drawGoalHeat(d) {
  const t = d.heat, { svg, width, height } = vizCanvas("chart-goal-heat", chartH(70 + t.rates.length * 38), { minWidth: 560 }), m = { left: 62, right: 10, top: 10, bottom: 44 };
  const x = d3.scaleBand().domain(t.years).range([m.left, width - m.right]).padding(0.06), y = d3.scaleBand().domain([...t.rates].reverse()).range([m.top, height - m.bottom]).padding(0.08);
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickSize(0).tickFormat((v) => `${v}y`)));
  axisText(svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).tickSize(0).tickFormat((v) => `${v}%`)));
  svg.selectAll(".domain").remove();
  label(svg, width - m.right, height - 6, "Years →   (rows: return per year)", { size: 11, anchor: "end", fill: GOAL.today });
  const color = (p) => (p >= 99.95 ? GOAL.plan : p >= 75 ? GOAL.target : GOAL.cut), depth = (p) => (p >= 99.95 ? 0.45 + Math.min(0.5, (p - 100) / 300) : p >= 75 ? 0.35 + (p - 75) / 60 : 0.25 + (Math.max(0, 75 - p) / 75) * 0.5);
  t.cells.forEach((c) => {
    const mine = c.years === d.goal.years && c.rate === d.goal.return_pct, g = svg.append("g");
    g.append("rect").attr("x", x(c.years)).attr("width", x.bandwidth()).attr("y", y(c.rate)).attr("height", y.bandwidth()).attr("rx", 5).attr("fill", color(c.pct)).attr("fill-opacity", depth(c.pct)).attr("stroke", mine ? GOAL.ink : "none").attr("stroke-width", 3);
    label(g, x(c.years) + x.bandwidth() / 2, y(c.rate) + y.bandwidth() / 2 + 4, c.pct > 999 ? ">999%" : `${Math.max(0, Math.round(c.pct))}%`, { anchor: "middle", size: x.bandwidth() < 44 ? 10 : 12, weight: mine ? 800 : 600 });
    g.style("cursor", "pointer").on("click", () => { hideTip(); const { limits: _limits, ...goal } = goalData.goal; sendGoal({ ...goal, years: c.years, return_pct: c.rate }); })
      .on("mousemove", (evt) => showTip(evt, `<strong>${c.years} years at ${c.rate}%</strong><br/>${fmtINR(c.amount)}<br/>${Math.round(c.pct)}% of the target`)).on("mouseleave", hideTip);
  });
}

// ---------- the goal on every other page ----------
window.renderGoalStrips = async function renderGoalStrips(tabs) {
  if (goalPagesKey !== state.dataVersion || !goalPages) {
    goalPages = await apiGet("/api/goal/pages");
    goalPagesKey = state.dataVersion;
  }
  tabs.forEach((tab) => {
    const section = document.getElementById(`tab-${tab}`), lines = goalPages.pages[tab] || [];
    section?.querySelector(":scope > .goal-strip")?.remove();
    if (!section || !lines.length) return;
    const strip = document.createElement("div");
    strip.className = "goal-strip";
    strip.innerHTML = `<strong>Your goal on this page: ${escapeHtml(fmtCompact(goalPages.amount))} by ${escapeHtml(MONTH_LABEL(goalPages.end))}</strong>${goalPages.reachable ? "" : "<span>Not reachable yet with cuts alone</span>"}<button type="button">Open the plan</button><ul>${lines.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>`;
    strip.querySelector("button").addEventListener("click", () => openTab("goal"));
    const title = section.querySelector(":scope > .print-section-title");
    if (title) title.after(strip); else section.prepend(strip);
  });
};
