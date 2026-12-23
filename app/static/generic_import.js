/* Isolated Generic CSV Import & Data Source / Currency Controller (Zero impact on BudgetPulse flow) */
(() => {
  let rawCsvText = "";
  const $ = (id) => document.getElementById(id);

  function setMsg(id, text, isErr = false) {
    const el = $(id);
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("err", Boolean(isErr));
  }

  function closeModal() {
    $("generic-modal-backdrop")?.classList.remove("open");
    $("generic-modal")?.classList.remove("open");
  }

  function switchModalTab(tab) {
    document.querySelectorAll("#generic-modal [data-mtab]").forEach((b) =>
      b.classList.toggle("active", b.dataset.mtab === tab)
    );
    $("mtab-import").style.display = tab === "import" ? "block" : "none";
    $("mtab-source").style.display = tab === "source" ? "block" : "none";
  }

  async function hydrateSourceTab() {
    try {
      const res = await fetch("/api/profile");
      if (!res.ok) return;
      const data = await res.json();
      const prof = data.profile || {};
      const hasCsv = Boolean(data.sources?.imported_csv?.available);
      const sel = $("src-select");
      sel.value = prof.active_source || "budgetpulse";
      const csvOpt = sel.querySelector('option[value="imported_csv"]');
      if (csvOpt) {
        csvOpt.disabled = !hasCsv;
        csvOpt.textContent = hasCsv ? "Imported Generic CSV" : "Imported Generic CSV (import a CSV first)";
      }
      $("src-currency").value = prof.currency_code || "INR";
      $("csv-currency").value = prof.currency_code || "INR";
    } catch (_) {}
  }

  async function openModal(defaultTab) {
    $("settings-menu")?.classList.remove("open");
    setMsg("csv-status-msg", "");
    setMsg("src-status-msg", "");
    switchModalTab(defaultTab);
    $("generic-modal-backdrop")?.classList.add("open");
    $("generic-modal")?.classList.add("open");
    await hydrateSourceTab();
  }

  function populateSelect(id, headers, selected, optional = true) {
    const el = $(id);
    if (!el) return;
    el.innerHTML = (optional ? `<option value="">(None)</option>` : "") +
      headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`).join("");
    if (selected && headers.includes(selected)) el.value = selected;
  }

  function syncAmountModeUi() {
    const split = $("map-amt-mode").value === "split";
    $("wrap-map-amount").style.display = split ? "none" : "flex";
    $("wrap-map-debit").style.display = split ? "flex" : "none";
    $("wrap-map-credit").style.display = split ? "flex" : "none";
  }

  function renderPreviewTable(headers, rows) {
    const wrap = $("csv-preview-wrap");
    if (!wrap) return;
    const ths = headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("");
    const trs = rows.map((r) => `<tr>${headers.map((h) => `<td>${escapeHtml(r[h] || "")}</td>`).join("")}</tr>`).join("");
    wrap.innerHTML = `<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;
  }

  window.addEventListener("DOMContentLoaded", () => {
    $("btn-import-csv")?.addEventListener("click", () => openModal("import"));
    $("btn-data-source")?.addEventListener("click", () => openModal("source"));
    $("generic-modal-close")?.addEventListener("click", closeModal);
    $("generic-modal-backdrop")?.addEventListener("click", closeModal);
    document.querySelectorAll("#generic-modal [data-mtab]").forEach((b) =>
      b.addEventListener("click", () => switchModalTab(b.dataset.mtab))
    );
    $("map-amt-mode")?.addEventListener("change", syncAmountModeUi);

    $("csv-file-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      setMsg("csv-status-msg", `Reading ${file.name}...`);
      try {
        rawCsvText = await file.text();
        const res = await fetch("/api/import/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ csv_text: rawCsvText }),
        });
        if (!res.ok) throw new Error(await readError(res));
        const info = await res.json();
        const m = info.suggested_mapping || {};
        $("map-amt-mode").value = info.amount_mode || "single";
        syncAmountModeUi();
        populateSelect("map-date", info.headers, m.date, false);
        populateSelect("map-amount", info.headers, m.amount, true);
        populateSelect("map-debit", info.headers, m.debit, true);
        populateSelect("map-credit", info.headers, m.credit, true);
        populateSelect("map-category", info.headers, m.category, true);
        populateSelect("map-description", info.headers, m.description, true);
        populateSelect("map-account", info.headers, m.account, true);
        populateSelect("map-payee", info.headers, m.payee, true);
        populateSelect("map-note", info.headers, m.note, true);
        renderPreviewTable(info.headers, info.sample_rows || []);
        $("csv-mapper-area").style.display = "block";
        setMsg("csv-status-msg", `Detected ${info.total_rows.toLocaleString()} rows & ${info.headers.length} columns. Review mapping and click Import.${(info.warnings || []).map((w) => ` ⚠ ${w}`).join("")}`, (info.warnings || []).length > 0);
        if (info.detected_date_order) $("map-date-fmt").value = info.detected_date_order;
      } catch (err) {
        setMsg("csv-status-msg", `Preview failed: ${err.message}`, true);
      }
    });

    $("btn-commit-csv")?.addEventListener("click", async () => {
      if (!rawCsvText) { setMsg("csv-status-msg", "Please choose a CSV file first.", true); return; }
      const btn = $("btn-commit-csv");
      btn.disabled = true;
      setMsg("csv-status-msg", "Normalizing & loading generic CSV...");
      try {
        const mapping = {
          date: $("map-date").value,
          amount_mode: $("map-amt-mode").value,
          amount: $("map-amount").value,
          debit: $("map-debit").value,
          credit: $("map-credit").value,
          category: $("map-category").value,
          description: $("map-description").value,
          account: $("map-account").value,
          default_account: $("map-default-account").value.trim() || "Primary Account",
          payee: $("map-payee").value,
          note: $("map-note").value,
          date_format: $("map-date-fmt").value,
          invert_sign: $("map-invert").checked,
        };
        const res = await fetch("/api/import/commit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ csv_text: rawCsvText, mapping, currency_code: $("csv-currency").value }),
        });
        if (!res.ok) throw new Error(await readError(res));
        const out = await res.json();
        await window.reloadDashboardFromMeta(out.meta);
        const warnings = out.import?.warnings || [];
        if (warnings.length) {
          setMsg("csv-status-msg", `Imported ${out.import.rows_imported.toLocaleString()} rows. ⚠ ${warnings.join(" ⚠ ")}`, true);
        } else {
          closeModal();
        }
      } catch (err) {
        setMsg("csv-status-msg", `Import failed: ${err.message}`, true);
      } finally {
        btn.disabled = false;
      }
    });

    $("btn-save-source")?.addEventListener("click", async () => {
      const btn = $("btn-save-source");
      btn.disabled = true;
      setMsg("src-status-msg", "Updating data source...");
      try {
        const res = await fetch("/api/profile", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ active_source: $("src-select").value, currency_code: $("src-currency").value }),
        });
        if (!res.ok) throw new Error(await readError(res));
        const out = await res.json();
        await window.reloadDashboardFromMeta(out.meta);
        closeModal();
      } catch (err) {
        setMsg("src-status-msg", `Update failed: ${err.message}`, true);
      } finally {
        btn.disabled = false;
      }
    });
  });
})();
