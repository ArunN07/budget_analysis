/* Keeps the open page in step with the data: syncs in the background, then redraws without a manual refresh. */
(() => {
  const toast = () => document.getElementById("sync-toast");
  let polling = false, hideTimer = null;

  function show(text, kind = "busy") {
    const el = toast();
    clearTimeout(hideTimer);
    el.className = `sync-toast ${kind}`;
    el.querySelector("span").textContent = text;
    el.hidden = false;
    if (kind === "done") hideTimer = setTimeout(() => { el.hidden = true; }, 7000);
  }

  /** Redraw with new data. keepPeriod: stay on the chosen period, but follow the default if that is what is shown. */
  window.showNewData = async function showNewData(meta, { keepPeriod = false } = {}) {
    const followed = state.defaultPeriod === `${state.year}|${state.month}`;
    applyMetaState(meta);
    if (!keepPeriod) state.account = "ALL";
    if (!keepPeriod || followed) selectDefaultPeriod(meta);
    renderFilterOptions(meta);
    await refreshActiveTab();
  };

  const setButtons = (busy) => ["btn-sync", "btn-full-sync"].forEach((id) => { document.getElementById(id).disabled = busy; });

  async function follow() {
    if (polling) return;
    polling = true;
    setButtons(true);
    let misses = 0;
    try {
      for (;;) {
        let job;
        try {
          const res = await fetch("/api/sync/status", { cache: "no-store" });
          if (!res.ok) throw new Error(await readError(res));
          job = await res.json();
          misses = 0;
        } catch (err) { // The computer may have slept, or the app was restarted.
          if (++misses > 5) throw err;
        }
        if (job?.status === "running") show(`${job.message} ${Math.round(job.seconds || 0)}s`);
        else if (job?.status === "failed") throw new Error(job.error);
        else if (job?.status === "done") {
          show("Drawing the new data…");
          await window.showNewData(job.meta, { keepPeriod: true });
          const r = job.result || {};
          show(`Up to date: ${(r.total_rows || job.meta.total_transactions).toLocaleString()} payments, ${r.updated_accounts ?? 0} account${r.updated_accounts === 1 ? "" : "s"} refreshed.`, "done");
          return;
        } else if (job) { toast().hidden = true; return; }
        await new Promise((ok) => setTimeout(ok, 700));
      }
    } catch (err) {
      show(`The sync did not finish: ${err.message}`, "failed");
    } finally {
      polling = false;
      setButtons(false);
    }
  }

  window.startSync = async function startSync(full) {
    document.getElementById("settings-menu")?.classList.remove("open");
    show("Starting the sync…");
    try {
      const res = await fetch(`/api/sync?full=${full ? "true" : "false"}`, { method: "POST" });
      if (!res.ok && res.status !== 409) throw new Error(await readError(res)); // 409: one is running, so follow that one.
      await follow();
    } catch (err) {
      show(`The sync did not start: ${err.message}`, "failed");
    }
  };

  /** Another window, a second device, or a restart may have changed the data while this page was in the background. */
  async function catchUp() {
    if (document.hidden || polling || state.isPrintMode || !state.dataVersion) return;
    try {
      const res = await fetch("/api/meta", { cache: "no-store" });
      const meta = res.ok ? await res.json() : null;
      if (meta && meta.data_version !== state.dataVersion) await window.showNewData(meta, { keepPeriod: true });
    } catch (_) { /* The app is not running; the next click will say so. */ }
  }

  window.addEventListener("DOMContentLoaded", () => {
    if (new URLSearchParams(location.search).get("print_mode") === "1") return;
    toast().querySelector("button").addEventListener("click", () => { toast().hidden = true; });
    document.addEventListener("visibilitychange", catchUp);
    window.addEventListener("focus", catchUp);
    window.addEventListener("pageshow", (e) => e.persisted && catchUp()); // Safari restores old pages from memory.
    fetch("/api/sync/status").then((r) => r.json()).then((job) => job.status === "running" && follow()).catch(() => {});
  });
})();
