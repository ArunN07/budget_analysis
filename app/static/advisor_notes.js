/* Adviser's notes: what every panel shows, the problem in it, and the solution, for the current filters. */
window.clearAdvisorNotes = () => document.querySelectorAll(".advisor-note").forEach((n) => n.remove());

/** Keep the place of every note while it loads. Otherwise the page jumps when the notes arrive, and a click lands on the wrong chart. */
window.holdAdvisorNotes = () => document.querySelectorAll(`#tab-${state.activeTab} .card`).forEach((card) => {
  const guide = card.querySelector(".panel-summary");
  if (card.querySelector(".advisor-note")) card.querySelector(".advisor-note").classList.add("is-waiting");
  else if (guide) guide.insertAdjacentHTML("beforebegin", '<div class="advisor-note is-waiting"><div><strong>Adviser\'s note:</strong> Reading your figures…</div>' + "<div>&nbsp;</div>".repeat(7) + "</div>");
});

/** Every line is a <div> of its own, because the exports copy a note line by line. */
function solutionLines(s) {
  const line = (cls, name, text) => `<div class="${cls}"><strong>${name}:</strong> ${escapeHtml(text)}</div>`;
  return line(s.ok ? "note-fine" : "note-problem", s.ok ? "No problem here" : "Problem", s.problem)
    + `<div class="note-solution"><strong>${s.ok ? "Keep it this way" : "Solution"}:</strong></div>`
    + s.steps.map((t, i) => `<div class="note-step"><b>${i + 1}.</b> ${escapeHtml(t)}</div>`).join("")
    + (s.result ? line("note-result", "What it brings", s.result) : "");
}

/** Notes are keyed by the id of the chart, table, or text block they describe (see app/advisor.py). */
window.renderAdvisorNotes = async function renderAdvisorNotes() {
  // The screen needs one page; a report needs its own page or all of them.
  const tab = state.isPrintMode ? new URLSearchParams(location.search).get("tab") || "" : state.activeTab;
  const notes = await apiGet(`/api/advisor-notes?${queryParams({ tab })}`);
  window.clearAdvisorNotes();
  Object.entries(notes).forEach(([id, note]) => {
    const card = document.getElementById(id)?.closest(".card");
    if (!card) return;
    const div = document.createElement("div");
    div.className = "advisor-note";
    div.innerHTML = [["Adviser's note", note.insight], ["In detail", note.detail], ["Next step", note.solution ? "" : note.action]]
      .filter(([, text]) => text).map(([name, text]) => `<div><strong>${name}:</strong> ${escapeHtml(text)}</div>`).join("") + (note.solution ? solutionLines(note.solution) : "");
    card.insertBefore(div, card.querySelector(".panel-summary"));
  });
  // A panel without a note would look forgotten, so it says why there is no advice.
  document.querySelectorAll(state.isPrintMode ? ".card" : `#tab-${tab} .card`).forEach((card) => {
    const guide = card.querySelector(".panel-summary");
    if (guide && !card.querySelector(".advisor-note")) guide.insertAdjacentHTML("beforebegin", '<div class="advisor-note"><div><strong>Adviser\'s note:</strong> There are too few entries here for advice. Choose All Years or all accounts at the top to see the problem and its solution.</div></div>');
  });
};
