/* Per-Panel Export Utility — PNG/SVG/PDF for D3 Charts & Full CSV/Excel/PDF for Tables */
(() => {
  const slugify = (s) => String(s || "panel").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 48) || "panel";
  const todayStr = () => new Date().toISOString().slice(0, 10);

  function triggerDownload(blob, filename) {
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 1000);
  }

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
        cloneEls[i].setAttribute("fill", cs.fill);
        cloneEls[i].setAttribute("font-family", cs.fontFamily);
        cloneEls[i].setAttribute("font-size", cs.fontSize);
        cloneEls[i].setAttribute("font-weight", cs.fontWeight);
      } else if (tag === "path" || tag === "line" || tag === "rect" || tag === "circle") {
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

  function exportChartSvg(card, title) {
    const svg = card.querySelector("svg:not(.exp-ico)");
    if (!svg) return;
    const { clone } = cloneThemedSvg(svg);
    const xml = new XMLSerializer().serializeToString(clone);
    triggerDownload(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }), `${slugify(title)}_${todayStr()}.svg`);
  }

  function exportChartPng(card, title) {
    const svg = card.querySelector("svg:not(.exp-ico)");
    if (!svg) return;
    const { clone, w, h, bg } = cloneThemedSvg(svg);
    const xml = new XMLSerializer().serializeToString(clone);
    const img = new Image();
    const url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }));
    img.onload = () => {
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      canvas.toBlob((blob) => {
        if (blob) triggerDownload(blob, `${slugify(title)}_${todayStr()}.png`);
      }, "image/png");
    };
    img.src = url;
  }
  function sortMatrixRows(rows, colIdx, dir) {
    if (colIdx < 0 || !dir) return rows;
    return [...rows].sort((a, b) => {
      const av = parseSortVal(a[colIdx]);
      const bv = parseSortVal(b[colIdx]);
      if (av.empty && bv.empty) return 0;
      if (av.empty) return 1;
      if (bv.empty) return -1;
      const cmp = av.type === "num" && bv.type === "num" ? av.val - bv.val : String(av.val).localeCompare(String(bv.val));
      return cmp * dir;
    });
  }

  function extractTableData(card) {
    const table = card.querySelector("table");
    if (!table) return null;
    const sCol = Number(table.dataset.sortCol ?? -1);
    const sDir = Number(table.dataset.sortDir ?? 0);
    if (table.id === "table-family-evidence" && typeof window.getFullFamilyEvidenceRows === "function") {
      const rows = window.getFullFamilyEvidenceRows();
      // DOM columns: 0=Date, 1=Member, 2=Account, 3=Category, 4=Description, 5=Amount
      const domToExpCol = [0, 1, 3, 4, 5, 8];
      let matrix = rows.map((r) => [r.date, r.member, r.matched_in || "", r.account, r.category, r.description, r.payee, r.note || "", (-Number(r.amount || 0)).toFixed(2)]);
      if (sCol >= 0 && sDir && domToExpCol[sCol] !== undefined) matrix = sortMatrixRows(matrix, domToExpCol[sCol], sDir);
      return {
        headers: ["Date", "Member", "Matched In", "Account", "Category", "Description", "Payee", "Note", "Net Amount"],
        rows: matrix,
      };
    }
    if (table.id === "table-family-primary-agg" && typeof window.getFullPrimaryAggRows === "function") {
      const rows = window.getFullPrimaryAggRows();
      let matrix = rows.map((r) => [r.account, r.category, r.kind, String(r.tx_count), r.outflow.toFixed(2), r.inflow.toFixed(2), r.net_paid.toFixed(2)]);
      if (sCol >= 0 && sDir) matrix = sortMatrixRows(matrix, sCol, sDir);
      return {
        headers: ["Account", "Category", "Kind & Insight", "Txns", "Paid", "Returned", "Net Paid"],
        rows: matrix,
      };
    }
    const headers = [...table.querySelectorAll("thead th")].map((th) => th.textContent.replace(/[⇅▲▼]/g, "").trim());
    const rows = [...table.querySelectorAll("tbody tr")]
      .filter((tr) => !tr.querySelector("td[colspan]") || tr.querySelectorAll("td").length > 1)
      .map((tr) => [...tr.querySelectorAll("td")].map((td) => td.innerText.replace(/\s+/g, " ").trim()));
    return { headers, rows };
  }

  function exportTableCsv(card, title) {
    const data = extractTableData(card);
    if (!data || !data.rows.length) return;
    const escCsv = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [data.headers.map(escCsv).join(","), ...data.rows.map((r) => r.map(escCsv).join(","))];
    triggerDownload(new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }), `${slugify(title)}_${todayStr()}.csv`);
  }

  function exportTableExcel(card, title) {
    const data = extractTableData(card);
    if (!data || !data.rows.length) return;
    const escX = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const ths = data.headers.map((h) => `<th style="background:#0e1526;color:#ffffff;font-weight:bold;border:1px solid #cbd5e1;padding:6px;">${escX(h)}</th>`).join("");
    const trs = data.rows.map((r) => `<tr>${r.map((c) => `<td style="border:1px solid #cbd5e1;padding:5px;">${escX(c)}</td>`).join("")}</tr>`).join("");
    const html = `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel"><head><meta charset="UTF-8" /></head><body><table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></body></html>`;
    triggerDownload(new Blob(["\uFEFF" + html], { type: "application/vnd.ms-excel;charset=utf-8" }), `${slugify(title)}_${todayStr()}.xls`);
  }

  const ICON_DOWNLOAD = `<svg class="exp-ico" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 20h16"/></svg>`;

  async function exportSinglePanelPdf(card, title, btnEl) {
    const origHtml = btnEl ? btnEl.innerHTML : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "…"; }
    try {
      const hasTable = Boolean(card.querySelector("table"));
      const hasSvg = Boolean(card.querySelector("svg:not(.exp-ico)"));
      const hasRich = Boolean(card.querySelector(".issue-card, .diag-layout, .insight-card, .pillar-row"));
      const isMulti = card.querySelectorAll(".chart-box, table").length > 1;
      const hostCard = card.closest(".card") || card;
      const scopeBadge = hostCard.querySelector(".scope-badge")?.textContent?.trim() || "";
      const summaryTxt = (hostCard.querySelector(".panel-summary")?.textContent || "").replace(/^Summary:\s*/i, "").trim();
      const escH = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

      let bodyHtml = "";
      let subtitle = `${scopeBadge ? scopeBadge + " · " : ""}Generated ${new Date().toLocaleString()}`;
      if (hasTable && !hasSvg && !hasRich && !isMulti) {
        const data = extractTableData(card);
        if (!data || !data.rows.length) return;
        subtitle = `${data.rows.length.toLocaleString()} rows · ${subtitle}`;
        const ths = data.headers.map((h, i) => `<th class="${i === data.headers.length - 1 ? "num" : ""}">${escH(h)}</th>`).join("");
        const trs = data.rows.map((r) => {
          const cells = r.map((c, i) => {
            const isLast = i === r.length - 1;
            const s = String(c ?? "");
            const cls = isLast ? `num ${s.trim().startsWith("-") ? "neg" : ""}` : "";
            return `<td class="${cls}">${escH(s)}</td>`;
          }).join("");
          return `<tr>${cells}</tr>`;
        }).join("");
        bodyHtml = `<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;
      } else if (hasSvg && !hasTable && !hasRich && !isMulti) {
        const { clone } = cloneThemedSvg(card.querySelector("svg:not(.exp-ico)"));
        bodyHtml = new XMLSerializer().serializeToString(clone);
      } else {
        // Rich or mixed panel (issue cards, diagnostics, CFP memo, multi-panel):
        // Clone cleanly, strip all UI chrome/noise, and inline themed SVGs.
        const origSvgs = [...card.querySelectorAll("svg:not(.exp-ico)")];
        const clone = card.cloneNode(true);
        clone.querySelectorAll(".card-header, .panel-summary, .panel-exp-wrap, .sub-exp-bar, .controls, .viz-pills, .sort-ico, .sort-ind, button, input").forEach((n) => n.remove());
        const cloneSvgs = [...clone.querySelectorAll("svg")];
        cloneSvgs.forEach((cSvg, idx) => {
          if (origSvgs[idx]) {
            cSvg.replaceWith(cloneThemedSvg(origSvgs[idx]).clone);
          }
        });
        bodyHtml = clone.innerHTML;
      }

      const res = await fetch("/api/export-panel-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title,
          subtitle,
          body_html: bodyHtml,
          summary: summaryTxt,
          theme: (window.state && window.state.theme) || document.documentElement.dataset.theme || "dark",
          landscape: true,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const blob = await res.blob();
      triggerDownload(blob, `${slugify(title)}_${todayStr()}.pdf`);
    } catch (err) {
      alert(`Panel PDF export failed: ${err.message}`);
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.innerHTML = origHtml; }
    }
  }

  function closeAllMenus() {
    document.querySelectorAll(".panel-exp-menu.open").forEach((m) => m.classList.remove("open"));
  }

  function buildExportControl(targetEl, getTitleFn) {
    const wrap = document.createElement("div");
    wrap.className = "panel-exp-wrap";
    wrap.innerHTML = `<button type="button" class="panel-exp-btn" title="Export this visualization" aria-label="Export this visualization">${ICON_DOWNLOAD}</button><div class="panel-exp-menu"></div>`;
    const btn = wrap.querySelector(".panel-exp-btn");
    const menu = wrap.querySelector(".panel-exp-menu");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const wasOpen = menu.classList.contains("open");
      closeAllMenus();
      if (wasOpen) return;
      const title = getTitleFn();
      const hasSvg = Boolean(targetEl.querySelector("svg:not(.exp-ico)"));
      const hasTable = Boolean(targetEl.querySelector("table"));
      const items = [];
      if (hasSvg) {
        items.push({ label: "Chart PNG (2× HiDPI)", fn: () => exportChartPng(targetEl, title) });
        items.push({ label: "Chart SVG (Vector)", fn: () => exportChartSvg(targetEl, title) });
      }
      if (hasTable) {
        items.push({ label: "Table CSV (Full Data)", fn: () => exportTableCsv(targetEl, title) });
        items.push({ label: "Table Excel (.xls)", fn: () => exportTableExcel(targetEl, title) });
      }
      items.push({ label: hasTable && !hasSvg ? "Full Table PDF (Direct)" : "Panel PDF (Direct)", fn: () => exportSinglePanelPdf(targetEl, title, btn) });
      menu.innerHTML = items.map((it, idx) => `<button type="button" class="panel-exp-item" data-idx="${idx}">${it.label}</button>`).join("");
      menu.querySelectorAll(".panel-exp-item").forEach((b) => {
        b.addEventListener("click", (ev) => { ev.stopPropagation(); closeAllMenus(); items[Number(b.dataset.idx)].fn(); });
      });
      menu.classList.add("open");
    });
    return wrap;
  }

  function attachPanelExportButtons() {
    document.querySelectorAll(".card").forEach((card) => {
      const hdr = card.querySelector(".card-header");
      const h2 = card.querySelector(".card-title");
      const baseTitle = () => (h2 ? h2.textContent.trim() : "Panel");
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
            const prevTxt = prevEl && !prevEl.classList.contains("chart-box") && !prevEl.classList.contains("table-wrap")
              ? prevEl.textContent.trim().slice(0, 48)
              : "";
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
      const mo = new MutationObserver(() => {
        if (table.dataset.sortingNow === "1") return;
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
              const av = parseSortVal(a.cells[colIdx]?.innerText);
              const bv = parseSortVal(b.cells[colIdx]?.innerText);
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
      const th = table.querySelectorAll("thead th")[col];
      if (!th) return;
      th.click();
      if (dir === -1) th.click();
    });
  };

  document.addEventListener("click", closeAllMenus);
  window.addEventListener("DOMContentLoaded", () => setTimeout(() => { attachPanelExportButtons(); attachTableSorting(); }, 150));
})();
