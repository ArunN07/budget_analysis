"""Pure budget analytics, balance reconciliation, forecasting, and insights engine."""

from __future__ import annotations

import calendar
import csv
import math
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.assets import match_loans
from app.debt_filter import debt_test
from app.profile import DEVOTION_WORDS, FinanceProfile, matches_any
from app.recurring import mark_one_time


@dataclass(slots=True)
class AccountInfo:
    account_id: str
    name: str
    account_type: str
    opening_date: str
    initial_balance: float
    signed_initial_balance: float
    bp_current_balance: float
    signed_current_balance: float
    is_credit: bool


@dataclass(slots=True)
class Transaction:
    date: datetime
    date_str: str
    year: int
    month: int
    ym: str
    weekday: int
    account: str
    category: str
    description: str
    amount: float
    check: str
    payee: str
    note: str
    kind: str  # "transfer" | "loan" | "income" | "expense" | "refund" | "capital"
    pillar: str = "Needs"
    meaning: str = ""  # Life value from a profile rule; empty means that the category decides.
    care: bool = False  # Treatment, shown on its own on Life Since the Separation.
    once: bool = False  # A one-time purchase, not part of a normal month (see app/recurring.py).
    returned: float = 0.0  # Part of this payment that came back later (see _match_refunds).
    left_out: bool = False  # A personal loan that the user does not want to count (see app/debt_filter.py).
    financed: float = 0.0  # Part that a bank loan paid (see app/assets.py). On the loan itself: the part used for its investment.

    @property
    def earned(self) -> float:
        """Inflow that counts as income (0 for refunds, borrowed money, and withdrawn savings)."""
        return self.amount if self.amount > 0 and self.kind not in ("refund", "capital") else 0.0

    @property
    def spend(self) -> float:
        """What a payment really cost you: the amount paid, minus what came back and what a loan paid. Never negative; a refund row itself costs 0."""
        return round(-self.amount - self.returned - self.financed, 2) if self.amount < 0 else 0.0

    @property
    def own_paid(self) -> float:
        """What left your own pocket on that day, for statistics about single payments and days."""
        return round(-self.amount - self.financed, 2) if self.amount < 0 else 0.0

    @property
    def is_spending(self) -> bool:
        """Payments and refunds, for lists that must show both."""
        return self.amount < 0 or self.kind == "refund"

    @property
    def is_debt(self) -> bool:
        """Money lent to or borrowed from a person that still counts. Use this for every debt figure, and kind == "loan" only to keep loans out of spending."""
        return self.kind == "loan" and not self.left_out

    @property
    def counterparty(self) -> str:
        return self.payee if self.payee != "(No Payee)" else self.description


def _parse_date(date_str: str) -> datetime:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return datetime(1970, 1, 1)


def _today() -> date:
    return date.today()


def _match_refunds(txns: list[Transaction]) -> None:
    """Take every refund off the payment it belongs to, so that no month, payee, or description can cost less than nothing.

    Refund rows rarely repeat the original text, so the closest payment of the same category is used: same text and amount,
    then same description and payee, then same description, then same payee, then the latest one. Payments made before the
    refund come first; an advance can only be matched with later ones. Totals over the whole ledger do not change.
    """
    paid: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        t.returned = 0.0
        if t.kind == "expense" and t.amount < 0:
            paid[t.category].append(t)
    for refund in (t for t in txns if t.kind == "refund"):
        left = refund.amount

        def rank(t: Transaction) -> tuple[bool, int, int]:
            same_text, same_payee = t.description == refund.description, t.payee == refund.payee and t.payee != "(No Payee)"
            exact = abs(-t.amount - t.returned - refund.amount) < 0.01 and (same_text or same_payee)
            tier = 0 if exact else 1 if same_text and same_payee else 2 if same_text else 3 if same_payee else 4
            return t.date > refund.date, tier, abs((refund.date - t.date).days)

        for t in sorted((t for t in paid[refund.category] if -t.amount - t.returned > 0.005), key=rank):
            part = min(left, -t.amount - t.returned)
            t.returned = round(t.returned + part, 2)
            left = round(left - part, 2)
            if left <= 0.005:
                break


class BudgetEngine:
    """In-memory budget analytics engine backed by CSV files."""

    def __init__(
        self,
        transactions_csv: Path,
        balances_csv: Path | None,
        profile: FinanceProfile | None = None,
    ) -> None:
        self.transactions_csv = transactions_csv
        self.balances_csv = balances_csv
        self.profile = profile or FinanceProfile()
        self.accounts: dict[str, AccountInfo] = {}
        self.transactions: list[Transaction] = []
        self.years: list[int] = []
        self._memo: dict[Any, Any] = {}
        self.purchases: list[dict[str, Any]] = []  # Large purchases, each judged as one-time or coming back.
        self.version = 0  # Changes with every reload, so that an open page can see that it is out of date.
        self.reload()

    def switch_source(
        self,
        transactions_csv: Path,
        balances_csv: Path | None,
        profile: FinanceProfile | None = None,
    ) -> None:
        self.transactions_csv = transactions_csv
        self.balances_csv = balances_csv
        if profile is not None:
            self.profile = profile
        self.reload()

    def reload(self) -> None:
        """Rebuild from disk. State is swapped in at the end so concurrent readers never see a partial ledger."""
        accounts: dict[str, AccountInfo] = {}
        if self.balances_csv and self.balances_csv.exists():
            with self.balances_csv.open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    acc_type = row.get("Account Type", "Savings Accounts").strip()
                    info = AccountInfo(
                        account_id=row.get("Account ID", "").strip(),
                        name=row.get("Account Name", "").strip(),
                        account_type=acc_type,
                        opening_date=row.get("Opening Date", "").strip(),
                        initial_balance=float(row.get("Initial Balance", 0) or 0),
                        signed_initial_balance=float(row.get("Signed Initial Balance", 0) or 0),
                        bp_current_balance=float(row.get("BudgetPulse Current Balance", 0) or 0),
                        signed_current_balance=float(row.get("Signed Current Balance", 0) or 0),
                        is_credit="credit" in acc_type.lower(),
                    )
                    accounts[info.name] = info

        txns: list[Transaction] = []
        if self.transactions_csv.exists():
            with self.transactions_csv.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh):
                    dt = _parse_date(row.get("Date", ""))
                    if dt.year < 1990:
                        continue
                    amt = float(row.get("Amount", 0) or 0)
                    cat = (row.get("Category") or "").strip() or "Uncategorized"
                    acc = (row.get("Account Name") or "").strip() or "Unknown"
                    payee = (row.get("Payee") or "").strip() or "(No Payee)"
                    desc = (row.get("Description") or "").strip() or "(No Description)"
                    txns.append(
                        Transaction(
                            date=dt,
                            date_str=dt.strftime("%Y-%m-%d"),
                            year=dt.year,
                            month=dt.month,
                            ym=dt.strftime("%Y-%m"),
                            weekday=dt.weekday(),
                            account=acc,
                            category=cat,
                            description=desc,
                            amount=amt,
                            check=(row.get("Check") or "").strip(),
                            payee=payee,
                            note=(row.get("Note") or "").strip(),
                            kind=self.profile.classify_kind(cat, amt),
                        )
                    )
        txns.sort(key=lambda t: t.date)
        self._assign_kinds_and_pillars(txns)
        self.loan_names, self.loan_links = match_loans(txns, self.profile)
        purchases = mark_one_time(txns, self.profile)
        # Synthesize account entries for any accounts not present in balances_csv (e.g. Generic CSV mode)
        acc_sums: dict[str, float] = defaultdict(float)
        acc_first: dict[str, str] = {}
        for t in txns:
            acc_sums[t.account] += t.amount
            acc_first.setdefault(t.account, t.date_str)
        for idx, acc_name in enumerate(sorted(acc_sums.keys()), start=1):
            if acc_name not in accounts:
                is_cc = "credit" in acc_name.lower() or "card" in acc_name.lower()
                net = round(acc_sums[acc_name], 2)
                accounts[acc_name] = AccountInfo(
                    account_id=f"csv-{idx}",
                    name=acc_name,
                    account_type="Credit Card" if is_cc else "Bank Account",
                    opening_date=acc_first.get(acc_name, ""),
                    initial_balance=0.0,
                    signed_initial_balance=0.0,
                    bp_current_balance=net,
                    signed_current_balance=net,
                    is_credit=is_cc,
                )
        self.accounts = accounts
        self.transactions = txns
        self.purchases = purchases
        self.years = sorted({t.year for t in txns})
        self._memo = {}
        self.version += 1

    def reclassify(self, profile: FinanceProfile) -> None:
        """Apply changed settings without reading the files again. Rows are copied, so readers keep a complete ledger."""
        txns = [replace(t, kind=profile.classify_kind(t.category, t.amount), meaning="", care=False, once=False, returned=0.0, financed=0.0) for t in self.transactions]
        self.profile = profile
        self._assign_kinds_and_pillars(txns)
        self.loan_names, self.loan_links = match_loans(txns, profile)
        purchases = mark_one_time(txns, profile)
        self.transactions, self.purchases, self._memo = txns, purchases, {}
        self.version += 1

    def debt_hint(self, person: str) -> str:
        """What the user left out of the debts with this person, for a line below the name. Empty when all entries count."""
        def build() -> dict[str, list[int]]:
            out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            for t in self.transactions:
                if t.kind == "loan":
                    out[t.counterparty][0] += 1
                    out[t.counterparty][1] += t.left_out
            return dict(out)
        entries, left = self.memo("debt_hint", build).get(person, (0, 0))
        rule = self.profile.debt_rules.get(person, {})
        if not left:
            return ""
        return f"since {rule['start']}" if list(rule) == ["start"] and not self.profile.debt_query else f"{entries - left:,} of {entries:,} entries count"

    def memo(self, key: Any, build: Callable[[], Any]) -> Any:
        """Cache an expensive model until the next reload or day. Callers must not mutate the result."""
        cache = self._memo
        full_key = (key, _today())
        if full_key not in cache:
            cache[full_key] = build()
        return cache[full_key]

    def _assign_kinds_and_pillars(self, txns: list[Transaction]) -> None:
        net_by_cat: dict[str, float] = defaultdict(float)
        for t in txns:
            net_by_cat[t.category] += t.amount
        pillars = {c: self.profile.classify_pillar(c) for c in net_by_cat}
        inflow_kind = {c: self.profile.classify_inflow(c, net < 0) for c, net in net_by_cat.items()}
        counts = debt_test(self.profile.debt_rules, self.profile.debt_query)
        for t in txns:
            t.pillar = pillars[t.category]
            t.left_out = t.kind == "loan" and not counts(t)
            if t.kind == "income" and t.amount > 0:
                t.kind = inflow_kind[t.category]
        _match_refunds(txns)
        self._assign_meanings(txns)

    def _assign_meanings(self, txns: list[Transaction]) -> None:
        rules = self.profile.meanings
        text = {id(t): f"{t.description} {t.payee}".lower() for t in txns}
        near = {r["near"]: {t.date.toordinal() + k for t in txns if r["near"] in text[id(t)] for k in range(-2, 3)} for r in rules if r["near"]}
        for t in txns:
            if t.kind == "transfer":
                continue
            words, category = text[id(t)], t.category.strip().lower()
            for r in rules:
                if (
                    (not r["categories"] or category in r["categories"])
                    and (not r["contains"] or any(w in words for w in r["contains"]))
                    and not any(w in words for w in r["except"])
                    and (not r["near"] or t.date.toordinal() in near[r["near"]])
                ):
                    t.meaning, t.care = r["value"], r["care"]
                    break
        self._find_pilgrimages(txns)

    def _find_pilgrimages(self, txns: list[Transaction]) -> None:
        """A trip is a pilgrimage when one of its payments or its destination shows it. Payments to one place within three days are one trip."""
        faith = {c for c in {t.category for t in txns} if self.profile.classify_value(c, "") == "Faith & Devotion"}
        places = {t.description.strip().lower() for t in txns if t.category in faith and "pilgrimage" in t.category.lower() and len(t.description.strip()) > 4}
        by_place: dict[str, list[Transaction]] = defaultdict(list)
        trip_days = {t.date_str for t in txns if matches_any(t.category, self.profile.rule("trip_words"))}
        gifts = [t for t in txns if t.category in faith and t.kind == "expense"]
        home = {p for p, n in Counter(t.payee for t in gifts if t.date_str not in trip_days).items() if n >= 4}
        away = {t.date_str for t in gifts if t.payee not in home}
        for t in txns:
            if t.kind == "expense" and not t.meaning and t.category not in faith and matches_any(t.category, self.profile.rule("trip_words")) and "office" not in t.description.lower():
                by_place[t.description.strip().lower()].append(t)
        for place, rows in by_place.items():
            rows.sort(key=lambda t: t.date)
            trip: list[Transaction] = []
            for t in [*rows, None]:
                if trip and (t is None or (t.date - trip[-1].date).days > 3):
                    days = {x.date_str for x in trip}
                    if any(p in place for p in places) or days & away or any(matches_any(f"{x.description} {x.payee} {x.note}", DEVOTION_WORDS) for x in trip):
                        for x in trip:
                            x.meaning = "Faith & Devotion"
                    trip = []
                if t is not None:
                    trip.append(t)

    def partial_month(self) -> str | None:
        """Return the latest ledger month (YYYY-MM) if it is still in progress, else None."""
        if not self.transactions:
            return None
        last = self.transactions[-1].date.date()
        today = _today()
        days_in_month = calendar.monthrange(last.year, last.month)[1]
        in_progress = (last.year, last.month) >= (today.year, today.month) or last.day < days_in_month - 5
        return f"{last.year:04d}-{last.month:02d}" if in_progress else None

    def complete_months(self, yms: list[str] | None = None) -> list[str]:
        """Sorted months excluding the in-progress one (kept only when it is all the data there is)."""
        months = sorted(yms if yms is not None else {t.ym for t in self.transactions})
        partial = self.partial_month()
        done = [m for m in months if partial is None or m < partial]
        return done or months

    def _filter_txns(
        self,
        year: int | None = None,
        month: int | None = None,
        ym: str | None = None,
        date_str: str | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> list[Transaction]:
        out: list[Transaction] = []
        for t in self.transactions:
            if year is not None and t.year != year:
                continue
            if month is not None and t.month != month:
                continue
            if ym and t.ym != ym:
                continue
            if date_str and t.date_str != date_str:
                continue
            if account and account != "ALL" and t.account != account:
                continue
            if exclude_transfers and t.kind == "transfer":
                continue
            if exclude_loans and t.kind == "loan":
                continue
            out.append(t)
        return out

    def get_metadata(self) -> dict[str, Any]:
        months_by_year: dict[str, list[int]] = defaultdict(list)
        seen: dict[int, set[int]] = defaultdict(set)
        for t in self.transactions:
            seen[t.year].add(t.month)
        for yr in sorted(seen.keys()):
            months_by_year[str(yr)] = sorted(seen[yr])
        partial = self.partial_month()
        complete = self.complete_months()
        default_ym = complete[-1] if complete else None
        return {
            "years": self.years,
            "months_by_year": months_by_year,
            "partial_month": partial,
            "default_year": int(default_ym[:4]) if default_ym else None,
            "default_month": int(default_ym[5:]) if default_ym else None,
            "accounts": sorted(self.accounts.keys()),
            "total_transactions": len(self.transactions),
            "min_date": self.transactions[0].date_str if self.transactions else None,
            "max_date": self.transactions[-1].date_str if self.transactions else None,
            "currency": self.profile.currency_code,
            "currency_symbol": self.profile.currency_symbol,
            "locale": self.profile.locale,
            "compact_style": self.profile.compact_style,
            "profile_name": self.profile.profile_name,
            "pages_off": self.profile.pages_off,
        }

    def get_account_balances(self) -> dict[str, Any]:
        tx_sums: dict[str, float] = defaultdict(float)
        tx_counts: dict[str, int] = defaultdict(int)
        last_dates: dict[str, str] = {}
        for t in self.transactions:
            tx_sums[t.account] += t.amount
            tx_counts[t.account] += 1
            last_dates[t.account] = t.date_str

        rows = []
        total_initial = 0.0
        total_computed = 0.0
        total_bp_net = 0.0
        total_assets = 0.0
        total_liabilities = 0.0
        for name, info in self.accounts.items():
            net_tx = tx_sums.get(name, 0.0)
            computed = round(info.signed_initial_balance + net_tx, 2)
            bp_bal = round(info.signed_current_balance, 2)
            diff = round(computed - bp_bal, 2)
            total_initial += info.signed_initial_balance
            total_computed += computed
            total_bp_net += bp_bal
            if info.is_credit:
                total_liabilities += bp_bal
            else:
                total_assets += bp_bal
            rows.append(
                {
                    "account_id": info.account_id,
                    "name": name,
                    "account_type": info.account_type,
                    "is_credit": info.is_credit,
                    "opening_date": info.opening_date,
                    "signed_initial_balance": round(info.signed_initial_balance, 2),
                    "transactions_net": round(net_tx, 2),
                    "computed_balance": computed,
                    "budgetpulse_balance": bp_bal,
                    "reconciliation_diff": diff,
                    "tx_count": tx_counts.get(name, 0),
                    "last_tx_date": last_dates.get(name, "-"),
                }
            )
        rows.sort(key=lambda r: abs(r["budgetpulse_balance"]), reverse=True)

        # Monthly Liquid Assets vs Credit Card Debt timeline
        asset_run = sum(a.signed_initial_balance for a in self.accounts.values() if not a.is_credit)
        debt_run = sum(a.signed_initial_balance for a in self.accounts.values() if a.is_credit)
        m_asset: dict[str, float] = defaultdict(float)
        m_debt: dict[str, float] = defaultdict(float)
        for t in self.transactions:
            info = self.accounts.get(t.account)
            if info and info.is_credit:
                m_debt[t.ym] += t.amount
            else:
                m_asset[t.ym] += t.amount
        all_yms = sorted(set(m_asset.keys()) | set(m_debt.keys()))
        assets_vs_debt = []
        for ym in all_yms:
            asset_run += m_asset.get(ym, 0.0)
            debt_run += m_debt.get(ym, 0.0)
            assets_vs_debt.append({
                "ym": ym,
                "assets": round(max(0.0, asset_run), 2),
                "debt": round(max(0.0, -debt_run), 2),
                "net": round(asset_run + debt_run, 2),
            })

        return {
            "accounts": rows,
            "assets_vs_debt": assets_vs_debt[-48:],
            "totals": {
                "initial_net_worth": round(total_initial, 2),
                "computed_net_worth": round(total_bp_net, 2),
                "ledger_computed_net_worth": round(total_computed, 2),
                "assets": round(total_assets, 2),
                "liabilities": round(total_liabilities, 2),
            },
        }


    def net_worth_totals(self, account: str | None = None) -> dict[str, float]:
        """Live assets, liabilities, and net worth, limited to one account when filtered."""
        infos = [a for n, a in self.accounts.items() if not account or account == "ALL" or n == account]
        assets = sum(a.signed_current_balance for a in infos if not a.is_credit)
        liabilities = sum(a.signed_current_balance for a in infos if a.is_credit)
        return {
            "assets": round(assets, 2),
            "liabilities": round(liabilities, 2),
            "computed_net_worth": round(assets + liabilities, 2),
        }

    def projection_base_net_worth(self, account: str | None = None) -> float:
        """Net worth at the end of the last complete month, so projections do not count the current month twice."""
        partial = self.partial_month()
        month_to_date = sum(
            t.amount for t in self.transactions
            if t.ym == partial and (not account or account == "ALL" or t.account == account)
        )
        return round(self.net_worth_totals(account)["computed_net_worth"] - month_to_date, 2)

    def _monthly_net_worth_series(self, account: str | None = None) -> dict[str, float]:
        if account and account != "ALL":
            running = (
                self.accounts[account].signed_initial_balance
                if account in self.accounts
                else 0.0
            )
            txns = [t for t in self.transactions if t.account == account]
        else:
            running = sum(a.signed_initial_balance for a in self.accounts.values())
            txns = self.transactions

        monthly_delta: dict[str, float] = defaultdict(float)
        for t in txns:
            monthly_delta[t.ym] += t.amount

        series: dict[str, float] = {}
        for ym in sorted(monthly_delta.keys()):
            running += monthly_delta[ym]
            series[ym] = round(running, 2)
        return series

    def get_overview_and_cashflow(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> dict[str, Any]:
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        nw_map = self._monthly_net_worth_series(account=account)

        monthly: dict[str, dict[str, float]] = defaultdict(
            lambda: {"income": 0.0, "expense": 0.0, "invested": 0.0, "capital": 0.0, "count": 0}
        )
        for t in txns:
            m = monthly[t.ym]
            m["count"] += 1
            m["income"] += t.earned
            m["expense"] += t.spend
            if t.pillar == "Savings":
                m["invested"] += t.spend
            if t.kind == "capital":
                m["capital"] += t.amount - t.financed
        total_income = sum(m["income"] for m in monthly.values())
        total_expense = sum(m["expense"] for m in monthly.values())
        total_invested = sum(m["invested"] for m in monthly.values())
        total_capital = sum(m["capital"] for m in monthly.values())

        yms = sorted(monthly.keys())
        cashflow = []
        exp_window: list[float] = []
        for ym in yms:
            inc = round(monthly[ym]["income"], 2)
            exp = round(monthly[ym]["expense"], 2)
            net = round(inc - exp, 2)
            exp_window.append(exp)
            if len(exp_window) > 3:
                exp_window.pop(0)
            cashflow.append(
                {
                    "ym": ym,
                    "income": inc,
                    "expense": exp,
                    "net": net,
                    "invested": round(monthly[ym]["invested"], 2),
                    "expense_ma3": round(sum(exp_window) / len(exp_window), 2),
                    "net_worth": nw_map.get(ym, 0.0),
                    "count": int(monthly[ym]["count"]),
                }
            )

        # Money moved into savings/investments is saved, not spent.
        net_savings = total_income - (total_expense - total_invested)
        savings_rate = (net_savings / total_income * 100.0) if total_income > 0 else 0.0
        months_n = max(len(yms), 1)
        balances = self.net_worth_totals(account)

        # Yearly evolution (across all years for the selected account/transfer/loan toggles)
        all_yr_txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        yr_map: dict[int, dict[str, float]] = defaultdict(lambda: {"income": 0.0, "expense": 0.0, "invested": 0.0})
        for t in all_yr_txns:
            yr_map[t.year]["income"] += t.earned
            yr_map[t.year]["expense"] += t.spend
            if t.pillar == "Savings":
                yr_map[t.year]["invested"] += t.spend
        yearly = []
        for yr in sorted(yr_map.keys()):
            yi, ye = yr_map[yr]["income"], yr_map[yr]["expense"]
            ysr = ((yi - ye + yr_map[yr]["invested"]) / yi * 100.0) if yi > 0 else 0.0
            yearly.append({
                "year": yr,
                "income": round(yi, 2),
                "expense": round(ye, 2),
                "net": round(yi - ye, 2),
                "savings_rate": round(max(-100.0, min(100.0, ysr)), 1),
            })

        # A short selection still needs a trend, so add the 24 months that lead up to it.
        end = yms[-1] if yms else None
        trend = []
        if end and len(yms) < 6 and month is not None and year is not None:
            full = self.get_overview_and_cashflow(account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans)["cashflow"]
            trend = [{**c, "selected": c["ym"] in monthly} for c in full if c["ym"] <= end][-24:]

        return {
            "kpis": {
                "total_income": round(total_income, 2),
                "total_expense": round(total_expense, 2),
                "invested": round(total_invested, 2),
                "capital_inflow": round(total_capital, 2),
                "net_savings": round(net_savings, 2),
                "savings_rate": round(savings_rate, 1),
                "avg_monthly_income": round(total_income / months_n, 2),
                "avg_monthly_expense": round(total_expense / months_n, 2),
                "tx_count": len(txns),
                "months_count": len(yms),
                "net_worth": balances["computed_net_worth"],
                "assets": balances["assets"],
                "liabilities": balances["liabilities"],
            },
            "cashflow": cashflow,
            "trend": trend,
            "yearly": yearly,
        }

    def get_category_drilldown(
        self,
        year: int | None = None,
        month: int | None = None,
        ym: str | None = None,
        account: str | None = None,
        flow: str = "expense",
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> dict[str, Any]:
        """Build 4-level D3 hierarchy: Root -> Category -> Description -> Payee -> Note."""
        txns = self._filter_txns(
            year=year,
            month=month,
            ym=ym,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        # tree[cat][desc][payee][note] = total_amount (expense leaves are net of refunds)
        tree: dict[str, dict[str, dict[str, dict[str, float]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
        )
        cat_counts: Counter[str] = Counter()
        for t in txns:
            val = t.spend if flow == "expense" else t.earned
            if val == 0:
                continue
            tree[t.category][t.description][t.payee][t.note or "(No Note)"] += val
            cat_counts[t.category] += 1

        children = []
        for cat, descs in tree.items():
            desc_nodes = []
            cat_total = 0.0
            for desc, payees in descs.items():
                payee_nodes = []
                desc_total = 0.0
                for payee, notes in payees.items():
                    note_items = sorted(notes.items(), key=lambda x: x[1], reverse=True)
                    payee_total = sum(v for _, v in note_items)
                    desc_total += payee_total
                    note_nodes = [
                        {
                            "name": note,
                            "value": round(v, 2),
                            "level": "note",
                            "category": cat,
                            "description": desc,
                            "payee": payee,
                        }
                        for note, v in note_items
                    ]
                    payee_nodes.append(
                        {
                            "name": payee,
                            "level": "payee",
                            "category": cat,
                            "description": desc,
                            "_total": payee_total,
                            "children": note_nodes,
                        }
                    )
                payee_nodes.sort(key=lambda n: n.pop("_total"), reverse=True)
                cat_total += desc_total
                desc_nodes.append(
                    {
                        "name": desc,
                        "level": "description",
                        "category": cat,
                        "_total": desc_total,
                        "children": payee_nodes,
                    }
                )
            desc_nodes.sort(key=lambda n: n.pop("_total"), reverse=True)
            children.append(
                {
                    "name": cat,
                    "level": "category",
                    "count": cat_counts[cat],
                    "_total": cat_total,
                    "children": desc_nodes,
                }
            )

        children.sort(key=lambda c: c.pop("_total"), reverse=True)

        # Multi-year trend lines for top 6 categories
        top6_names = [c["name"] for c in children[:6]]
        trend_by_yr: dict[str, dict[int, float]] = {nm: defaultdict(float) for nm in top6_names}
        all_trend_txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        for t in all_trend_txns:
            if t.category in trend_by_yr:
                trend_by_yr[t.category][t.year] += t.spend if flow == "expense" else t.earned
        trends = [
            {
                "category": nm,
                "series": [{"year": yr, "value": round(max(0.0, trend_by_yr[nm].get(yr, 0.0)), 2)} for yr in self.years],
            }
            for nm in top6_names
        ]
        return {
            "name": f"All {flow.title()}s",
            "level": "root",
            "children": children,
            "trends": trends,
            "trend_years": self.years,
        }

    def get_heatmap(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> dict[str, Any]:
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        cells: dict[tuple[int, int], dict[str, float]] = defaultdict(
            lambda: {"expense": 0.0, "income": 0.0, "count": 0}
        )
        for t in txns:
            c = cells[(t.year, t.month)]
            c["count"] += 1
            c["expense"] += t.spend
            c["income"] += t.earned

        data = []
        active_years = sorted({yr for (yr, _mo) in cells.keys()})
        for (yr, mo), vals in sorted(cells.items()):
            data.append(
                {
                    "year": yr,
                    "month": mo,
                    "ym": f"{yr:04d}-{mo:02d}",
                    "expense": round(vals["expense"], 2),
                    "income": round(vals["income"], 2),
                    "net": round(vals["income"] - vals["expense"], 2),
                    "count": int(vals["count"]),
                }
            )
        return {"years": active_years or self.years, "cells": data}

    def get_sankey(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> dict[str, Any]:
        """Build Sankey flows: Top Income Categories -> Cash Pool -> Top Expense Categories + Savings."""
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        inc_cats: Counter[str] = Counter()
        exp_cats: Counter[str] = Counter()
        for t in txns:
            inc_cats[t.category] += t.earned
            exp_cats[t.category] += t.spend
        inc_cats = +inc_cats
        exp_cats = +exp_cats

        top_inc = inc_cats.most_common(7)
        other_inc = sum(v for _, v in inc_cats.most_common()[7:])
        if other_inc > 0:
            top_inc.append(("Other Income", other_inc))

        top_exp = exp_cats.most_common(14)
        rest_exp = exp_cats.most_common()[14:]
        other_exp = sum(v for _, v in rest_exp)
        other_exp_names = [k for k, _ in rest_exp]
        if other_exp > 0:
            top_exp.append((f"Other Expenses ({len(rest_exp)})", other_exp))

        total_inc = sum(v for _, v in top_inc)
        total_exp = sum(v for _, v in top_exp)

        nodes: list[dict[str, str]] = []
        links: list[dict[str, Any]] = []
        idx: dict[str, int] = {}

        def add_node(key: str, label: str, group: str) -> int:
            if key not in idx:
                idx[key] = len(nodes)
                nodes.append({"name": label, "group": group})
            return idx[key]

        pool_id = add_node("POOL", "Total Cash Flow", "pool")
        for cat, val in top_inc:
            if val <= 0:
                continue
            nid = add_node(f"INC:{cat}", cat, "income")
            links.append({"source": nid, "target": pool_id, "value": round(val, 2)})

        for cat, val in top_exp:
            if val <= 0:
                continue
            nid = add_node(f"EXP:{cat}", cat, "expense")
            links.append({"source": pool_id, "target": nid, "value": round(val, 2)})

        if total_inc > total_exp:
            sav_id = add_node("SAV:Net Savings", "Net Savings", "savings")
            links.append(
                {"source": pool_id, "target": sav_id, "value": round(total_inc - total_exp, 2)}
            )

        return {
            "nodes": nodes,
            "links": links,
            "other_expense_categories": other_exp_names,
            "total_income": round(total_inc, 2),
            "total_expense": round(total_exp, 2),
            "net_flow": round(total_inc - total_exp, 2),
        }

    def _seasonal_forecast_series(
        self, yms: list[str], values: list[float], horizon: int
    ) -> list[dict[str, float]]:
        """Damped linear trend + monthly seasonality forecast with empirical 80%/95% bands."""
        n = len(values)
        if n == 0:
            return []
        window = min(n, 36)
        hist_yms = yms[-window:]
        hist_vals = values[-window:]
        m = len(hist_vals)

        mean_all = sum(hist_vals) / max(m, 1)
        by_month: dict[int, list[float]] = defaultdict(list)
        for ym, v in zip(hist_yms, hist_vals):
            by_month[int(ym.split("-")[1])].append(v)

        seasonal: dict[int, float] = {}
        for mo in range(1, 13):
            if by_month[mo] and mean_all > 0:
                raw_idx = (sum(by_month[mo]) / len(by_month[mo])) / mean_all
                seasonal[mo] = max(0.65, min(1.45, raw_idx))
            else:
                seasonal[mo] = 1.0

        deseason = [
            v / seasonal[int(ym.split("-")[1])] for ym, v in zip(hist_yms, hist_vals)
        ]

        xs = list(range(m))
        x_mean = (m - 1) / 2.0
        y_mean = sum(deseason) / m
        denom = sum((x - x_mean) ** 2 for x in xs) or 1.0
        slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, deseason)) / denom
        intercept = y_mean - slope * x_mean

        damp = 0.85
        fitted = [
            max(0.0, (intercept + slope * x) * seasonal[int(ym.split("-")[1])])
            for x, ym in zip(xs, hist_yms)
        ]
        residuals = [actual - pred for actual, pred in zip(hist_vals, fitted)]
        sigma = statistics.pstdev(residuals) if len(residuals) > 2 else mean_all * 0.15

        last_yr, last_mo = map(int, hist_yms[-1].split("-"))
        out = []
        cum_damp = 0.0
        for step in range(1, horizon + 1):
            mo_idx = last_mo + step
            yr = last_yr + (mo_idx - 1) // 12
            mo = ((mo_idx - 1) % 12) + 1
            cum_damp += damp ** step
            base = (intercept + slope * (m - 1)) + slope * cum_damp
            point = max(0.0, base * seasonal[mo])
            spread = sigma * math.sqrt(1.0 + 0.08 * step)
            out.append(
                {
                    "ym": f"{yr:04d}-{mo:02d}",
                    "point": round(point, 2),
                    "low80": round(max(0.0, point - 1.28 * spread), 2),
                    "high80": round(point + 1.28 * spread, 2),
                    "low95": round(max(0.0, point - 1.96 * spread), 2),
                    "high95": round(point + 1.96 * spread, 2),
                }
            )
        return out

    def get_forecast(
        self,
        horizon: int = 12,
        exclude_transfers: bool = True,
        exclude_loans: bool = True,
        expense_delta_pct: float = 0.0,
        income_delta_pct: float = 0.0,
    ) -> dict[str, Any]:
        horizon = max(1, min(24, horizon))
        overview = self.get_overview_and_cashflow(
            exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
        )
        cf = overview["cashflow"]
        if len(cf) < 3:
            return {"history": cf, "forecast": [], "category_forecasts": []}

        complete = set(self.complete_months([c["ym"] for c in cf]))
        train = [c for c in cf if c["ym"] in complete]

        yms = [c["ym"] for c in train]
        inc_fc = self._seasonal_forecast_series(yms, [c["income"] for c in train], horizon)
        exp_fc = self._seasonal_forecast_series(yms, [c["expense"] for c in train], horizon)

        inc_mult = 1.0 + income_delta_pct / 100.0
        exp_mult = 1.0 + expense_delta_pct / 100.0
        running_nw = self.projection_base_net_worth()

        forecast_rows = []
        for i, e in zip(inc_fc, exp_fc):
            inc_pt = round(i["point"] * inc_mult, 2)
            exp_pt = round(e["point"] * exp_mult, 2)
            net_pt = round(inc_pt - exp_pt, 2)
            running_nw = round(running_nw + net_pt, 2)
            forecast_rows.append(
                {
                    "ym": e["ym"],
                    "income": inc_pt,
                    "expense": exp_pt,
                    "expense_low80": round(e["low80"] * exp_mult, 2),
                    "expense_high80": round(e["high80"] * exp_mult, 2),
                    "expense_low95": round(e["low95"] * exp_mult, 2),
                    "expense_high95": round(e["high95"] * exp_mult, 2),
                    "net": net_pt,
                    "projected_net_worth": running_nw,
                }
            )

        last12_yms = set(yms[-12:])
        last3_yms = set(yms[-3:])
        txns = self._filter_txns(
            exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
        )
        cat12: Counter[str] = Counter()
        cat3: Counter[str] = Counter()
        for t in txns:
            if t.ym in last12_yms:
                cat12[t.category] += t.spend
            if t.ym in last3_yms:
                cat3[t.category] += t.spend

        cat_forecasts = []
        for cat, total12 in cat12.most_common(12):
            avg12 = total12 / max(len(last12_yms), 1)
            avg3 = cat3[cat] / max(len(last3_yms), 1)
            projected = (0.6 * avg3 + 0.4 * avg12) * exp_mult
            trend_pct = ((avg3 - avg12) / avg12 * 100.0) if avg12 > 0 else 0.0
            cat_forecasts.append(
                {
                    "category": cat,
                    "avg_12m": round(avg12, 2),
                    "avg_3m": round(avg3, 2),
                    "next_month_forecast": round(projected, 2),
                    "trend_pct": round(trend_pct, 1),
                }
            )

        return {
            "history": train[-24:],
            "forecast": forecast_rows,
            "category_forecasts": cat_forecasts,
            "summary": {
                "projected_total_income": round(sum(r["income"] for r in forecast_rows), 2),
                "projected_total_expense": round(sum(r["expense"] for r in forecast_rows), 2),
                "projected_net_savings": round(sum(r["net"] for r in forecast_rows), 2),
                "projected_end_net_worth": forecast_rows[-1]["projected_net_worth"]
                if forecast_rows
                else running_nw,
            },
        }

    def get_insights(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = True,
    ) -> dict[str, Any]:
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        cards: list[dict[str, Any]] = []
        fm = self.profile.format_money
        if not txns:
            return {"cards": cards, "anomalies": [], "recurring": [], "weekday_pattern": [], "pareto": []}

        cat_exp: Counter[str] = Counter()
        total_exp = 0.0
        for t in txns:
            cat_exp[t.category] += t.spend
        cat_exp = +cat_exp
        total_exp = sum(cat_exp.values())

        top5 = cat_exp.most_common(5)
        top5_share = (sum(v for _, v in top5) / total_exp * 100.0) if total_exp > 0 else 0.0
        if top5:
            cards.append(
                {
                    "title": "Top Expense Driver",
                    "severity": "info",
                    "metric": f"{top5[0][0]} ({fm(top5[0][1])})",
                    "detail": f"Your top 5 categories account for {top5_share:.1f}% of all spending.",
                }
            )

        by_year_exp: dict[int, float] = defaultdict(float)
        for t in self._filter_txns(
            exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
        ):
            by_year_exp[t.year] += t.spend
        yrs = sorted(by_year_exp.keys())
        if len(yrs) >= 2:
            y_cur, y_prev = yrs[-1], yrs[-2]
            prev_e, cur_e = by_year_exp[y_prev], by_year_exp[y_cur]
            partial = self.partial_month()
            ytd = partial is not None and int(partial[:4]) == y_cur
            if ytd:
                # Compare the same calendar span, not a part-year against a full year.
                cutoff = self.transactions[-1].date
                prev_e = sum(
                    t.spend for t in self._filter_txns(year=y_prev, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans)
                    if (t.month, t.date.day) <= (cutoff.month, cutoff.day)
                )
            span = " year-to-date" if ytd else ""
            yoy = ((cur_e - prev_e) / prev_e * 100.0) if prev_e > 0 else 0.0
            cards.append(
                {
                    "title": f"YoY Spending ({y_prev} → {y_cur})",
                    "severity": "warn" if yoy > 12 else "good",
                    "metric": f"{yoy:+.1f}%",
                    "detail": f"Spent {fm(cur_e)} in {y_cur}{span} vs {fm(prev_e)} in {y_prev}{' over the same dates' if ytd else ''}.",
                }
            )

        mo_totals: dict[int, list[float]] = defaultdict(list)
        ym_exp: dict[str, float] = defaultdict(float)
        for t in txns:
            ym_exp[t.ym] += t.spend
        ym_exp = {ym: max(0.0, v) for ym, v in ym_exp.items()}
        for ym, val in ym_exp.items():
            mo_totals[int(ym.split("-")[1])].append(val)
        month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        if len(mo_totals) >= 2:
            peak_mo = max(mo_totals.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
            low_mo = min(mo_totals.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
            cards.append({
                "title": "Seasonal Spend Pattern",
                "severity": "info",
                "metric": f"Peak: {month_names[peak_mo[0]]} ({fm(sum(peak_mo[1])/len(peak_mo[1]))}/mo)",
                "detail": f"Lightest month on average is {month_names[low_mo[0]]} ({fm(sum(low_mo[1])/len(low_mo[1]))}/mo).",
            })
        else:
            active_days = len({t.date_str for t in txns if t.amount < 0}) or 1
            cards.append({
                "title": "Daily Burn Rate (Selected Period)",
                "severity": "info",
                "metric": f"{fm(total_exp / active_days)} / active day",
                "detail": f"Spent {fm(total_exp)} across {active_days} active spending days.",
            })

        loan_txns = self._filter_txns(year=year, month=month, account=account, exclude_transfers=True, exclude_loans=False)
        loan_to = sum(abs(t.amount) for t in loan_txns if t.is_debt and t.amount < 0)
        loan_from = sum(t.amount for t in loan_txns if t.is_debt and t.amount > 0)
        scope_tag = "All-Time" if (year is None and month is None) else "Selected Scope"
        if loan_to or loan_from:
            net_loan = loan_to - loan_from
            cards.append({
                "title": f"Loans Ledger ({scope_tag})",
                "severity": "warn" if abs(net_loan) > self.profile.scaled(50000) else "info",
                "metric": f"Net {fm(net_loan)}",
                "detail": f"Loan To: {fm(loan_to)} | Loan From: {fm(loan_from)}.",
            })

        exp_vals = list(ym_exp.values())
        anomalies = []
        if len(exp_vals) >= 6:
            mean_e = statistics.mean(exp_vals)
            std_e = statistics.pstdev(exp_vals) or 1.0
            for ym, val in sorted(ym_exp.items(), key=lambda x: x[1], reverse=True):
                z = (val - mean_e) / std_e
                if z >= 1.6:
                    top_tx = sorted(
                        [t for t in txns if t.ym == ym and t.amount < 0],
                        key=lambda t: t.own_paid,
                        reverse=True,
                    )[:3]
                    anomalies.append(
                        {
                            "ym": ym,
                            "expense": round(val, 2),
                            "z_score": round(z, 2),
                            "vs_avg_pct": round((val - mean_e) / mean_e * 100.0, 1),
                            "top_drivers": [
                                {"category": t.category, "payee": t.payee, "amount": round(t.own_paid, 2)}
                                for t in top_tx
                            ],
                        }
                    )
            anomalies = anomalies[:8]
        else:
            day_exp: dict[str, float] = defaultdict(float)
            for t in txns:
                if t.amount < 0:
                    day_exp[t.date_str] += t.own_paid
            d_vals = list(day_exp.values())
            if d_vals:
                mean_d = statistics.mean(d_vals)
                std_d = statistics.pstdev(d_vals) or 1.0
                for ds, val in sorted(day_exp.items(), key=lambda x: x[1], reverse=True)[:6]:
                    top_tx = sorted([t for t in txns if t.date_str == ds and t.amount < 0], key=lambda t: t.own_paid, reverse=True)[:2]
                    anomalies.append({
                        "ym": ds, "is_date": True, "expense": round(val, 2),
                        "z_score": round((val - mean_d) / std_d, 2),
                        "vs_avg_pct": round((val - mean_d) / max(mean_d, 1.0) * 100.0, 1),
                        "top_drivers": [{"category": t.category, "payee": t.payee, "amount": round(t.own_paid, 2)} for t in top_tx],
                    })

        payee_months: dict[str, set[str]] = defaultdict(set)
        payee_amounts: dict[str, list[float]] = defaultdict(list)
        payee_cat: dict[str, Counter[str]] = defaultdict(Counter)
        for t in txns:
            if t.amount < 0 and t.payee != "(No Payee)":
                payee_months[t.payee].add(t.ym)
                payee_amounts[t.payee].append(t.own_paid)
                payee_cat[t.payee][t.category] += 1

        distinct_m = len(ym_exp)
        min_m = 6 if distinct_m >= 12 else (2 if distinct_m >= 3 else 1)
        min_tx = 1 if min_m >= 2 else 2

        recurring = []
        for payee, months_set in payee_months.items():
            amts = payee_amounts[payee]
            if len(months_set) >= min_m and len(amts) >= min_tx:
                recurring.append({
                    "payee": payee, "category": payee_cat[payee].most_common(1)[0][0],
                    "months_active": len(months_set), "tx_count": len(amts),
                    "avg_amount": round(sum(amts) / len(amts), 2), "total_spent": round(sum(amts), 2),
                })
        recurring.sort(key=lambda r: r["total_spent"], reverse=True)
        recurring = recurring[:12]

        wd_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        wd_totals = [0.0] * 7
        wd_counts = [0] * 7
        for t in txns:
            if t.amount < 0:
                wd_totals[t.weekday] += t.own_paid
                wd_counts[t.weekday] += 1
        weekday_pattern = [
            {
                "day": wd_names[i],
                "total": round(wd_totals[i], 2),
                "count": wd_counts[i],
                "avg_tx": round(wd_totals[i] / wd_counts[i], 2) if wd_counts[i] else 0.0,
            }
            for i in range(7)
        ]

        pareto = []
        cum_p = 0.0
        for cat, val in cat_exp.most_common(15):
            cum_p += val
            pareto.append({
                "category": cat,
                "amount": round(val, 2),
                "cum_pct": round((cum_p / total_exp * 100.0) if total_exp > 0 else 0.0, 1),
            })

        # Transaction size distribution buckets (profile currency-aware)
        bucket_defs = self.profile.tx_size_buckets()
        b_cnt = [0] * len(bucket_defs)
        b_tot = [0.0] * len(bucket_defs)
        for t in txns:
            if t.own_paid <= 0:
                continue
            v = t.own_paid
            for idx, (_lbl, lo, hi) in enumerate(bucket_defs):
                if lo <= v < hi or (idx == 0 and v <= hi):
                    b_cnt[idx] += 1
                    b_tot[idx] += v
                    break
        tx_buckets = [
            {"bucket": lbl, "count": b_cnt[i], "total": round(b_tot[i], 2)}
            for i, (lbl, _, _) in enumerate(bucket_defs)
        ]

        return {
            "cards": cards,
            "anomalies": anomalies,
            "recurring": recurring,
            "weekday_pattern": weekday_pattern,
            "pareto": pareto,
            "tx_buckets": tx_buckets,
        }

    def get_budget_buckets(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = True,
    ) -> dict[str, Any]:
        """Segregate all expense categories into Needs, Wants, Luxury, and Savings & Investments."""
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        bucket_totals: Counter[str] = Counter({"Needs": 0.0, "Wants": 0.0, "Luxury": 0.0, "Savings": 0.0})
        cat_bucket_amt: dict[tuple[str, str], float] = defaultdict(float)
        cat_bucket_cnt: Counter[tuple[str, str]] = Counter()
        total_income = 0.0

        for t in txns:
            total_income += t.earned
            v = t.spend
            if v == 0:
                continue
            b = t.pillar
            bucket_totals[b] += v
            cat_bucket_amt[(b, t.category)] += v
            cat_bucket_cnt[(b, t.category)] += 1

        for b in bucket_totals:
            bucket_totals[b] = max(0.0, bucket_totals[b])
        outflow_sum = sum(bucket_totals.values())
        total_outflow = outflow_sum or 1.0
        # Yearly evolution across all years (respecting account/transfer/loan toggles)
        all_txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        yr_bk: dict[int, Counter[str]] = defaultdict(Counter)
        for t in all_txns:
            yr_bk[t.year][t.pillar] += t.spend

        yearly_evolution = [
            {
                "year": yr,
                "Needs": round(max(0.0, yr_bk[yr]["Needs"]), 2),
                "Wants": round(max(0.0, yr_bk[yr]["Wants"]), 2),
                "Luxury": round(max(0.0, yr_bk[yr]["Luxury"]), 2),
                "Savings": round(max(0.0, yr_bk[yr]["Savings"]), 2),
            }
            for yr in self.years
        ]

        summary = [
            {
                "bucket": b,
                "amount": round(bucket_totals[b], 2),
                "pct_outflow": round(bucket_totals[b] / total_outflow * 100.0, 1),
                "pct_income": round((bucket_totals[b] / total_income * 100.0) if total_income > 0 else 0.0, 1),
            }
            for b in ("Needs", "Wants", "Luxury", "Savings")
        ]

        categories = [
            {
                "bucket": b,
                "category": cat,
                "amount": round(amt, 2),
                "pct_outflow": round(amt / total_outflow * 100.0, 1),
                "tx_count": cat_bucket_cnt[(b, cat)],
            }
            for (b, cat), amt in sorted(cat_bucket_amt.items(), key=lambda kv: kv[1], reverse=True)
        ]

        benchmark = [
            {"label": "Needs", "actual": summary[0]["pct_outflow"], "target": 50.0},
            {"label": "Wants", "actual": summary[1]["pct_outflow"], "target": 20.0},
            {"label": "Luxury", "actual": summary[2]["pct_outflow"], "target": 10.0},
            {"label": "Savings", "actual": summary[3]["pct_outflow"], "target": 20.0},
        ]

        return {
            "total_income": round(total_income, 2),
            "total_outflow": round(outflow_sum, 2),
            "summary": summary,
            "benchmark": benchmark,
            "yearly": yearly_evolution,
            "categories": categories,
        }

    def get_d3_gallery_data(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = True,
    ) -> dict[str, Any]:
        """Prepare data for D3 Gallery charts: Streamgraph, Radial, Slopegraph, Boxplot, Calendar, Chord, Dumbbell."""
        txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        scoped_txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        # 1) Streamgraph: Top 8 expense categories by year
        cat_totals: Counter[str] = Counter()
        yr_cat: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        ym_exp: dict[str, float] = defaultdict(float)
        ym_inc: dict[str, float] = defaultdict(float)
        for t in txns:
            v = t.spend
            if v:
                cat_totals[t.category] += v
                yr_cat[t.year][t.category] += v
                ym_exp[t.ym] += v
            ym_inc[t.ym] += t.earned

        top8 = [c for c, _ in cat_totals.most_common(8)]
        stream_rows = []
        for yr in self.years:
            row: dict[str, Any] = {"year": yr}
            for c in top8:
                row[c] = round(max(0.0, yr_cat[yr].get(c, 0.0)), 2)
            stream_rows.append(row)

        def qtl(s: list[float], q: float) -> float:
            pos = (len(s) - 1) * q
            lo = int(math.floor(pos))
            hi = min(len(s) - 1, lo + 1)
            return s[lo] * (1.0 - (pos - lo)) + s[hi] * (pos - lo)

        # 2) Radial Seasonality: Jan..Dec average income & expense + Min/Q25/Median/Q75/Max bands
        all_yms = sorted(set(ym_exp.keys()) | set(ym_inc.keys()))
        complete = self.complete_months(all_yms)
        radial_yms = complete or all_yms
        mo_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        mo_e: dict[int, list[tuple[int, float]]] = defaultdict(list)
        mo_i: dict[int, list[float]] = defaultdict(list)
        for ym in radial_yms:
            yr_num, m = (int(x) for x in ym.split("-"))
            mo_e[m].append((yr_num, ym_exp.get(ym, 0.0)))
            mo_i[m].append(ym_inc.get(ym, 0.0))
        radial = []
        for m in range(1, 13):
            pairs = mo_e[m]
            vals = sorted(v for _, v in pairs)
            peak_yr = max(pairs, key=lambda x: x[1])[0] if pairs else None
            radial.append({
                "month": m,
                "label": mo_names[m],
                "years": len(vals),
                "avg_expense": round(sum(vals) / len(vals), 2) if vals else 0.0,
                "avg_income": round(sum(mo_i[m]) / len(mo_i[m]), 2) if mo_i[m] else 0.0,
                "min_expense": round(vals[0], 2) if vals else 0.0,
                "q25_expense": round(qtl(vals, 0.25), 2) if vals else 0.0,
                "median_expense": round(qtl(vals, 0.50), 2) if vals else 0.0,
                "q75_expense": round(qtl(vals, 0.75), 2) if vals else 0.0,
                "max_expense": round(vals[-1], 2) if vals else 0.0,
                "peak_year": peak_yr,
            })

        # 3) Slopegraph: up to 4 consecutive 12M windows (36-48M Ago -> 24-36M Ago -> Prior 12M -> Recent 12M)
        slope_windows: list[tuple[str, set[str]]] = []
        if len(complete) > 36:
            slope_windows.append(("36–48M Ago", set(complete[-48:-36])))
        if len(complete) > 24:
            slope_windows.append(("24–36M Ago", set(complete[-36:-24])))
        slope_windows.append(("Prior 12M", set(complete[-24:-12])))
        slope_windows.append(("Recent 12M", set(complete[-12:])))
        slope_counts: list[Counter[str]] = [Counter() for _ in slope_windows]
        for t in txns:
            for w_idx, (_, ym_set) in enumerate(slope_windows):
                if t.ym in ym_set:
                    slope_counts[w_idx][t.category] += t.spend
                    break
        combined_slope: Counter[str] = Counter()
        for cnt in slope_counts:
            combined_slope += cnt
        top_slope_cats = [c for c, _ in combined_slope.most_common(10)]
        c_p12, c_r12 = slope_counts[-2], slope_counts[-1]
        slopegraph_periods = [lbl for lbl, _ in slope_windows]
        slopegraph = [
            {
                "category": c,
                "prior": round(c_p12.get(c, 0.0), 2),
                "recent": round(c_r12.get(c, 0.0), 2),
                "delta": round(c_r12.get(c, 0.0) - c_p12.get(c, 0.0), 2),
                "periods": [round(cnt.get(c, 0.0), 2) for cnt in slope_counts],
            }
            for c in top_slope_cats
        ]

        # 4) Yearly Monthly-Spend Boxplot (Min, Q25, Median, Q75, Max per year)
        yr_months: dict[int, list[float]] = defaultdict(list)
        for ym, val in ym_exp.items():
            yr_months[int(ym.split("-")[0])].append(val)

        boxplots = []
        for yr in self.years:
            vals = sorted(yr_months.get(yr, []))
            if not vals:
                continue
            boxplots.append({
                "year": yr,
                "min": round(vals[0], 2),
                "q25": round(qtl(vals, 0.25), 2),
                "median": round(qtl(vals, 0.50), 2),
                "q75": round(qtl(vals, 0.75), 2),
                "max": round(vals[-1], 2),
                "months": len(vals),
            })

        # 5) GitHub-style 365-day Daily Expense Calendar for selected (or latest) year
        cal_year = year if year is not None else (self.years[-1] if self.years else 2026)
        cal_map: dict[str, dict[str, Any]] = {}
        for t in txns:
            if t.year == cal_year and t.amount < 0:
                rec = cal_map.get(t.date_str)
                if rec is None:
                    rec = {"date": t.date_str, "expense": 0.0, "count": 0}
                    cal_map[t.date_str] = rec
                rec["expense"] += t.own_paid
                rec["count"] += 1
        calendar_days = [
            {"date": r["date"], "expense": round(r["expense"], 2), "count": r["count"]}
            for r in sorted(cal_map.values(), key=lambda x: x["date"])
        ]

        # 6) Dumbbell: Avg Active Month vs Peak Single-Month per top 12 categories.
        # A typical month and a peak need several months, so a short selection uses the 24 months up to its end.
        dumbbell_months = sorted({t.ym for t in scoped_txns})
        if 0 < len(dumbbell_months) < 6:
            dumbbell_months = [ym for ym in sorted({t.ym for t in txns}) if ym <= dumbbell_months[-1]][-24:]
        in_dumbbell = set(dumbbell_months)
        scoped_cat_totals: Counter[str] = Counter()
        cat_ym_map: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for t in txns:
            if t.amount < 0 and t.ym in in_dumbbell:
                scoped_cat_totals[t.category] += t.own_paid
                cat_ym_map[t.category][t.ym] += t.own_paid
        dumbbell = []
        for cat, _tot in scoped_cat_totals.most_common(12):
            mvals = list(cat_ym_map[cat].values())
            if mvals:
                dumbbell.append({
                    "category": cat,
                    "avg_month": round(sum(mvals) / len(mvals), 2),
                    "peak_month": round(max(mvals), 2),
                    "months": len(mvals),
                })

        # 7) Account Transfer Chord Matrix (match same-day + same-amount Transfer pairs)
        tf_by_key: dict[tuple[str, float], list[Transaction]] = defaultdict(list)
        acc_tf_vol: Counter[str] = Counter()
        for t in self.transactions:
            if t.kind == "transfer":
                tf_by_key[(t.date_str, round(abs(t.amount), 2))].append(t)
                acc_tf_vol[t.account] += abs(t.amount)
        top_acc = [a for a, _ in acc_tf_vol.most_common(8)]
        acc_idx = {a: i for i, a in enumerate(top_acc)}
        n_acc = len(top_acc)
        matrix = [[0.0] * n_acc for _ in range(n_acc)]
        for pair in tf_by_key.values():
            outs = [t for t in pair if t.amount < 0 and t.account in acc_idx]
            ins = [t for t in pair if t.amount > 0 and t.account in acc_idx]
            for o, i_tx in zip(outs, ins):
                if o.account != i_tx.account:
                    matrix[acc_idx[o.account]][acc_idx[i_tx.account]] += round(abs(o.amount), 2)
        matrix = [[round(v, 2) for v in row] for row in matrix]

        return {
            "stream_keys": top8,
            "streamgraph": stream_rows,
            "radial": radial,
            "slopegraph": slopegraph,
            "slopegraph_periods": slopegraph_periods,
            "boxplots": boxplots,
            "calendar_year": cal_year,
            "calendar_days": calendar_days,
            "dumbbell": dumbbell,
            "dumbbell_months": len(dumbbell_months),
            "chord": {"accounts": top_acc, "matrix": matrix},
        }

    def get_daily_expenses(
        self,
        year: int | None = None,
        month: int | None = None,
        account: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = True,
    ) -> dict[str, Any]:
        """Return highest-expense dates, daily timeline, and day-of-month (1-31) pattern."""
        txns = self._filter_txns(
            year=year,
            month=month,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        wd_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        by_date: dict[str, dict[str, Any]] = {}
        dom_totals: dict[int, float] = defaultdict(float)
        dom_counts: dict[int, int] = defaultdict(int)
        dom_dates: dict[int, set[str]] = defaultdict(set)

        for t in txns:
            if t.amount >= 0:
                continue
            val = t.own_paid
            rec = by_date.get(t.date_str)
            if rec is None:
                rec = {
                    "date": t.date_str,
                    "day": t.date.day,
                    "weekday": wd_names[t.weekday],
                    "expense": 0.0,
                    "count": 0,
                    "top_tx": (0.0, "", ""),
                }
                by_date[t.date_str] = rec
            rec["expense"] += val
            rec["count"] += 1
            if val > rec["top_tx"][0]:
                rec["top_tx"] = (val, t.category, t.description)

            d_num = t.date.day
            dom_totals[d_num] += val
            dom_counts[d_num] += 1
            dom_dates[d_num].add(t.date_str)

        all_dates = [
            {
                "date": r["date"],
                "day": r["day"],
                "weekday": r["weekday"],
                "expense": round(r["expense"], 2),
                "count": r["count"],
                "top_category": r["top_tx"][1],
                "top_description": r["top_tx"][2],
                "top_amount": round(r["top_tx"][0], 2),
            }
            for r in by_date.values()
        ]
        top_dates = sorted(all_dates, key=lambda r: r["expense"], reverse=True)[:25]
        chronological = sorted(all_dates, key=lambda r: r["date"])

        day_of_month = [
            {
                "day": d,
                "total": round(dom_totals[d], 2),
                "avg_per_active_day": round(dom_totals[d] / len(dom_dates[d]), 2)
                if dom_dates[d]
                else 0.0,
                "tx_count": dom_counts[d],
                "active_days": len(dom_dates[d]),
            }
            for d in range(1, 32)
        ]

        return {
            "is_single_month": year is not None and month is not None,
            "top_dates": top_dates,
            "daily_series": chronological if (year is not None and month is not None) else top_dates[:20],
            "day_of_month": day_of_month,
        }

    def get_transactions(
        self,
        year: int | None = None,
        month: int | None = None,
        ym: str | None = None,
        date_str: str | None = None,
        account: str | None = None,
        category: str | None = None,
        description: str | None = None,
        payee: str | None = None,
        note: str | None = None,
        kind: str | None = None,
        flow: str | None = None,
        search: str | None = None,
        member: str | None = None,
        counterparty: str | None = None,
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        txns = self._filter_txns(
            year=year,
            month=month,
            ym=ym,
            date_str=date_str,
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        q = (search or "").strip().lower()
        mem_patterns = None
        if member:
            from app.family_insights import _compile_member_patterns, classify_family_member
            mem_patterns = _compile_member_patterns(self.profile.family_members)
        filtered, left_out = [], 0
        for t in reversed(txns):
            if member and mem_patterns is not None:
                matched_mem, _ = classify_family_member(t, mem_patterns)
                if matched_mem != member:
                    continue
            if category and t.category != category:
                continue
            if description and t.description != description:
                continue
            if payee and t.payee != payee:
                continue
            if counterparty and t.counterparty != counterparty:
                continue
            if note is not None and note != "":
                t_note = t.note if t.note else "(No Note)"
                if t_note != note:
                    continue
            if kind and t.kind != kind:
                continue
            if flow == "expense" and not t.is_spending:
                continue
            if flow == "income" and t.earned == 0:
                continue
            if q and not (
                q in t.category.lower()
                or q in t.payee.lower()
                or q in t.description.lower()
                or q in t.account.lower()
                or q in t.note.lower()
            ):
                continue
            if t.left_out and (member or kind == "loan"):  # These lists explain a debt figure, so they must add up to it.
                left_out += 1
                continue
            filtered.append(t)

        total = len(filtered)
        page = filtered[offset : offset + limit]
        return {
            "total": total,
            "left_out": left_out,
            "sum": round(sum(t.amount for t in filtered), 2),
            "cost": round(sum(t.spend for t in filtered), 2),
            "returned": round(sum(t.returned for t in filtered), 2),
            "financed": round(sum(t.financed for t in filtered if t.amount < 0), 2),
            "items": [
                {
                    "date": t.date_str,
                    "account": t.account,
                    "category": t.category,
                    "payee": t.payee,
                    "description": t.description,
                    "amount": round(t.amount, 2),
                    "returned": t.returned,
                    "financed": t.financed,
                    "note": t.note,
                    "kind": t.kind,
                }
                for t in page
            ],
        }

