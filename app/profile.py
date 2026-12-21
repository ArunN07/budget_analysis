"""Externalized Finance Profile, Currency Presets & Category Taxonomy Rules."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROFILE_PATH = DATA_DIR / "profile.json"
IMPORTED_LEDGER_PATH = DATA_DIR / "imported_ledger.csv"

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
        return base


def load_profile(path: Path = PROFILE_PATH) -> FinanceProfile:
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return FinanceProfile.from_dict(raw)
        except (OSError, json.JSONDecodeError):
            pass
    return FinanceProfile()


def save_profile(profile: FinanceProfile, path: Path = PROFILE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

