/* Adviser's notes: one insight and one next step on every panel, for the current filters. */
window.clearAdvisorNotes = () => document.querySelectorAll(".advisor-note").forEach((n) => n.remove());

/** Notes are keyed by the id of the chart, table, or text block they describe (see app/advisor.py). */
window.renderAdvisorNotes = async function renderAdvisorNotes() {
  const notes = await apiGet(`/api/advisor-notes?${queryParams()}`);
  window.clearAdvisorNotes();
  Object.entries(notes).forEach(([id, note]) => {
    const card = document.getElementById(id)?.closest(".card");
    if (!card) return;
    const div = document.createElement("div");
    div.className = "advisor-note";
    div.innerHTML = [["Adviser's note", note.insight], ["In detail", note.detail], ["Next step", note.action]]
      .filter(([, text]) => text).map(([name, text]) => `<div><strong>${name}:</strong> ${escapeHtml(text)}</div>`).join("");
    card.insertBefore(div, card.querySelector(".panel-summary"));
  });
};
