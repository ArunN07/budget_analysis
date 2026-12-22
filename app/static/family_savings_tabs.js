/* Family Care & Support Evidence Tab + Monthly Utilization & IT Job Uncertainty Shield (D3.js v7) */
(() => {
  let MEM_COLORS = {};
  const ALLOC_COLORS = { Needs: "#38bdf8", Wants: "#f59e0b", Luxury: "#a78bfa", Savings: "#10b981", Unspent: "#34d399" };
  let _famEvidence = [];
  let _famPrimaryAgg = [];
  let _famFilter = "ALL";
  let _primaryMember = "Primary";

  function drawWrappedLegend(svg, items, startX, maxW, yStart = 12) {
    let cx = startX, cy = yStart, rowsUsed = 1;
    items.forEach(({ label, color, dash }) => {
      const itemW = Math.max(76, String(label).length * 6.4 + 28);
      if (cx > startX && cx + itemW > maxW) {
        cx = startX;
        cy += 16;
        rowsUsed += 1;
      }
      const g = svg.append("g").attr("transform", `translate(${cx},${cy})`);
      if (dash !== undefined) {
        g.append("line").attr("x1", 0).attr("x2", 14).attr("y1", -2).attr("y2", -2).attr("stroke", color).attr("stroke-width", 2.4).attr("stroke-dasharray", dash);
        g.append("text").attr("x", 18).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "10.5px").text(label);
      } else {
        g.append("rect").attr("width", 9).attr("height", 9).attr("y", -7).attr("fill", color).attr("rx", 2);
        g.append("text").attr("x", 13).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "10.5px").text(label);
      }
      cx += itemW;
    });
    return rowsUsed;
  }

  function drawHBarSimple(elId, rows, labelKey, valKey, colorFn, onClick) {
    const el = document.getElementById(elId);
    if (!el) return;
    el.innerHTML = "";
    if (!rows || !rows.length) { el.innerHTML = "<p class='card-hint'>No data in current filter.</p>"; return; }
    const w = Math.max(el.clientWidth || 460, 320), h = Math.max(240, rows.length * 28 + 30);
    const m = { top: 10, right: 82, bottom: 16, left: 172 };
    const maxCh = Math.max(14, Math.floor((m.left - 18) / 6.6));
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const y = d3.scaleBand().domain(rows.map((d) => d[labelKey])).range([m.top, h - m.bottom]).padding(0.24);
    const x = d3.scaleLinear().domain([0, (d3.max(rows, (d) => d[valKey]) || 1) * 1.12]).range([m.left, w - m.right]);
    svg.append("g").attr("transform", `translate(${m.left - 4},0)`).call(d3.axisLeft(y).tickSize(0)).call((g) => g.select(".domain").remove())
      .selectAll("text").attr("fill", "#cbd5e1").style("font-size", "11px").text((t) => (String(t).length > maxCh ? String(t).slice(0, maxCh - 1) + "…" : t));
    const g = svg.append("g").selectAll("g").data(rows).join("g").style("cursor", onClick ? "pointer" : "default")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d[labelKey])}</strong><br/>${fmtINR(d[valKey])}`))
      .on("mouseleave", hideTip).on("click", (_, d) => onClick && onClick(d));
    g.append("rect").attr("x", m.left).attr("y", (d) => y(d[labelKey])).attr("height", y.bandwidth()).attr("rx", 4)
      .attr("width", (d) => Math.max(2, x(d[valKey]) - m.left)).attr("fill", (d, i) => colorFn(d, i));
    g.append("text").attr("x", (d) => x(d[valKey]) + 6).attr("y", (d) => y(d[labelKey]) + y.bandwidth() / 2 + 4)
      .attr("fill", "#e2e8f0").style("font-size", "11px").style("font-weight", "600").text((d) => fmtCompact(d[valKey]));
  }

  function getFilteredEvidenceRows() {
    const q = (document.getElementById("fam-evidence-search")?.value || "").trim().toLowerCase();
    return _famEvidence.filter((r) => {
      if (_famFilter !== "ALL" && r.member !== _famFilter) return false;
      if (q && !(r.category + " " + r.description + " " + r.payee + " " + r.note + " " + r.account).toLowerCase().includes(q)) return false;
      return true;
    });
  }
  function getFilteredPrimaryAggRows() {
    const exLoans = Boolean(document.getElementById("fam-agg-ex-loans")?.checked);
    return exLoans ? _famPrimaryAgg.filter((r) => !r.is_loan) : _famPrimaryAgg;
  }
  window.getFullFamilyEvidenceRows = () => getFilteredEvidenceRows();
  window.getFullPrimaryAggRows = () => getFilteredPrimaryAggRows();

  function _getUrlSortFor(tableId) {
    const raw = new URLSearchParams(window.location.search).get("table_sorts") || "";
    for (const part of raw.split(",")) {
      const [id, c, d] = part.split(":");
      if (id === tableId && Number(d)) return { col: Number(c), dir: Number(d) };
    }
    return null;
  }

  function _sortRowsByKey(rows, keyFn, dir) {
    return [...rows].sort((a, b) => {
      const av = keyFn(a), bv = keyFn(b);
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * dir;
      return String(av ?? "").toLowerCase().localeCompare(String(bv ?? "").toLowerCase()) * dir;
    });
  }

  function renderEvidenceTable(forceAll = false) {
    const tbody = document.querySelector("#table-family-evidence tbody");
    if (!tbody) return;
    let rows = getFilteredEvidenceRows();
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="card-hint">No matching records in current filter.</td></tr>`;
      return;
    }
    if (state.isPrintMode && !forceAll) {
      const s = _getUrlSortFor("table-family-evidence");
      if (s) {
        const keys = [(r) => r.date, (r) => r.member, (r) => r.account, (r) => r.category, (r) => r.description, (r) => -Number(r.amount || 0)];
        if (keys[s.col]) rows = _sortRowsByKey(rows, keys[s.col], s.dir);
      }
    }
    const maxRows = forceAll ? rows.length : (state.isPrintMode ? 20 : 350);
    const displayRows = rows.slice(0, maxRows);
    const truncNote = rows.length > displayRows.length
      ? `<tr><td colspan="6" class="card-hint" style="text-align:center;">Showing top ${displayRows.length.toLocaleString()} of ${rows.length.toLocaleString()} verified records${state.isPrintMode ? " in Full PDF (use panel ↓ Export for Full CSV / Excel / PDF)" : " — use filter pills or search above to narrow results"}.</td></tr>`
      : "";
    tbody.innerHTML = displayRows.map((r) => `
      <tr class="clickable" data-cat="${escapeHtml(r.category)}" data-dt="${r.date}">
        <td>${r.date}</td>
        <td><span class="pill" style="background:${MEM_COLORS[r.member] || "#38bdf8"}22;color:${MEM_COLORS[r.member] || "#38bdf8"}">${escapeHtml(r.member)}</span><br/><span style="color:var(--muted);font-size:10px">via ${escapeHtml(r.matched_in || "Ledger")}</span></td>
        <td>${escapeHtml(r.account)}</td>
        <td>${escapeHtml(r.category)}</td>
        <td><strong>${escapeHtml(r.description)}</strong><br/><span style="color:var(--muted);font-size:11px">${escapeHtml(r.payee)}${r.note ? " · " + escapeHtml(r.note) : ""}</span></td>
        <td class="num ${r.amount >= 0 ? "neg" : "pos"}"><strong>${fmtINR(-r.amount)}</strong></td>
      </tr>`).join("") + truncNote;
    tbody.querySelectorAll("tr.clickable").forEach((tr) => {
      tr.onclick = () => openDrawer({ date: tr.dataset.dt, category: tr.dataset.cat, flow: "expense" }, `${tr.dataset.dt} · ${tr.dataset.cat}`);
    });
  }
  window.renderFullFamilyEvidenceForPrint = () => renderEvidenceTable(true);
  window.restoreFamilyEvidenceAfterPrint = () => renderEvidenceTable(false);

  function drawMemberDonut(items, total) {
    const el = document.getElementById("chart-fam-donut");
    el.innerHTML = "";
    if (!items.length) { el.innerHTML = "<p class='card-hint'>No family care records in current filter.</p>"; return; }
    const w = Math.max(el.clientWidth || 440, 320), h = 320, r = Math.min(w, h) / 2 - 28;
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const g = svg.append("g").attr("transform", `translate(${w / 2},${h / 2})`);
    const pie = d3.pie().value((d) => d.amount).sort(null).padAngle(0.02);
    const arc = d3.arc().innerRadius(r * 0.56).outerRadius(r).cornerRadius(5);
    g.append("text").attr("text-anchor", "middle").attr("dy", "-0.3em").attr("fill", "#8fa1c2").style("font-size", "11px").text("FAMILY CARE");
    g.append("text").attr("text-anchor", "middle").attr("dy", "0.95em").attr("fill", "#e6edf7").style("font-size", "18px").style("font-weight", "700").text(fmtCompact(total));
    g.selectAll("path").data(pie(items)).join("path").attr("d", arc)
      .attr("fill", (d) => MEM_COLORS[d.data.member] || "#38bdf8").attr("stroke", "#0b1020").attr("stroke-width", 1.5).style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.data.member)}</strong><br/>${fmtINR(d.data.amount)} (${((d.data.amount / (total || 1)) * 100).toFixed(1)}%) · ${d.data.count} txns`))
      .on("mouseleave", hideTip)
      .on("click", (_, d) => {
        _famFilter = d.data.member;
        document.querySelectorAll("#fam-member-pills .viz-pill").forEach((b) => b.classList.toggle("active", b.dataset.mem === _famFilter));
        renderEvidenceTable();
      });
  }

  function drawShwethaTimeline(rows) {
    const el = document.getElementById("chart-fam-shwetha-tl");
    el.innerHTML = "";
    if (!rows.length) { el.innerHTML = "<p class='card-hint'>No timeline records found.</p>"; return; }
    const w = Math.max(el.clientWidth || 500, 340), h = 320, m = { top: 20, right: 64, bottom: 38, left: 60 };
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scaleBand().domain(rows.map((d) => d.ym)).range([m.left, w - m.right]).padding(0.22);
    const yBar = d3.scaleLinear().domain([0, (d3.max(rows, (d) => d.monthly) || 1) * 1.15]).nice().range([h - m.bottom, m.top]);
    const yCum = d3.scaleLinear().domain([0, (d3.max(rows, (d) => d.cumulative) || 1) * 1.08]).nice().range([h - m.bottom, m.top]);
    const step = Math.max(1, Math.ceil((rows.length * 64) / Math.max(180, w - m.left - m.right)));
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(rows.filter((_, i) => i % step === 0).map((d) => d.ym))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(yBar).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${w - m.right},0)`).call(d3.axisRight(yCum).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#10b981").style("font-size", "10px");
    svg.append("g").selectAll("rect").data(rows).join("rect")
      .attr("x", (d) => x(d.ym)).attr("y", (d) => yBar(d.monthly)).attr("width", x.bandwidth()).attr("height", (d) => Math.max(1, yBar(0) - yBar(d.monthly)))
      .attr("fill", "#f43f5e").attr("fill-opacity", 0.65).attr("rx", 2).style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym}</strong><br/>Monthly: <span class="neg">${fmtINR(d.monthly)}</span><br/>Cumulative: <span class="pos">${fmtINR(d.cumulative)}</span>`))
      .on("mouseleave", hideTip).on("click", (_, d) => openDrawer({ ym: d.ym, member: _primaryMember, flow: "expense" }, `${_primaryMember} · ${d.ym}`));
    svg.append("path").datum(rows).attr("fill", "none").attr("stroke", "#10b981").attr("stroke-width", 2.4)
      .attr("d", d3.line().x((d) => x(d.ym) + x.bandwidth() / 2).y((d) => yCum(d.cumulative)).curve(d3.curveMonotoneX));
  }
  function drawStackedBars(elId, rows, xKey, keys, colorMap, isPct = false) {
    const el = document.getElementById(elId);
    if (!el) return;
    el.innerHTML = "";
    if (!rows || !rows.length || !keys || !keys.length) { el.innerHTML = "<p class='card-hint'>No data available.</p>"; return; }
    const w = Math.max(el.clientWidth || 500, 340);
    const estLegendW = keys.reduce((s, k) => s + Math.max(76, String(k).length * 6.4 + 28), 0);
    const legendRows = estLegendW > (w - 72) ? 2 : 1;
    const h = 320 + (legendRows - 1) * 16;
    const m = { top: 24 + (legendRows - 1) * 16, right: 16, bottom: 42, left: 56 };
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const stack = d3.stack().keys(keys)(rows);
    const x = d3.scaleBand().domain(rows.map((d) => String(d[xKey]))).range([m.left, w - m.right]).padding(0.24);
    const maxY = isPct ? 100 : (d3.max(stack, (s) => d3.max(s, (d) => d[1])) || 1) * 1.1;
    const y = d3.scaleLinear().domain([0, maxY]).nice().range([h - m.bottom, m.top]);
    const avgLblPx = Math.max(46, d3.max(rows, (d) => String(d[xKey]).length) * 6.8 + 14);
    const step = Math.max(1, Math.ceil((rows.length * avgLblPx) / Math.max(180, w - m.left - m.right)));
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(rows.filter((_, i) => i % step === 0).map((d) => String(d[xKey])))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => (isPct ? `${v}%` : fmtCompact(v)))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").selectAll("g").data(stack).join("g").attr("fill", (s) => colorMap[s.key] || "#38bdf8")
      .selectAll("rect").data((s) => s.map((d) => ({ ...d, key: s.key }))).join("rect")
      .attr("x", (d) => x(String(d.data[xKey]))).attr("y", (d) => y(d[1])).attr("width", x.bandwidth()).attr("height", (d) => Math.max(0, y(d[0]) - y(d[1]))).attr("rx", 2)
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.data[xKey]} · ${escapeHtml(d.key)}</strong><br/>${isPct ? (d[1] - d[0]).toFixed(1) + "%" : fmtINR(d[1] - d[0])}`))
      .on("mouseleave", hideTip);
    drawWrappedLegend(svg, keys.map((k) => ({ label: k, color: colorMap[k] || "#38bdf8" })), m.left, w - m.right, 12);
  }

  function drawPrimaryLoanChart(rows) {
    const el = document.getElementById("chart-fam-loans");
    if (!el) return;
    el.innerHTML = "";
    if (!rows || !rows.length) { el.innerHTML = "<p class='card-hint'>No Loan To / Loan From transactions recorded.</p>"; return; }
    const w = Math.max(el.clientWidth || 640, 340), h = 310, m = { top: 30, right: 64, bottom: 40, left: 60 };
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x0 = d3.scaleBand().domain(rows.map((d) => d.ym)).range([m.left, w - m.right]).padding(0.22);
    const x1 = d3.scaleBand().domain(["loan_to", "loan_from"]).range([0, x0.bandwidth()]).padding(0.1);
    const maxBar = d3.max(rows, (d) => Math.max(d.loan_to, d.loan_from)) || 1;
    const yBar = d3.scaleLinear().domain([0, maxBar * 1.15]).nice().range([h - m.bottom, m.top]);
    const netExt = d3.extent([...rows.map((d) => d.cumulative_net), 0]);
    const yNet = d3.scaleLinear().domain([netExt[0] * 1.15, (netExt[1] || 1) * 1.15]).nice().range([h - m.bottom, m.top]);
    const step = Math.max(1, Math.ceil((rows.length * 64) / Math.max(180, w - m.left - m.right)));
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x0).tickValues(rows.filter((_, i) => i % step === 0).map((d) => d.ym))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(yBar).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${w - m.right},0)`).call(d3.axisRight(yNet).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#f59e0b").style("font-size", "10px");
    const g = svg.append("g").selectAll("g").data(rows).join("g").attr("transform", (d) => `translate(${x0(d.ym)},0)`).style("cursor", "pointer")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.ym} · ${escapeHtml(_primaryMember)} Loans</strong><br/>Loan To (Lent): <span class="neg">${fmtINR(d.loan_to)}</span><br/>Loan From (Returned): <span class="pos">${fmtINR(d.loan_from)}</span><br/>Cumulative Net: <span class="warn">${fmtINR(d.cumulative_net)}</span>`))
      .on("mouseleave", hideTip)
      .on("click", (_, d) => openDrawer({ ym: d.ym, member: _primaryMember, kind: "loan", exclude_loans: "false" }, `${_primaryMember} Loans · ${d.ym}`));
    g.append("rect").attr("x", x1("loan_to")).attr("y", (d) => yBar(d.loan_to)).attr("width", x1.bandwidth()).attr("height", (d) => Math.max(0, yBar(0) - yBar(d.loan_to))).attr("fill", "#f43f5e").attr("rx", 2);
    g.append("rect").attr("x", x1("loan_from")).attr("y", (d) => yBar(d.loan_from)).attr("width", x1.bandwidth()).attr("height", (d) => Math.max(0, yBar(0) - yBar(d.loan_from))).attr("fill", "#10b981").attr("rx", 2);
    svg.append("path").datum(rows).attr("fill", "none").attr("stroke", "#f59e0b").attr("stroke-width", 2.2).attr("stroke-dasharray", "4,3")
      .attr("d", d3.line().x((d) => x0(d.ym) + x0.bandwidth() / 2).y((d) => yNet(d.cumulative_net)).curve(d3.curveMonotoneX));
    drawWrappedLegend(svg, [{ label: "Loan To (Lent)", color: "#f43f5e" }, { label: "Loan From (Returned)", color: "#10b981" }, { label: "Cumulative Net", color: "#f59e0b", dash: "4,3" }], m.left, w - m.right, 12);
  }

  function renderPrimaryAggTable() {
    const tbody = document.querySelector("#table-family-primary-agg tbody");
    if (!tbody) return;
    let filtered = getFilteredPrimaryAggRows();
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="card-hint">No transactions for ${escapeHtml(_primaryMember)} in current filter.</td></tr>`;
      return;
    }
    if (state.isPrintMode) {
      const s = _getUrlSortFor("table-family-primary-agg");
      if (s) {
        const keys = [(r) => r.account, (r) => r.category, (r) => r.kind, (r) => r.tx_count, (r) => r.outflow, (r) => r.inflow, (r) => r.net_paid];
        if (keys[s.col]) filtered = _sortRowsByKey(filtered, keys[s.col], s.dir);
      }
    }
    const maxR = state.isPrintMode ? 20 : 300;
    const rows = filtered.slice(0, maxR);
    const noteRow = filtered.length > rows.length
      ? `<tr><td colspan="7" class="card-hint" style="text-align:center;">Showing top ${rows.length} of ${filtered.length} grouped entries (use panel ↓ Export for Full CSV / Excel / PDF).</td></tr>`
      : "";
    tbody.innerHTML = rows.map((r) => `
      <tr class="clickable" data-acc="${escapeHtml(r.account)}" data-cat="${escapeHtml(r.category)}">
        <td>${escapeHtml(r.account)}</td>
        <td><strong>${escapeHtml(r.category)}</strong></td>
        <td><span class="pill">${escapeHtml(r.kind)}</span></td>
        <td class="num">${r.tx_count}</td>
        <td class="num neg">${fmtINR(r.outflow)}</td>
        <td class="num pos">${r.inflow > 0 ? fmtINR(r.inflow) : "—"}</td>
        <td class="num ${r.net_paid >= 0 ? "neg" : "pos"}"><strong>${fmtINR(r.net_paid)}</strong></td>
      </tr>`).join("") + noteRow;
    tbody.querySelectorAll("tr.clickable").forEach((tr) => {
      tr.onclick = () => openDrawer({ account: tr.dataset.acc, category: tr.dataset.cat, member: _primaryMember, exclude_loans: "false" }, `${_primaryMember} · ${tr.dataset.acc} · ${tr.dataset.cat}`);
    });
  }

  window.renderFamilyCareTab = async function renderFamilyCareTab() {
    let data;
    try {
      data = await apiGet(`/api/family-care?${queryParams()}`);
    } catch (err) {
      const box = document.getElementById("family-summary-notes");
      if (box) box.innerHTML = `<div class="issue-card critical"><strong>Failed to load Family Care data:</strong> ${escapeHtml(err.message || String(err))}</div>`;
      return;
    }
    const k = data.kpis || {};
    const members = data.members || [];
    _primaryMember = data.primary_member || "Primary";
    const primColor = (members.find((m) => m.name === _primaryMember) || {}).color || "#f43f5e";
    MEM_COLORS = Object.fromEntries(members.map((m) => [m.name, m.color || "#38bdf8"]));
    _famEvidence = data.evidence_ledger || [];
    _famPrimaryAgg = data.primary_aggregated || [];

    // Dynamically update section headings from profile members
    const secNames = (data.secondary_members || []).join(" & ") || "Other Family Members";
    const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
    setText("fam-focus-title", `${_primaryMember} — Financial Support & Loan Transparency Summary`);
    setText("fam-focus-cats-title", `${_primaryMember} — Category Breakdown (Net Direct Care)`);
    setText("fam-focus-tl-title", `${_primaryMember} — Monthly & Cumulative Care Trajectory (All-Time)`);
    setText("fam-focus-descs-title", `${_primaryMember} — Top Descriptions Breakdown (Net of Returns)`);
    setText("fam-others-title", `${secNames} — Direct Care Breakdown`);
    setText("fam-loan-tl-title", `${_primaryMember} — Loan To vs. Loan From Timeline (All-Time)`);
    setText("fam-agg-title", `${_primaryMember} — Aggregated Summary (Account · Category · Kind)`);

    document.getElementById("family-kpis").innerHTML =
      `<div class="kpi"><div class="kpi-label">Total Family Care (Net)</div><div class="kpi-value info">${fmtINR(k.total_family_care)}</div><div class="kpi-sub">${k.family_pct_income}% of income (filtered)</div></div>` +
      members.map((m) => `
        <div class="kpi" style="border-top:3px solid ${m.color}">
          <div class="kpi-label">${escapeHtml(m.name)}</div>
          <div class="kpi-value" style="color:${m.color}">${fmtINR(m.spend)}</div>
          <div class="kpi-sub">${m.tx_count} txns · All-Time ${fmtCompact(m.all_time_spend)}</div>
        </div>`).join("");

    document.getElementById("family-summary-notes").innerHTML = `
      <div class="issue-card" style="border-left-color:${primColor};margin-bottom:6px;">
        <strong>All-Time Direct Care for ${escapeHtml(_primaryMember)} (Net of Returns):</strong>
        Gross Paid <strong>${fmtINR(k.primary_all_gross)}</strong> − Returned <span class="pos">${fmtINR(k.primary_all_returned)}</span> = <span class="info"><strong>${fmtINR(k.primary_all_time)}</strong></span> across <strong>${k.primary_all_count}</strong> verified transactions (excluding internal transfers &amp; loans).
      </div>
      <div class="issue-card" style="border-left-color:var(--accent);margin-bottom:0;">
        <strong>${escapeHtml(_primaryMember)} Loan Ledger (Selected Scope):</strong> Lent (Loan To) <strong>${fmtINR(k.primary_loan_to)}</strong> · Returned (Loan From) <span class="pos">${fmtINR(k.primary_loan_from)}</span> · Net Balance <strong>${fmtINR(k.primary_net_loan)}</strong>.
      </div>
    `;

    const memberNames = members.map((m) => m.name);
    drawMemberDonut(data.member_share || [], k.total_family_care || 1);
    drawHBarSimple("chart-fam-shwetha-cats", data.primary_categories || [], "category", "amount", () => primColor, (d) => openDrawer({ category: d.category, member: _primaryMember, flow: "expense" }, `${_primaryMember} · ${d.category}`));
    drawHBarSimple("chart-fam-shwetha-descs", data.primary_descriptions || [], "description", "amount", () => primColor, (d) => {
      _famFilter = _primaryMember;
      document.querySelectorAll("#fam-member-pills .viz-pill").forEach((b) => b.classList.toggle("active", b.dataset.mem === _famFilter));
      const srchEl = document.getElementById("fam-evidence-search");
      if (srchEl) srchEl.value = d.description;
      renderEvidenceTable();
      document.getElementById("table-family-evidence")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    drawShwethaTimeline(data.primary_timeline || []);
    drawStackedBars("chart-fam-yearly", data.yearly_by_member || [], "year", memberNames, MEM_COLORS, false);
    drawHBarSimple("chart-fam-parents", data.other_members_categories || [], "category", "amount", (d) => d.color || "#38bdf8", (d) => openDrawer({ category: d.raw_category, member: d.member, flow: "expense" }, d.category));
    drawPrimaryLoanChart(data.primary_loan_timeline || []);
    renderPrimaryAggTable();
    const aggExCb = document.getElementById("fam-agg-ex-loans");
    if (aggExCb) aggExCb.onchange = () => renderPrimaryAggTable();

    const pillsBox = document.getElementById("fam-member-pills");
    if (pillsBox) {
      if (_famFilter !== "ALL" && !memberNames.includes(_famFilter)) _famFilter = "ALL";
      pillsBox.innerHTML = `<button class="viz-pill ${_famFilter === "ALL" ? "active" : ""}" data-mem="ALL">All Family</button>` +
        memberNames.map((n) => `<button class="viz-pill ${_famFilter === n ? "active" : ""}" data-mem="${escapeHtml(n)}">${escapeHtml(n)}</button>`).join("");
      pillsBox.querySelectorAll(".viz-pill").forEach((b) => {
        b.onclick = () => {
          pillsBox.querySelectorAll(".viz-pill").forEach((x) => x.classList.remove("active"));
          b.classList.add("active");
          _famFilter = b.dataset.mem;
          renderEvidenceTable();
        };
      });
    }
    renderEvidenceTable();
    const srch = document.getElementById("fam-evidence-search");
    if (srch) srch.oninput = () => renderEvidenceTable();
  };
  window.renderBucketsUtilizationExtras = async function renderBucketsUtilizationExtras() {
    const data = await apiGet(`/api/utilization-savings?${queryParams()}`);
    drawStackedBars("chart-util-weekly", data.weekly_pattern || [], "week", ["Needs", "Wants", "Luxury", "Savings"], ALLOC_COLORS, false);
    drawStackedBars("chart-util-alloc24", data.monthly_allocation || [], "ym", ["Needs", "Wants", "Luxury", "Savings", "Unspent"], ALLOC_COLORS, true);
  };

  function drawBlueprintBars(rows) {
    const el = document.getElementById("chart-it-blueprint");
    if (!el) return;
    el.innerHTML = "";
    if (!rows.length) { el.innerHTML = "<p class='card-hint'>No data available.</p>"; return; }
    const w = Math.max(el.clientWidth || 480, 320), h = 310, m = { top: 28, right: 16, bottom: 48, left: 58 };
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x0 = d3.scaleBand().domain(rows.map((d) => d.bucket)).range([m.left, w - m.right]).padding(0.26);
    const x1 = d3.scaleBand().domain(["actual", "target"]).range([0, x0.bandwidth()]).padding(0.14);
    const y = d3.scaleLinear().domain([0, (d3.max(rows, (d) => Math.max(d.actual, d.target)) || 1) * 1.14]).nice().range([h - m.bottom, m.top]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x0)).selectAll("text")
      .attr("fill", "#cbd5e1").style("font-size", "10px").attr("transform", "rotate(-12)").style("text-anchor", "end");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(4).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    const g = svg.append("g").selectAll("g").data(rows).join("g").attr("transform", (d) => `translate(${x0(d.bucket)},0)`);
    g.append("rect").attr("x", x1("actual")).attr("y", (d) => y(d.actual)).attr("width", x1.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.actual))).attr("fill", "#f43f5e").attr("rx", 4)
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.bucket)}</strong><br/>Actual (12M Avg): ${fmtINR(d.actual)}/mo<br/>IT-Safe Target: ${fmtINR(d.target)}/mo`)).on("mouseleave", hideTip);
    g.append("rect").attr("x", x1("target")).attr("y", (d) => y(d.target)).attr("width", x1.bandwidth()).attr("height", (d) => Math.max(0, y(0) - y(d.target))).attr("fill", "#10b981").attr("rx", 4)
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${escapeHtml(d.bucket)}</strong><br/>IT-Safe Target: ${fmtINR(d.target)}/mo<br/>Actual (12M Avg): ${fmtINR(d.actual)}/mo`)).on("mouseleave", hideTip);
    const lg = svg.append("g").attr("transform", `translate(${m.left},12)`);
    [["Your 12M Actual", "#f43f5e"], ["IT-Safe Blueprint", "#10b981"]].forEach(([lbl, col], i) => {
      const it = lg.append("g").attr("transform", `translate(${i * 150},0)`);
      it.append("rect").attr("width", 9).attr("height", 9).attr("y", -7).attr("fill", col).attr("rx", 2);
      it.append("text").attr("x", 13).attr("y", 1).attr("fill", "#cbd5e1").style("font-size", "10.5px").text(lbl);
    });
  }
  window.renderCoachItShieldExtras = async function renderCoachItShieldExtras() {
    const data = await apiGet(`/api/utilization-savings?${queryParams()}`);
    const sh = data.it_shield || {};
    drawHBarSimple("chart-it-runway", sh.runway_bars || [], "label", "amount", (d, i) => (d.kind === "actual" ? "#38bdf8" : ["#f59e0b", "#10b981", "#818cf8"][i - 1] || "#10b981"));
    drawBlueprintBars(sh.salary_blueprint || []);

    const el = document.getElementById("chart-it-stepup");
    if (!el) return;
    el.innerHTML = "";
    const rows = sh.stepup_24m || [];
    if (!rows.length) { el.innerHTML = "<p class='card-hint'>No data available.</p>"; return; }
    const w = Math.max(el.clientWidth || 720, 360), h = 310, m = { top: 28, right: 20, bottom: 36, left: 64 };
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} ${h}`).style("width", "100%");
    const x = d3.scalePoint().domain(rows.map((d) => d.month)).range([m.left, w - m.right]);
    const maxV = d3.max(rows, (d) => Math.max(d.stepup_habit, d.current_habit, d.shield_12m)) || 1;
    const y = d3.scaleLinear().domain([0, maxV * 1.12]).nice().range([h - m.bottom, m.top]);
    svg.append("g").attr("transform", `translate(0,${h - m.bottom})`).call(d3.axisBottom(x).tickValues(rows.filter((_, i) => i % 3 === 0).map((d) => d.month))).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    svg.append("g").attr("transform", `translate(${m.left},0)`).call(d3.axisLeft(y).ticks(5).tickFormat(fmtCompact)).selectAll("text").attr("fill", "#94a3b8").style("font-size", "10px");
    const lines = [
      { key: "shield_12m", label: "Layoff Shield Target", color: "#f59e0b", dash: "5,4" },
      { key: "current_habit", label: "Current Savings Pace", color: "#f43f5e", dash: "4,3" },
      { key: "stepup_habit", label: "Step-Up Savings Habit", color: "#10b981", dash: null },
    ];
    lines.forEach((s) => {
      svg.append("path").datum(rows).attr("fill", "none").attr("stroke", s.color).attr("stroke-width", s.key === "stepup_habit" ? 2.6 : 2).attr("stroke-dasharray", s.dash)
        .attr("d", d3.line().x((d) => x(d.month)).y((d) => y(d[s.key])).curve(d3.curveMonotoneX));
    });
    drawWrappedLegend(svg, lines.map((s) => ({ label: s.label, color: s.color, dash: s.dash || "" })), m.left, w - m.right, 12);
    svg.append("g").selectAll("circle").data(rows).join("circle").attr("cx", (d) => x(d.month)).attr("cy", (d) => y(d.stepup_habit)).attr("r", 3.5).attr("fill", "#10b981")
      .on("mousemove", (evt, d) => showTip(evt, `<strong>${d.month} (Save Rate: ${d.step_rate_pct}%)</strong><br/>Step-Up Balance: <span class="pos">${fmtINR(d.stepup_habit)}</span><br/>Current Pace: ${fmtINR(d.current_habit)}<br/>12M Shield: ${fmtINR(d.shield_12m)}`)).on("mouseleave", hideTip);
  };
})();
