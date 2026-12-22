"""Externalized Finance Profile, Currency Presets & Category Taxonomy Rules."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings

DATA_DIR = settings.data_dir
PROFILE_PATH = settings.profile_path
IMPORTED_LEDGER_PATH = settings.imported_ledger_path

CURRENCY_PRESETS: dict[str, dict[str, str]] = {
    "INR": {"name": "Indian Rupee (INR ₹ · k/L/Cr)", "currency_code": "INR", "currency_symbol": "₹", "locale": "en-IN", "compact_style": "indian"},
    "USD": {"name": "US Dollar (USD $ · k/M/B)", "currency_code": "USD", "currency_symbol": "$", "locale": "en-US", "compact_style": "international"},
    "EUR": {"name": "Euro (EUR € · k/M/B)", "currency_code": "EUR", "currency_symbol": "€", "locale": "de-DE", "compact_style": "international"},
    "GBP": {"name": "British Pound (GBP £ · k/M/B)", "currency_code": "GBP", "currency_symbol": "£", "locale": "en-GB", "compact_style": "international"},
}

DEFAULT_TRANSFER_CATEGORIES = ["transfer", "internal transfer", "credit card payment", "cc payment", "self transfer"]
DEFAULT_LOAN_CATEGORIES = ["loan to", "loan from"]
DEFAULT_PILLAR_KEYWORDS: dict[str, list[str]] = {
    "Savings": ["investment", "chit", "father's business", "saving", "mutual", "stock", "fd", "ppf", "nps", "lic", "401k", "ira", "etf", "sip"],
    "Luxury": ["trip", "shopping", "gadget", "ornament", "entertainment", "movie", "party", "dining", "vacation", "hotel", "jewel", "luxury", "travel"],
    "Wants": ["outside food", "gift", "personal expense", "dharma", "pooja", "homa", "temple", "pilgrimage", "internet payment loses", "transaction fee", "snacks", "hobby", "subscription", "coffee", "restaurant", "charity"],
}

DEFAULT_FAMILY_MEMBERS: list[dict[str, Any]] = [
    {"name": "Shwetha", "color": "#f43f5e", "is_primary": True, "keywords": ["shwetha", "shweta", "swetha", "sweta", "wife", "gynec"]},
    {"name": "Mother", "color": "#38bdf8", "is_primary": False, "keywords": ["mother", "amma", "mom"]},
    {"name": "Father", "color": "#10b981", "is_primary": False, "keywords": ["father", "appa", "dad"]},
    {"name": "Parents (Mother & Father)", "color": "#f59e0b", "is_primary": False, "keywords": ["parent", "parents"]},
    {"name": "Shared Family", "color": "#a78bfa", "is_primary": False, "keywords": ["marriage", "wedding", "family"]},
]

DEFAULT_SAVINGS_TARGETS: dict[str, Any] = {
    "save_pct": 30.0,
    "needs_pct": 50.0,
    "wants_pct": 12.0,
    "luxury_pct": 8.0,
    "runway_months": [3, 6, 12],
    "stepup_per_quarter_pct": 2.0,
    "stepup_cap_pct": 35.0,
}


@dataclass
class FinanceProfile:
    profile_name: str = "BudgetPulse Default (INR)"
    active_source: str = "budgetpulse"  # "budgetpulse" | "imported_csv"
    currency_code: str = "INR"
    currency_symbol: str = "₹"
    locale: str = "en-IN"
    compact_style: str = "indian"
    transfer_categories: list[str] = field(default_factory=lambda: list(DEFAULT_TRANSFER_CATEGORIES))
    loan_categories: list[str] = field(default_factory=lambda: list(DEFAULT_LOAN_CATEGORIES))
    pillar_keywords: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_PILLAR_KEYWORDS.items()})
    category_overrides: dict[str, str] = field(default_factory=dict)
    family_members: list[dict[str, Any]] = field(default_factory=lambda: [dict(m, keywords=list(m["keywords"])) for m in DEFAULT_FAMILY_MEMBERS])
    savings_targets: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_SAVINGS_TARGETS, runway_months=list(DEFAULT_SAVINGS_TARGETS["runway_months"])))

    def classify_kind(self, category: str, amount: float) -> str:
        c = category.strip().lower()
        if c in {x.strip().lower() for x in self.transfer_categories}:
            return "transfer"
        if c in {x.strip().lower() for x in self.loan_categories}:
            return "loan"
        return "income" if amount >= 0 else "expense"

    def classify_pillar(self, category: str) -> str:
        c_clean = category.strip()
        if c_clean in self.category_overrides:
            return self.category_overrides[c_clean]
        c = c_clean.lower()
        for k, v in self.category_overrides.items():
            if k.strip().lower() == c:
                return v
        for pillar in ("Savings", "Luxury", "Wants"):
            if any(kw.strip().lower() in c for kw in self.pillar_keywords.get(pillar, []) if kw.strip()):
                return pillar
        return "Needs"

    def format_money(self, value: float) -> str:
        return f"{'-' if value < 0 else ''}{self.currency_symbol}{abs(value):,.0f}"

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
        for k in ("profile_name", "active_source", "currency_code", "currency_symbol", "locale", "compact_style"):
            if raw.get(k):
                setattr(base, k, str(raw[k]))
        for list_k in ("transfer_categories", "loan_categories"):
            if isinstance(raw.get(list_k), list):
                setattr(base, list_k, [str(x).strip() for x in raw[list_k] if str(x).strip()])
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
                    })
            if cleaned_mem:
                base.family_members = cleaned_mem
        if isinstance(raw.get("savings_targets"), dict):
            for tk in ("save_pct", "needs_pct", "wants_pct", "luxury_pct", "stepup_per_quarter_pct", "stepup_cap_pct"):
                if tk in raw["savings_targets"]:
                    base.savings_targets[tk] = float(raw["savings_targets"][tk])
            if isinstance(raw["savings_targets"].get("runway_months"), list) and raw["savings_targets"]["runway_months"]:
                base.savings_targets["runway_months"] = [int(x) for x in raw["savings_targets"]["runway_months"] if int(x) > 0]
        return base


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
    path.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

