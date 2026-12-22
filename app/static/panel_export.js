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
    const svg = card.querySelector("svg");
    if (!svg) return;
    const { clone } = cloneThemedSvg(svg);
    const xml = new XMLSerializer().serializeToString(clone);
    triggerDownload(new Blob([xml], { type: "image/svg+xml;charset=utf-8" }), `${slugify(title)}_${todayStr()}.svg`);
  }

  function exportChartPng(card, title) {
    const svg = card.querySelector("svg");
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
  function extractTableData(card) {
    const table = card.querySelector("table");
    if (!table) return null;
    if (table.id === "table-family-evidence" && typeof window.getFullFamilyEvidenceRows === "function") {
      const rows = window.getFullFamilyEvidenceRows();
      return {
        headers: ["Date", "Member", "Matched In", "Account", "Category", "Description", "Payee", "Note", "Amount"],
        rows: rows.map((r) => [r.date, r.member, r.matched_in || "", r.account, r.category, r.description, r.payee, r.note || "", (-Number(r.amount || 0)).toFixed(2)]),
      };
    }
    const headers = [...table.querySelectorAll("thead th")].map((th) => th.textContent.trim());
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

  async function exportSinglePanelPdf(card, title, btnEl) {
    const origText = btnEl ? btnEl.textContent : "";
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "PDF..."; }
    try {
      const hasTable = Boolean(card.querySelector("table"));
      const hasSvg = Boolean(card.querySelector("svg"));
      const scopeBadge = card.querySelector(".scope-badge")?.textContent?.trim() || "";
      const summaryTxt = (card.querySelector(".panel-summary")?.textContent || "").replace(/^Summary:\s*/i, "").trim();
      const escH = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

      let bodyHtml = "";
      let subtitle = `${scopeBadge ? scopeBadge + " · " : ""}Generated ${new Date().toLocaleString()}`;
      if (hasTable) {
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
      } else if (hasSvg) {
        const { clone } = cloneThemedSvg(card.querySelector("svg"));
        bodyHtml = new XMLSerializer().serializeToString(clone);
      } else {
        bodyHtml = card.innerHTML;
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
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = origText; }
    }
  }

  function closeAllMenus() {
    document.querySelectorAll(".panel-exp-menu.open").forEach((m) => m.classList.remove("open"));
  }

  function attachPanelExportButtons() {
    document.querySelectorAll(".card").forEach((card) => {
      const hdr = card.querySelector(".card-header");
      const h2 = card.querySelector(".card-title");
      if (!hdr || !h2 || hdr.querySelector(".panel-exp-wrap")) return;
      const wrap = document.createElement("div");
      wrap.className = "panel-exp-wrap";
      wrap.innerHTML = `<button type="button" class="panel-exp-btn" title="Export this panel">&#8595; Export</button><div class="panel-exp-menu"></div>`;
      const btn = wrap.querySelector(".panel-exp-btn");
      const menu = wrap.querySelector(".panel-exp-menu");
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const wasOpen = menu.classList.contains("open");
        closeAllMenus();
        if (wasOpen) return;
        const title = h2.textContent.trim();
        const hasSvg = Boolean(card.querySelector("svg"));
        const hasTable = Boolean(card.querySelector("table"));
        const items = [];
        if (hasSvg) {
          items.push({ label: "Chart PNG (2× HiDPI)", fn: () => exportChartPng(card, title) });
          items.push({ label: "Chart SVG (Vector)", fn: () => exportChartSvg(card, title) });
        }
        if (hasTable) {
          items.push({ label: "Table CSV (Full Data)", fn: () => exportTableCsv(card, title) });
          items.push({ label: "Table Excel (.xls)", fn: () => exportTableExcel(card, title) });
        }
        items.push({ label: hasTable ? "Full Table PDF (Direct)" : "Panel PDF (Direct)", fn: () => exportSinglePanelPdf(card, title, btn) });
        menu.innerHTML = items.map((it, idx) => `<button type="button" class="panel-exp-item" data-idx="${idx}">${it.label}</button>`).join("");
        menu.querySelectorAll(".panel-exp-item").forEach((b) => {
          b.addEventListener("click", (ev) => { ev.stopPropagation(); closeAllMenus(); items[Number(b.dataset.idx)].fn(); });
        });
        menu.classList.add("open");
      });
      hdr.appendChild(wrap);
    });
  }

  document.addEventListener("click", closeAllMenus);
  window.addEventListener("DOMContentLoaded", () => setTimeout(attachPanelExportButtons, 150));
})();
