/* Full report layout: packs whole cards into fixed A4 landscape sheets.
   Everything is drawn at SHEET size and scaled once to the paper, so Chrome, Edge, and Safari break pages at the same places. */
/** An A4 landscape sheet that is `width` CSS pixels wide on screen. A narrower sheet prints larger. */
const sheetOf = (width) => ({ width, height: Math.floor(738 * width / 1068), zoom: 1068 / width });
const FULL_SHEET = sheetOf(1400);
const PANEL_WIDTHS = [1050, 1220, 1400]; // A single panel uses the first one on which it fits.
let panelSheet = FULL_SHEET;
const SHEET_HEAD = 45, GAP = 12, MIN_CHART_SCALE = 0.78, MIN_CARD_SCALE = 0.62;

/** Heights at which every chart is drawn, relative to its height on screen. Packing starts with BASE and may fall back to the first; filling uses the larger ones. */
const CHART_SIZES = [0.64, 0.76, 0.88, 1, 1.15, 1.3, 1.5, 1.72, 2], BASE = 1;
const chartVersions = new Map(); // chart id -> one SVG per entry of CHART_SIZES

/** Run a render once per size and keep the drawings. The page ends up showing BASE. */
window.renderAtEverySize = async function renderAtEverySize(render) {
  let result;
  for (const i of [...CHART_SIZES.keys()].filter((k) => k !== BASE).concat(BASE)) {
    state.chartScale = CHART_SIZES[i];
    result = await render();
    document.querySelectorAll(".chart-box[id]").forEach((box) => {
      const svg = box.querySelector("svg");
      if (!svg) return;
      if (!chartVersions.has(box.id)) chartVersions.set(box.id, []);
      chartVersions.get(box.id)[i] = svg;
    });
  }
  return result;
};

const chartBoxes = (blocks) => blocks.flatMap((el) => [...el.querySelectorAll(".chart-box[id]")]).filter((box) => chartVersions.has(box.id) && box.querySelector("svg"));

/** Replace the drawing in a chart box by the one of the given size. Returns false when there is none. */
function setChartSize(box, size) {
  const next = chartVersions.get(box.id)[size];
  if (next) box.querySelector("svg").replaceWith(next);
  if (next) box.dataset.size = String(size);
  return Boolean(next);
}

const outerH = (el) => el.getBoundingClientRect().height;

/** Give every chart in these blocks the tallest version for which `fits()` still holds, smallest charts first. Charts side by side stay equal. */
function growCharts(blocks, fits) {
  const sizeOf = (box) => Number(box.dataset.size ?? BASE);
  let open = [...d3.group(chartBoxes(blocks), (box) => box.closest(".grid-2") || box).values()];
  while (open.length) {
    open.sort((a, b) => sizeOf(a[0]) - sizeOf(b[0]));
    const row = open[0], size = sizeOf(row[0]);
    if (row.every((box) => setChartSize(box, size + 1)) && fits()) continue;
    row.forEach((box) => setChartSize(box, size));
    open = open.slice(1);
  }
}

/** Use up what is still free by enlarging whole blocks a little. */
function growBlocks(blocks, max, fits) {
  for (let k = 1.03; k <= max; k += 0.03) {
    blocks.forEach((el) => { el.style.zoom = String(k); });
    if (fits()) continue;
    blocks.forEach((el) => { el.style.zoom = String(k - 0.03); });
    return;
  }
}

/** Panels that are read against each other, such as expense and income (same data-match), get the same size even on different sheets. */
function equalizeMatches(pages) {
  const units = pages.flatMap((p) => p.units.filter((u) => u.dataset.match).map((u) => ({ u, page: p })));
  d3.group(units, (x) => x.u.dataset.match).forEach((group) => {
    if (group.length < 2) return;
    const zoom = Math.min(...group.map((x) => Number(x.u.style.zoom) || 1));
    group.forEach((x) => x.page.units.forEach((u) => { if (u.style.zoom) u.style.zoom = String(zoom); }));
    const boxes = chartBoxes(group.map((x) => x.u)), size = Math.min(...boxes.map((box) => Number(box.dataset.size ?? BASE)));
    boxes.forEach((box) => { if (Number(box.dataset.size ?? BASE) !== size) setChartSize(box, size); });
    const drawings = boxes.map((box) => box.querySelector("svg")), low = Math.min(...drawings.map(outerH));
    drawings.forEach((svg) => { if (outerH(svg) > low + 1) svg.style.maxHeight = `${low / zoom}px`; });
  });
}

/** Draw a single panel for the narrowest sheet that holds it, so that text is as large as possible. */
window.renderPanel = async function renderPanel(id, render) {
  const card = document.getElementById(id).closest(".card");
  const hasCharts = Boolean(card.querySelector(".chart-box[id]"));
  let sections;
  for (const width of PANEL_WIDTHS) {
    panelSheet = sheetOf(width);
    setSheet(panelSheet);
    sections = hasCharts ? await window.renderAtEverySize(render) : await render();
    const boxes = chartBoxes([card]);
    boxes.forEach((box) => setChartSize(box, 0));
    const fits = outerH(card) + GAP <= panelSheet.height - SHEET_HEAD;
    boxes.forEach((box) => setChartSize(box, BASE));
    if (fits) break;
  }
  return sections;
};

/** Long tables are already cut to 20 rows (see truncateAllTablesForFullPdf). Cut a little more if that makes the card fit its sheet. */
function trimRows(card, limit) {
  const note = card.querySelector(".rows-note");
  if (!note || outerH(card) <= limit) return outerH(card) <= limit;
  const rows = [...note.parentElement.children].slice(0, [...note.parentElement.children].indexOf(note)), removed = [];
  while (outerH(card) > limit && rows.length > 8) { removed.unshift(rows.pop()); removed[0].remove(); }
  if (outerH(card) > limit) { note.before(...removed); return false; }
  if (removed.length) note.firstElementChild.textContent = note.textContent.replace(/top \d+/, `top ${rows.length}`);
  return true;
}

/** Before rendering a single panel: give its card the full width and hide everything else on the tab.
    part: only the chart or table with this id, not the whole card. */
window.isolatePanel = function isolatePanel(id, part) {
  const el = document.getElementById(id), card = el.closest(".card"), section = card.closest(".tab-panel");
  const hide = (nodes) => nodes.forEach((n) => n.classList.add("not-exported"));
  section.prepend(card);
  hide([...section.children].filter((n) => n !== card && !n.matches(".print-section-title")));
  if (part) {
    const box = el.closest(".chart-box, .table-wrap");
    let before = box.previousElementSibling;
    if (before?.matches(".sub-exp-bar")) before = before.previousElementSibling;
    const caption = before?.matches(".card-hint") ? [before] : [];
    hide([...card.children].filter((n) => n !== box && !caption.includes(n) && !n.matches(".card-header, .panel-summary")));
    card.querySelector(".card-header").after(...caption, box);
  }
};

/** Remove wording that only makes sense on screen, and the tabs that were not asked for. */
function prepareForPaper(main, onlyTab) {
  main.querySelectorAll(".not-exported, .lab-part").forEach((el) => el.remove()); // A heading between cards could end up alone at the bottom of a sheet.
  if (onlyTab) {
    main.querySelectorAll(".tab-panel").forEach((s) => { if (s.id !== `tab-${onlyTab}`) s.remove(); });
    document.getElementById("print-heading").textContent = `BudgetPulse · ${document.querySelector(`.tab[data-tab="${onlyTab}"]`).textContent.trim()}`;
  }
  // "Click..." means nothing on paper; the rest of a hint is often the chart's legend, so keep that.
  main.querySelectorAll(".card-header > .card-hint, .card .card-hint").forEach((h) => {
    if (!/click/i.test(h.textContent) || h.closest("table, .advisor-note")) return;
    h.textContent = h.textContent.replace(/\s*\([^)]*click[^)]*\)/gi, "").split(/\s+[·—]\s+/).filter((t) => t && !/click/i.test(t)).join(" · ");
    if (!h.textContent) h.remove();
  });
  main.querySelectorAll(".card-title").forEach((t) => { t.textContent = t.textContent.replace(/\s*\(click[^)]*\)/gi, ""); });
}

function setSheet({ width, height, zoom }) {
  const css = document.body.style;
  css.setProperty("--sheet-w", `${width}px`);
  css.setProperty("--sheet-h", `${height}px`);
  css.setProperty("--sheet-zoom", String(zoom));
}

/** One picture. The server draws it and trims the empty space below. A tab is one tall sheet; a panel has the shape of A4 landscape. */
window.composePageImage = function composePageImage(onlyTab, panel = null) {
  const main = document.querySelector("main.container");
  prepareForPaper(main, onlyTab);
  main.querySelectorAll(".print-section-title").forEach((t) => t.remove());
  document.body.classList.add("report-image");
  if (!panel) return;
  if (!document.getElementById("print-meta").textContent.includes("WARNING")) document.getElementById("print-banner").remove();
  document.body.classList.add("panel-image");
  const card = document.getElementById(panel).closest(".card"), limit = parseFloat(getComputedStyle(card).minHeight);
  card.style.minHeight = "0";
  const fits = () => outerH(card) <= limit;
  growCharts([card], fits);
  growBlocks([card], 1.6, fits);
  card.style.minHeight = `${limit / (Number(card.style.zoom) || 1)}px`;
  main.style.zoom = String(PANEL_WIDTHS[0] / panelSheet.width); // The picture is always as wide as the first sheet.
};

/** onlyTab: lay out a single tab; panel: a single card of it; without both, the whole report. */
window.composePrintPages = function composePrintPages(onlyTab = null, panel = null) {
  const main = document.querySelector("main.container");
  const outer = outerH;
  const svgs = (els) => els.flatMap((el) => [...el.querySelectorAll("svg:not(.exp-ico)")]);
  const sheet = panel ? panelSheet : FULL_SHEET, bodyHeight = sheet.height - SHEET_HEAD;
  setSheet(sheet);
  prepareForPaper(main, onlyTab);

  const pages = [];
  const banner = document.getElementById("print-banner"), scope = document.getElementById("print-meta").textContent;
  let page = null;
  const newPage = (name) => {
    const el = document.createElement("div");
    el.className = "print-page";
    el.innerHTML = `<div class="print-sheet"><div class="print-head"><span></span><span class="print-no"></span></div><div class="print-body"></div></div>`;
    main.appendChild(el);
    page = { el, body: el.querySelector(".print-body"), units: [] };
    el.querySelector(".print-head span").textContent = `BudgetPulse · ${name}`;
    pages.push(page);
  };
  const used = () => page.units.reduce((sum, u) => sum + outer(u) + GAP, 0);
  const room = () => bodyHeight - used();
  const add = (el) => { page.body.appendChild(el); page.units.push(el); };

  const setChartScale = (els, k) => svgs(els).forEach((s) => {
    s.dataset.h ??= String(outer(s));
    s.style.maxHeight = `${Number(s.dataset.h) * k}px`;
  });
  /** Shrink the charts in these blocks together until they fit; leaves them as they were when they cannot. */
  const shrinkToFit = (els, limit) => {
    const total = () => els.reduce((sum, u) => sum + outer(u) + GAP, 0), boxes = chartBoxes(els).filter((box) => box.dataset.size !== "0");
    boxes.forEach((box) => setChartSize(box, 0));
    if (total() <= limit) return true;
    boxes.forEach((box) => setChartSize(box, BASE));
    const before = svgs(els).map((s) => [s, s.style.maxHeight]);
    for (let k = 0.96; k >= MIN_CHART_SCALE; k -= 0.04) {
      setChartScale(els, k);
      if (total() <= limit) return true;
    }
    before.forEach(([s, h]) => { s.style.maxHeight = h; });
    return false;
  };

  /** Move the end of a long list or table into a "(continued)" card. Returns the new card, or null if nothing can move. */
  const splitCard = (unit, limit) => {
    if (!unit.classList.contains("card")) return null;
    const lists = [...unit.querySelectorAll("tbody, div")].filter((el) => el.querySelectorAll(":scope > tr, :scope > .issue-card").length >= 3);
    const list = lists.sort((a, b) => outer(b) - outer(a))[0];
    if (!list) return null;
    const rest = unit.cloneNode(false);
    rest.appendChild(unit.querySelector(".card-header").cloneNode(true));
    rest.querySelector(".card-title").textContent += " (continued)";
    let target = document.createElement("div");
    rest.appendChild(target);
    if (list.tagName === "TBODY") {
      const table = list.parentElement.cloneNode(false);
      table.appendChild(list.parentElement.querySelector("thead").cloneNode(true));
      target.appendChild(table);
      target = table.appendChild(document.createElement("tbody"));
    } else {
      target.className = list.className;
    }
    while (outer(unit) > limit && list.children.length > 1) target.prepend(list.lastElementChild);
    if (target.children.length && outer(unit) <= limit) return rest;
    list.append(...target.children); // It cannot fit here: put everything back, or these rows would be missing from the report.
    return null;
  };

  /** Last resort for a block that is taller than a sheet and cannot be split. */
  const scaleDown = (unit, limit) => {
    // zoom, not transform: the print layout must see the smaller size. A narrow margin allows for text that wraps differently.
    for (let k = 0.98; k >= MIN_CARD_SCALE; k -= 0.02) {
      unit.style.zoom = String(k);
      if (outer(unit) <= limit * 0.98) break;
    }
    return unit;
  };

  const fitsAlone = (unit) => outer(unit) + GAP <= bodyHeight;
  const toc = [];
  const tabs = [...document.querySelectorAll(".tab")].filter((t) => !onlyTab || t.dataset.tab === onlyTab);
  tabs.forEach((tab, i) => {
    const section = document.getElementById(`tab-${tab.dataset.tab}`), name = tab.textContent.trim();
    const title = section.querySelector(".print-section-title");
    title.textContent = `${i + 1}. ${name}`;
    const units = [...section.children].filter((el) => el !== title && outer(el) > 4);
    if (!page) {
      newPage(name);
      if (onlyTab) banner.remove(); // The line at the top of each sheet names the page and the scope.
      else add(banner);
    }
    // Key figures should not be the only panel of a new chapter at the bottom of a sheet. The cover is the exception.
    const first = outer(title) + GAP + units.slice(0, i > 0 && units[0]?.matches(".kpi-card, .goal-strip") ? 2 : 1).reduce((s, u) => s + outer(u) + GAP, 0);
    if (page.units.length && room() < first) newPage(name);
    if (onlyTab) title.remove();
    else add(title);
    toc.push({ label: `${i + 1}. ${name}`, page: pages.length });

    while (units.length) {
      // When one of two matching panels has a sheet to itself, so does the other. Otherwise one would be much smaller.
      const match = units[0].dataset.match, twin = match && pages.find((p) => p !== page && p.units.some((u) => u.dataset.match === match));
      if (twin && twin.units.every((u) => u.dataset.match || u === title || u === banner) && fitsAlone(units[0])) {
        if (page.units.length) newPage(name);
        add(units.shift());
        if (units.length) newPage(name);
        continue;
      }
      // Next in order if it fits; otherwise any later block that fits; otherwise shrink the page's charts a little.
      let at = outer(units[0]) + GAP <= room() ? 0 : -1;
      if (at < 0 && page.units.some((u) => svgs([u]).length) && shrinkToFit([...page.units, units[0]], bodyHeight)) at = 0;
      if (at < 0) at = units.findIndex((u) => outer(u) + GAP <= room());
      if (at >= 0) { add(units.splice(at, 1)[0]); continue; }
      const next = units[0], alone = page.units.length === 0 || (page.units.length === 1 && [title, banner].includes(page.units[0]));
      if (!alone) {
        if (!fitsAlone(next) && room() > 380) {
          const rest = splitCard(next, room() - GAP);
          if (rest) { add(units.shift()); section.appendChild(rest); units.unshift(rest); }
        }
        newPage(name);
        continue;
      }
      const limit = room() - GAP;
      if (trimRows(next, limit)) { add(units.shift()); continue; }
      if (next.classList.contains("grid-2") && limit / outer(next) < 0.88) {
        units.splice(0, 1, ...next.children); // Too much for half a sheet each: give each panel the full width.
        next.after(...units.slice(0, next.children.length));
        continue;
      }
      if (shrinkToFit([next], limit + GAP)) { add(units.shift()); continue; }
      // Slightly too tall: shrink the whole card. Much too tall: continue it on the next sheet.
      const rest = limit / outer(next) >= 0.8 ? null : splitCard(next, limit);
      if (rest) { add(units.shift()); section.appendChild(rest); units.unshift(rest); newPage(name); continue; }
      units.shift();
      add(scaleDown(next, limit));
    }
    section.remove();
  });

  pages.forEach((p) => {
    const height = () => p.units.reduce((sum, u) => sum + outer(u) + GAP, 0), fits = () => height() <= bodyHeight, shrunk = p.units.some((u) => u.style.zoom || svgs([u]).some((g) => g.style.maxHeight));
    if (shrunk) return;
    growCharts(p.units, fits);
    growBlocks(p.units.filter((u) => u !== banner), panel ? 1.6 : 1.2, () => height() <= bodyHeight - 8);
  });

  equalizeMatches(pages);

  if (onlyTab) main.querySelectorAll(".print-head span:first-child").forEach((el) => { el.textContent += ` · ${scope}`; });
  pages.forEach((p, i) => { p.el.querySelector(".print-no").textContent = `Page ${i + 1} of ${pages.length}`; });
  document.body.classList.add("composed");
  if (!onlyTab) document.getElementById("print-toc").innerHTML = toc.map((t) => `<span>${escapeHtml(t.label)}<b>${t.page}</b></span>`).join("");
  return pages.length;
};

/** Screen-only bar for browsers where the server cannot create the PDF itself (for example a Mac with only Safari). */
window.offerBrowserPrint = function offerBrowserPrint() {
  const bar = document.createElement("div");
  bar.className = "print-offer";
  bar.innerHTML = `<span>In the print window choose <strong>A4</strong>, <strong>Landscape</strong>, and turn on <strong>Print backgrounds</strong>. Then pick <strong>Save as PDF</strong>.</span><button type="button" class="btn">Print or save as PDF</button>`;
  bar.querySelector("button").addEventListener("click", () => window.print());
  document.body.prepend(bar);
};
