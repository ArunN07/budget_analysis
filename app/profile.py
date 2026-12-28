"""Externalized Finance Profile, Currency Presets & Category Taxonomy Rules."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import settings
from app.debt_filter import clean_debt_rules, clean_query
from app.files import replace_file
from app.rules import BY_KEY, clean_rules, clean_value

PROFILE_PATH = settings.profile_path

CURRENCY_PRESETS: dict[str, dict[str, str]] = {
    "INR": {"name": "Indian Rupee (INR ₹ · k/L/Cr)", "currency_code": "INR", "currency_symbol": "₹", "locale": "en-IN", "compact_style": "indian"},
    "USD": {"name": "US Dollar (USD $ · k/M/B)", "currency_code": "USD", "currency_symbol": "$", "locale": "en-US", "compact_style": "international"},
    "EUR": {"name": "Euro (EUR € · k/M/B)", "currency_code": "EUR", "currency_symbol": "€", "locale": "de-DE", "compact_style": "international"},
    "GBP": {"name": "British Pound (GBP £ · k/M/B)", "currency_code": "GBP", "currency_symbol": "£", "locale": "en-GB", "compact_style": "international"},
}

DEFAULT_TRANSFER_CATEGORIES = ["transfer", "internal transfer", "credit card payment", "cc payment", "self transfer"]
DEFAULT_LOAN_CATEGORIES = ["loan to", "loan from"]
# Bank/EMI borrowing: money received is capital (never income); repayments stay in the operating budget.
DEFAULT_FINANCING_CATEGORIES = ["loan", "bank loan", "personal loan", "home loan", "car loan", "education loan", "gold loan"]
# Inflows in these categories are always income, even when the category is mostly used for spending.
DEFAULT_INCOME_CATEGORIES = ["gift"]
CATCH_ALL_CATEGORIES = frozenset({"", "uncategorized", "other", "others", "misc", "miscellaneous", "general", "unknown"})
EARNED_KEYWORDS = ("salary", "income", "interest", "dividend", "bonus", "gratuity", "wage", "payroll")
# Single source of truth for cross-module category tags (ml_engine, deep_insights, family_insights).
# Wealth and discretionary spend are NOT tags: they come from classify_pillar().
DEFAULT_CATEGORY_TAGS: dict[str, list[str]] = {
    "leak": ["internet payment loses", "transaction fee", "late fee", "finance charge", "penalty", "fine", "bank interest", "loan interest", "credit card interest", "bank charge", "money loss"],
    "obligation": ["loan", "divorce", "marriage", "tax", "emi", "debt"],
    "religious": ["homa", "pooja", "temple", "pilgrimage", "religious", "seva"],
    "social": ["dharma", "charity", "donation", "gift", "help", "social"],
    "family": ["family", "parents", "marriage", "home needs", "household", "health insurance", "term insurance"],
    "fixed": ["household", "family", "loan", "emi", "lic", "insurance", "medical", "internet", "home needs", "education", "utilities", "parents"],
}
# What spending says about values, checked in this order. Anything else in the Savings pillar is "Security & Future".
DEFAULT_VALUE_KEYWORDS: dict[str, list[str]] = {
    "Responsibility": ["loan", "emi", "debt", "tax", "divorce", "late fee", "penalty", "bank charge", "bank interest", "internet payment loses", "transaction fee", "money loss"],
    "Security & Future": ["insurance", "lic"],
    "Faith & Devotion": ["homa", "pooja", "temple", "pilgrimage", "religious", "seva", "church", "mosque", "gurudwara"],
    "Generosity & Dharma": ["dharma", "charity", "donation", "gift", "treat", "help", "social"],
    "Health": ["medical", "health", "gym", "fitness", "doctor", "pharmacy", "hospital"],
    "Family & People": ["family", "parents", "father", "mother", "marriage", "wedding", "child", "kids"],
    "Learning & Growth": ["book", "course", "education", "learning", "training", "school", "tuition"],
    "Joy & Experiences": ["trip", "travel", "vacation", "movie", "entertainment", "party", "dining", "hotel", "shopping", "gadget", "ornament", "jewel", "outside food", "restaurant", "hobby", "music"],
    "Home & Living": ["household", "home", "house", "rent", "grocer", "utilities", "electricity", "internet", "mobile", "transport", "fuel", "vehicle", "repair", "maintenance", "office"],
}
# Life events that charts may show but written narratives must never bring up.
DEFAULT_QUIET_TOPICS = ["divorce", "legal", "funeral", "bribe"]
INR_PER_FOREIGN_UNIT = 50.0  # Advice thresholds are tuned in INR; other presets divide by this (₹500 ≈ $10).
DEFAULT_PILLAR_KEYWORDS: dict[str, list[str]] = {
    "Savings": ["investment", "chit", "saving", "mutual", "stock", "fd", "ppf", "nps", "lic", "401k", "ira", "etf", "sip"],
    "Luxury": ["trip", "shopping", "gadget", "ornament", "entertainment", "movie", "party", "dining", "vacation", "hotel", "jewel", "luxury", "travel"],
    "Wants": ["outside food", "gift", "personal expense", "dharma", "pooja", "homa", "temple", "pilgrimage", "internet payment loses", "transaction fee", "snacks", "hobby", "subscription", "coffee", "restaurant", "charity"],
}

DEFAULT_FAMILY_MEMBERS: list[dict[str, Any]] = [
    {"name": "Partner", "color": "#f43f5e", "is_primary": True, "keywords": ["partner", "spouse", "wife", "husband"]},
    {"name": "Mother", "color": "#38bdf8", "is_primary": False, "keywords": ["mother", "amma", "mom"]},
    {"name": "Father", "color": "#10b981", "is_primary": False, "keywords": ["father", "appa", "dad"]},
    {"name": "Parents (Mother & Father)", "color": "#f59e0b", "is_primary": False, "keywords": ["parent", "parents"]},
    {"name": "Children", "color": "#22d3ee", "is_primary": False, "keywords": ["child", "children", "kids", "son", "daughter"]},
    {"name": "Shared Family", "color": "#a78bfa", "is_primary": False, "keywords": ["marriage", "wedding", "family"]},
]

# How a city ride is recognised, from the payee or the description. Edit these in the profile for another country.
DEFAULT_RIDE_WORDS: dict[str, list[str]] = {
    "cab": ["auto", "cab", "taxi", "uber", "ola", "rapido", "namma yatri", "namma yathri", "lyft", "bolt", "grab", "tempo"],
    "public": ["bmtc", "bmrcl", "bus", "metro", "local train", "tram", "subway", "monthly pass", "day pass"],
    "long_distance": ["ksrtc", "irctc", "red bus", "redbus", "msrtc", "railway", "airlines", "airport"],
}

DEFAULT_SAVINGS_TARGETS: dict[str, Any] = {
    "save_pct": 30.0,
    "needs_pct": 50.0,
    "wants_pct": 12.0,
    "luxury_pct": 8.0,
    "runway_months": [3, 6, 12],
    "stepup_per_quarter_pct": 2.0,
    "stepup_cap_pct": 35.0,
}


@lru_cache(maxsize=2048)
def keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Compile a word-anchored matcher.

    Keywords of up to 4 characters match whole words only (plural allowed), so "lic" matches "LIC Premium"
    but not "Policy" or "Public". Longer keywords match from the start of a word ("jewel" -> "Jewellery").
    """
    kw = keyword.strip().lower()
    tail = r"(?:e?s)?(?!\w)" if len(kw) <= 4 else ""
    return re.compile(rf"(?<!\w){re.escape(kw)}{tail}", re.IGNORECASE)


def matches_any(text: str, keywords: list[str] | tuple[str, ...]) -> bool:
    return any(keyword_pattern(k).search(text) for k in keywords if k.strip())


def _group_indian(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*parts, tail])


# Words on a payment that show that a trip was a pilgrimage, and well-known places of pilgrimage.
DEVOTION_WORDS = (
    "temple", "pooja", "puja", "homa", "hundi", "kanike", "dakshina", "seva", "guru", "guruji", "ashram", "ashrama", "mutt", "mandir", "mandira", "swamy", "devi", "sri rama", "bhagavanta",
    "vedike", "archane", "abhisheka", "prasada", "darshan", "yathra", "yatra", "pilgrimage", "piligrimage", "church", "mosque", "dargah", "gurudwara", "flowers", "coconut", "kumkum",
    "kashi", "sringeri", "horanadu", "kollur", "kukke", "dharmasthala", "puttaparthi", "tirupati", "belaguru", "hariharapura", "mahadeshwara", "divine park", "devine park", "mullayyana",
)


# The goal planner starts from here; every value can be changed on its page. The target is in rupees and scaled for other currencies.
GOAL_DEFAULTS: dict[str, Any] = {
    "target": 8_000_000, "years": 10, "return_pct": 8.0, "return_range": 3.0, "income_growth_pct": 5.0, "price_rise_pct": 5.0, "start": 0.0, "keep_value": False, "count_people": True,
}
_GOAL_RANGES = {"target": (1, 1e13), "years": (1, 40), "return_pct": (0, 25), "return_range": (0, 10), "income_growth_pct": (0, 25), "price_rise_pct": (0, 20), "start": (0, 1e13), "one_time_year": (0, 1e13)}


def _number(value: Any, low: float, high: float) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and low <= value <= high
    return value if ok else None


def clean_goal(raw: Any) -> dict[str, Any]:
    """Keep only valid values. An empty result means that no goal is set."""
    if not isinstance(raw, dict) or _number(raw.get("target"), *_GOAL_RANGES["target"]) is None:
        return {}
    out: dict[str, Any] = {k: v for k, span in _GOAL_RANGES.items() if (v := _number(raw.get(k), *span)) is not None}
    if "years" in out:
        out["years"] = int(out["years"])
    out.update({k: bool(raw[k]) for k in ("keep_value", "count_people") if k in raw})
    limits = raw.get("limits")
    out["limits"] = {str(k): v for k, x in limits.items() if (v := _number(x, 0, 100)) is not None} if isinstance(limits, dict) else {}
    return out


def clean_loan_terms(raw: Any) -> dict[str, dict[str, Any]]:
    """{loan: {tenure in months, first_emi "YYYY-MM", rate in %, amount, left, left_on "YYYY-MM"}}; every part is optional."""
    out: dict[str, dict[str, Any]] = {}
    for name, x in (raw.items() if isinstance(raw, dict) else ()):
        if not isinstance(x, dict):
            continue
        terms: dict[str, Any] = {k: v for k, low, top in (("tenure", 1, 480), ("rate", 0, 60), ("amount", 1, 1e12), ("left", 1, 1e12)) if (v := _number(x.get(k), low, top)) is not None}
        if "tenure" in terms:
            terms["tenure"] = int(terms["tenure"])
        terms.update({k: x[k] for k in ("first_emi", "left_on") if re.fullmatch(r"(19[89]\d|20\d\d)-(0[1-9]|1[0-2])", str(x.get(k) or ""))})
        if set(terms) - {"left_on"}:
            out[str(name)] = terms
    return out


def clean_meanings(raw: Any, values: dict[str, Any]) -> list[dict[str, Any]]:
    """Rules such as {"contains": ["temple town"], "categories": ["Trip"], "except": [], "near": "", "value": "Faith & Devotion", "care": false}.

    contains/except: text in the description or payee. categories: exact names. near: only within two days of a payment
    with this text. care: treatment, shown on its own on Life Since the Separation.
    """
    def texts(rule: dict[str, Any], key: str) -> list[str]:
        items = rule.get(key)
        return [str(x).strip().lower() for x in items if str(x).strip()] if isinstance(items, list) else []

    out = []
    for rule in raw if isinstance(raw, list) else []:
        if isinstance(rule, dict) and rule.get("value") in values and (texts(rule, "contains") or texts(rule, "categories")):
            out.append({
                "contains": texts(rule, "contains"), "categories": texts(rule, "categories"), "except": texts(rule, "except"),
                "near": str(rule.get("near") or "").strip().lower(), "value": rule["value"], "care": bool(rule.get("care")),
            })
    return out


RELATIONS = ("wife", "husband", "partner", "mother", "father", "son", "daughter", "brother", "sister", "friend")
EVENT_KINDS = ("divorce", "separation")


def clean_life_event(raw: Any) -> dict[str, str]:
    """{"date": "YYYY-MM-DD", "kind": "divorce", "relation": "wife", "person": name of a family member or ""}. Empty without a valid date."""
    try:
        day = date.fromisoformat(str(raw["date"]))
    except (KeyError, TypeError, ValueError):
        return {}
    relation, kind = (str(raw.get(k) or "").strip().lower() for k in ("relation", "kind"))
    return {"date": day.isoformat(), "kind": kind if kind in EVENT_KINDS else EVENT_KINDS[0], "relation": relation if relation in RELATIONS[:3] else "", "person": str(raw.get("person") or "").strip()[:60]}


def clean_texts(raw: Any, allowed: tuple[str, ...] | None = None) -> dict[str, str]:
    """{text: text}, for choices that belong to one payment or one loan."""
    return {str(k): str(v).strip()[:120] for k, v in (raw.items() if isinstance(raw, dict) else ()) if isinstance(v, str) and (allowed is None or v in allowed)}


# What a category can be, and the profile list that stores it.
CATEGORY_ROLES = {"transfer": "transfer_categories", "loan": "loan_categories", "borrowed": "financing_categories", "income": "income_categories"}


@dataclass
class FinanceProfile:
    profile_name: str = "My finances"
    active_source: str = "budgetpulse"  # Only read once, from profiles of older versions (see LedgerSession).
    currency_code: str = "INR"
    currency_symbol: str = "₹"
    locale: str = "en-IN"
    compact_style: str = "indian"
    transfer_categories: list[str] = field(default_factory=lambda: list(DEFAULT_TRANSFER_CATEGORIES))
    loan_categories: list[str] = field(default_factory=lambda: list(DEFAULT_LOAN_CATEGORIES))
    financing_categories: list[str] = field(default_factory=lambda: list(DEFAULT_FINANCING_CATEGORIES))
    income_categories: list[str] = field(default_factory=lambda: list(DEFAULT_INCOME_CATEGORIES))
    category_tags: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_CATEGORY_TAGS.items()})
    value_keywords: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_VALUE_KEYWORDS.items()})
    quiet_topics: list[str] = field(default_factory=lambda: list(DEFAULT_QUIET_TOPICS))
    life_values: list[str] = field(default_factory=list)  # The three values the user says matter most, in order.
    # What payments really are, when the category cannot say it. First match wins; see clean_meanings().
    meanings: list[dict[str, Any]] = field(default_factory=list)
    life_event: dict[str, str] = field(default_factory=dict)  # A divorce or separation; private, see clean_life_event().
    show_names: bool = False  # False: people are shown by their relation ("Wife"), so that nobody reads a name by accident.
    rules: dict[str, Any] = field(default_factory=dict)  # Limits and word lists that the user changed; see app/rules.py.
    payment_marks: dict[str, str] = field(default_factory=dict)  # Purchase -> "once" or "again"; regular bill -> "no". See app/recurring.py.
    loan_assets: dict[str, str] = field(default_factory=dict)  # Loan -> the investment it paid for; "" means that nothing was kept.
    debt_rules: dict[str, dict[str, Any]] = field(default_factory=dict)  # Person -> which Loan To and Loan From entries count; see app/debt_filter.py. Without a rule, all of them.
    debt_query: str = ""  # The same for everybody, as a query. Both must agree.
    cut_limits: dict[str, float] = field(default_factory=dict)  # Category -> the largest cut in % that the user accepts.
    pages_off: list[str] = field(default_factory=list)  # Pages that are hidden from the menu and the report.
    ride_words: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_RIDE_WORDS.items()})
    loan_terms: dict[str, dict[str, Any]] = field(default_factory=dict)  # Tenure, rate, and balance of loans; see clean_loan_terms().
    goal: dict[str, Any] = field(default_factory=dict)  # Set on the Goal Planner page; see clean_goal().
    undelivered: list[str] = field(default_factory=list)  # Investments that were paid for but never handed over.
    investment_values: dict[str, float] = field(default_factory=dict)  # Investment name -> what it is worth today, entered by the user.
    pillar_keywords: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_PILLAR_KEYWORDS.items()})
    category_overrides: dict[str, str] = field(default_factory=dict)
    family_members: list[dict[str, Any]] = field(default_factory=lambda: [dict(m, keywords=list(m["keywords"])) for m in DEFAULT_FAMILY_MEMBERS])
    savings_targets: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_SAVINGS_TARGETS, runway_months=list(DEFAULT_SAVINGS_TARGETS["runway_months"])))

    # ----- rules and people -----
    def rule(self, key: str) -> Any:
        """A limit or word list: the user's own value, or the default (see app/rules.py)."""
        spec = BY_KEY[key]
        if spec.default == ():  # A word list that is a field of this profile.
            name, _, part = key.partition(".")
            return getattr(self, name)[part] if part else getattr(self, name)
        if key in self.rules:
            return self.rules[key]
        return round(self.scaled(spec.default)) if spec.unit == "money" else spec.default

    def set_rule(self, key: str, value: Any) -> bool:
        """None returns to the default. False when the value is not valid."""
        spec = BY_KEY.get(key)
        if spec is None:
            return False
        if value is None:
            cleaned = type(self)().rule(key) if spec.default == () else None
        elif (cleaned := clean_value(spec, value)) is None:
            return False
        if spec.default == ():
            name, _, part = key.partition(".")
            if part:
                getattr(self, name)[part] = list(cleaned)
            else:
                setattr(self, name, list(cleaned))
        elif cleaned is None:
            self.rules.pop(key, None)
        else:
            self.rules[key] = cleaned
        return True

    def label_of(self, name: str) -> str:
        """How a family member is shown: by relation, or by name when the user wants names."""
        member = next((m for m in self.family_members if m["name"] == name), None)
        relation = (member or {}).get("relation", "")
        return relation.capitalize() if relation and not self.show_names else name

    def in_words(self, name: str) -> str:
        """The same inside a sentence: "your wife", or the name."""
        label = self.label_of(name)
        return f"your {label.lower()}" if label.lower() in RELATIONS else label

    @property
    def labels(self) -> dict[str, str]:
        return {m["name"]: self.label_of(m["name"]) for m in self.family_members}

    def classify_kind(self, category: str, amount: float) -> str:
        c = category.strip().lower()
        if c in {x.strip().lower() for x in self.transfer_categories}:
            return "transfer"
        if c in {x.strip().lower() for x in self.loan_categories}:
            return "loan"
        return "income" if amount >= 0 else "expense"

    def is_financing(self, category: str) -> bool:
        return category.strip().lower() in {x.strip().lower() for x in self.financing_categories}

    def classify_inflow(self, category: str, is_spending_category: bool) -> str:
        """Classify a positive operating amount as income, capital, or refund.

        capital: borrowed money or withdrawn savings/investments (never income).
        refund:  money coming back in a category that is mostly spending (reduces that spending).
        """
        c = category.strip().lower()
        if c in {x.strip().lower() for x in self.income_categories}:
            return "income"
        if self.is_financing(category):
            return "capital"
        if matches_any(c, EARNED_KEYWORDS):
            return "income"
        if self.classify_pillar(category) == "Savings":
            return "capital"
        if is_spending_category and c not in CATCH_ALL_CATEGORIES:
            return "refund"
        return "income"

    @property
    def people_words(self) -> list[str]:
        return [k for m in self.family_members for k in member_words(m)]

    def event_person(self) -> str:
        """The family member that the divorce or separation is about: the chosen one, or else the one with this relation."""
        couple = [m for m in self.family_members if m.get("relation") in RELATIONS[:3]]
        same = [m for m in couple if m["relation"] == self.life_event.get("relation")] or (couple if self.life_event.get("relation") in ("", "partner") else [])
        chosen = self.life_event.get("person", "")
        return chosen if any(m["name"] == chosen for m in self.family_members) else same[0]["name"] if same else ""

    def rename_person(self, old: str, new: str) -> None:
        """Everything that names a person follows. Payments still carry the old name, so it stays a search word."""
        member = next((m for m in self.family_members if m["name"] == new), None)
        if member and old.lower() not in {k.lower() for k in member["keywords"]}:
            member["keywords"].append(old)
        if self.life_event.get("person") == old:
            self.life_event["person"] = new

    def has_tag(self, category: str, tag: str) -> bool:
        return matches_any(category, self.category_tags.get(tag, [])) or (tag == "family" and matches_any(category, self.people_words))

    def role_of(self, category: str) -> str:
        """What the user says about a category: "transfer", "loan", "borrowed", "income", or "auto"."""
        c = category.strip().lower()
        return next((role for role, attr in CATEGORY_ROLES.items() if c in {x.strip().lower() for x in getattr(self, attr)}), "auto")

    def set_role(self, category: str, role: str) -> None:
        c = category.strip().lower()
        for attr in CATEGORY_ROLES.values():
            setattr(self, attr, [x for x in getattr(self, attr) if x.strip().lower() != c])
        if role in CATEGORY_ROLES:
            getattr(self, CATEGORY_ROLES[role]).append(category.strip())

    def classify_value(self, category: str, pillar: str) -> str:
        """Map a category to the life value it expresses; unmatched spending is "Everyday Self"."""
        for value, keywords in self.value_keywords.items():
            if matches_any(category, keywords):
                return value
        if matches_any(category, self.people_words):
            return "Family & People"
        return "Security & Future" if pillar == "Savings" else "Everyday Self"

    def scaled(self, inr_value: float) -> float:
        """Convert an INR-tuned advice threshold to a sensible figure in the active currency."""
        return inr_value if self.currency_code == "INR" else inr_value / INR_PER_FOREIGN_UNIT

    def classify_pillar(self, category: str) -> str:
        c_clean = category.strip()
        if c_clean in self.category_overrides:
            return self.category_overrides[c_clean]
        c = c_clean.lower()
        for k, v in self.category_overrides.items():
            if k.strip().lower() == c:
                return v
        for pillar in ("Savings", "Luxury", "Wants"):
            if matches_any(c, self.pillar_keywords.get(pillar, [])):
                return pillar
        return "Needs"

    def format_money(self, value: float) -> str:
        n = int(round(abs(value)))
        digits = _group_indian(n) if self.compact_style == "indian" else f"{n:,}"
        return f"{'-' if value < 0 and n else ''}{self.currency_symbol}{digits}"

    def tx_size_buckets(self) -> list[tuple[str, float, float]]:
        s = self.currency_symbol
        if self.compact_style == "indian":
            return [(f"≤{s}100", 0.0, 100.0), (f"{s}100–500", 100.0, 500.0), (f"{s}500–2k", 500.0, 2000.0), (f"{s}2k–10k", 2000.0, 10000.0), (f"{s}10k–50k", 10000.0, 50000.0), (f"{s}50k–2L", 50000.0, 200000.0), (f">{s}2L", 200000.0, float("inf"))]
        return [(f"≤{s}10", 0.0, 10.0), (f"{s}10–50", 10.0, 50.0), (f"{s}50–200", 50.0, 200.0), (f"{s}200–500", 200.0, 500.0), (f"{s}500–2k", 500.0, 2000.0), (f"{s}2k–10k", 2000.0, 10000.0), (f">{s}10k", 10000.0, float("inf"))]

    def apply_currency_preset(self, code: str) -> None:
        preset = CURRENCY_PRESETS.get(code.upper())
        if preset:
            self.currency_code = preset["currency_code"]
            self.currency_symbol = preset["currency_symbol"]
            self.locale = preset["locale"]
            self.compact_style = preset["compact_style"]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> FinanceProfile:
        base = cls()
        base.apply_currency_preset(str(raw.get("currency_code") or ""))  # A profile may name only the code; its own symbol and format win below.
        for k in ("profile_name", "active_source", "currency_code", "currency_symbol", "locale", "compact_style"):
            if raw.get(k):
                setattr(base, k, str(raw[k]))
        for list_k in ("transfer_categories", "loan_categories", "financing_categories", "income_categories", "life_values", "quiet_topics", "undelivered", "pages_off"):
            if isinstance(raw.get(list_k), list):
                setattr(base, list_k, [str(x).strip() for x in raw[list_k] if str(x).strip()])
        if isinstance(raw.get("category_tags"), dict):
            for tag in DEFAULT_CATEGORY_TAGS:
                if isinstance(raw["category_tags"].get(tag), list):
                    base.category_tags[tag] = [str(x).strip() for x in raw["category_tags"][tag] if str(x).strip()]
        if isinstance(raw.get("value_keywords"), dict):
            for value in DEFAULT_VALUE_KEYWORDS:
                if isinstance(raw["value_keywords"].get(value), list):
                    base.value_keywords[value] = [str(x).strip() for x in raw["value_keywords"][value] if str(x).strip()]
        if isinstance(raw.get("ride_words"), dict):
            for group in DEFAULT_RIDE_WORDS:
                if isinstance(raw["ride_words"].get(group), list):
                    base.ride_words[group] = [str(x).strip() for x in raw["ride_words"][group] if str(x).strip()]
        if isinstance(raw.get("pillar_keywords"), dict):
            for p in ("Savings", "Luxury", "Wants"):
                if isinstance(raw["pillar_keywords"].get(p), list):
                    base.pillar_keywords[p] = [str(x).strip() for x in raw["pillar_keywords"][p] if str(x).strip()]
        if isinstance(raw.get("category_overrides"), dict):
            base.category_overrides = {str(k).strip(): str(v).strip() for k, v in raw["category_overrides"].items() if str(k).strip() and str(v).strip() in {"Needs", "Wants", "Luxury", "Savings"}}
        if isinstance(raw.get("family_members"), list) and raw["family_members"]:
            cleaned_mem = []
            for m in raw["family_members"]:
                if isinstance(m, dict) and str(m.get("name", "")).strip():
                    cleaned_mem.append({
                        "name": str(m["name"]).strip(),
                        "color": str(m.get("color") or "#38bdf8").strip(),
                        "is_primary": bool(m.get("is_primary", False)),
                        "keywords": [str(k).strip() for k in (m.get("keywords") or []) if str(k).strip()],
                        "relation": _relation(m),
                    })
            if cleaned_mem:
                base.family_members = cleaned_mem
        base.meanings = clean_meanings(raw.get("meanings"), base.value_keywords)
        base.rules = clean_rules(raw.get("rules"))
        base.show_names = raw.get("show_names") is True
        base.payment_marks = clean_texts(raw.get("payment_marks"), ("once", "again", "no"))
        base.loan_assets = clean_texts(raw.get("loan_assets"))
        old = raw.get("debt_starts") if isinstance(raw.get("debt_starts"), dict) else {}  # Older profiles knew only a start date.
        base.debt_rules = clean_debt_rules({**{k: {"start": v} for k, v in old.items()}, **(raw.get("debt_rules") if isinstance(raw.get("debt_rules"), dict) else {})})
        base.debt_query = clean_query(raw.get("debt_query"))
        base.goal = clean_goal(raw.get("goal"))
        own = raw.get("cut_limits") if isinstance(raw.get("cut_limits"), dict) else {}
        # Older profiles kept the limits inside the goal. They belong to the categories, with or without a goal.
        base.cut_limits = {**base.goal.pop("limits", {}), **{str(k): v for k, x in own.items() if (v := _number(x, 0, 100)) is not None}}
        base.loan_terms = clean_loan_terms(raw.get("loan_terms"))
        base.life_event = clean_life_event(raw.get("life_event"))
        if base.life_event and not base.life_event["relation"]:
            member = next((m for m in base.family_members if m["name"] == base.life_event["person"]), {})
            base.life_event["relation"] = member.get("relation") if member.get("relation") in RELATIONS[:3] else "partner"
        if isinstance(raw.get("investment_values"), dict):
            for name, value in raw["investment_values"].items():
                if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                    base.investment_values[str(name)] = float(value)
        if isinstance(raw.get("savings_targets"), dict):
            for tk in ("save_pct", "needs_pct", "wants_pct", "luxury_pct", "stepup_per_quarter_pct", "stepup_cap_pct"):
                if tk in raw["savings_targets"]:
                    base.savings_targets[tk] = float(raw["savings_targets"][tk])
            if isinstance(raw["savings_targets"].get("runway_months"), list) and raw["savings_targets"]["runway_months"]:
                base.savings_targets["runway_months"] = [int(x) for x in raw["savings_targets"]["runway_months"] if int(x) > 0]
        return base


def member_words(member: dict[str, Any]) -> list[str]:
    """The words that mean this person. The name itself always counts, so a new name works without repeating it."""
    words = [str(k).strip() for k in member.get("keywords") or [] if str(k).strip()]
    name = str(member.get("name") or "").strip()
    return words if not name or name.lower() in {w.lower() for w in words} else [*words, name]


def _relation(member: dict[str, Any]) -> str:
    """What the user chose; for older profiles, the relation that is one of the search words."""
    if "relation" in member:
        value = str(member["relation"] or "").strip().lower()
        return value if value in RELATIONS else ""
    words = {str(k).strip().lower() for k in member.get("keywords") or []}
    found = [r for r in RELATIONS if r in words]
    return found[0] if len(found) == 1 else ""


def load_profile(path: Path = PROFILE_PATH) -> FinanceProfile:
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return FinanceProfile.from_dict(raw)
        except (OSError, json.JSONDecodeError):
            pass
    default_prof = FinanceProfile()
    try:
        save_profile(default_prof, path)
    except OSError:
        pass
    return default_prof


def save_profile(profile: FinanceProfile, path: Path = PROFILE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    replace_file(tmp, path)

