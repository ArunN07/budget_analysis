/* Loan terms: one form for tenure, first EMI, rate, amount, and balance. It is shown on Loans, Goal Planner, and Data & Setup. */
const LOAN = { paid: "#10b981", open: "#f43f5e", gap: "#f59e0b", unknown: "#64748b", ink: "#cbd5e1", soft: "#94a3b8" };

window.loanTermsForm = function loanTermsForm(boxId, loans, afterSave) {
  const box = document.getElementById(boxId);
  if (!loans.length) { box.innerHTML = '<span class="card-hint">No running EMI was found.</span>'; return; }
  const v = (x, k) => x.terms[k] ?? "";
  const hint = (x, k) => ({ tenure: x.tenure ?? "", rate: x.rate, amount: "", left: x.left === null ? "" : Math.round(x.left) }[k]);
  box.innerHTML = loans.map((x, i) => {
    const [year, month] = (x.terms.first_emi || "").split("-"), [autoYear, autoMonth] = x.first_emi.split("-");
    return `<div class="loan-row" data-i="${i}"><span class="goal-loan">${escapeHtml(x.loan)} · ${fmtINR(x.emi)} a month</span>
      <label>Total tenure<span class="goal-two"><input type="number" min="1" max="480" step="1" data-k="tenure" value="${v(x, "tenure")}" placeholder="${hint(x, "tenure") || "?"}"><select data-k="unit" aria-label="Unit of the tenure"><option value="1">months</option><option value="12">years</option></select></span></label>
      <label>First EMI<span class="goal-two"><select data-k="month" aria-label="Month of the first EMI"><option value="">${MONTH_NAMES[Number(autoMonth)]}?</option>${MONTH_NAMES.slice(1).map((m, k) => `<option value="${k + 1}"${Number(month) === k + 1 ? " selected" : ""}>${m}</option>`).join("")}</select><input type="number" min="1990" max="2100" step="1" data-k="year" value="${year || ""}" placeholder="${autoYear}" aria-label="Year of the first EMI"></span></label>
      <label>Interest per year %<input type="number" min="0" max="60" step="0.05" data-k="rate" value="${v(x, "rate")}" placeholder="${hint(x, "rate")}${x.rate_source === "assumed" ? "?" : ""}"></label>
      <label>Amount borrowed<input type="number" min="0" step="any" data-k="amount" value="${v(x, "amount")}" placeholder="optional"></label>
      <label>Still owed today<input type="number" min="0" step="any" data-k="left" value="${v(x, "left")}" placeholder="${hint(x, "left") || "optional"}"></label>
      <button type="button" class="btn" data-act="save">Save</button>${Object.keys(x.terms).length ? '<button type="button" class="btn btn-ghost" data-act="clear">Clear</button>' : ""}
      <span class="goal-msg" role="status">${escapeHtml(x.warning || "")}</span></div>`;
  }).join("");
  box.querySelectorAll(".loan-row").forEach((row) => {
    const x = loans[Number(row.dataset.i)], field = (k) => row.querySelector(`[data-k="${k}"]`), num = (k) => (field(k).value === "" ? null : Number(field(k).value));
    row.querySelector(".goal-msg").classList.toggle("err", Boolean(x.warning));
    const send = async (terms, btn) => {
      const msg = row.querySelector(".goal-msg");
      btn.disabled = true;
      msg.classList.remove("err");
      msg.textContent = "Saving, every page follows…";
      try {
        const res = await fetch("/api/loans/terms", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ loan: x.loan, terms }) });
        if (!res.ok) throw new Error(await readError(res));
        applyMetaState((await res.json()).meta);
        await afterSave();
      } catch (err) {
        msg.classList.add("err");
        msg.textContent = err.message;
        btn.disabled = false;
      }
    };
    row.querySelector('[data-act="save"]').addEventListener("click", (e) => {
      const terms = { tenure: num("tenure") === null ? null : Math.round(num("tenure") * Number(field("unit").value)), rate: num("rate"), amount: num("amount"), left: num("left") };
      const month = num("month"), year = num("year");
      if ((month === null) !== (year === null)) {
        row.querySelector(".goal-msg").classList.add("err");
        row.querySelector(".goal-msg").textContent = "Choose the month and the year of the first EMI, or leave both empty.";
        return;
      }
      if (month) terms.first_emi = `${year}-${String(month).padStart(2, "0")}`;
      // A balance belongs to the month in which it was entered; an unchanged one keeps its month.
      if (terms.left !== null && terms.left === x.terms.left) terms.left_on = x.terms.left_on;
      send(Object.fromEntries(Object.entries(terms).filter(([, value]) => value !== null && value !== undefined)), e.target);
    });
    row.querySelector('[data-act="clear"]')?.addEventListener("click", (e) => send({}, e.target));
    row.querySelectorAll("input").forEach((el) => el.addEventListener("keydown", (e) => { if (e.key === "Enter") row.querySelector('[data-act="save"]').click(); }));
  });
};

/* Loan Tracker: from the first EMI to the last one, with today as a line. */
window.drawLoanTracker = function drawLoanTracker(loans, asOf) {
  const c = vizCanvas("chart-loan-tracker", chartH(66 + loans.length * 74), { minWidth: 560, empty: loans.length ? null : "No running EMI was found." });
  if (!c) return;
  const { svg, width, height } = c, m = { left: 14, right: 30, top: 34, bottom: 28 }, at = (ym) => Number(ym.slice(0, 4)) * 12 + Number(ym.slice(5)) - 1;
  const lo = d3.min(loans, (x) => at(x.first_emi)), known = loans.filter((x) => x.latest_end).map((x) => at(x.latest_end) + 1), hi = Math.max(at(asOf) + 12, ...known);
  const x = d3.scaleLinear().domain([lo, hi]).range([m.left, width - m.right]), y = d3.scaleBand().domain(loans.map((l) => l.loan)).range([m.top, height - m.bottom]).padding(0.08);
  const step = Math.max(1, Math.ceil((hi - lo) / 12 / (width / 80)));
  axisText(svg.append("g").attr("transform", `translate(0,${height - m.bottom})`).call(d3.axisBottom(x).tickValues(d3.range(Math.ceil(lo / 12), Math.floor(hi / 12) + 1, step).map((v) => v * 12)).tickFormat((v) => String(v / 12))));
  wrapLegend(svg, [{ name: "Paid", color: LOAN.paid }, { name: "Still to pay", color: LOAN.open }, { name: "Month without an EMI in your records", color: LOAN.gap }, { name: "End not known", color: LOAN.unknown }], m.left, 14, width - m.left);
  loans.forEach((l) => {
    const g = svg.append("g"), top = y(l.loan) + y.bandwidth() * 0.4, h = Math.min(24, y.bandwidth() * 0.36), now = Math.min(at(l.last.slice(0, 7)) + 1, hi), end = l.latest_end ? at(l.latest_end) + 1 : null, bar = (a, b, color, op) => g.append("rect").attr("x", x(a)).attr("width", Math.max(2, x(b) - x(a))).attr("y", top).attr("height", h).attr("fill", color).attr("fill-opacity", op);
    label(g, m.left, top - 8, `${l.loan} · ${fmtINR(l.emi)} a month`, { size: 12, weight: 700 });
    bar(at(l.first_emi), now, LOAN.paid, 0.85);
    if (end && end > now) bar(now, end, LOAN.open, 0.5);
    if (!end) {
      bar(now, hi, LOAN.unknown, 0.45);
      g.append("path").attr("d", `M${x(hi)},${top - 3}l13,${h / 2 + 3}l-13,${h / 2 + 3}z`).attr("fill", LOAN.unknown);
    }
    l.gaps.slice(0, 60).forEach((ym) => g.append("rect").attr("x", x(at(ym))).attr("width", Math.max(3, x(at(ym) + 1) - x(at(ym)))).attr("y", top).attr("height", h).attr("fill", LOAN.gap));
    const count = l.to_go !== null ? `${l.made} of ${l.tenure} EMIs paid, ${l.to_go} to go` : `${l.recorded} EMIs in your records`;
    const when = !l.latest_end ? "enter the tenure to see the end" : l.earliest_end === l.latest_end ? `ends ${MONTH_LABEL(l.latest_end)}` : `ends between ${MONTH_LABEL(l.earliest_end)} and ${MONTH_LABEL(l.latest_end)}`;
    label(g, m.left, top + h + 14, `${count} · ${when}${l.left === null ? "" : ` · ${l.source === "you" ? "" : "about "}${fmtCompact(l.left)} still owed`}`, { size: 11, fill: LOAN.soft });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", y(l.loan)).attr("height", y.bandwidth()).attr("fill", "transparent");
    g.style("cursor", "pointer").on("click", () => openDrawer({ search: l.loan, ...ALL_TIME }, l.loan)).on("mouseleave", hideTip)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(l.loan)}</strong><br/>First EMI ${MONTH_LABEL(l.first_emi)}<br/>${count}<br/>Interest ${l.rate}% (${l.rate_source === "you" ? "entered" : l.rate_source})${l.left === null ? "" : `<br/>Still owed ${fmtINR(l.left)}`}${l.interest_to_come === null ? "" : `<br/>Interest still to come ${fmtINR(l.interest_to_come)}`}${l.gaps.length ? `<br/>${l.gaps.length} month${l.gaps.length > 1 ? "s" : ""} without an EMI` : ""}`));
  });
  svg.append("line").attr("x1", x(at(asOf) + 1)).attr("x2", x(at(asOf) + 1)).attr("y1", m.top - 4).attr("y2", height - m.bottom).attr("stroke", LOAN.ink).attr("stroke-width", 1.6).attr("stroke-dasharray", "5,4").style("pointer-events", "none");
  label(svg, x(at(asOf) + 1) + 5, m.top + 4, "Today", { size: 10.5, weight: 700 });
};
