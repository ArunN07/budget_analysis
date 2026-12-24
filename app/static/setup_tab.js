/* Data & Setup: choose a source, match a file with the final columns, and say what the categories mean. */
(() => {
  const $ = (id) => document.getElementById(id);
  const ROLE_NAMES = { auto: "Automatic", transfer: "Transfer between own accounts", loan: "Loan to or from a person", borrowed: "Bank loan or EMI", income: "Always income" };
  const LAYOUTS = { single: "One amount column", split: "Money out and money in", flag: "Amount with a Dr / Cr column" };
  let setup = null, file = null, mapping = {}, changes = {}, picked = null, previewTimer = null;

  async function send(url, body, raw = false) {
    const res = await fetch(url, raw ? { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(await readError(res));
    return res.json();
  }

  /** Run an action from a button: no double clicks, and the reason of a failure next to it. */
  async function act(btn, msgId, busy, work) {
    const msg = $(msgId), text = btn.textContent;
    btn.disabled = true;
    msg.className = "setup-msg";
    msg.textContent = busy;
    try {
      msg.textContent = (await work()) || "";
    } catch (err) {
      msg.className = "setup-msg err";
      msg.textContent = err.message;
    } finally {
      btn.disabled = false;
      btn.textContent = text;
    }
  }

  const options = (list, value) => list.map(([v, name]) => `<option value="${escapeHtml(v)}"${v === value ? " selected" : ""}>${escapeHtml(name)}</option>`).join("");

  window.renderSetupTab = async function renderSetupTab() {
    setup = await apiGet("/api/setup");
    changes = {};
    drawSources();
    drawCategories();
    drawAccounts();
    drawPeople();
    const { emi } = await apiGet("/api/lending-emi");
    window.loanTermsForm("setup-loans", emi.active, () => refreshActiveTab());
    if (!file) resetFile();
    else fillTargets();
  };

  // ---------- 1. sources ----------
  function drawSources() {
    $("setup-sources").innerHTML = setup.sources.map((s) => {
      const months = Object.keys(s.months), open = s.id === setup.active;
      return `<div class="source-card${open ? " open" : ""}" data-id="${escapeHtml(s.id)}">
        <div class="source-top"><strong>${escapeHtml(s.label)}</strong><span class="pill">${escapeHtml(s.kind)}</span>${open ? '<span class="pill pill-on">Open now</span>' : ""}</div>
        <div class="card-hint">${s.rows ? `${s.rows.toLocaleString()} payments · ${s.accounts} account${s.accounts === 1 ? "" : "s"} · ${MONTH_LABEL(months[0])} to ${MONTH_LABEL(months[months.length - 1])}` : "No data yet"}</div>
        <div class="source-strip"></div>
        ${(s.files || []).length ? `<div class="card-hint">Last file: ${escapeHtml(s.files[s.files.length - 1].name)} (${s.files[s.files.length - 1].rows.toLocaleString()} new)</div>` : ""}
        <div class="source-actions">
          ${open || !s.available ? "" : '<button type="button" class="btn" data-act="open">Open</button>'}
          ${open && s.can_sync ? '<button type="button" class="btn" data-act="sync">Sync now</button><button type="button" class="btn btn-ghost" data-act="full">Full sync</button>' : ""}
          ${s.can_remove ? '<button type="button" class="btn btn-ghost" data-act="remove">Remove</button>' : ""}
        </div></div>`;
    }).join("");
    setup.sources.forEach((s) => {
      const card = $("setup-sources").querySelector(`[data-id="${CSS.escape(s.id)}"]`);
      drawStrip(card.querySelector(".source-strip"), s.months);
      card.querySelectorAll("[data-act]").forEach((btn) => btn.addEventListener("click", () => sourceAction(btn, s)));
    });
  }

  /** One cell per month; darker means more payments. Gaps show months without data. */
  function drawStrip(el, months) {
    const have = Object.keys(months);
    if (!have.length) return;
    const all = [];
    for (let [y, m] = have[0].split("-").map(Number); all.length < 600; m++) {
      if (m > 12) { m = 1; y++; }
      all.push(`${y}-${String(m).padStart(2, "0")}`);
      if (all[all.length - 1] >= have[have.length - 1]) break;
    }
    const w = 300, x = d3.scaleBand().domain(all).range([0, w]).padding(all.length > 100 ? 0 : 0.12), top = d3.quantile(Object.values(months).sort(d3.ascending), 0.9) || 1;
    const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${w} 22`).attr("preserveAspectRatio", "none");
    all.forEach((ym) => svg.append("rect").attr("x", x(ym)).attr("width", x.bandwidth()).attr("height", 22).attr("fill", months[ym] ? "#38bdf8" : "#64748b").attr("fill-opacity", months[ym] ? 0.25 + 0.75 * Math.min(1, months[ym] / top) : 0.12)
      .on("mousemove", (evt) => showTip(evt, `<strong>${MONTH_LABEL(ym)}</strong><br/>${months[ym] ? `${months[ym]} payments` : "No data"}`)).on("mouseleave", hideTip));
  }

  function sourceAction(btn, s) {
    const what = btn.dataset.act;
    if (what === "sync" || what === "full") { window.startSync(what === "full"); return; }
    if (what === "remove" && !window.confirm(`Remove "${s.label}" and its settings from this computer? The original file is not touched.`)) return;
    act(btn, "setup-source-msg", what === "open" ? "Opening…" : "Removing…", async () => {
      const out = await send(what === "open" ? "/api/setup/source" : "/api/setup/source/remove", { id: s.id });
      await window.showNewData(out.meta);
      return what === "open" ? `${s.label} is open.` : `${s.label} was removed.`;
    });
  }

  // ---------- 2. a file and its columns ----------
  function resetFile() {
    file = null;
    mapping = {};
    picked = null;
    $("setup-map").hidden = true;
    $("setup-file").value = "";
    $("setup-drop-text").innerHTML = "<strong>Choose a file</strong> or drop it here";
    setStep(1);
  }

  const setStep = (n) => document.querySelectorAll("#setup-steps li").forEach((li, i) => { li.classList.toggle("done", i + 1 < n); li.classList.toggle("now", i + 1 === n); });

  async function takeFile(f) {
    const msg = $("setup-file-msg");
    msg.className = "setup-msg";
    msg.textContent = `Reading ${f.name}…`;
    try {
      const info = await send(`/api/uploads?name=${encodeURIComponent(f.name)}`, f, true);
      file = info;
      const kept = info.remembered;
      mapping = kept ? { ...kept } : { ...info.suggested_mapping, amount_mode: info.amount_mode, date_format: info.detected_date_order || "AUTO", default_account: "", invert_sign: false };
      $("setup-drop-text").innerHTML = `<strong>${escapeHtml(f.name)}</strong> · ${info.total_rows.toLocaleString()} rows · ${info.headers.length} columns. Click to choose another file.`;
      msg.textContent = [kept ? "This file has the same columns as an earlier one, so its mapping was used again." : "The columns were matched for you. Check them below.", ...info.warnings].join(" ");
      $("setup-map").hidden = false;
      $("setup-layout").innerHTML = options(Object.entries(LAYOUTS), mapping.amount_mode);
      $("setup-date-format").value = mapping.date_format || "AUTO";
      $("setup-default-account").value = mapping.default_account || "";
      $("setup-invert").checked = Boolean(mapping.invert_sign);
      $("setup-new-name").value = f.name.replace(/\.[^.]+$/, "").slice(0, 60);
      fillTargets();
      drawMapping();
      queuePreview(0);
    } catch (err) {
      resetFile();
      msg.className = "setup-msg err";
      msg.textContent = err.message;
    }
  }

  function fillTargets() {
    const old = $("setup-target").value, sets = setup.sources.filter((s) => s.files);
    $("setup-target").innerHTML = options([["", "A new data set"], ...sets.map((s) => [s.id, `Add to "${s.label}"`])], old);
    $("setup-currency").innerHTML = options(setup.currencies.map((c) => [c.code, c.name]), $("setup-currency").value || setup.currency);
    $("setup-new-name-wrap").hidden = Boolean($("setup-target").value);
  }

  const fields = () => setup.fields.filter((f) => f.modes.includes(mapping.amount_mode));
  const sample = (h) => file.sample_rows.map((r) => r[h]).find((v) => v) || "empty";

  /** Left: the columns of the file. Right: the final columns. Lines show what goes where. */
  function drawMapping() {
    const used = new Map(fields().filter((f) => mapping[f.name]).map((f) => [mapping[f.name], f.label]));
    $("map-from").innerHTML = `<div class="map-head">Columns in your file</div>` + file.headers.map((h) =>
      `<button type="button" class="map-item${used.has(h) ? " used" : ""}${picked === h ? " picked" : ""}" data-col="${escapeHtml(h)}"><strong>${escapeHtml(h)}</strong><span>${escapeHtml(clip(sample(h), 34))}</span></button>`).join("");
    $("map-to").innerHTML = `<div class="map-head">Final columns</div>` + fields().map((f) =>
      `<div class="map-item map-field${mapping[f.name] ? " used" : f.required ? " missing" : ""}" data-field="${f.name}" title="${escapeHtml(f.help)}"><strong>${escapeHtml(f.label)}${f.required ? " *" : ""}</strong>
        <select aria-label="Column for ${escapeHtml(f.label)}">${options([["", f.required ? "Choose a column" : "Not in this file"], ...file.headers.map((h) => [h, h])], mapping[f.name] || "")}</select>
        <span class="map-help">${escapeHtml(f.help)}</span></div>`).join("");
    $("map-from").querySelectorAll("[data-col]").forEach((el) => el.addEventListener("click", () => { picked = picked === el.dataset.col ? null : el.dataset.col; drawMapping(); }));
    $("map-to").querySelectorAll("[data-field]").forEach((el) => {
      el.querySelector("select").addEventListener("change", (e) => setColumn(el.dataset.field, e.target.value));
      el.addEventListener("click", (e) => { if (picked && e.target.tagName !== "SELECT" && e.target.tagName !== "OPTION") setColumn(el.dataset.field, picked); });
    });
    drawLinks();
  }

  function setColumn(name, header) {
    // A column has one meaning, so it leaves its old place.
    if (header) Object.keys(mapping).forEach((k) => { if (mapping[k] === header && setup.fields.some((f) => f.name === k)) mapping[k] = ""; });
    mapping[name] = header;
    picked = null;
    drawMapping();
    queuePreview();
  }

  function drawLinks() {
    const svg = d3.select("#map-links"), box = $("map-links").getBoundingClientRect();
    svg.selectAll("*").remove();
    if (box.width < 20) return; // Narrow screens show only the final columns.
    svg.attr("viewBox", `0 0 ${box.width} ${box.height}`);
    const colors = d3.scaleOrdinal(["#38bdf8", "#10b981", "#f59e0b", "#a78bfa", "#f472b6", "#22d3ee"]);
    fields().forEach((f, i) => {
      const from = mapping[f.name] && $("map-from").querySelector(`[data-col="${CSS.escape(mapping[f.name])}"]`), to = $("map-to").querySelector(`[data-field="${f.name}"]`);
      if (!from || !to) return;
      const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), y0 = a.top + a.height / 2 - box.top, y1 = b.top + b.height / 2 - box.top;
      svg.append("path").attr("d", d3.linkHorizontal()({ source: [4, y0], target: [box.width - 4, y1] })).attr("fill", "none").attr("stroke", colors(i)).attr("stroke-width", 3).attr("stroke-opacity", 0.75);
      [[4, y0], [box.width - 4, y1]].forEach(([cx, cy]) => svg.append("circle").attr("cx", cx).attr("cy", cy).attr("r", 4).attr("fill", colors(i)));
    });
  }

  function queuePreview(wait = 250) {
    clearTimeout(previewTimer);
    setStep(2);
    $("setup-load").disabled = true;
    previewTimer = setTimeout(preview, wait);
  }

  async function preview() {
    const mine = JSON.stringify(mapping), box = $("setup-preview");
    try {
      const p = await send("/api/uploads/preview", { token: file.token, mapping, currency_code: $("setup-currency").value });
      if (mine !== JSON.stringify(mapping)) return; // A newer choice is on its way.
      const money = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
      box.innerHTML = `<div class="kpi-grid setup-kpis">${[["Payments", p.rows.toLocaleString(), `${p.min_date} to ${p.max_date}`], ["Money in", money.format(p.money_in), ""], ["Money out", money.format(p.money_out), ""], ["Accounts", p.accounts.length, clip(p.accounts.join(", "), 40)], ["Categories", p.categories, mapping.category ? "" : "No category column: most charts need one"]]
        .map(([k, v, s]) => `<div class="kpi"><div class="kpi-label">${k}</div><div class="kpi-value info">${escapeHtml(v)}</div><div class="kpi-sub">${escapeHtml(s)}</div></div>`).join("")}</div>
        ${p.warnings.map((w) => `<div class="setup-warn">${escapeHtml(w)}</div>`).join("")}
        <div class="card-hint">This is how the first rows will look:</div>
        <div class="table-wrap"><table><thead><tr>${p.columns.map((c, i) => `<th${i === 4 ? ' class="num"' : ""}>${escapeHtml(c)}</th>`).join("")}</tr></thead><tbody>${p.sample.map((r) => `<tr>${r.map((v, i) => `<td${i === 4 ? ` class="num ${v < 0 ? "neg" : "pos"}"` : ""}>${escapeHtml(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      $("setup-load").disabled = false;
      setStep(3);
    } catch (err) {
      if (mine !== JSON.stringify(mapping)) return;
      box.innerHTML = `<div class="setup-warn">${escapeHtml(err.message)}</div>`;
    }
  }

  function loadFile() {
    const btn = $("setup-load");
    act(btn, "setup-load-msg", "Loading and recalculating every page…", async () => {
      const out = await send("/api/uploads/commit", { token: file.token, mapping, currency_code: $("setup-currency").value, label: $("setup-new-name").value, source_id: $("setup-target").value });
      const i = out.import;
      resetFile();
      $("setup-file-msg").textContent = "";
      await window.showNewData(out.meta);
      setStep(4);
      return `Loaded ${i.rows_added.toLocaleString()} payments${i.duplicates ? `; ${i.duplicates.toLocaleString()} were there already` : ""}. Now check what your categories mean.`;
    });
  }

  // ---------- 3. categories ----------
  function drawCategories() {
    const q = $("setup-cat-search").value.trim().toLowerCase(), rows = setup.categories.filter((c) => c.name.toLowerCase().includes(q));
    $("setup-cats").innerHTML = rows.length ? rows.map((c) => {
      const now = { role: c.role, pillar: c.own_pillar ? c.pillar : "auto", ...changes[c.name] };
      return `<tr data-name="${escapeHtml(c.name)}"${changes[c.name] ? ' class="changed"' : ""}><td><strong>${escapeHtml(c.name)}</strong></td><td class="num">${fmtINR(c.paid)}</td><td class="num">${fmtINR(c.received)}</td><td class="num">${c.count.toLocaleString()}</td>
        <td><select data-key="role" aria-label="Meaning of ${escapeHtml(c.name)}">${options(setup.roles.map((r) => [r, ROLE_NAMES[r]]), now.role)}</select></td>
        <td><select data-key="pillar" aria-label="Group of ${escapeHtml(c.name)}">${options([["auto", c.own_pillar ? "Automatic" : `Automatic (${c.pillar})`], ...setup.pillars.map((p) => [p, p])], now.pillar)}</select></td></tr>`;
    }).join("") : `<tr><td colspan="6" class="card-hint">${setup.categories.length ? "No category has this name." : "Load some data first."}</td></tr>`;
    $("setup-cats").querySelectorAll("select").forEach((sel) => sel.addEventListener("change", () => {
      const tr = sel.closest("tr"), c = setup.categories.find((x) => x.name === tr.dataset.name);
      changes[c.name] = { role: c.role, pillar: c.own_pillar ? c.pillar : "auto", ...changes[c.name], [sel.dataset.key]: sel.value };
      tr.classList.add("changed");
      showChanges();
    }));
    showChanges();
  }

  function showChanges() {
    const n = Object.keys(changes).length;
    $("setup-cats-save").disabled = !n;
    $("setup-cats-save").textContent = n ? `Save ${n} change${n > 1 ? "s" : ""}` : "Save changes";
  }

  // ---------- 4. accounts ----------
  function drawAccounts() {
    $("setup-accounts-card").hidden = !setup.can_edit_accounts;
    $("setup-accounts").innerHTML = setup.accounts.map((a) => `<tr data-name="${escapeHtml(a.name)}"><td><strong>${escapeHtml(a.name)}</strong></td><td><select aria-label="Type of ${escapeHtml(a.name)}">${options([...new Set([...setup.account_types, a.type])].map((t) => [t, t]), a.type)}</select></td>
      <td class="num"><input type="number" step="0.01" value="${a.balance}" aria-label="Balance of ${escapeHtml(a.name)}" /></td></tr>`).join("");
  }

  // ---------- 5. people, currency, pages ----------
  function drawPeople() {
    $("setup-people").innerHTML = "";
    setup.people.forEach(addPerson);
    $("setup-main-currency").innerHTML = options(setup.currencies.map((c) => [c.code, c.name]), setup.currency);
    $("setup-pages").innerHTML = [...document.querySelectorAll(".sidebar .tab[data-tab]")].filter((t) => !["overview", "setup"].includes(t.dataset.tab)).map((t) =>
      `<label class="toggle-chip"><input type="checkbox" value="${t.dataset.tab}"${setup.pages_off.includes(t.dataset.tab) ? "" : " checked"} /> ${escapeHtml(t.textContent)}</label>`).join("");
  }

  function addPerson(p = { name: "", keywords: [], color: "#22d3ee", is_primary: false }) {
    const row = document.createElement("div");
    row.className = "person-row";
    row.innerHTML = `<input type="color" value="${escapeHtml(p.color)}" aria-label="Color" /><input type="text" class="p-name" placeholder="Name" maxlength="60" value="${escapeHtml(p.name)}" aria-label="Name" />
      <input type="text" class="p-words" placeholder="Words that mean this person, such as mom, mother" value="${escapeHtml(p.keywords.join(", "))}" aria-label="Words" />
      <label class="toggle-chip" title="The Family Care page shows this person first"><input type="radio" name="p-main"${p.is_primary ? " checked" : ""} /> Main</label><button type="button" class="btn btn-ghost" aria-label="Remove this person">×</button>`;
    row.querySelector("button").addEventListener("click", () => row.remove());
    $("setup-people").appendChild(row);
  }

  function savePeople(btn) {
    act(btn, "setup-people-msg", "Saving…", async () => {
      const people = [...document.querySelectorAll("#setup-people .person-row")].map((r) => ({
        name: r.querySelector(".p-name").value.trim(), color: r.querySelector('[type="color"]').value, is_primary: r.querySelector('[type="radio"]').checked,
        keywords: r.querySelector(".p-words").value.split(",").map((w) => w.trim()).filter(Boolean),
      })).filter((p) => p.name);
      people.forEach((p) => { if (!p.keywords.length) p.keywords = [p.name]; });
      const off = [...document.querySelectorAll("#setup-pages input")].filter((i) => !i.checked).map((i) => i.value);
      const out = await send("/api/profile", { family_members: people, currency_code: $("setup-main-currency").value, pages_off: off });
      await window.showNewData(out.meta, { keepPeriod: true });
      return "Saved. Every page uses these settings now.";
    });
  }

  window.addEventListener("DOMContentLoaded", () => {
    const drop = $("setup-drop");
    $("setup-file").addEventListener("change", (e) => { if (e.target.files[0]) takeFile(e.target.files[0]); });
    ["dragenter", "dragover"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) takeFile(e.dataTransfer.files[0]); });
    $("setup-layout").addEventListener("change", (e) => { mapping.amount_mode = e.target.value; drawMapping(); queuePreview(); });
    $("setup-date-format").addEventListener("change", (e) => { mapping.date_format = e.target.value; queuePreview(); });
    $("setup-default-account").addEventListener("input", (e) => { mapping.default_account = e.target.value; queuePreview(); });
    $("setup-invert").addEventListener("change", (e) => { mapping.invert_sign = e.target.checked; queuePreview(); });
    $("setup-currency").addEventListener("change", () => file && queuePreview());
    $("setup-target").addEventListener("change", fillTargets);
    $("setup-load").addEventListener("click", loadFile);
    $("setup-cat-search").addEventListener("input", drawCategories);
    $("setup-cats-save").addEventListener("click", (e) => act(e.target, "setup-cats-msg", "Saving and recalculating…", async () => {
      const out = await send("/api/setup/categories", { changes });
      await window.showNewData(out.meta, { keepPeriod: true });
      return "Saved. Every page uses the new meaning now.";
    }).then(showChanges));
    $("setup-accounts-save").addEventListener("click", (e) => act(e.target, "setup-accounts-msg", "Saving…", async () => {
      const accounts = Object.fromEntries([...document.querySelectorAll("#setup-accounts tr")].map((tr) => [tr.dataset.name, { type: tr.querySelector("select").value, balance: Number(tr.querySelector("input").value) }]));
      const out = await send("/api/setup/accounts", { accounts });
      await window.showNewData(out.meta, { keepPeriod: true });
      return "Saved.";
    }));
    $("setup-person-add").addEventListener("click", () => addPerson());
    $("setup-people-save").addEventListener("click", (e) => savePeople(e.target));
    window.addEventListener("resize", () => file && state.activeTab === "setup" && drawLinks());
  });
})();
