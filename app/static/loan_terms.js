/* Loan Tracker and the split of EMIs. The terms are entered in Settings (settings_tab.js). */
const LOAN = { paid: "#10b981", open: "#f43f5e", gap: "#f59e0b", unknown: "#64748b", ink: "#cbd5e1", soft: "#94a3b8" };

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

/* Where Your EMIs Go: for each running loan, what the EMIs so far paid off and what was interest. */
window.drawLoanSplit = function drawLoanSplit(loans) {
  const rows = loans.filter((l) => l.repaid !== null), c = vizCanvas("chart-loan-split", chartH(40 + Math.max(1, rows.length) * 82), { minWidth: 560, empty: rows.length ? null : loans.length ? "No balance is known. Enter the tenure and the interest in Settings, under Loans." : "No running EMI was found." });
  if (!c) return;
  const { svg, width } = c, left = 14, x = d3.scaleLinear().domain([0, d3.max(rows, (l) => l.paid)]).range([0, width - left * 2]), fit = Math.floor((width - left * 2) / 5.9);
  wrapLegend(svg, [{ name: "Paid off the loan", color: LOAN.paid }, { name: "Interest and fees", color: LOAN.gap }], left, 14, width - left);
  rows.forEach((l, i) => {
    const g = svg.append("g"), top = 58 + i * 82, h = 24;
    let at = left;
    label(g, left, top - 8, clip(`${l.loan} · ${l.recorded} EMIs · ${fmtCompact(l.paid)} paid`, Math.floor(fit * 0.85)), { size: 12, weight: 700 });
    [[l.repaid, LOAN.paid], [l.interest_paid, LOAN.gap]].forEach(([v, color]) => {
      const w = x(v);
      if (w < 0.5) return;
      g.append("rect").attr("x", at).attr("width", w).attr("y", top).attr("height", h).attr("fill", color).attr("fill-opacity", 0.85);
      if (w > 96) label(g, at + 8, top + h / 2 + 4, `${fmtCompact(v)} · ${Math.round((v / l.paid) * 100)}%`, { size: 11.5, weight: 700, fill: "#0b1020" });
      else if (w > 52) label(g, at + 6, top + h / 2 + 4, fmtCompact(v), { size: 11, weight: 700, fill: "#0b1020" });
      at += w;
    });
    label(g, left, top + h + 16, clip(`Next EMI: ${fmtINR(l.next_repaid)} off the loan, ${fmtINR(Math.max(0, l.emi - l.next_repaid))} interest · ${fmtCompact(l.left)} still owed${l.asset ? ` · paid for ${l.asset}` : ""}`, fit), { size: 11, fill: LOAN.soft });
    g.append("rect").attr("x", 0).attr("width", width).attr("y", top - 22).attr("height", 74).attr("fill", "transparent");
    g.style("cursor", "pointer").on("click", () => openDrawer({ search: l.loan, ...ALL_TIME }, l.loan)).on("mouseleave", hideTip)
      .on("mousemove", (evt) => showTip(evt, `<strong>${escapeHtml(l.loan)}</strong><br/>EMIs paid ${fmtINR(l.paid)}<br/>Paid off ${fmtINR(l.repaid)}<br/>Interest and fees ${fmtINR(l.interest_paid)}<br/>Still owed ${fmtINR(l.left)}${l.interest_to_come === null ? "" : `<br/>Interest still to come ${fmtINR(l.interest_to_come)}`}${l.received ? `<br/>Received ${fmtINR(l.received)} on ${l.received_on}` : ""}`));
  });
};
