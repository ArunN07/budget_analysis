"""Life before and after a separation: what changed in the ledger, how sure that is, and what may help.

The date, the kind (divorce or separation), and who it is about ("your wife") live in the private profile (`life_event`),
never in the code. A name is shown only when the user wants names. This is the only page that may speak about
quiet topics. It compares two periods. It must never say that the event caused a change, blame a person, or guess at
feelings or reasons. Details of the user's own medical payments are not listed, only how many there were. Treatment is
named only when the user marked it in the profile (`meanings` with `care`).
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.analytics import BudgetEngine, Transaction
from app.family_insights import _compile_member_patterns, classify_family_member
from app.predictive import build_emi_outlook
from app.profile import RELATIONS, matches_any
from app.assets import label_of, link_loans
from app.purpose import _operating, meaning_of, value_of
from app.recurring import ONE_TIME

AREAS = {
    "Divorce costs": "#f43f5e", "Support for {person}": "#fb7185", "Your own health": "#10b981", "Care for your mind": "#2dd4bf", "Family's health": "#22d3ee", "Family support": "#38bdf8",
    "Home & daily life": "#94a3b8", "Faith & pilgrimage": "#a78bfa", "Shopping & leisure": "#f472b6", "Gold & ornaments": "#eab308", "Gifts & giving": "#f59e0b",
    "Yourself": "#84cc16", "Insurance": "#6366f1", ONE_TIME: "#f97316", "Loan EMIs": "#ef4444",
}
THEMES = {
    "Moving your body": ("yoga", "gym", "fitness", "swim", "badminton", "trek", "cycling", "sports"),
    "Other trips": ("trip", "travel", "holiday"),
    "Faith": ("temple", "pilgrimage", "homa", "pooja"),
    "Outings with family": ("family trip", "family expenses"),
    "Care for your mind": (),
    "Learning": ("training", "book", "course", "education"),
}
Note = tuple[str, str]


def _rank_p(a: list[float], b: list[float]) -> float:
    """Two-sided p-value of the rank-sum test. Ranks keep one huge payment from deciding the result."""
    pool = sorted(a + b)
    first: dict[float, float] = {}
    counts = Counter(pool)
    pos = 0
    for v in sorted(counts):
        first[v] = pos + (counts[v] + 1) / 2
        pos += counts[v]
    n, m = len(a), len(b)
    u = sum(first[x] for x in a) - n * (n + 1) / 2
    ties = sum(c ** 3 - c for c in counts.values()) / ((n + m) * (n + m - 1))
    var = n * m / 12 * (n + m + 1 - ties)
    return math.erfc(abs(u - n * m / 2) / math.sqrt(var) / math.sqrt(2)) if var > 0 else 1.0


def _shift(ym: str, k: int) -> str:
    y, m = divmod(int(ym[:4]) * 12 + int(ym[5:]) - 1 + k, 12)
    return f"{y}-{m + 1:02d}"


def _reading(before: list[float], after: list[float], prices: float, largest: float) -> str:
    b, a = statistics.fmean(before), statistics.fmean(after)
    if max(a, b) < 1:
        return "No clear change"
    if a > b * prices and largest > 0.4 * sum(after):
        return "Mostly one payment"
    if b * 0.9 <= a <= b * prices * 1.1:
        return "No clear change"
    clear = _rank_p(before, after) < 0.05
    if a > b:
        return "Clearly higher" if clear else "Higher, but uneven"
    return "Clearly lower" if clear else "Lower, but uneven"


def build_separation(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("separation", lambda: _separation(engine))


def _separation(engine: BudgetEngine) -> dict[str, Any]:
    event, profile = engine.profile.life_event, engine.profile
    base = {"available": False, "event": event}
    if not event:
        return {**base, "reason": "Enter the date in Settings, under You and Your Family, to compare life before and after it."}
    day = date.fromisoformat(event["date"])
    # Who it is about: the family member the user chose, or the one with this relation.
    couple = [m for m in profile.family_members if m.get("relation") in RELATIONS[:3]]
    same = [m for m in couple if m["relation"] == event["relation"]] or (couple if event["relation"] == "partner" else [])
    member = event["person"] or (same[0]["name"] if same else "")
    if same and not event["person"]:
        event = {**event, "relation": same[0]["relation"]}
    month, person = event["date"][:7], profile.in_words(member) if member and profile.show_names else f"your {event['relation']}"
    event = {**event, "person": member}
    legal_words, gold_words, city_travel = (profile.rule(k) for k in ("legal_words", "gold_words", "city_travel_words"))
    complete = engine.complete_months()
    before = [m for m in complete if _shift(month, -24) <= m < month]
    after = [m for m in complete if m > month]
    if len(before) < 6 or len(after) < 3:
        return {**base, "reason": "At least 6 complete months before the date and 3 after it are needed."}
    year1, now = after[:12], after[-12:]
    names = {k: k.format(person=person).replace("Divorce costs", f"Costs of the {event['kind']}") for k in AREAS}
    patterns = _compile_member_patterns(engine.profile.family_members)
    as_of = engine.transactions[-1].date.date()
    prices = (1 + profile.rule("past_price_pct") / 100) ** ((len(before) + len(after)) / 2 / 12)

    def area(t: Transaction, who: str | None) -> str:
        value = meaning_of(engine, t)
        if t.care:
            return "Care for your mind"
        if matches_any(t.category, legal_words):
            return "Divorce costs"
        if who and who == event["person"]:
            return "Support for {person}"
        if value == "Health":
            return "Family's health" if who or "family" in t.category.lower() else "Your own health"
        if t.once:
            return ONE_TIME
        if matches_any(t.category, gold_words):
            return "Gold & ornaments"
        return {
            "Responsibility": "Loan EMIs", "Home & Living": "Home & daily life", "Family & People": "Family support", "Faith & Devotion": "Faith & pilgrimage",
            "Joy & Experiences": "Shopping & leisure", "Generosity & Dharma": "Gifts & giving", "Security & Future": "Insurance",
        }.get(value, "Yourself")

    by_area: dict[str, Counter[str]] = defaultdict(Counter)
    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    big_area: Counter[str] = Counter()
    big_cat: dict[str, tuple[float, str]] = {}
    lanes: dict[str, Counter[str]] = defaultdict(Counter)
    visits: dict[str, set[str]] = defaultdict(set)
    clinic: Counter[str] = Counter()
    clinic_names: Counter[str] = Counter()
    care_travel = 0.0
    # Days, not payments: how finely a trip is recorded must not look like more trips.
    themes: dict[str, dict[int, set[str]]] = {k: defaultdict(set) for k in THEMES}
    theme_spend: dict[str, Counter[int]] = defaultdict(Counter)
    rides: dict[str, dict[str, Counter[str]]] = {k: {"n": Counter(), "spend": Counter()} for k in ("cab", "public")}
    gold_plan: Counter[str] = Counter()
    gold_bought: Counter[str] = Counter()
    big_saving = (0.0, "")
    earned: Counter[str] = Counter()
    saved: Counter[str] = Counter()
    withdrawn: Counter[str] = Counter()
    legal: Counter[str] = Counter()
    legal_kinds: Counter[str] = Counter()
    first_legal = ""
    after_set = set(after)
    for t in _operating(engine):
        if t.ym < before[0]:
            continue
        earned[t.ym] += t.earned
        if t.kind == "capital" and t.pillar == "Savings":
            withdrawn[t.ym] += t.amount
            if matches_any(f"{t.category} {t.description}", gold_words):
                gold_plan[t.date_str] += t.amount
        if t.spend == 0:
            continue
        if t.pillar == "Savings":
            saved[t.ym] += t.spend
            if t.ym < month and t.spend > big_saving[0]:
                big_saving = (t.spend, f"{t.description or t.category}, {t.ym}")
            continue
        who, _ = classify_family_member(t, patterns)
        name = area(t, who)
        by_area[name][t.ym] += t.spend
        shown = ONE_TIME if name == ONE_TIME else f"{t.category} (care for your mind)" if t.care else f"{t.category} (pilgrimage)" if t.meaning == "Faith & Devotion" and value_of(engine, t.category) != t.meaning else t.category
        by_cat[shown][t.ym] += t.spend
        if t.care and value_of(engine, t.category) == "Health":
            clinic[t.date_str] += t.spend
            clinic_names[t.payee] += 1
        elif t.care:
            care_travel += t.spend
        if t.ym in after_set:
            big_area[name] = max(big_area[name], t.spend)
            if t.spend > big_cat.get(shown, (0.0, ""))[0]:
                big_cat[shown] = (t.spend, t.ym if name in ("Your own health", "Care for your mind") else f"{t.description or t.category}, {t.ym}")
            if matches_any(t.category, gold_words):
                gold_bought[t.date_str] += t.spend
        if name in ("Your own health", "Family's health", "Care for your mind") or who == event["person"] and meaning_of(engine, t) == "Health":
            lanes[{"Your own health": "You", "Care for your mind": "Your mind"}.get(name) or profile.label_of(who or "Others")][t.ym] += t.spend
        if name == "Your own health" and t.amount < 0:
            visits[t.ym].add(t.date_str)
        if name == "Divorce costs" and t.date.date() >= day:
            legal[t.ym] += t.spend
            legal_kinds[t.description or t.category] += t.spend
            first_legal = first_legal or t.date_str
        if t.amount < 0 and matches_any(t.category, city_travel):
            ride = f"{t.payee} {t.description}"
            words = engine.profile.ride_words
            mode = None if matches_any(ride, words["long_distance"]) else next((k for k in ("cab", "public") if matches_any(ride, words[k])), None)
            if mode:
                rides[mode]["n"][t.ym] += 1
                rides[mode]["spend"][t.ym] += t.spend
        text = f"{t.category} {t.description}".lower()
        quarter = math.floor(((t.date.year - day.year) * 12 + t.date.month - day.month) / 3)
        for theme, words in THEMES.items():
            source = t.category if theme in ("Trips", "Faith", "Outings with family") else text
            fits = {"Care for your mind": t.care, "Faith": matches_any(source, words) or t.meaning == "Faith & Devotion"}.get(theme, matches_any(source, words))
            if t.amount < 0 and fits and not (theme == "Other trips" and (t.meaning or "family" in source.lower() or "office" in text)):
                themes[theme][quarter].add(t.date_str)
                theme_spend[theme][quarter] += t.spend

    def mean(series: Counter[str], months: list[str]) -> float:
        return sum(series[m] for m in months) / len(months)

    def row(name: str, series: Counter[str], largest: float) -> dict[str, Any]:
        b, a = mean(series, before), mean(series, after)
        return {
            "name": name, "before": round(b, 2), "after": round(a, 2), "year1": round(mean(series, year1), 2), "now": round(mean(series, now), 2),
            "beyond_prices": round(a - b * (prices if a > b else 1), 2), "largest": round(largest, 2),
            "reading": _reading([series[m] for m in before], [series[m] for m in after], prices, largest),
        }

    areas = [{**row(names[k], by_area[k], big_area[k]), "key": k, "color": AREAS[k]} for k in AREAS if any(by_area[k].values())]
    cats = [{**row(c, s, big_cat.get(c, (0.0, ""))[0]), "largest_text": big_cat.get(c, (0.0, ""))[1]} for c, s in by_cat.items()]
    floor = engine.profile.scaled(500)
    cats = [c for c in cats if max(c["before"], c["after"]) >= floor and not engine.profile.is_financing(c["name"])]
    ups = sorted((c for c in cats if c["beyond_prices"] > floor), key=lambda c: -c["beyond_prices"])[:9]
    downs = sorted((c for c in cats if c["after"] < c["before"] - floor), key=lambda c: c["after"] - c["before"])[:6]

    fixed = ("Divorce costs", "Loan EMIs", ONE_TIME)
    her = profile.label_of(member) if member else ""
    living = Counter({m: sum(s[m] for k, s in by_area.items() if k not in fixed) for m in [*before, month, *after]})
    pace = statistics.fmean(legal[m] for m in after[-6:])
    running, curve = 0.0, []
    for m in sorted({*legal, *after}):
        running += legal[m]
        curve.append({"ym": m, "paid": round(legal[m], 2), "total": round(running, 2)})
    emis, links = build_emi_outlook(engine), {k: v["asset"] for k, v in link_loans(engine).items()}
    lent, came = Counter(), Counter()
    for t in engine.transactions:
        if t.kind == "loan":
            (lent if t.amount < 0 else came)[t.ym] += abs(t.amount)
    periods = [{
        "name": name, "months": len(ms), "income": round(mean(earned, ms), 2), "living": round(mean(living, ms), 2), "emis": round(mean(by_area["Loan EMIs"], ms), 2),
        "divorce": round(mean(by_area["Divorce costs"], ms), 2), "once": round(mean(by_area[ONE_TIME], ms), 2), "saved": round(mean(saved, ms) - mean(withdrawn, ms), 2), "lent": round(mean(lent, ms) - mean(came, ms), 2),
    } for name, ms in (("Before", before), ("First year after", year1), ("Latest 12 months", now))]
    lane_order = sorted(lanes, key=lambda k: (k != "You", k != "Your mind", k == her, -sum(lanes[k].values())))
    q_last = math.floor(((as_of.year - day.year) * 12 + as_of.month - day.month) / 3)
    out = {
        "available": True, "event": event, "person": person, "lane": her, "one_time": {"before": round(mean(by_area[ONE_TIME], before), 2), "now": round(mean(by_area[ONE_TIME], now), 2)}, "month": month, "days": (as_of - day).days, "months_after": len(after), "price_pct": round((prices - 1) * 100),
        "period_before": [before[0], before[-1]], "period_after": [after[0], after[-1]], "areas": areas, "ups": ups, "downs": downs,
        "line": [{"ym": m, "living": round(living[m], 2), "divorce": round(by_area["Divorce costs"][m], 2), "once": round(by_area[ONE_TIME][m], 2), "emis": round(by_area["Loan EMIs"][m], 2)} for m in [*before, month, *after]],
        "living": {"before": round(mean(living, before), 2), "after": round(mean(living, after), 2), "now": round(mean(living, now), 2)},
        "health": {
            "lanes": [{"name": k, "before": round(mean(lanes[k], before), 2), "after": round(mean(lanes[k], after), 2), "months": [{"ym": m, "amount": round(lanes[k][m], 2)} for m in [*before, month, *after] if lanes[k][m] > 0]} for k in lane_order],
            "visits_before": round(sum(len(visits[m]) for m in before) / len(before) * 12, 1), "visits_after": round(sum(len(visits[m]) for m in after) / len(after) * 12, 1),
        },
        "legal": {"total": round(running, 2), "curve": curve, "pace": round(pace, 2), "next_year": round(pace * 12, 2), "first": first_legal, "kinds": [{"name": k, "amount": round(v, 2)} for k, v in legal_kinds.most_common(5)]},
        "recovery": [{"theme": k, "cells": [{"q": q, "count": len(v[q]), "amount": round(theme_spend[k][q], 2)} for q in range(-8, q_last + 1)]} for k, v in themes.items() if v or k != "Care for your mind"],
        "periods": periods, "rides": _rides(rides, before, month, after),
        "mind": {
            "place": clinic_names.most_common(1)[0][0] if clinic_names else "", "days": len(clinic), "first": min(clinic, default=""), "total": round(sum(clinic.values()) + care_travel, 2), "travel": round(care_travel, 2),
            "monthly": round(mean(by_area["Care for your mind"], now), 2), "weeks": max(0, (date.fromisoformat(min(clinic)) - day).days // 7) if clinic else 0,
        },
        "new_loans": [{"loan": x["loan"], "since": min([x["first"], *(t.date_str for t in engine.transactions if t.pillar == "Savings" and links.get(x["loan"]) and label_of(t, profile)[0] == links[x["loan"]])])} for x in emis["active"] if x["first"] > event["date"]],
        "gold_from_plan": round(sum(min(v, gold_plan[day_]) for day_, v in gold_bought.items()), 2), "big_saving": {"amount": big_saving[0], "text": big_saving[1]},
        "care_months": sum(by_area["Family support"][m] > 0 for m in after),
        "person_accounts": sorted({t.account for t in engine.transactions if event["person"] and event["person"].lower() in t.account.lower()}),
    }
    out["letter"], out["steps"] = _letter(engine, out), _steps(engine, out)
    return out


def _rides(rides: dict[str, dict[str, Counter[str]]], before: list[str], month: str, after: list[str]) -> dict[str, Any]:
    """Cab and auto rides against public transport in the city, per month."""
    recent = after[-6:]

    def rate(mode: str, what: str, months: list[str]) -> float:
        return round(sum(rides[mode][what][m] for m in months) / len(months), 2)

    out: dict[str, Any] = {name: {f"{mode}_{what}": rate(mode, what, ms) for mode in rides for what in ("n", "spend")} for name, ms in (("before", before), ("after", after), ("recent", recent))}
    cab, bus = (out["recent"][f"{m}_spend"] / out["recent"][f"{m}_n"] if out["recent"][f"{m}_n"] else 0.0 for m in ("cab", "public"))
    third = out["recent"]["cab_n"] / 3
    return {
        **out, "available": out["before"]["cab_n"] + out["after"]["cab_n"] > 0, "cab_fare": round(cab, 2), "public_fare": round(bus, 2),
        "swap": round(third), "swap_saves": round(third * max(0.0, cab - bus), 2),
        "months": [{"ym": m, **{f"{mode}_{what}": round(rides[mode][what][m], 2) for mode in rides for what in ("n", "spend")}} for m in [*before, month, *after]],
    }


def _get(d: dict[str, Any], key: str) -> dict[str, Any]:
    empty = {"before": 0.0, "after": 0.0, "now": 0.0, "year1": 0.0, "beyond_prices": 0.0, "largest": 0.0, "reading": "No clear change", "name": key.format(person=d["person"])}
    return next((a for a in d["areas"] if a["key"] == key), empty)


def _letter(engine: BudgetEngine, d: dict[str, Any]) -> dict[str, Any]:
    fm = engine.profile.format_money
    own, fam, legal, emi = (_get(d, k) for k in ("Your own health", "Family's health", "Divorce costs", "Loan EMIs"))
    lanes, r = {x["name"]: x for x in d["health"]["lanes"]}, d["rides"]
    others_b, mind = sum(x["before"] for k, x in lanes.items() if k not in ("You", "Your mind", d["lane"])), d["mind"]
    soon = f", {mind['weeks']} weeks after the date" if mind["first"] > d["event"]["date"] and mind["weeks"] < 52 else ""
    changed = [
        f"Medical costs for the rest of your family went from {fm(others_b)} to {fm(fam['after'])} a month." if fam["after"] > others_b * 1.2 else "",
        f"Days with a payment for your own health went from about {d['health']['visits_before']:.0f} to {d['health']['visits_after']:.0f} a year, and from {fm(own['before'])} to {fm(own['after'])} a month." if own["after"] > own["before"] * 1.2 else "",
        f"You began treatment for your mind at {mind['place']} on {mind['first']}{soon}. Since then there were {mind['days']} clinic days, which cost {fm(mind['total'])} with travel." if mind["days"] else "",
        f"The case itself has cost {fm(d['legal']['total'])} so far, about {fm(d['legal']['pace'])} a month recently." if d["legal"]["total"] else "",
        *(f"{a['name']} went from {fm(a['before'])} to {fm(a['after'])} a month{' (mostly one payment)' if a['reading'] == 'Mostly one payment' else ''}." for a in sorted(d["areas"], key=lambda a: -a["beyond_prices"])
          if a["key"] in ("Faith & pilgrimage", "Shopping & leisure", "Gold & ornaments", "Home & daily life") and a["reading"] != "No clear change" and a["beyond_prices"] > engine.profile.scaled(2000)),
        f"City cab and auto rides went from {r['before']['cab_n']:.0f} to {r['recent']['cab_n']:.0f} a month in the last six months, and from {fm(r['before']['cab_spend'])} to {fm(r['recent']['cab_spend'])}." if r["recent"]["cab_n"] > r["before"]["cab_n"] * 1.3 else "",
        f"{fm(d['gold_from_plan'])} of the gold was paid with your own gold savings plan, so that part is savings in another form." if d["gold_from_plan"] else "",
    ]
    first_year, latest = d["periods"][1]["living"], d["living"]["now"]
    loans = [f"{x['loan']} payments began after the date" + (f", but the first payment for it was in {x['since'][:7]}, before the {d['event']['kind']}" if x["since"] < d["event"]["date"] else "") for x in d["new_loans"]]
    steady = [a["name"] for a in d["areas"] if a["reading"] == "No clear change" and a["after"] > engine.profile.scaled(1500)]
    active = [r["theme"].lower() for r in d["recovery"] if sum(c["count"] for c in r["cells"] if c["q"] >= max(0, r["cells"][-1]["q"] - 3)) > 0]
    held = [
        f"Living cost, without the case, EMIs, and one-time purchases, was {fm(d['living']['before'])} a month before, {fm(first_year)} in the first year after, and {fm(latest)} in the latest 12 months." + (f" The rise came later, not right after the {d['event']['kind']}." if first_year < d["living"]["before"] < latest else ""),
        "You asked for help and kept going back. That takes strength, and it is the most useful spending on this page." if mind["days"] >= 3 else "",
        f"No clear change: {', '.join(steady)}." if steady else "",
        f"In the last year your records still show: {', '.join(active)}. Many people lean on these in hard times." if active else "",
    ]
    apart = [
        f"Loan EMIs went from {fm(emi['before'])} to {fm(emi['after'])} a month. {'. '.join(loans)}. EMIs are therefore shown apart and not counted as a cost of the {d['event']['kind']}." if loans else "",
        "Parents grow older, prices rise, and salaries change in the same years. The records show what changed, not why.",
        "They also cannot show grief, sleep, or peace. If those are hard right now, that matters more than any figure here.",
    ]
    return {
        "statement": f"{d['months_after']} full months have passed. In {'all' if d['care_months'] == d['months_after'] else d['care_months']} of them your records show that you supported your family.",
        "columns": [["What changed", changed], ["What held", held], ["What to keep apart", apart]],
        "support": ("You have a doctor who knows you. If the days get heavy, call the clinic first, and do not wait for the next appointment." if mind["days"] else "If the days are heavy, talk to someone you trust or a counsellor.") + (" In India, Tele-MANAS answers day and night on 14416, free of charge." if engine.profile.currency_code == "INR" else ""),
    }


def _steps(engine: BudgetEngine, d: dict[str, Any]) -> list[dict[str, str]]:
    fm = engine.profile.format_money
    legal, fam, gold = _get(d, "Divorce costs"), _get(d, "Family's health"), _get(d, "Gold & ornaments")
    steps = []

    def add(when: str, title: str, why: str, do: str) -> None:
        steps.append({"when": when, "title": title, "why": why, "do": do})

    mind = d["mind"]
    if mind["days"]:
        add("This week", "Protect your treatment first", f"{mind['days']} clinic days since {mind['first']}, about {fm(mind['monthly'])} a month with travel in the last year.", "Pay for it before the case and before any loan to others. Keep the next appointment, and never stop or change a medicine on your own, even in good weeks.")
        add("This month", "Make the treatment easier to keep", f"{fm(mind['travel'])} of {fm(mind['total'])} went into travel." if mind["travel"] else "What is easy to reach is easier to continue.", "Ask your doctor whether some follow-ups can be online and whether counselling would help next to the medicine. Ask your insurer in writing what it pays for.")
    if d["legal"]["pace"] > 0:
        add("This week", "Give the case its own money", f"It takes about {fm(d['legal']['pace'])} a month and now mixes with household money.", f"Move {fm(d['legal']['pace'])} on salary day to a separate account and pay only the case from it.")
    if d["legal"]["total"]:
        add("This month", "Ask for the remaining cost in writing", f"You have paid {fm(d['legal']['total'])} since {d['legal']['first']}. At this pace another year adds {fm(d['legal']['next_year'])}.", "Ask your lawyer which stages remain, what each costs, and whether mutual consent or mediation is possible in your case.")
    names = " An account in your ledger carries that name: " + ", ".join(d["person_accounts"]) + "." if d["person_accounts"] else ""
    add("This month", "List everything that is shared", "Nominees, joint accounts, add-on cards, insurance, and property papers often stay unchanged for years." + names, "Write the list, then ask your lawyer what you may change while the case is open. Do not sell, gift, or change anything on your own.")
    add("Next 3 months" if mind["days"] else "This month", "Look after the person paying for all this", f"Your records show about {d['health']['visits_after']:.0f} days a year with a payment for your {'physical' if mind['days'] else 'own'} health.", "Book one full health check and tell the doctor what the last two years were like" + (", including every medicine you take." if mind["days"] else ". Include sleep and mood."))
    if fam["after"] > engine.profile.scaled(3000):
        add("Next 3 months", "Prepare for family medical bills", f"They average {fm(fam['after'])} a month now, in large and irregular bills.", f"Keep {fm(fam['after'] * 3)} for this alone, and check what your parents' health cover pays before the next hospital visit.")
    add("Next 3 months", "Wait 30 days before large decisions", (f"Gold and ornaments average {fm(gold['after'])} a month since then. " if gold["after"] > gold["before"] and gold["after"] > engine.profile.scaled(3000) else "") + "In a hard period, big purchases, loans, and favours are easy to agree to.", "For anything above one month of groceries, write it down, wait 30 days, and ask one person who has nothing to gain.")
    r = d["rides"]
    if r["recent"]["cab_n"] > r["before"]["cab_n"] * 1.3 and r["swap_saves"] > engine.profile.scaled(300):
        add("Next 3 months", "Trade every third cab ride", f"You take about {r['recent']['cab_n']:.0f} cab or auto rides a month now and took {r['before']['cab_n']:.0f} before. A ride costs about {fm(r['cab_fare'])}, and a public transport payment about {fm(r['public_fare'])}.",
            f"Take the bus or metro for about {r['swap']} of them, by day and on routes you know. That keeps about {fm(r['swap_saves'])} a month and adds some walking. Keep the cab for late hours, heavy days, and hospital visits.")
    add("Next 12 months", "Keep what carries you", "Faith, pilgrimage, movement, and family time are not waste. They are the cheapest support you have.", "Give them a fixed monthly amount, so that they never have to compete with the case.")
    add("Next 12 months", "Keep your records complete", "This ledger already shows what you paid, for whom, and when.", "Save receipts for the case and for all family support in one folder, and give your lawyer what they ask for.")
    order = ("This week", "This month", "Next 3 months", "Next 12 months")
    return sorted(steps, key=lambda s: order.index(s["when"]))


class SeparationNotes:
    """Adviser's notes for the page. `self.e` and `self.fm` come from _PanelNotes."""

    e: BudgetEngine
    fm: Any

    def _sep(self) -> dict[str, Any] | None:
        d = build_separation(self.e)
        return d if d["available"] else None

    def n_sep_kpis(self) -> Note | None:
        d = self._sep()
        return d and (f"Living cost without the case and EMIs is {self.fm(d['living']['now'])} a month now, against {self.fm(d['living']['before'])} before.", "Judge the case by its own figure. Then it cannot hide in the household budget.")

    def d_sep_kpis(self) -> str | None:
        d = self._sep()
        return d and f"Before means {d['period_before'][0]} to {d['period_before'][1]}, after means {d['period_after'][0]} to {d['period_after'][1]}. The month of the date is left out. Prices alone may explain a rise of about {d['price_pct']}%, assuming {self.e.profile.rule('past_price_pct'):g}% a year."

    def n_sep_letter(self) -> Note | None:
        d = self._sep()
        up = d and next((a for a in sorted(d["areas"], key=lambda a: -a["beyond_prices"]) if a["key"] not in ("Loan EMIs", "Divorce costs") and a["reading"] == "Clearly higher"), None)
        return (f"Apart from EMIs and the case, the clearest lasting rise is {up['name']}: {self.fm(up['before'])} to {self.fm(up['after'])} a month.", "Read this once, slowly. Then choose one step from the list below, not all of them.") if up else None

    def d_sep_letter(self) -> str | None:
        d = self._sep()
        clear = [a["name"] for a in d["areas"] if a["reading"] == "Clearly higher"] if d else []
        return f"Clearly higher in most months, not only because of one bill: {', '.join(clear)}." if clear else None

    def n_chart_sep_shift(self) -> Note | None:
        d = self._sep()
        rows = sorted((a for a in d["areas"] if a["key"] != "Loan EMIs"), key=lambda a: -a["beyond_prices"]) if d else []
        return (f"More is spent on {rows[0]['name']} (+{self.fm(rows[0]['beyond_prices'])} a month beyond price rises) and {rows[1]['name']} (+{self.fm(rows[1]['beyond_prices'])}).", "Decide for each area whether the rise was chosen, needed, or just happened. Only the last kind needs cutting.") if len(rows) > 1 and rows[1]["beyond_prices"] > 0 else None

    def d_chart_sep_shift(self) -> str | None:
        d = self._sep()
        down = sorted((a for a in d["areas"] if a["after"] < a["before"]), key=lambda a: a["after"] - a["before"])[:3] if d else []
        return "Lower than before: " + "; ".join(f"{a['name']} {self.fm(a['before'])} to {self.fm(max(0, a['after']))}" for a in down) + "." if down else None

    def n_chart_sep_line(self) -> Note | None:
        d = self._sep()
        if not d:
            return None
        rows = [r for r in d["line"] if r["ym"] > d["month"]]
        top = max(rows, key=lambda r: r["living"])
        return f"The most expensive month since then was {top['ym']}, with {self.fm(top['living'])} of living cost.", "Look at the average lines, not at single spikes. Spikes need a reserve, a higher line needs a decision."

    def d_chart_sep_line(self) -> str | None:
        d = self._sep()
        return d and f"Average living cost was {self.fm(d['living']['before'])} a month before, {self.fm(d['living']['after'])} over the whole time after, and {self.fm(d['living']['now'])} in the latest 12 months."

    def n_chart_sep_health(self) -> Note | None:
        d = self._sep()
        lanes = [x for x in d["health"]["lanes"] if x["name"] not in ("You", "Your mind", d["lane"])] if d else []
        up = max(lanes, key=lambda x: x["after"] - x["before"], default=None)
        return (f"The largest medical change is for {up['name']}: {self.fm(up['before'])} a month before, {self.fm(up['after'])} after.", "Check the health cover for this person first, then your own.") if up and up["after"] > up["before"] else None

    def d_chart_sep_health(self) -> str | None:
        d = self._sep()
        you = next((x for x in d["health"]["lanes"] if x["name"] == "You"), None) if d else None
        return you and f"For yourself it was {self.fm(you['before'])} a month before and {self.fm(you['after'])} after, on about {d['health']['visits_before']:.0f} and {d['health']['visits_after']:.0f} days a year. More days can also mean that you take better care of yourself." + (f" Care for your mind is a line of its own, with {d['mind']['days']} clinic days." if d["mind"]["days"] else "")

    def n_chart_sep_legal(self) -> Note | None:
        d = self._sep()
        return (f"The case has cost {self.fm(d['legal']['total'])} since {d['legal']['first']}.", "Ask for the remaining stages and fees in writing before you pay the next bill.") if d and d["legal"]["total"] else None

    def d_chart_sep_legal(self) -> str | None:
        d = self._sep()
        return f"In the last six months it was about {self.fm(d['legal']['pace'])} a month. At this pace another 12 months add {self.fm(d['legal']['next_year'])}. Largest parts: " + "; ".join(f"{k['name']} {self.fm(k['amount'])}" for k in d["legal"]["kinds"][:3]) + "." if d and d["legal"]["total"] else None

    def n_chart_sep_wheel(self) -> Note | None:
        d = self._sep()
        rows = [a for a in d["areas"] if a["key"] != "Loan EMIs"] if d else []
        b, n = sum(max(0, a["before"]) for a in rows), sum(max(0, a["now"]) for a in rows)
        if not b or not n:
            return None
        up = max(rows, key=lambda a: a["now"] / n - a["before"] / b)
        return f"{up['name']} takes {max(0, up['now']) / n * 100:.0f}% of living money now and took {max(0, up['before']) / b * 100:.0f}% before.", "Ask whether the outer shape looks like the life you want next. Move one petal at a time."

    def d_chart_sep_wheel(self) -> str | None:
        d = self._sep()
        rows = sorted((a for a in d["areas"] if a["key"] != "Loan EMIs"), key=lambda a: -a["now"])[:4] if d else []
        return "Largest petals in the latest 12 months: " + "; ".join(f"{a['name']} {self.fm(a['now'])} a month" for a in rows) + "." if rows else None

    def n_table_sep_cats(self) -> Note | None:
        d = self._sep()
        clear = [c for c in d["ups"] if c["reading"] == "Clearly higher" and not matches_any(c["name"], self.e.profile.rule("legal_words"))] if d else []
        return (f"{', '.join(c['name'] for c in clear[:3])} rose in most months, so {'this is a new habit or need' if len(clear) == 1 else 'these are new habits or needs'}.", "Give each of them a monthly amount. Treat rows marked as one payment as events, not as habits.") if clear else None

    def d_table_sep_cats(self) -> str | None:
        d = self._sep()
        one = [f"{c['name']} ({c['largest_text']}, {self.fm(c['largest'])})" for c in d["ups"] if c["reading"] == "Mostly one payment"][:3] if d else []
        return f"Raised mostly by a single payment: {'; '.join(one)}." if one else None

    def n_chart_sep_recovery(self) -> Note | None:
        d = self._sep()
        if not d:
            return None
        count = {r["theme"]: sum(c["count"] for c in r["cells"] if c["q"] >= r["cells"][-1]["q"] - 3) for r in d["recovery"] if r["theme"] != "Care for your mind"}
        most, least = max(count, key=lambda k: count[k]), min(count, key=lambda k: count[k])
        return f"In the last four quarters the most frequent source of strength was {most.lower()}, and the rarest was {least.lower()}.", "Put one thing from the emptiest row into next month's calendar. It does not have to cost anything."

    def d_chart_sep_recovery(self) -> str | None:
        d = self._sep()
        if not d:
            return None
        parts = []
        for r in d["recovery"]:
            b = [c["count"] for c in r["cells"] if c["q"] < 0]
            a = [c["count"] for c in r["cells"] if c["q"] >= 0]
            parts.append(f"{r['theme'].lower()} {statistics.fmean(b):.1f} to {statistics.fmean(a):.1f}")
        return "Days per quarter, before to after: " + "; ".join(parts) + "."

    def n_chart_sep_rides(self) -> Note | None:
        d = self._sep()
        r = d["rides"] if d else None
        if not r or not r["available"]:
            return None
        b, n = r["before"], r["recent"]
        more = n["cab_n"] > b["cab_n"] * 1.3
        return (f"You take about {n['cab_n']:.0f} cab or auto rides a month now and took {b['cab_n']:.0f} before. Public transport went from {b['public_n']:.0f} to {n['public_n']:.0f} payments a month.",
                f"Swap about {r['swap']} rides a month for the bus or metro. That keeps about {self.fm(r['swap_saves'])} a month. Keep the cab for late hours and hard days." if more else "This is under control. Keep choosing the ride that fits the day.")

    def d_chart_sep_rides(self) -> str | None:
        d = self._sep()
        r = d["rides"] if d else None
        if not r or not r["available"]:
            return None
        share = {k: r[k]["cab_spend"] / ((r[k]["cab_spend"] + r[k]["public_spend"]) or 1) * 100 for k in ("before", "recent")}
        return f"Cabs and autos cost {self.fm(r['before']['cab_spend'])} a month before, {self.fm(r['after']['cab_spend'])} since then, and {self.fm(r['recent']['cab_spend'])} in the last six months. Their share of city travel money went from {share['before']:.0f}% to {share['recent']:.0f}%. More office days, health, or late hours can be the reason. The records do not say."

    def n_chart_sep_money(self) -> Note | None:
        d = self._sep()
        if not d:
            return None
        b, n = d["periods"][0], d["periods"][-1]
        name, diff = max((("EMIs", n["emis"] - b["emis"]), ("The case", n["divorce"] - b["divorce"]), ("Living cost", n["living"] - b["living"])), key=lambda x: x[1])
        return f"{name} changed your month the most: {self.fm(diff)} more than before.", "Work on the largest change first. Small savings elsewhere cannot balance it."

    def d_chart_sep_money(self) -> str | None:
        d = self._sep()
        return d and "Money put aside each month, after withdrawals: " + "; ".join(f"{p['name'].lower()} {self.fm(p['saved'])}" for p in d["periods"]) + f". A negative figure means savings were used up. The largest single amount before was {self.fm(d['big_saving']['amount'])} ({d['big_saving']['text']})."

    def n_sep_steps(self) -> Note | None:
        d = self._sep()
        return d and (f"Start with one step: {d['steps'][0]['title'].lower()}.", "Do one step a week. Slow and steady is enough.")

    def d_sep_steps(self) -> str | None:
        d = self._sep()
        return d and "The steps come from your own figures. Legal questions belong to your lawyer and health questions to your doctor."
