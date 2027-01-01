/* Panel exports. PDF and PNG are A4 landscape pages drawn by the report engine (print_layout.js); CSV, Excel, and SVG are made here. */
(() => {
  /** File name of a panel. The name of a part, such as "(Table 1)", is shortened on its own, or every part of a card with a long title gets the same name. */
  const slugify = (s) => {
    const [, title, caption, number] = String(s || "").match(/^(.*?)(?: — ([^—]*)| \(((?:Table|Chart) \d+)\))?$/s);
    return [title, caption || number].map((t) => (t || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_/, "").slice(0, 48).replace(/_$/, "")).filter(Boolean).join("_") || "panel";
  };
  const paperText = (t) => t.replace(/\s*[([—–·]\s*click\b.*$/i, "").trim(); // "Click…" means nothing outside the app.
  const todayStr = () => new Date().toISOString().slice(0, 10);

  function triggerDownload(blob, filename) {
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    // Safari reads the blob after the click returns, so it must stay valid for a while.
    setTimeout(() => URL.revokeObjectURL(u), 60000);
  }
  window.downloadBlob = triggerDownload;

  function cloneThemedSvg(svg) {
    const clone = svg.cloneNode(true);
    const vb = svg.viewBox?.baseVal;
    const w = (vb && vb.width) || svg.clientWidth || 720;
    const h = (vb && vb.height) || svg.clientHeight || 360;
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    if (!clone.getAttribute("viewBox")) clone.setAttribute("viewBox", `0 0 ${w} ${h}`);
    clone.setAttribute("preserveAspectRatio", "xMidYMid meet");
    clone.setAttribute("width", String(w));
    clone.setAttribute("height", String(h));
    // Inline computed fill/stroke/font styles so Light & Dark themes export faithfully
    const origEls = svg.querySelectorAll("*");
    const cloneEls = clone.querySelectorAll("*");
    for (let i = 0; i < origEls.length && i < cloneEls.length; i++) {
      const cs = getComputedStyle(origEls[i]);
      const tag = origEls[i].tagName.toLowerCase();
      if (tag === "text") {
        if (/click/i.test(cloneEls[i].textContent)) cloneEls[i].textContent = cloneEls[i].textContent.replace(/\s*·?\s*click.*$/i, "");
        cloneEls[i].setAttribute("fill", cs.fill);
        cloneEls[i].setAttribute("font-family", cs.fontFamily);
        cloneEls[i].setAttribute("font-size", cs.fontSize);
        cloneEls[i].setAttribute("font-weight", cs.fontWeight);
      } else if (["path", "line", "rect", "circle", "ellipse", "polygon", "polyline"].includes(tag)) {
        if (cs.fill && cs.fill !== "none") cloneEls[i].setAttribute("fill", cs.fill);
        if (cs.stroke && cs.stroke !== "none") cloneEls[i].setAttribute("stroke", cs.stroke);
      }
    }
    const bg = getComputedStyle(document.documentElement).getPropertyValue("--card").trim() || "#111827";
    const bgRect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    bgRect.setAttribute("width", String(w));
    bgRect.setAttribute("height", String(h));
    bgRect.setAttribute("fill", bg);
    clone.insertBefore(bgRect, clone.firstChild);
    return { clone, w, h, bg };
  }

  /** The adviser's note and the guide of a panel as "Name: text" lines. */
  const textLines = (card, selector) => [...(card.closest(".card") || card).querySelectorAll(`${selector} > div`)].map((d) => d.textContent.trim());

  /** Key-figure tiles as label, value, and context. */
  const figuresOf = (card) => [...card.querySelectorAll(".kpi, .insight-card")]
    .map((k) => [".kpi-label", ".kpi-value, .insight-metric", ".kpi-sub"].map((sel) => k.querySelector(sel)?.textContent.replace(/\s+/g, " ").trim() || ""));

  /** The whole panel as one SVG: title, scope, figures, charts, then the notes. At least as tall as A4 landscape. */
  function composeSvg(card, title) {
    const parts = [...card.querySelectorAll("svg:not(.exp-ico)")].map(cloneThemedSvg), figures = parts.length ? [] : figuresOf(card);
    if (!parts.length && !figures.length) throw new Error("This panel has no chart to export for the current filters.");
    const NS = "http://www.w3.org/2000/svg", css = getComputedStyle(document.documentElement), color = (name) => css.getPropertyValue(name).trim();
    const font = getComputedStyle(document.body).fontFamily, w = Math.max(900, ...parts.map((p) => p.w)), pad = 14, unit = w / 900; // Text grows with the picture.
    const out = document.createElementNS(NS, "svg"), pen = document.createElement("canvas").getContext("2d");
    const add = (tag, attrs, text) => {
      const el = document.createElementNS(NS, tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
      if (text) el.textContent = text;
      out.appendChild(el);
      return el;
    };
    const wrap = (text, size, width, weight = 400) => {
      pen.font = `${weight} ${size}px ${font}`;
      return text.split(/\s+/).reduce((lines, word) => {
        const line = lines.length ? `${lines[lines.length - 1]} ${word}` : word;
        if (lines.length && pen.measureText(line).width <= width) lines[lines.length - 1] = line;
        else lines.push(word);
        return lines;
      }, []);
    };
    const write = (text, y, size, fill, weight = 400) => {
      const lines = wrap(text, size, w - pad * 2, weight);
      lines.forEach((line, i) => add("text", { x: pad, y: y + i * size * 1.4, fill, "font-size": size, "font-weight": weight, "font-family": font }, line));
      return y + lines.length * size * 1.4;
    };
    const bg = add("rect", { width: w, fill: color("--card") });
    let y = write(title, 26 * unit, 17 * unit, color("--text"), 700);
    const scope = (card.closest(".card") || card).querySelector(".scope-badge")?.textContent.trim() || "";
    y = write(`${scope}${scope ? " · " : ""}${todayStr()}`, y - 2, 11.5 * unit, color("--muted")) + 4;
    const notes = [[".advisor-note", "--text"], [".panel-summary", "--muted"]].map(([selector, fill]) => ({ fill: color(fill), lines: textLines(card, selector) }));
    const noteHeight = notes.reduce((sum, n) => sum + 6 + n.lines.reduce((h, t) => h + wrap(t, 12.5 * unit, w - pad * 2).length * 17.5 * unit + 4, 0), 30);
    // Enlarge the charts as far as the A4 shape allows.
    const free = w / Math.SQRT2 - y - noteHeight - parts.length * 10, k = Math.max(1, Math.min((w - pad * 2) / Math.max(1, ...parts.map((p) => p.w)), free / Math.max(1, parts.reduce((sum, p) => sum + p.h, 0))));
    parts.forEach((p) => {
      Object.entries({ x: (w - p.w * k) / 2, y, width: p.w * k, height: p.h * k }).forEach(([name, v]) => p.clone.setAttribute(name, String(v)));
      out.appendChild(p.clone);
      y += p.h * k + 10;
    });
    const cols = 3, tile = (w - pad * 2 - 10 * (cols - 1)) / cols;
    figures.forEach(([name, value, sub], i) => {
      const x = pad + (i % cols) * (tile + 10), top = y + Math.floor(i / cols) * 116;
      add("rect", { x, y: top, width: tile, height: 106, rx: 8, fill: color("--bg-elev"), stroke: color("--border") });
      add("text", { x: x + 12, y: top + 22, fill: color("--muted"), "font-size": 11.5, "font-family": font }, name);
      add("text", { x: x + 12, y: top + 50, fill: color("--text"), "font-size": 22, "font-weight": 700, "font-family": font }, value);
      wrap(sub, 11.5, tile - 24).slice(0, 3).forEach((line, k) => add("text", { x: x + 12, y: top + 69 + k * 15, fill: color("--muted"), "font-size": 11.5, "font-family": font }, line));
    });
    if (figures.length) y += Math.ceil(figures.length / cols) * 116;
    y += 14 * unit;
    notes.forEach((n) => {
      n.lines.forEach((line) => { y = write(line, y, 12.5 * unit, n.fill) + 4; });
      y += 6;
    });
    const h = Math.max(y + 8, w / Math.SQRT2);
    bg.setAttribute("height", String(h));
    Object.entries({ xmlns: NS, width: w, height: h, viewBox: `0 0 ${w} ${h}` }).forEach(([k, v]) => out.setAttribute(k, String(v)));
    return { xml: new XMLSerializer().serializeToString(out), w, h };
  }

  function exportChartSvg(card, title) {
    triggerDownload(new Blob([composeSvg(card, title).xml], { type: "image/svg+xml;charset=utf-8" }), `${slugify(title)}_${todayStr()}.svg`);
  }

  /** PNG made by this browser. Used when no Chrome-family browser is installed, for example on a Mac with only Safari. */
  async function drawPng(card, title) {
    const { xml, w, h } = composeSvg(card, title);
    const url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }));
    try {
      const img = new Image();
      img.src = url;
      await img.decode(); // Safari can fire onload before an SVG is ready to draw.
      const scale = 2, canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
      if (!blob) throw new Error("The browser could not create the image.");
      triggerDownload(blob, `${slugify(title)}_${todayStr()}.png`);
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function whileBusy(btn, work) {
    const html = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = "…";
    try { await work(); } finally { btn.disabled = false; btn.innerHTML = html; }
  }

  /** One panel, or one part of it, as an A4 landscape page with its notes. */
  async function exportPanel(kind, target, title, btn) {
    const part = !target.matches(".card"), id = target.id || target.querySelector("[id]").id;
    const qs = reportQuery({ tab: state.activeTab, view: window.currentPageView(), panel: id, part: String(part) });
    if (!state.canExportPdf) {
      if (kind === "png") return drawPng(target, title);
      if (!window.open(`/?print_mode=1&browser_print=1&${qs}`, "_blank")) throw new Error("Your browser blocked the print window. Allow pop-ups for this page and try again.");
      return undefined;
    }
    return whileBusy(btn, async () => {
      const res = await fetch(`/api/${kind === "png" ? "export-page-png" : "export-pdf"}?${qs}`);
      if (!res.ok) throw new Error(await readError(res));
      triggerDownload(await res.blob(), `${slugify(title)}_${todayStr()}.${kind}`);
    });
  }

  const plain = (s) => String(s ?? "").replace(/\s+/g, " ").trim();
  /** The text of a cell. data-value: what an input in the cell stands for. data-not-in-sheet: a label that only decorates another value; Excel and CSV leave it out. */
  function cellText(td, forSheet = false) {
    if (td.dataset.value !== undefined || !forSheet || !td.querySelector("[data-not-in-sheet]")) return plain(td.dataset.value ?? td.innerText);
    const copy = td.cloneNode(true);
    copy.querySelectorAll("[data-not-in-sheet]").forEach((el) => el.remove());
    return plain(copy.textContent);
  }
  const headersOf = (table) => [...table.querySelectorAll("thead th")].map((th) => th.textContent.replace(/[⇅▲▼]/g, "").trim());
  /** One entry for every column: a wide cell is followed by empty ones, or the cells after it move to the left. */
  const perColumn = (tr, read, empty) => [...tr.querySelectorAll("td")].flatMap((td) => [read(td), ...Array(td.colSpan - 1).fill(empty)]);
  /** The rows as they stand on the page, without the line that says "nothing found". */
  const shownRows = (table) => [...table.querySelectorAll("tbody tr")].filter((tr) => !tr.querySelector("td[colspan]") || tr.querySelectorAll("td").length > 1);

  /** Tables whose file has more columns than the page. `from` names the column of the page that each column of the file looks like. */
  const FULL_ROWS = {
    "table-family-evidence": {
      rows: () => window.getFullFamilyEvidenceRows(), from: [0, 1, null, 2, 3, 4, null, null, 5],
      headers: ["Date", "Member", "Matched In", "Account", "Category", "Description", "Payee", "Note", "Net Amount"],
      cells: (r) => [r.date, r.member, r.matched_in || "", r.account, r.category, r.description, r.payee, r.note || "", (-Number(r.amount || 0)).toFixed(2)],
    },
    "table-family-primary-agg": {
      rows: () => window.getFullPrimaryAggRows(), from: [0, 1, 2, 3, 4, 5, 6],
      headers: ["Account", "Category", "Kind & Insight", "Txns", "Paid", "Returned", "Net Paid"],
      cells: (r) => [r.account, r.category, r.kind, String(r.tx_count), r.outflow.toFixed(2), r.inflow.toFixed(2), r.net_paid.toFixed(2)],
    },
  };

  function extractTableData(card, forSheet = false) {
    const table = card.querySelector("table");
    if (!table) return card.matches(".kpi-card") ? { headers: ["Figure", "Value", "Context"], rows: figuresOf(card) } : null;
    const trs = shownRows(table), full = FULL_ROWS[table.id];
    if (!full) return { headers: headersOf(table), rows: trs.map((tr) => perColumn(tr, (td) => cellText(td, forSheet), "")) };
    const all = full.rows();
    return { headers: full.headers, rows: trs.map((tr, i) => full.cells(all[Number(tr.dataset.origIdx ?? i)])) }; // A sorted row remembers where it came from.
  }

  // ---------- the look of a cell, for Excel ----------
  /** A CSS colour over a background, as RRGGBB. Empty when it is fully transparent. */
  function hexOver(css, below = "FFFFFF") {
    const [r, g, b, a = 1] = (css.match(/[\d.]+/g) || []).map(Number);
    if (b === undefined || !a) return "";
    return [r, g, b].map((v, i) => Math.round(v * a + parseInt(below.slice(i * 2, i * 2 + 2), 16) * (1 - a)).toString(16).padStart(2, "0")).join("").toUpperCase();
  }

  function lookOf(td) {
    const runs = [], base = parseFloat(getComputedStyle(td).fontSize);
    let fill = "";
    const add = (text, css) => {
      const run = { text, color: hexOver(css.color), bold: Number(css.fontWeight) >= 600, italic: css.fontStyle === "italic", small: parseFloat(css.fontSize) < base * 0.95 }, last = runs.at(-1);
      if (last && ["color", "bold", "italic", "small"].every((k) => last[k] === run[k])) last.text += text;
      else runs.push(run);
    };
    const endsLine = () => !runs.length || /\n$/.test(runs.at(-1).text);
    const walk = (el) => {
      const css = getComputedStyle(el);
      if (css.display === "none" || css.visibility === "hidden" || el.matches("[data-not-in-sheet]")) return;
      const block = el !== td && /^(block|flex|grid)$/.test(css.display);
      if (block && !endsLine()) runs.at(-1).text += "\n";
      el.childNodes.forEach((n) => {
        if (n.nodeType === 1) { if (n.tagName === "BR") { if (!endsLine()) runs.at(-1).text += "\n"; } else walk(n); return; }
        let text = n.nodeType === 3 ? n.data.replace(/\s+/g, " ") : "";
        if (endsLine() || / $/.test(runs.at(-1).text)) text = text.trimStart();
        if (!text) return;
        if (text.trim() && !fill) for (let p = el; p && p.tagName !== "TBODY" && !fill; p = p.parentElement) fill = hexOver(getComputedStyle(p).backgroundColor);
        add(css.textTransform === "uppercase" ? text.toUpperCase() : text, css);
      });
      if (block && !endsLine()) runs.at(-1).text += "\n";
    };
    if (td.dataset.value === undefined) walk(td); else add(plain(td.dataset.value), getComputedStyle(td));
    if (runs.length) runs.at(-1).text = runs.at(-1).text.trimEnd();
    if (runs.every((r) => r.small)) runs.forEach((r) => { r.small = false; }); // Small only next to larger text.
    return { runs: runs.filter((r) => r.text), fill, right: /^(right|end)$/.test(getComputedStyle(td).textAlign) };
  }

  /** The looks of all cells. A sheet is white, so the colours are those of the light theme. Nothing is drawn while the theme is switched. */
  function looksOf(table, rows) {
    const root = document.documentElement, theme = root.dataset.theme, from = FULL_ROWS[table.id]?.from;
    root.dataset.theme = "light";
    try {
      return shownRows(table).map((tr, r) => {
        const own = perColumn(tr, lookOf, null);
        return rows[r].map((text, c) => {
          const look = from ? (from[c] === null ? null : own[from[c]]) : own[c];
          // Where the file has another text than the page, the first look of the cell counts.
          return look && plain(look.runs.map((x) => x.text).join("")).toLowerCase() !== plain(text).toLowerCase() ? { ...look, runs: text && look.runs.length ? [{ ...look.runs[0], text }] : [] } : look;
        });
      });
    } finally {
      root.dataset.theme = theme;
    }
  }

  function exportTableCsv(card, title) {
    const data = extractTableData(card, true);
    if (!data || !data.rows.length) throw new Error("This table has no rows for the current filters.");
    const escCsv = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [data.headers.map(escCsv).join(","), ...data.rows.map((r) => r.map(escCsv).join(","))];
    triggerDownload(new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }), `${slugify(title)}_${todayStr()}.csv`);
  }

  async function exportTableExcel(card, title) {
    const data = extractTableData(card, true);
    if (!data || !data.rows.length) throw new Error("This table has no rows for the current filters.");
    const res = await fetch("/api/export-table-xlsx", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, headers: data.headers, rows: data.rows.map((r) => r.map((c) => String(c ?? ""))), looks: card.querySelector("table") ? looksOf(card.querySelector("table"), data.rows) : null }),
    });
    if (!res.ok) throw new Error(await readError(res));
    triggerDownload(await res.blob(), `${slugify(title)}_${todayStr()}.xlsx`);
  }

  const ICON_DOWNLOAD = `<svg class="exp-ico" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 20h16"/></svg>`;

  /** A table on its own: every row, over as many pages as it needs. */
  async function exportTablePdf(card, title, btn) {
    const data = extractTableData(card);
    if (!data || !data.rows.length) throw new Error("This table has no rows for the current filters.");
    // Without a Chrome-family browser the page prints itself. The window must open during the click or it is blocked.
    const printWin = state.canExportPdf ? null : window.open("", "_blank");
    if (!state.canExportPdf && !printWin) throw new Error("Your browser blocked the print window. Allow pop-ups for this page and try again.");
    const table = card.querySelector("table"), box = card.closest(".card") || card, sorted = Number(table.dataset.sortDir ?? 0);
    const order = sorted ? `Sorted by ${headersOf(table)[Number(table.dataset.sortCol)]} ${sorted > 0 ? "▲" : "▼"}` : "";
    try {
      await whileBusy(btn, async () => {
        const res = await fetch("/api/export-panel-pdf", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title,
            subtitle: [`${data.rows.length.toLocaleString()} rows`, order, box.querySelector(".scope-badge")?.textContent.trim(), `Generated ${new Date().toLocaleString()}`].filter(Boolean).join(" · "),
            body_html: [table, ...box.querySelectorAll(".advisor-note, .panel-summary")].map((el) => el.outerHTML).join(""),
            theme: state.theme,
            as_html: Boolean(printWin),
          }),
        });
        if (!res.ok) throw new Error(await readError(res));
        if (!printWin) { triggerDownload(await res.blob(), `${slugify(title)}_${todayStr()}.pdf`); return; }
        printWin.document.write(await res.text());
        printWin.document.close();
        printWin.focus();
        printWin.print();
      });
    } catch (err) {
      printWin?.close();
      throw err;
    }
  }

  function closeAllMenus() {
    document.querySelectorAll(".panel-exp-menu.open").forEach((m) => m.classList.remove("open"));
  }

  function buildExportControl(targetEl, getTitleFn) {
    const wrap = document.createElement("div");
    wrap.className = "panel-exp-wrap";
    wrap.innerHTML = `<button type="button" class="panel-exp-btn" title="Export this panel" aria-label="Export this panel">${ICON_DOWNLOAD}</button><div class="panel-exp-menu"></div>`;
    const btn = wrap.querySelector(".panel-exp-btn");
    const menu = wrap.querySelector(".panel-exp-menu");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const wasOpen = menu.classList.contains("open");
      closeAllMenus();
      if (wasOpen) return;
      const title = getTitleFn();
      const hasSvg = Boolean(targetEl.querySelector("svg:not(.exp-ico)")), hasTable = Boolean(targetEl.querySelector("table")), isFigures = targetEl.matches(".kpi-card");
      const onlyTable = hasTable && !hasSvg && targetEl.querySelectorAll("table").length === 1 && !targetEl.querySelector(".issue-card, .kpi");
      const items = [onlyTable
        ? { label: "PDF (A4, all rows)", fn: () => exportTablePdf(targetEl, title, btn) }
        : { label: "PDF (A4 landscape)", fn: () => exportPanel("pdf", targetEl, title, btn) }];
      if (state.canExportPdf || hasSvg || isFigures) {
        items.push({ label: hasTable ? `PNG (A4, top ${state.exportTableRows} rows)` : "PNG (A4 landscape)", fn: () => exportPanel("png", targetEl, title, btn) });
      }
      if (hasSvg || isFigures) items.push({ label: "SVG (vector)", fn: () => exportChartSvg(targetEl, title) });
      if (hasTable || isFigures) {
        items.push({ label: isFigures ? "CSV (all figures)" : "CSV (all rows)", fn: () => exportTableCsv(targetEl, title) });
        items.push({ label: isFigures ? "Excel (all figures)" : "Excel (all rows)", fn: () => exportTableExcel(targetEl, title) });
      }
      menu.innerHTML = items.map((it, idx) => `<button type="button" class="panel-exp-item" data-idx="${idx}">${it.label}</button>`).join("");
      menu.querySelectorAll(".panel-exp-item").forEach((b) => {
        b.addEventListener("click", async (ev) => {
          ev.stopPropagation();
          closeAllMenus();
          try { await items[Number(b.dataset.idx)].fn(); } catch (err) { alert(`Export failed: ${err.message}`); }
        });
      });
      menu.classList.add("open");
    });
    return wrap;
  }

  function attachPanelExportButtons() {
    document.querySelectorAll(".card").forEach((card) => {
      const hdr = card.querySelector(".card-header");
      const h2 = card.querySelector(".card-title");
      const baseTitle = () => (h2 ? paperText(h2.textContent.trim()) : "Panel");
      const vizTargets = [...card.querySelectorAll(".chart-box, .table-wrap")];

      if (hdr && h2 && !hdr.querySelector(".panel-exp-wrap")) {
        hdr.appendChild(buildExportControl(card, baseTitle));
      }

      // When a card contains multiple visualizations (e.g. chart + table side-by-side),
      // add an individual down-arrow export icon right above each chart/table sub-panel.
      if (vizTargets.length > 1) {
        vizTargets.forEach((box, idx) => {
          if (box.dataset.subExpAttached === "1") return;
          box.dataset.subExpAttached = "1";
          const isTbl = Boolean(box.querySelector("table"));
          const prevEl = box.previousElementSibling;
          const subTitle = () => {
            const prevTxt = prevEl && !prevEl.matches(".chart-box, .table-wrap, .card-header") ? paperText(prevEl.textContent.trim()).split(/(?<=.{12}) [·(]/)[0].replace(/^(.{0,60})\b.*$/s, "$1").trim() : "";
            return prevTxt ? `${baseTitle()} — ${prevTxt}` : `${baseTitle()} (${isTbl ? "Table" : "Chart"} ${idx + 1})`;
          };
          const bar = document.createElement("div");
          bar.className = "sub-exp-bar";
          bar.appendChild(buildExportControl(box, subTitle));
          box.parentElement.insertBefore(bar, box);
        });
      }
    });
  }

  function parseSortVal(txt) {
    const s = String(txt || "").replace(/\s+/g, " ").trim();
    if (!s || s === "—" || s === "-") return { empty: true, type: "empty", val: 0 };
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return { empty: false, type: "date", val: s };
    const cleaned = s.replace(/[₹$€£,%+\s]/g, "");
    if (/^-?\d+(\.\d+)?$/.test(cleaned)) return { empty: false, type: "num", val: parseFloat(cleaned) };
    return { empty: false, type: "str", val: s.toLowerCase() };
  }

  function attachTableSorting() {
    document.querySelectorAll("table").forEach((table) => {
      const thead = table.querySelector("thead");
      const tbody = table.querySelector("tbody");
      if (!thead || !tbody || table.dataset.sortBound === "1") return;
      table.dataset.sortBound = "1";

      const ths = [...thead.querySelectorAll("th")];
      let sortCol = -1;
      let sortDir = 0; // 0 = initial, 1 = asc, -1 = desc

      // Reset sort state whenever tbody is re-rendered with new data
      const mo = new MutationObserver((changes) => {
        // Moved rows, and the line below a shortened table, are not new data.
        if (table.dataset.sortingNow === "1" || !changes.some((m) => [...m.addedNodes].some((n) => n.nodeType === 1 && n.dataset.origIdx === undefined && !n.matches(".rows-note")))) return;
        sortCol = -1;
        sortDir = 0;
        delete table.dataset.sortCol;
        delete table.dataset.sortDir;
        ths.forEach((h) => {
          h.classList.remove("sort-asc", "sort-desc");
          const ic = h.querySelector(".sort-ico");
          if (ic) ic.textContent = "⇅";
        });
      });
      mo.observe(tbody, { childList: true });

      ths.forEach((th, colIdx) => {
        th.classList.add("sortable-th");
        if (!th.querySelector(".sort-ico")) {
          const sp = document.createElement("span");
          sp.className = "sort-ico";
          sp.textContent = "⇅";
          th.appendChild(sp);
        }
        th.addEventListener("click", () => {
          const allRows = [...tbody.querySelectorAll("tr")];
          if (!allRows.length) return;
          // Separate pinned summary/footer rows (colspan or explicit total row)
          const pinned = [];
          const sortable = [];
          allRows.forEach((tr, idx) => {
            if (tr.dataset.origIdx === undefined) tr.dataset.origIdx = String(idx);
            const isFooter = Boolean(tr.querySelector("td[colspan]")) || tr.style.fontWeight === "700";
            if (isFooter) pinned.push(tr);
            else sortable.push(tr);
          });
          if (!sortable.length) return;

          if (sortCol !== colIdx) { sortCol = colIdx; sortDir = 1; }
          else if (sortDir === 1) { sortDir = -1; }
          else { sortCol = -1; sortDir = 0; }
          table.dataset.sortCol = String(sortCol);
          table.dataset.sortDir = String(sortDir);

          ths.forEach((h, i) => {
            h.classList.toggle("sort-asc", i === sortCol && sortDir === 1);
            h.classList.toggle("sort-desc", i === sortCol && sortDir === -1);
            const ic = h.querySelector(".sort-ico");
            if (ic) ic.textContent = i === sortCol ? (sortDir === 1 ? "▲" : "▼") : "⇅";
          });

          if (sortDir === 0) {
            sortable.sort((a, b) => Number(a.dataset.origIdx) - Number(b.dataset.origIdx));
          } else {
            sortable.sort((a, b) => {
              const av = parseSortVal(a.cells[colIdx]?.dataset.value ?? a.cells[colIdx]?.innerText);
              const bv = parseSortVal(b.cells[colIdx]?.dataset.value ?? b.cells[colIdx]?.innerText);
              if (av.empty && bv.empty) return 0;
              if (av.empty) return 1;
              if (bv.empty) return -1;
              let cmp = 0;
              if (av.type === "num" && bv.type === "num") cmp = av.val - bv.val;
              else cmp = String(av.val).localeCompare(String(bv.val));
              return cmp * sortDir;
            });
          }

          table.dataset.sortingNow = "1";
          const frag = document.createDocumentFragment();
          sortable.forEach((tr) => frag.appendChild(tr));
          pinned.forEach((tr) => frag.appendChild(tr));
          tbody.appendChild(frag);
          setTimeout(() => { delete table.dataset.sortingNow; }, 0);
        });
      });
    });
  }

  window.getActiveTableSortsParam = function getActiveTableSortsParam() {
    const parts = [];
    document.querySelectorAll("table[id]").forEach((t) => {
      const c = Number(t.dataset.sortCol ?? -1);
      const d = Number(t.dataset.sortDir ?? 0);
      if (c >= 0 && d) parts.push(`${t.id}:${c}:${d}`);
    });
    return parts.join(",");
  };

  window.applyTableSortsFromUrl = function applyTableSortsFromUrl() {
    const raw = new URLSearchParams(window.location.search).get("table_sorts") || "";
    if (!raw) return;
    attachTableSorting();
    raw.split(",").forEach((entry) => {
      const [id, colStr, dirStr] = entry.split(":");
      const table = document.getElementById(id);
      const col = Number(colStr), dir = Number(dirStr);
      if (!table || isNaN(col) || !dir) return;
      if (Number(table.dataset.sortCol ?? -1) === col && Number(table.dataset.sortDir) === dir) return; // Another click would undo it.
      const th = table.querySelectorAll("thead th")[col];
      if (!th) return;
      th.click();
      if (dir === -1) th.click();
    });
  };

  document.addEventListener("click", closeAllMenus);
  window.addEventListener("DOMContentLoaded", () => setTimeout(() => { attachPanelExportButtons(); attachTableSorting(); }, 150));
})();
