/* Page-level export: the tab you are looking at as an A4 PDF or one tall PNG. The server draws both from the report layout. */
(() => {
  const PILL_GROUPS = ["bucket-filter-pills", "pc-pills", "fam-member-pills"];
  const INPUTS = ["fam-evidence-search", "fam-agg-ex-loans"];
  const drillPath = (node) => (node ? node.ancestors().reverse().slice(1).map((n) => n.data.name) : []);

  /** What the user changed inside the tab, so that the export shows the same view. */
  window.currentPageView = function currentPageView() {
    const panel = document.getElementById(`tab-${state.activeTab}`), view = { pills: {}, inputs: {} };
    PILL_GROUPS.forEach((id) => {
      const group = panel.querySelector(`#${id}`);
      if (group) view.pills[id] = [...group.children].findIndex((b) => b.classList.contains("active"));
    });
    INPUTS.forEach((id) => {
      const el = panel.querySelector(`#${id}`);
      if (el) view.inputs[id] = el.type === "checkbox" ? el.checked : el.value;
    });
    if (state.activeTab === "drilldown") view.drill = [drillPath(state.drillNode), drillPath(state.drillIncNode)];
    return JSON.stringify(view);
  };

  /** Print mode: repeat those choices after the tab has rendered. */
  window.applyPageView = function applyPageView(json) {
    if (!json) return;
    const view = JSON.parse(json);
    Object.entries(view.inputs || {}).forEach(([id, value]) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (el.type === "checkbox") el.checked = Boolean(value);
      else el.value = String(value);
      el.dispatchEvent(new Event(el.type === "checkbox" ? "change" : "input"));
    });
    Object.entries(view.pills || {}).forEach(([id, i]) => { if (i > 0) document.getElementById(id)?.children[i]?.click(); });
    [["drillNode", "expense"], ["drillIncNode", "income"]].forEach(([key, flow], i) => {
      (view.drill?.[i] || []).every((name) => {
        const next = state[key]?.children?.find((n) => n.data.name === name);
        if (next) state[key] = next;
        return Boolean(next);
      });
      if (view.drill?.[i]?.length) drawDrilldownViz(flow);
    });
  };

  async function exportPage(kind, btn) {
    const tab = state.activeTab, name = document.querySelector(`.tab[data-tab="${tab}"]`).textContent.trim();
    const qs = reportQuery({ tab, view: window.currentPageView() });
    if (!state.canExportPdf) {
      window.open(`/?print_mode=1&browser_print=1&${qs}`, "_blank");
      return;
    }
    const label = btn.querySelector(".page-exp-label");
    btn.disabled = true;
    label.textContent = "Exporting…";
    try {
      const res = await fetch(`/api/${kind === "png" ? "export-page-png" : "export-pdf"}?${qs}`);
      if (!res.ok) throw new Error(await readError(res));
      const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
      window.downloadBlob(await res.blob(), `budgetpulse_${slug}_${new Date().toISOString().slice(0, 10)}.${kind}`);
    } catch (err) {
      alert(`Page export failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      label.textContent = "Export Page";
    }
  }

  const btn = document.getElementById("btn-page-export"), menu = document.getElementById("page-export-menu");
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = !menu.classList.contains("open");
    document.querySelectorAll(".panel-exp-menu.open").forEach((m) => m.classList.remove("open"));
    const png = menu.querySelector('[data-kind="png"]');
    png.disabled = !state.canExportPdf;
    png.title = png.disabled ? "Needs Chrome, Edge, Brave, or Chromium on this computer" : "";
    menu.classList.toggle("open", open);
  });
  menu.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => exportPage(b.dataset.kind, btn)));
})();
