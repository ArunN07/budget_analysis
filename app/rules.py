"""Every limit, assumption, and word list that the calculations use, declared in one place.

A new setting needs one line here: Settings draws its form from this list, the profile stores only what the user changed,
and the code reads it with `profile.rule(key)`. A key with a dot belongs to a word list that the profile already has,
such as "pillar_keywords.Savings".
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Rule:
    key: str
    group: str
    label: str
    default: Any  # A number, or a tuple of words.
    low: float = 0
    high: float = 100
    step: float = 1
    unit: str = ""  # "money" amounts are in rupees and scaled for other currencies.
    help: str = ""

    @property
    def is_words(self) -> bool:
        return isinstance(self.default, tuple)


PAY, ADVICE, ASSUME, EXPORT, CUT, KIND, WORDS = "One-time and regular payments", "Limits for advice", "Assumptions", "Exports", "How much may be cut", "Words: kinds of investment", "Words: how payments are recognised"
KIND_WORDS = {  # First match wins, so the order matters.
    "Gold": ("gold", "jewel", "sovereign"), "Rent deposit": ("house advance", "rent deposit", "security deposit"),
    "Land": ("plot", "site", "land", "property", "real estate", "house", "flat", "apartment"), "Chit funds": ("chit", "chits"),
    "Market funds": ("mutual", "fund", "sip", "stock", "share", "equity", "etf"), "Bank deposits": ("deposit", "rd", "fd", "ppf", "nps"),
    "Life insurance": ("lic", "premium", "policy"), "Family business": ("business",),
}
CUT_GROUPS = {"Luxury": (30, 70), "One-time": (0, 50), "Wants": (20, 50), "Faith and giving": (10, 40), "Needs": (5, 25), "Family support": (0, 15)}

RULES: tuple[Rule, ...] = (
    Rule("one_time_min", PAY, "A purchase can be one-time from this amount", 5000, 1, 1e9, 100, "money", "Smaller payments always count as part of a normal month."),
    Rule("one_time_factor", PAY, "Or when it is this many times the usual payment of its kind", 3, 1.5, 50, 0.5, "times", "One large transfer to a person who usually gets a small one is not a new monthly cost."),
    Rule("one_time_months", PAY, "Paid in this many other months within a year before or after: regular", 4, 1, 12, 1, "months"),
    Rule("one_time_years", PAY, "Paid in this many years in a row: comes back every year", 3, 2, 10, 1, "years", "Twice may be chance. Insurance, taxes, and fees count from the first time."),
    Rule("loan_use_days", PAY, "A loan pays for its investment within this many days", 180, 0, 3650, 10, "days", "Payments for it in this time count as made with the bank's money. They are part of the price, but not of your spending: your EMIs are."),
    Rule("emi_limit_pct", ADVICE, "EMIs may take this share of income", 30, 5, 80, 1, "%"),
    Rule("keep_pct", ADVICE, "A healthy share of income to keep", 20, 1, 80, 1, "%"),
    Rule("lend_limit_pct", ADVICE, "Yearly limit for loans to others, as a share of one month's income", 25, 0, 500, 5, "%"),
    Rule("spread_pct", ADVICE, "No kind of investment should hold more than", 40, 10, 100, 5, "%"),
    Rule("benchmark_pct", ASSUME, "What a plain bank deposit pays a year", 7, 0, 30, 0.25, "%"),
    Rule("loan_rate_pct", ASSUME, "Interest of a loan whose rate is unknown", 12, 0, 60, 0.25, "%"),
    Rule("short_month_cost", ASSUME, "A month without money for your needs is as bad as this many months without wants", 6, 1, 60, 1, "months", "Used by the reinforcement learning panel of the ML Lab. A higher number makes it more careful."),
    Rule("past_price_pct", ASSUME, "Price rise a year when two periods are compared", 5, 0, 30, 0.5, "%", "Used on Life Since the Separation. The goal has its own price rise."),
    Rule("export_table_rows", EXPORT, "Table rows shown in PDF reports and PNG exports", 20, 5, 500, 1, "rows", "Applies to Full PDF, Page PDF, and table PNG exports. Panel-level PDF, CSV, and Excel exports always include every row."),
    *(Rule(f"cut_{g}_{end}".replace(" ", "_").lower(), CUT, f"{g}: {'at least' if i == 0 else 'at most'}", span[i], 0, 100, 5, "%") for g, span in CUT_GROUPS.items() for i, end in enumerate(("low", "high"))),
    *(Rule(f"kind_{k}".replace(" ", "_").lower(), KIND, k, words) for k, words in KIND_WORDS.items()),
    Rule("yearly_words", WORDS, "Comes back, even when it was seen only once", ("insurance", "premium", "policy", "tax", "fee", "fees", "subscription", "renewal", "membership", "licence", "license", "school", "tuition", "rent", "maintenance")),
    Rule("legal_words", WORDS, "Costs of a divorce or another case", ("divorce", "legal", "lawyer", "alimony", "advocate", "court")),
    Rule("loan_filler", WORDS, "Words in a loan name that say nothing about what it bought", ("loan", "loans", "emi", "bank", "home", "house", "site", "plot", "land", "property", "flat", "car", "gold", "personal", "the", "for", "and", "new", "old", "my")),
    Rule("gold_words", WORDS, "Gold and ornaments", ("ornament", "jewel", "gold")),
    Rule("city_travel_words", WORDS, "Categories for travel in the city", ("transport", "commut", "taxi")),
    Rule("trip_words", WORDS, "Categories for journeys", ("trip", "travel", "vacation", "holiday")),
    *(Rule(f"pillar_keywords.{p}", WORDS, f"Group {p}", ()) for p in ("Savings", "Luxury", "Wants")),
    *(Rule(f"value_keywords.{v}", WORDS, f"Value {v}", ()) for v in ("Responsibility", "Security & Future", "Faith & Devotion", "Generosity & Dharma", "Health", "Family & People", "Learning & Growth", "Joy & Experiences", "Home & Living")),
    *(Rule(f"ride_words.{k}", WORDS, name, ()) for k, name in (("cab", "Cab and auto rides"), ("public", "Public transport"), ("long_distance", "Journeys to other towns, not city rides"))),
    Rule("quiet_topics", WORDS, "Topics that advice never brings up on other pages", ()),
)
BY_KEY = {r.key: r for r in RULES}


def cut_key(group: str, end: str) -> str:
    return f"cut_{group}_{end}".replace(" ", "_").lower()


def clean_value(rule: Rule, raw: Any) -> Any:
    """The value in its valid form, or None."""
    if rule.is_words:
        words = raw.split(",") if isinstance(raw, str) else raw if isinstance(raw, list) else None
        return None if words is None else list(dict.fromkeys(w for x in words if (w := str(x).strip().lower())))
    ok = isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw) and rule.low <= raw <= rule.high
    return raw if ok else None


def clean_rules(raw: Any) -> dict[str, Any]:
    """Only known keys with valid values. Word lists of the profile itself are stored there, not here."""
    return {k: v for k, x in (raw.items() if isinstance(raw, dict) else ()) if k in BY_KEY and BY_KEY[k].default != () and (v := clean_value(BY_KEY[k], x)) is not None}


def describe_rules(profile: Any) -> list[dict[str, Any]]:
    """Everything the form needs, in the order of the declaration."""
    fresh = type(profile)()
    fresh.currency_code = profile.currency_code
    return [{**asdict(r), "default": _plain(fresh.rule(r.key)), "value": _plain(profile.rule(r.key)), "words": r.is_words, "own": _plain(profile.rule(r.key)) != _plain(fresh.rule(r.key))} for r in RULES]


def _plain(v: Any) -> Any:
    return list(v) if isinstance(v, (tuple, list)) else v
