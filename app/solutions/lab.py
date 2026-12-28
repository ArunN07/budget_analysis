"""Solutions for the ML Lab. A method that cannot predict leads to a reserve, and one that can leads to a plan for next month."""

from __future__ import annotations

from typing import Any

from app.ml_lab import LOGISTIC, build_ml_lab
from app.panel_details import join
from app.solutions.base import Solution, SolutionTools, good


class LabSolutions(SolutionTools):
    def _lab_data(self, name: str) -> dict[str, Any] | None:
        d = build_ml_lab(self.e)
        return d[name] if d["available"] and d[name].get("available", True) else None

    def _lab_peak(self) -> float:
        """What a typical costly month costs on top of a usual one."""
        over = sorted(m["cost"] - m["cost"] / (1 + m["over_pct"] / 100) for m in self._lab_data("neighbours")["rows"][-60:] if m["costly"])
        return over[len(over) // 2] if over else 0.0

    def _lab_cushion(self, problem: str, *first: str) -> Solution:
        """Nobody can say when, so be ready always."""
        peak, rows = max(self._lab_peak(), self.e.profile.scaled(5000)), self._levers(1)
        return self.bad(problem, *first, f"Keep {self.fm(peak)} apart: a typical costly month costs that much more than a usual one.", f"Fill it with {self.fm(peak / 6)} a month for half a year.", *self._limits(rows), result="A costly month is paid from the cushion, whenever it comes.")

    def _lab_method(self, name: str, *first: str) -> Solution | None:
        """For the nine methods that answer the same question."""
        d = build_ml_lab(self.e)
        if not d["available"]:
            return None
        row = next(r for r in d["contest"]["rows"] if r["name"] == name)
        if not row["passed"]:
            return self.bad(f"{name} cannot tell you which month will be costly.", *first, f"Be ready in every month instead: keep {self.fm(max(self._lab_peak(), self.e.profile.scaled(5000)))} apart. A typical costly month costs that much more than a usual one.", result="It does not matter any more which month it will be.")
        if row["next_pct"] <= d["risk"]["base_rate_pct"]:
            return good(f"It expects a normal month: {row['next_pct']:.0f}% against {d['risk']['base_rate_pct']:.0f}% in the last three years.", *first, self._save_step())
        rows = self._levers(2, None, ("Luxury", "Wants"))
        return self.bad(f"The chance of a costly month is {row['next_pct']:.0f}%, above the {d['risk']['base_rate_pct']:.0f}% of the last three years.", *first, f"Decide in the first week what can wait: {self._list(rows)}." if rows else "Decide in the first week which purchases can wait.", f"Plan with at most {self.fm(d['risk']['threshold'])} for the whole month.", gain=self._sum(rows))

    def s_lab_kpis(self) -> Solution | None:
        c = self._lab_data("contest")
        return c and (self._lab_method(c["best"]) if c["passed"] else self._lab_cushion("Your costly months come without a warning in the records."))

    def s_table_lab_map(self) -> Solution | None:
        line = self._lab_data("line")
        steps = [f"Next year a month will cost about {self.fm(line['per_year'])} more. Take that into the plan." if line and line["clear"] and line["per_year"] > 0 else ""]
        rows = self._levers(2)
        return self._lab_data("contest") and self.bad("Twenty methods are too many to act on.", *steps, *self._limits(rows), "Ignore every answer marked \"Not better than chance\" or \"Not clear\".", gain=self._sum(rows))

    def s_chart_lab_causes(self) -> Solution | None:
        x = self._lab_data("causes")
        if not x:
            return None
        names = [r["category"] for r in x["rows"] if self.loud(r["category"])]
        rows, pots = self._levers(2, names), [i for i in self._pots() if i["category"] in names][:2]
        return self.bad(f"A costly month costs about {self.fm(x['extra'])} on top, and about {round(self._lab_share() * 12)} come every year.", *self._limits(rows),
                        "Save for the lumps: " + "; ".join(f"{i['category']} {self.fm(i['save'])} a month" for i in pots) + "." if pots else f"Keep {self.fm(x['extra'])} apart for the next one, and fill it up again afterwards.", gain=self._sum(rows))

    def _lab_share(self) -> float:
        c = self._lab_data("contest")
        return c["costly"] / c["tested"] if c else 0.0

    def s_chart_lab_contest(self) -> Solution | None:
        c = self._lab_data("contest")
        return c and (self._lab_method(c["best"]) if c["passed"] else self._lab_cushion("Nine methods tried, and none did better than luck."))

    def s_chart_lab_folds(self) -> Solution | None:
        c = self._lab_data("contest")
        return c and self._lab_cushion(f"{c['costly']} of {c['tested']} tested months were costly, about {c['costly'] / c['tested'] * 12:.0f} a year.", "Mark the next costly month here when it comes, and check whether the shade warned you.")

    def s_chart_lab_roc(self) -> Solution | None:
        c = self._lab_data("contest")
        return c and (self._lab_method(c["best"]) if c["passed"] else self._lab_cushion("An alarm built on these methods would ring at the wrong time as often as at the right one.", "Do not set up such an alarm."))

    def s_chart_lab_importance(self) -> Solution | None:
        i = self._lab_data("importance")
        return i and (self._lab_method("Random forest", f"Before each month, check one thing: {i['rows'][0]['fact'].lower()}.") if i["clear"] else self._lab_cushion("Neither last month, nor the season, nor last year warns you."))

    def s_chart_lab_line(self) -> Solution | None:
        x = self._lab_data("line")
        if not x:
            return None
        if not x["clear"] or x["per_year"] <= 0:
            return good("Your cost of living does not rise.", self._save_step())
        rows = self._levers(3)
        return self.bad(f"If nothing changes, a month costs {self.fm(x['per_year'])} more in a year.", *self._limits(rows), "Check the line again in six months. It should be flatter by then.", gain=self._sum(rows))

    def s_chart_lab_logistic(self) -> Solution | None:
        return self._lab_method(LOGISTIC)

    def s_chart_lab_descent(self) -> Solution | None:
        rows = self._levers(1)
        return self._lab_data("descent") and self.bad("Large changes to a budget rarely last. Small steps that are checked do.", *self._limits(rows), "Go there in three steps, one a month, and look at the result before the next one.", gain=self._sum(rows))

    def s_chart_lab_shrink(self) -> Solution | None:
        x = self._lab_data("shrink")
        return x and good("A simple rule is enough for your months.", f"Use one number: at most {self.fm(self.d['living'] - self.d['saved'])} a month for living, on average over the year.", "Do not change it because of one good or bad month.")

    def s_chart_lab_balance(self) -> Solution | None:
        x, rows = self._lab_data("balance"), self._levers(3)
        return x and self.bad("A budget with twenty rules explains the past and fails next month.", f"Keep three limits and no more: {self._list(rows)}." if rows else "Keep three limits and no more.", gain=self._sum(rows))

    def s_chart_lab_neighbours(self) -> Solution | None:
        return self._lab_method("K-nearest neighbours")

    def s_chart_lab_tree(self) -> Solution | None:
        return self._lab_method("Decision tree")

    def s_chart_lab_forest(self) -> Solution | None:
        return self._lab_method("Random forest")

    def s_chart_lab_boosting(self) -> Solution | None:
        return self._lab_method("Gradient boosting")

    def s_chart_lab_svm(self) -> Solution | None:
        return self._lab_method("Support vector machine")

    def s_chart_lab_network(self) -> Solution | None:
        return self._lab_method("Neural network")

    def s_chart_lab_lstm(self) -> Solution | None:
        return self._lab_method("LSTM")

    def s_chart_lab_attention(self) -> Solution | None:
        return self._lab_method("Attention")

    def s_chart_lab_states(self) -> Solution | None:
        x = self._lab_data("states")
        if not x:
            return None
        if not x["clear"]:
            return self._lab_cushion("Costly months come one by one, not in phases.")
        extra = self.d["living"] * max(0.0, x["level_pct"][1] - x["level_pct"][0]) / 100
        if x["now"] == "calm":
            return self.bad(f"The next costly phase will last about {x['lasts'][1]:g} months, and each costs about {self.fm(extra)} more.", f"Save {self.fm(extra * x['lasts'][1])} for it while your months are calm.", *self._limits(self._levers(1)), result="The next costly phase is paid before it starts.")
        rows = self._levers(3, None, ("Luxury", "Wants"))
        return self.bad(f"You are in a costly phase, about {self.fm(extra)} a month above a calm one.", *self._limits(rows), "Start nothing new that costs money every month until the phase is over.", gain=self._sum(rows))

    def s_chart_lab_pca(self) -> Solution | None:
        x = self._lab_data("pca")
        if not x:
            return None
        names = [c for c in x["together"] if self.loud(c)][:4]
        rows = self._levers(2, names) if len(names) > 1 else []
        if not rows:
            other = self._levers(2)
            return good("No group of categories pushes your costs up together.", *self._limits(other))
        return self.bad(f"{join(names)} get expensive in the same months.", *self._limits(rows), "Look at their total once a week, not at each one alone.", gain=self._sum(rows))

    def s_chart_lab_policy(self) -> Solution | None:
        x = self._lab_data("policy")
        if not x:
            return None
        if not x["pause_now_pct"]:
            return good("Your reserve is large enough for your wants.", f"Keep at least {self.fm(max(x['free_from'] or 0, 0) * x['need'])} at all times." if x["free_from"] else "", self._save_step())
        rows = self._levers(3, None, ("Luxury", "Wants"))
        goal = (x["free_from"] - x["now"]) * x["need"] if x["free_from"] is not None else 0.0
        return self.bad(f"Your reserve is too small for all your wants: {self.fm(max(0.0, x['reserve']))} after card debt." if x["reserve"] >= 0 else f"Your cards owe {self.fm(-x['reserve'])} more than your accounts hold.", *self._limits(rows), f"Go back to normal when {self.fm(goal)} more is in the reserve." if goal >= 1 else "Go back to normal step by step, when the reserve grows.", gain=self._sum(rows))
