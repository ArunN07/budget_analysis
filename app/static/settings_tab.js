/* Settings: one page for everything that can be configured. Each part loads when it is opened, saves in place, and never redraws the page. */
(() => {
  const $ = (id) => document.getElementById(id);
  const PART_KEY = "bp_settings_part";
  let queue = Promise.resolve();

  async function send(url, body, raw = false) {
    const res = await fetch(url, raw ? { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(await readError(res));
    return res.json();
  }

  /** Save one change. Changes wait for each other, so that a quick second click cannot undo the first one. */
  function save(part, change) {
    const mine = queue.then(() => send(`/api/settings/${part}`, change)).then((out) => { applyMetaState(out.meta); return out.section; });
    queue = mine.catch(() => {});
    return mine;
  }

  /** Say next to the control what happened: saving, saved, or why it failed. */
  async function tell(el, work, done = "Saved") {
    el.className = `${el.dataset.base || (el.dataset.base = el.className)}`;
    el.textContent = "Saving…";
    try {
      const out = await work();
      el.classList.add("ok");
      el.textContent = `✓ ${done}`;
      return out;
    } catch (err) {
      el.classList.add("err");
      el.textContent = err.message;
      return null;
    }
  }

  /** The same for a button, which must not be pressed twice. */
  async function act(btn, msg, work, done) {
    btn.disabled = true;
    try { return await tell(msg, work, done); } finally { btn.disabled = false; }
  }

  const options = (list, value) => list.map(([v, name]) => `<option value="${escapeHtml(v)}"${v === value ? " selected" : ""}>${escapeHtml(name)}</option>`).join("");
  const number = (v) => (v === "" ? null : Number(v));
  const title = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  window.settingsKit = { send, act, tell, options };

  // ---------- the page and its parts ----------
  const PARTS = {
    data: () => window.renderSetupData(), goal: () => window.renderGoalSettings(), categories: () => window.renderSetupCategories(),
    loans: async () => drawLoans(await apiGet("/api/settings/loans")), debts: async () => drawDebts(await apiGet("/api/settings/debts")), investments: async () => drawInvestments(await apiGet("/api/settings/investments")),
    payments: async () => drawPayments(await apiGet("/api/settings/payments")), you: async () => drawYou(await apiGet("/api/settings/you")), rules: async () => drawRules(await apiGet("/api/settings/rules")),
  };
  const current = () => { const p = sessionStorage.getItem(PART_KEY); return p in PARTS ? p : "data"; };

  window.renderSetupTab = function renderSetupTab() {
    const part = current(), nav = $("set-nav"), on = nav.querySelector(`[data-set="${part}"]`);
    nav.scrollLeft = on.offsetLeft - (nav.clientWidth - on.offsetWidth) / 2; // On a phone the open part must be visible.
    document.querySelectorAll("#set-nav button").forEach((b) => { const on = b.dataset.set === part; b.classList.toggle("active", on); b.setAttribute("aria-selected", String(on)); });
    document.querySelectorAll("#tab-setup .set-page").forEach((p) => { p.hidden = p.id !== `set-${part}`; });
    return PARTS[part]();
  };

  /** Open Settings at one part, from a link on any page. */
  window.openSettings = function openSettings(part) {
    sessionStorage.setItem(PART_KEY, part);
    return openTab("setup");
  };

  // ---------- loans ----------
  let loans = null;
  function assetOptions(link, names) {
    const found = link.source === "words" ? `Found: ${link.asset}` : "Found nothing";
    return options([["auto", found], ["", "Nothing that lasts"], ...names.map((n) => [`=${n}`, n]), ["new", "Something else…"]], link.source === "you" ? (link.asset ? `=${link.asset}` : "") : "auto");
  }

  /** A loan and what it bought. "Something else" asks for a name, for a flat that only the bank paid for. */
  function wireAsset(box, loan) {
    const sel = box.querySelector("[data-asset]"), msg = box.querySelector(".set-state"), own = box.querySelector("[data-new]");
    const put = (asset) => tell(msg, async () => {
      loans = await save("loans", { loan, asset });
      const link = [...loans.loans, ...loans.earlier].find((x) => x.loan === loan).link;
      sel.innerHTML = assetOptions(link, loans.assets);
      own.hidden = true;
    });
    sel.addEventListener("change", () => {
      own.hidden = sel.value !== "new";
      if (sel.value === "new") own.focus();
      else put(sel.value === "auto" ? null : sel.value.replace(/^=/, ""));
    });
    own.addEventListener("change", () => own.value.trim() && put(own.value.trim()));
  }
  const assetField = (x, names) => `<select data-asset aria-label="What ${escapeHtml(x.loan)} paid for">${assetOptions(x.link, names)}</select><input type="text" data-new hidden maxlength="80" placeholder="Name, such as My flat" aria-label="Name of what it paid for" />`;

  function loanRow(x, names) {
    const v = (k) => x.terms[k] ?? "", [year, month] = (x.terms.first_emi || "").split("-"), [autoYear, autoMonth] = x.first_emi.split("-");
    return `<div class="loan-row goal-form" data-loan="${escapeHtml(x.loan)}"><span class="goal-loan">${escapeHtml(x.loan)} · ${fmtINR(x.emi)} a month<small>${loanState(x)}</small></span>
      <label>Total tenure<span class="goal-two"><input type="number" min="1" max="480" step="1" data-k="tenure" value="${v("tenure")}" placeholder="${x.tenure || "?"}"><select data-k="unit" aria-label="Unit of the tenure"><option value="1">months</option><option value="12">years</option></select></span></label>
      <label>First EMI<span class="goal-two"><select data-k="month" aria-label="Month of the first EMI"><option value="">${MONTH_NAMES[Number(autoMonth)]}?</option>${MONTH_NAMES.slice(1).map((m, k) => `<option value="${k + 1}"${Number(month) === k + 1 ? " selected" : ""}>${m}</option>`).join("")}</select><input type="number" min="1990" max="2100" step="1" data-k="year" value="${year || ""}" placeholder="${autoYear}" aria-label="Year of the first EMI"></span></label>
      <label>Interest per year %<input type="number" min="0" max="60" step="0.05" data-k="rate" value="${v("rate")}" placeholder="${x.rate}${x.rate_source === "assumed" ? "?" : ""}"></label>
      <label>Amount borrowed<input type="number" min="0" step="any" data-k="amount" value="${v("amount")}" placeholder="optional"></label>
      <label>Still owed today<input type="number" min="0" step="any" data-k="left" value="${v("left")}" placeholder="${x.left === null ? "optional" : Math.round(x.left)}"></label>
      <label>It paid for<span class="goal-two">${assetField(x, names)}</span></label>
      <button type="button" class="btn" data-act="save">Save terms</button><button type="button" class="btn btn-ghost" data-act="clear"${Object.keys(x.terms).length ? "" : " hidden"}>Clear terms</button>
      <span class="set-state" role="status">${escapeHtml(x.warning || "")}</span><small class="loan-money">${loanMoney(x)}</small></div>`;
  }
  /** Whether the records show the money of the loan. Without it, the price of what it paid for is too low. */
  const loanMoney = (x) => x.received ? `Your records show ${fmtINR(x.received)} received from ${x.received_on}.` : `The money of this loan is not in your records. If you want it there, add two entries on the day of the purchase, in one account: the amount received with the category of your EMIs, and the same amount paid for ${escapeHtml(x.link?.asset || "what you bought")}. No balance changes.`;
  const loanState = (x) => `${x.to_go !== null ? `${x.made} of ${x.tenure} EMIs paid` : `${x.recorded} EMIs in your records`} · ${x.latest_end ? `ends ${MONTH_LABEL(x.latest_end)}${x.earliest_end === x.latest_end ? "" : " at the latest"}` : "end not known"} · ${x.left === null ? "balance not known" : `${x.source === "you" ? "" : "about "}${fmtINR(x.left)} still owed`}`;

  function drawLoans(d) {
    loans = d;
    $("set-loan-rows").innerHTML = d.loans.length ? d.loans.map((x) => loanRow(x, d.assets)).join("") : '<p class="card-hint">No running EMI was found.</p>';
    $("set-loan-rows").querySelectorAll(".loan-row").forEach(wireLoan);
    $("set-earlier").hidden = !d.earlier.length;
    $("set-earlier-rows").innerHTML = d.earlier.map((x) => `<tr data-loan="${escapeHtml(x.loan)}"><td><strong>${escapeHtml(x.loan)}</strong></td><td>${assetField(x, d.assets)}</td><td><span class="set-state" role="status"></span></td></tr>`).join("");
    $("set-earlier-rows").querySelectorAll("tr").forEach((tr) => wireAsset(tr, tr.dataset.loan));
  }

  function wireLoan(row) {
    const name = row.dataset.loan, field = (k) => row.querySelector(`[data-k="${k}"]`), num = (k) => number(field(k).value), msg = row.querySelector(".set-state");
    msg.classList.toggle("err", Boolean(msg.textContent));
    wireAsset(row, name);
    const put = async (terms, btn) => {
      const out = await act(btn, msg, () => save("loans", { loan: name, terms }));
      if (!out) return;
      loans = out;
      const box = document.createElement("div"), x = out.loans.find((l) => l.loan === name);
      box.innerHTML = loanRow(x, out.assets);
      const fresh = box.firstElementChild;
      row.replaceWith(fresh);
      wireLoan(fresh);
      if (!x.warning) { const m = fresh.querySelector(".set-state"); m.classList.add("ok"); m.textContent = "✓ Saved"; }
    };
    row.querySelector('[data-act="save"]').addEventListener("click", (e) => {
      const terms = { tenure: num("tenure") === null ? null : Math.round(num("tenure") * Number(field("unit").value)), rate: num("rate"), amount: num("amount"), left: num("left") }, month = num("month"), year = num("year");
      if ((month === null) !== (year === null)) { msg.classList.add("err"); msg.textContent = "Choose the month and the year of the first EMI, or leave both empty."; return; }
      if (month) terms.first_emi = `${year}-${String(month).padStart(2, "0")}`;
      // A balance belongs to the month in which it was entered; an unchanged one keeps its month.
      const old = loans.loans.find((x) => x.loan === name).terms;
      if (terms.left !== null && terms.left === old.left) terms.left_on = old.left_on;
      put(Object.fromEntries(Object.entries(terms).filter(([, value]) => value !== null && value !== undefined)), e.currentTarget);
    });
    row.querySelector('[data-act="clear"]').addEventListener("click", (e) => put({}, e.currentTarget));
    row.querySelectorAll("input[data-k]").forEach((el) => el.addEventListener("keydown", (e) => { if (e.key === "Enter") row.querySelector('[data-act="save"]').click(); }));
  }

  // ---------- debts with people ----------
  let debts = null;
  const debtRows = () => [...$("set-debt-rows").querySelectorAll(".debt-row")], debtOf = (name) => debts.people.find((p) => p.person === name);

  /** Everybody has one row at most, so a name with a row is not offered in the other rows. */
  function offerPeople() {
    const who = (r) => r.querySelector("[data-who]"), taken = new Set(debtRows().map((r) => who(r).value).filter(Boolean));
    debtRows().forEach((r) => {
      const sel = who(r), own = sel.value;
      sel.innerHTML = options([...(own ? [] : [["", "Choose a person…"]]), ...debts.people.filter((p) => p.person === own || !taken.has(p.person)).map((p) => [p.person, `${p.person} (${p.entries.toLocaleString()} ${p.entries === 1 ? "entry" : "entries"})`])], own);
    });
    $("set-debt-add").disabled = debts.people.length <= debtRows().length;
    $("set-debt-add").textContent = debtRows().length ? "+ Add another person" : "+ Add a person";
  }

  const owes = (p, v) => (Math.abs(v) < 1 ? "nobody owes anything" : v > 0 ? `${p.person} owes you ${fmtINR(v)}` : `you owe ${p.person} ${fmtINR(-v)}`);

  /** What the filter does: how many entries are left out, and what they would change. */
  function describeDebt(row) {
    const p = debtOf(row.querySelector("[data-who]").value), text = row.querySelector("small"), n = p && `${p.entries.toLocaleString()} ${p.entries === 1 ? "entry" : "entries"}`;
    text.className = "";
    if (!p) { text.textContent = ""; return; }
    if (!p.entries) { text.textContent = "This name is no longer in your records. You can remove it."; return; }
    if (!p.left_out) { text.textContent = `${n} from ${p.first} to ${p.last}. All of them count.`; return; }
    text.classList.toggle("warn", Math.abs(p.open_left) >= 1);
    text.textContent = `${p.left_out.toLocaleString()} of ${n} ${p.left_out === 1 ? "is" : "are"} left out. With all entries, ${owes(p, p.open_left + p.open_now)}. With what counts now, ${p.left_out === p.entries ? "this person is in no debt figure" : owes(p, p.open_now)}.`;
  }

  // One save after the other: while a date is typed the field reports several changes.
  let debtQueue = Promise.resolve(), debtLists = 0;
  const inTurn = (job) => (debtQueue = debtQueue.then(job, job));

  const COLUMNS = ["Note", "Description", "Category", "Account", "Amount", "Date"];
  const TEXT_HOWS = [["is_not", "is not"], ["is", "is"], ["has_not", "does not contain"], ["has", "contains"]], NUMBER_HOWS = { Amount: [["min", "is at least"], ["max", "is at most"]], Date: [["max", "is on or before"], ["min", "is on or after"]] };

  /** One condition of a person: a column, a comparison, and a value that the records of this person suggest. */
  function addCondition(row, put, c = { column: "Note", how: "is_not", value: "" }) {
    const box = document.createElement("div"), list = `debt-values-${++debtLists}`;
    box.className = "debt-if";
    box.innerHTML = `<span></span><select data-column aria-label="Column">${options(COLUMNS.map((x) => [x, x]), c.column)}</select><select data-how aria-label="Comparison"></select><input data-value aria-label="Value" list="${list}" maxlength="200" /><datalist id="${list}"></datalist><button type="button" class="btn btn-ghost" aria-label="Remove this condition">×</button>`;
    const [column, how, value] = ["column", "how", "value"].map((k) => box.querySelector(`[data-${k}]`));
    const fit = (chosen, text) => {
      how.innerHTML = options(NUMBER_HOWS[column.value] || TEXT_HOWS, chosen);
      value.type = { Amount: "number", Date: "date" }[column.value] || "text";
      value.placeholder = value.type === "text" ? "Choose or type a text" : "";
      value.value = text;
    };
    value.addEventListener("focus", () => { box.querySelector("datalist").innerHTML = (debtOf(row.querySelector("[data-who]").value)?.values[column.value] || []).map((v) => `<option value="${escapeHtml(v)}"></option>`).join(""); });
    column.addEventListener("change", () => { fit("", ""); put(); });
    [how, value].forEach((el) => el.addEventListener("change", put));
    box.querySelector("button").addEventListener("click", () => { box.remove(); put(); });
    fit(c.how, c.value);
    row.querySelector(".debt-ifs").appendChild(box);
    return box;
  }

  /** The rule as it stands in the row. null while something is only half filled in. */
  function readRule(row) {
    const day = row.querySelector("[data-start]"), parts = [...row.querySelectorAll(".debt-if")].map((b) => ({ el: b.querySelector("[data-value]"), column: b.querySelector("[data-column]").value, how: b.querySelector("[data-how]").value }));
    if (row.querySelector("[data-never]").checked) return { never: true };
    if (!day.validity.valid || parts.some((p) => !p.el.validity.valid)) return null; // Half a typed year is not valid yet.
    return { start: day.value, only: parts.filter((p) => p.el.value.trim()).map((p) => ({ column: p.column, how: p.how, value: p.el.value.trim() })) };
  }

  function addDebt(p = null) {
    const row = document.createElement("div"), rule = p?.rule || {};
    row.className = "debt-row";
    row.dataset.was = p ? p.person : "";
    row.innerHTML = `<select data-who aria-label="Person">${p ? options([[p.person, p.person]], p.person) : ""}</select><label data-from>Count from <input data-start type="date" min="1990-01-01" value="${rule.start || ""}" /></label><label><input data-never type="checkbox"${rule.never ? " checked" : ""} /> Count nothing</label><button type="button" class="btn btn-ghost" data-remove aria-label="Remove this person">×</button><span class="set-state" role="status"></span><div class="debt-ifs"></div><button type="button" class="set-link" data-more>+ Add a condition</button><small></small>`;
    const sel = row.querySelector("[data-who]"), msg = row.querySelector(".set-state"), never = row.querySelector("[data-never]");
    const state = () => { const r = readRule(row); return r && JSON.stringify([sel.value, r]); };
    const show = () => ["[data-from]", ".debt-ifs", "[data-more]"].forEach((q) => { row.querySelector(q).hidden = never.checked; });
    let saved = "";
    const put = () => inTurn(async () => {
      const person = sel.value, now = state();
      if (!row.isConnected || !person || !now || now === saved || (!saved && now === JSON.stringify([person, { start: "", only: [] }]))) return; // Nothing is chosen yet.
      const out = await tell(msg, () => save("debts", { person, rule: JSON.parse(now)[1], was: row.dataset.was }));
      saved = out ? now : "?";
      if (!out) return;
      row.dataset.was = person;
      learnDebts(out);
    });
    (rule.only || []).forEach((c) => addCondition(row, put, c));
    if (p) saved = state();
    show();
    sel.addEventListener("change", () => { offerPeople(); describeDebt(row); put(); });
    row.querySelector("[data-start]").addEventListener("change", put);
    never.addEventListener("change", () => { show(); put(); });
    row.querySelector("[data-more]").addEventListener("click", () => addCondition(row, put).querySelector("[data-value]").focus());
    row.querySelector("[data-remove]").addEventListener("click", ({ currentTarget }) => inTurn(async () => {
      if (row.dataset.was) {
        const out = await act(currentTarget, msg, () => save("debts", { person: row.dataset.was, rule: null }));
        if (!out) return;
        learnDebts(out);
      }
      row.remove();
      offerPeople();
    }));
    $("set-debt-rows").appendChild(row);
    return row;
  }

  /** New figures after any change. The rows and the query keep what is being typed. */
  function learnDebts(d) {
    debts = d;
    debtRows().forEach(describeDebt);
    const names = (list) => list.map((x) => `<strong>${escapeHtml(x)}</strong>`).join(", "), left = d.people.filter((p) => p.left_out), sum = (k) => d.people.reduce((n, p) => n + p[k], 0);
    $("set-debt-doubts").innerHTML = [d.unknown.length ? `Not found in your loan entries: ${names(d.unknown)}. Check the spelling.` : "", d.idle.length ? `Named in the query, but all their entries count: ${names(d.idle)}. This is fine if you want it.` : ""].filter(Boolean).map((t) => `<p>${t}</p>`).join("");
    $("set-debt-sum").textContent = left.length ? `${sum("left_out").toLocaleString()} of ${sum("entries").toLocaleString()} entries are left out, for ${left.length} of ${d.people.length} people.` : "Nothing is left out. All entries count.";
    $("set-debt-left").hidden = !left.length;
    $("set-debt-left").querySelector("tbody").innerHTML = left.sort((a, b) => b.left_out - a.left_out).map((p) => `<tr><td><strong>${escapeHtml(p.person)}</strong></td><td class="num">${p.left_out.toLocaleString()} of ${p.entries.toLocaleString()}</td><td class="num">${fmtINR(p.open_left + p.open_now)}</td><td class="num">${p.left_out === p.entries ? "—" : fmtINR(p.open_now)}</td></tr>`).join("");
  }

  async function saveQuery(btn, query) {
    const out = await act(btn, $("set-debt-query-msg"), () => save("debts", { query }), query ? "Saved" : "Removed");
    if (!out) return;
    $("set-debt-query").value = out.query;
    learnDebts(out);
  }

  function drawDebts(d) {
    const box = $("set-debt-query"), typing = debts && box.value.trim() !== debts.query, started = debtRows().filter((r) => !r.dataset.was); // Newer data must not remove what is being filled in.
    debts = d;
    $("set-debt-rows").innerHTML = d.people.length ? "" : '<p class="card-hint">Your records have no Loan To or Loan From entries.</p>';
    d.people.filter((p) => p.rule).forEach((p) => addDebt(p));
    $("set-debt-rows").append(...started.filter((r) => !debtOf(r.querySelector("[data-who]").value)?.rule));
    if (!typing) box.value = d.query;
    offerPeople();
    learnDebts(d);
  }

  // ---------- investments ----------
  function drawInvestments(d) {
    $("set-inv-rows").innerHTML = d.holdings.length ? d.holdings.map((h) => `<tr data-name="${escapeHtml(h.name)}"><td><strong>${escapeHtml(h.name)}</strong><br/><span class="card-hint">${escapeHtml(h.kind)}${h.financed ? ` · ${fmtCompact(h.financed)} paid by a loan` : h.loan?.missing != null ? " · the bank's payment is not in your records" : ""}</span></td><td class="num">${fmtINR(h.put)}</td><td class="num">${fmtINR(h.back)}</td><td class="num">${!h.loan || (h.loan.known && !h.loan.left) ? "—" : h.loan.known ? fmtINR(h.loan.left) : "Not known"}</td>
      <td class="num"><input type="number" min="0" step="any" value="${h.value_now ?? ""}" placeholder="not entered" aria-label="Value of ${escapeHtml(h.name)} today" /></td><td><input type="checkbox"${h.waiting ? " checked" : ""} aria-label="${escapeHtml(h.name)} is paid but not received yet" /></td><td><span class="set-state" role="status"></span></td></tr>`).join("") : `<tr><td colspan="7" class="card-hint">${escapeHtml(d.reason || "No investments are recorded.")}</td></tr>`;
    $("set-inv-rows").querySelectorAll("tr[data-name]").forEach((tr) => {
      const name = tr.dataset.name, msg = tr.querySelector(".set-state");
      tr.querySelector('[type="number"]').addEventListener("change", (e) => tell(msg, () => save("investments", { name, value: number(e.target.value) })));
      tr.querySelector('[type="checkbox"]').addEventListener("change", (e) => tell(msg, () => save("investments", { name, waiting: e.target.checked })));
    });
  }

  // ---------- one-time and regular ----------
  let payments = null;
  function drawPayments(d) {
    payments = d;
    summary();
    purchases();
    bills();
  }

  function summary() {
    const last = payments.years[0] || 0;
    $("set-once-sum").textContent = payments.years.length ? `One-time purchases cost ${fmtINR(last)} in the last 12 months. A usual year had ${fmtINR(payments.usual_year)}, and plans use that. You can enter your own yearly amount under Goal.` : "A full year of records is needed to know a usual year.";
  }

  function purchases() {
    const q = $("set-pay-search").value.trim().toLowerCase(), show = $("set-pay-show").value;
    const rows = payments.purchases.filter((p) => `${p.what} ${p.category} ${p.payee}`.toLowerCase().includes(q) && (show === "all" || (show === "mine" ? p.mark : show === (p.once ? "once" : "again"))));
    $("set-pay-rows").innerHTML = rows.length ? rows.map((p) => `<tr data-id="${escapeHtml(p.id)}"${p.mark ? ' class="changed"' : ""}><td>${p.date}</td><td><strong>${escapeHtml(p.what)}</strong><br/><span class="card-hint">${escapeHtml(p.category)} · ${escapeHtml(p.payee)}${p.payments > 1 ? ` · ${p.payments} payments` : ""}</span></td><td class="num">${fmtINR(p.amount)}</td><td>${escapeHtml(p.why)}</td>
      <td><select aria-label="${escapeHtml(p.what)} counts as">${options([["", `Automatic (${p.auto === "once" ? "one-time" : "comes back"})`], ["once", "One-time"], ["again", "Comes back"]], p.mark || "")}</select></td><td><span class="set-state" role="status"></span></td></tr>`).join("") : '<tr><td colspan="6" class="card-hint">No large payment matches.</td></tr>';
    $("set-pay-rows").querySelectorAll("tr[data-id]").forEach((tr) => tr.querySelector("select").addEventListener("change", (e) => mark(tr, tr.dataset.id, e.target.value || null)));
  }

  function bills() {
    const rows = [...payments.bills.map((b) => ({ id: b.id, name: b.description, sub: `${b.category} · ${b.payee}`, cycle: b.cycle, amount: fmtINR(b.amount), seen: b.seen, on: true })), ...payments.stopped.map((b) => ({ id: b.id, name: b.description, sub: "You said that this is not regular", cycle: "—", amount: "—", seen: "—", on: false }))];
    $("set-bill-rows").innerHTML = rows.length ? rows.map((b) => `<tr data-id="${escapeHtml(b.id)}"${b.on ? "" : ' class="changed"'}><td><strong>${escapeHtml(b.name)}</strong><br/><span class="card-hint">${escapeHtml(b.sub)}</span></td><td>${b.cycle}</td><td class="num">${b.amount}</td><td class="num">${b.seen}</td><td><select aria-label="Is ${escapeHtml(b.name)} regular?">${options([["", "Yes, automatic"], ["no", "No"]], b.on ? "" : "no")}</select></td><td><span class="set-state" role="status"></span></td></tr>`).join("") : '<tr><td colspan="6" class="card-hint">No regular bill was found.</td></tr>';
    $("set-bill-rows").querySelectorAll("tr[data-id]").forEach((tr) => tr.querySelector("select").addEventListener("change", (e) => mark(tr, tr.dataset.id, e.target.value || null)));
  }

  async function mark(tr, id, value) {
    const out = await tell(tr.querySelector(".set-state"), () => save("payments", { marks: { [id]: value } }));
    if (!out) return;
    payments = out; // The row stays where it is; a filter or the next visit sorts it again.
    tr.classList.toggle("changed", Boolean(value));
    summary();
  }

  // ---------- you and your family ----------
  let you = null;
  function drawYou(d) {
    you = d;
    $("setup-people").innerHTML = "";
    d.people.forEach(addPerson);
    $("set-names").checked = d.show_names;
    drawEvent();
    $("set-values").innerHTML = `${[0, 1, 2].map((i) => `<label class="m-field"><span>${["First", "Second", "Third"][i]}</span><select>${options([["", "Choose…"], ...d.value_choices.map((v) => [v, v])], d.values[i] || "")}</select></label>`).join("")}<button type="button" class="btn">Save</button>`;
    $("set-values").querySelector("button").addEventListener("click", (e) => act(e.currentTarget, $("set-values-msg"), () => save("you", { values: [...$("set-values").querySelectorAll("select")].map((s) => s.value) })));
    $("setup-main-currency").innerHTML = options(d.currencies.map((c) => [c.code, c.name]), d.currency);
    $("setup-pages").innerHTML = [...document.querySelectorAll(".sidebar .tab[data-tab]")].filter((t) => !["overview", "setup"].includes(t.dataset.tab)).map((t) => `<label class="toggle-chip"><input type="checkbox" value="${t.dataset.tab}"${d.pages_off.includes(t.dataset.tab) ? "" : " checked"} /> ${escapeHtml(t.textContent)}</label>`).join("");
  }

  function drawEvent() {
    const e = you.event;
    $("set-event-kind").innerHTML = options(you.event_kinds.map((k) => [k, title(k)]), e.kind);
    $("set-event-date").value = e.date || "";
    $("set-event-relation").innerHTML = options(["wife", "husband", "partner"].map((r) => [r, title(r)]), e.relation || "partner");
    $("set-event-person").innerHTML = options([["", "The one with this relation"], ...you.people.map((p) => [p.name, p.name])], e.person || "");
  }

  function addPerson(p = { name: "", keywords: [], color: "#22d3ee", is_primary: false, relation: "" }) {
    const row = document.createElement("div");
    row.className = "person-row";
    row.dataset.was = p.name;
    row.innerHTML = `<input type="color" value="${escapeHtml(p.color)}" aria-label="Color" /><input type="text" class="p-name" placeholder="Name" maxlength="60" value="${escapeHtml(p.name)}" aria-label="Name" />
      <select class="p-relation" aria-label="Relation">${options([["", "Relation: none"], ...you.relations.map((r) => [r, `My ${r}`])], p.relation || "")}</select>
      <input type="text" class="p-words" placeholder="Words that mean this person, such as mom, mother" value="${escapeHtml(p.keywords.join(", "))}" aria-label="Words" />
      <label class="toggle-chip" title="The Family Care page shows this person first"><input type="radio" name="p-main"${p.is_primary ? " checked" : ""} /> Main</label><button type="button" class="btn btn-ghost" aria-label="Remove this person">×</button>${p.payments === undefined ? "" : `<small class="p-found">${p.payments ? `${p.payments.toLocaleString()} payments found` : "No payment found. Add the words that your records use for this person."}</small>`}`;
    row.querySelector("button").addEventListener("click", () => row.remove());
    $("setup-people").appendChild(row);
  }

  function readPeople() {
    const people = [...document.querySelectorAll("#setup-people .person-row")].map((r) => ({
      was: r.dataset.was, name: r.querySelector(".p-name").value.trim(), color: r.querySelector('[type="color"]').value, is_primary: r.querySelector('[type="radio"]').checked, relation: r.querySelector(".p-relation").value,
      keywords: r.querySelector(".p-words").value.split(",").map((w) => w.trim()).filter(Boolean),
    })).filter((p) => p.name);
    people.forEach((p) => { if (!p.keywords.length) p.keywords = [p.name]; });
    return people;
  }

  // ---------- rules and words ----------
  function drawRules(d) {
    const groups = d3.group(d.rules, (r) => r.group), unit = (r) => (r.unit === "money" ? state.currency.symbol : r.unit);
    $("set-rule-rows").innerHTML = [...groups].map(([name, rules]) => `<fieldset class="rule-group"><legend>${escapeHtml(name)}</legend>${rules.map((r) => `<div class="rule${r.own ? " own" : ""}${r.words ? " words" : ""}" data-key="${escapeHtml(r.key)}" data-text="${escapeHtml(`${r.label} ${name} ${r.words ? r.value.join(" ") : ""}`.toLowerCase())}">
      <label><span>${escapeHtml(r.label)}</span>${r.words ? `<textarea rows="2" spellcheck="false">${escapeHtml(r.value.join(", "))}</textarea>` : `<span class="goal-two"><input type="number" min="${r.low}" max="${r.high}" step="any" value="${r.value}" /> ${escapeHtml(unit(r))}</span>`}</label>
      <button type="button" class="btn btn-ghost" title="Back to ${escapeHtml(r.words ? "the original words" : String(r.default))}">Reset</button><span class="set-state" role="status"></span>${r.help ? `<small>${escapeHtml(r.help)}</small>` : ""}</div>`).join("")}</fieldset>`).join("");
    $("set-rule-rows").querySelectorAll(".rule").forEach((box) => {
      const key = box.dataset.key, field = box.querySelector("input, textarea");
      const put = async (value) => {
        const out = await tell(box.querySelector(".set-state"), () => save("rules", { rules: { [key]: value } }));
        if (!out) return;
        const r = out.rules.find((x) => x.key === key);
        box.classList.toggle("own", r.own);
        field.value = r.words ? r.value.join(", ") : r.value;
      };
      field.addEventListener("change", () => { if (field.value.trim() !== "") put(field.tagName === "TEXTAREA" ? field.value : Number(field.value)); });
      box.querySelector("button").addEventListener("click", () => put(null));
    });
    filterRules();
  }

  function filterRules() {
    const q = $("set-rule-search").value.trim().toLowerCase();
    document.querySelectorAll("#set-rule-rows .rule").forEach((b) => { b.hidden = !b.dataset.text.includes(q); });
    document.querySelectorAll("#set-rule-rows fieldset").forEach((f) => { f.hidden = !f.querySelector(".rule:not([hidden])"); });
  }

  window.addEventListener("DOMContentLoaded", () => {
    document.addEventListener("click", (e) => { const link = e.target.closest("[data-settings]"); if (link) window.openSettings(link.dataset.settings); });
    $("set-nav").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { sessionStorage.setItem(PART_KEY, b.dataset.set); refreshActiveTab(); } });
    $("set-debt-add").addEventListener("click", () => { const row = debtRows().find((r) => !r.querySelector("[data-who]").value) || addDebt(); offerPeople(); row.querySelector("[data-who]").focus(); });
    $("set-debt-query-save").addEventListener("click", (e) => saveQuery(e.currentTarget, $("set-debt-query").value.trim()));
    $("set-debt-query-clear").addEventListener("click", (e) => { $("set-debt-query").value = ""; saveQuery(e.currentTarget, ""); });
    $("set-pay-search").addEventListener("input", purchases);
    $("set-pay-show").addEventListener("change", purchases);
    $("set-rule-search").addEventListener("input", filterRules);
    $("setup-person-add").addEventListener("click", () => addPerson());
    $("setup-people-save").addEventListener("click", async (e) => {
      const out = await act(e.currentTarget, $("setup-people-msg"), () => save("you", { people: readPeople(), show_names: $("set-names").checked }));
      if (out) { you = out; $("setup-people").innerHTML = ""; out.people.forEach(addPerson); drawEvent(); }
    });
    $("set-names").addEventListener("change", (e) => tell($("setup-people-msg"), () => save("you", { show_names: e.target.checked })));
    $("set-event-save").addEventListener("click", (e) => act(e.currentTarget, $("set-event-msg"), () => save("you", { event: { date: $("set-event-date").value, kind: $("set-event-kind").value, relation: $("set-event-relation").value, person: $("set-event-person").value } })));
    $("set-pages-save").addEventListener("click", (e) => act(e.currentTarget, $("set-pages-msg"), () => save("you", { currency: $("setup-main-currency").value, pages_off: [...document.querySelectorAll("#setup-pages input")].filter((i) => !i.checked).map((i) => i.value) })));
  });
})();
