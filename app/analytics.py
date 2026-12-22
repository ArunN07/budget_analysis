"""Pure budget analytics, balance reconciliation, forecasting, and insights engine."""

from __future__ import annotations

import csv
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.profile import IMPORTED_LEDGER_PATH, FinanceProfile

TRANSFER_CATEGORIES = {"transfer"}
LOAN_CATEGORIES = {"loan to", "loan from"}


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
    kind: str  # "transfer" | "loan" | "income" | "expense"


def _parse_date(date_str: str) -> datetime:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return datetime(1970, 1, 1)


def _classify(category: str, amount: float) -> str:
    cat_low = category.strip().lower()
    if cat_low in TRANSFER_CATEGORIES:
        return "transfer"
    if cat_low in LOAN_CATEGORIES:
        return "loan"
    return "income" if amount >= 0 else "expense"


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
        self.accounts = {}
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
                    self.accounts[info.name] = info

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
        # Synthesize account entries for any accounts not present in balances_csv (e.g. Generic CSV mode)
        acc_sums: dict[str, float] = defaultdict(float)
        acc_first: dict[str, str] = {}
        for t in txns:
            acc_sums[t.account] += t.amount
            acc_first.setdefault(t.account, t.date_str)
        for idx, acc_name in enumerate(sorted(acc_sums.keys()), start=1):
            if acc_name not in self.accounts:
                is_cc = "credit" in acc_name.lower() or "card" in acc_name.lower()
                net = round(acc_sums[acc_name], 2)
                self.accounts[acc_name] = AccountInfo(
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
        self.transactions = txns
        self.years = sorted({t.year for t in txns})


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
        return {
            "years": self.years,
            "months_by_year": months_by_year,
            "accounts": sorted(self.accounts.keys()),
            "total_transactions": len(self.transactions),
            "min_date": self.transactions[0].date_str if self.transactions else None,
            "max_date": self.transactions[-1].date_str if self.transactions else None,
            "currency": self.profile.currency_code,
            "currency_symbol": self.profile.currency_symbol,
            "locale": self.profile.locale,
            "compact_style": self.profile.compact_style,
            "active_source": self.profile.active_source,
            "profile_name": self.profile.profile_name,
            "has_imported_csv": IMPORTED_LEDGER_PATH.exists(),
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
            lambda: {"income": 0.0, "expense": 0.0, "count": 0}
        )
        total_income = 0.0
        total_expense = 0.0
        for t in txns:
            m = monthly[t.ym]
            m["count"] += 1
            if t.amount >= 0:
                m["income"] += t.amount
                total_income += t.amount
            else:
                m["expense"] += abs(t.amount)
                total_expense += abs(t.amount)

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
                    "expense_ma3": round(sum(exp_window) / len(exp_window), 2),
                    "net_worth": nw_map.get(ym, 0.0),
                    "count": int(monthly[ym]["count"]),
                }
            )

        net_savings = total_income - total_expense
        savings_rate = (net_savings / total_income * 100.0) if total_income > 0 else 0.0
        months_n = max(len(yms), 1)
        balances = self.get_account_balances()["totals"]

        # Yearly evolution (across all years for the selected account/transfer/loan toggles)
        all_yr_txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        yr_map: dict[int, dict[str, float]] = defaultdict(lambda: {"income": 0.0, "expense": 0.0})
        for t in all_yr_txns:
            if t.amount >= 0:
                yr_map[t.year]["income"] += t.amount
            else:
                yr_map[t.year]["expense"] += abs(t.amount)
        yearly = []
        for yr in sorted(yr_map.keys()):
            yi, ye = yr_map[yr]["income"], yr_map[yr]["expense"]
            ysr = ((yi - ye) / yi * 100.0) if yi > 0 else 0.0
            yearly.append({
                "year": yr,
                "income": round(yi, 2),
                "expense": round(ye, 2),
                "net": round(yi - ye, 2),
                "savings_rate": round(max(-100.0, min(100.0, ysr)), 1),
            })

        return {
            "kpis": {
                "total_income": round(total_income, 2),
                "total_expense": round(total_expense, 2),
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
        # tree[cat][desc][payee][note] = total_amount
        tree: dict[str, dict[str, dict[str, dict[str, float]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
        )
        cat_counts: Counter[str] = Counter()
        for t in txns:
            if flow == "expense" and t.amount >= 0:
                continue
            if flow == "income" and t.amount <= 0:
                continue
            val = abs(t.amount)
            note_label = t.note if t.note else "(No Note)"
            tree[t.category][t.description][t.payee][note_label] += val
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
            if flow == "expense" and t.amount >= 0:
                continue
            if flow == "income" and t.amount <= 0:
                continue
            if t.category in trend_by_yr:
                trend_by_yr[t.category][t.year] += abs(t.amount)
        trends = [
            {
                "category": nm,
                "series": [{"year": yr, "value": round(trend_by_yr[nm].get(yr, 0.0), 2)} for yr in self.years],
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
            if t.amount < 0:
                c["expense"] += abs(t.amount)
            else:
                c["income"] += t.amount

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
        exclude_transfers: bool = True,
        exclude_loans: bool = False,
    ) -> dict[str, Any]:
        """Build Sankey flows: Top Income Categories -> Cash Pool -> Top Expense Categories + Savings."""
        txns = self._filter_txns(
            year=year,
            month=month,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        inc_cats: Counter[str] = Counter()
        exp_cats: Counter[str] = Counter()
        for t in txns:
            if t.amount > 0:
                inc_cats[t.category] += t.amount
            elif t.amount < 0:
                exp_cats[t.category] += abs(t.amount)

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

        med_cnt = statistics.median([c["count"] for c in cf[-12:]])
        train = cf[:-1] if cf[-1]["count"] < med_cnt * 0.65 else cf

        yms = [c["ym"] for c in train]
        inc_fc = self._seasonal_forecast_series(yms, [c["income"] for c in train], horizon)
        exp_fc = self._seasonal_forecast_series(yms, [c["expense"] for c in train], horizon)

        inc_mult = 1.0 + income_delta_pct / 100.0
        exp_mult = 1.0 + expense_delta_pct / 100.0
        running_nw = overview["kpis"]["net_worth"]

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
            if t.amount >= 0:
                continue
            if t.ym in last12_yms:
                cat12[t.category] += abs(t.amount)
            if t.ym in last3_yms:
                cat3[t.category] += abs(t.amount)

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
        if not txns:
            return {"cards": cards, "anomalies": [], "recurring": [], "weekday_pattern": [], "pareto": []}

        cat_exp: Counter[str] = Counter()
        total_exp = 0.0
        for t in txns:
            if t.amount < 0:
                cat_exp[t.category] += abs(t.amount)
                total_exp += abs(t.amount)

        top5 = cat_exp.most_common(5)
        top5_share = (sum(v for _, v in top5) / total_exp * 100.0) if total_exp > 0 else 0.0
        if top5:
            cards.append(
                {
                    "title": "Top Expense Driver",
                    "severity": "info",
                    "metric": f"{top5[0][0]} (₹{top5[0][1]:,.0f})",
                    "detail": f"Your top 5 categories account for {top5_share:.1f}% of all spending.",
                }
            )

        by_year_exp: dict[int, float] = defaultdict(float)
        for t in self._filter_txns(
            exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
        ):
            if t.amount < 0:
                by_year_exp[t.year] += abs(t.amount)
        yrs = sorted(by_year_exp.keys())
        if len(yrs) >= 2:
            y_cur, y_prev = yrs[-1], yrs[-2]
            prev_e, cur_e = by_year_exp[y_prev], by_year_exp[y_cur]
            yoy = ((cur_e - prev_e) / prev_e * 100.0) if prev_e > 0 else 0.0
            cards.append(
                {
                    "title": f"YoY Spending ({y_prev} → {y_cur})",
                    "severity": "warn" if yoy > 12 else "good",
                    "metric": f"{yoy:+.1f}%",
                    "detail": f"Spent ₹{cur_e:,.0f} in {y_cur} vs ₹{prev_e:,.0f} in {y_prev}.",
                }
            )

        mo_totals: dict[int, list[float]] = defaultdict(list)
        ym_exp: dict[str, float] = defaultdict(float)
        for t in txns:
            if t.amount < 0:
                ym_exp[t.ym] += abs(t.amount)
        for ym, val in ym_exp.items():
            mo_totals[int(ym.split("-")[1])].append(val)
        month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        if len(mo_totals) >= 2:
            peak_mo = max(mo_totals.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
            low_mo = min(mo_totals.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
            cards.append({
                "title": "Seasonal Spend Pattern",
                "severity": "info",
                "metric": f"Peak: {month_names[peak_mo[0]]} (₹{sum(peak_mo[1])/len(peak_mo[1]):,.0f}/mo)",
                "detail": f"Lightest month on average is {month_names[low_mo[0]]} (₹{sum(low_mo[1])/len(low_mo[1]):,.0f}/mo).",
            })
        else:
            active_days = len({t.date_str for t in txns if t.amount < 0}) or 1
            cards.append({
                "title": "Daily Burn Rate (Selected Period)",
                "severity": "info",
                "metric": f"₹{total_exp / active_days:,.0f} / active day",
                "detail": f"Spent ₹{total_exp:,.0f} across {active_days} active spending days.",
            })

        loan_txns = self._filter_txns(year=year, month=month, account=account, exclude_transfers=True, exclude_loans=False)
        loan_to = sum(abs(t.amount) for t in loan_txns if t.category.lower() == "loan to")
        loan_from = sum(abs(t.amount) for t in loan_txns if t.category.lower() == "loan from")
        scope_tag = "All-Time" if (year is None and month is None) else "Selected Scope"
        if loan_to or loan_from:
            net_loan = loan_to - loan_from
            cards.append({
                "title": f"Loans Ledger ({scope_tag})",
                "severity": "warn" if abs(net_loan) > 50000 else "info",
                "metric": f"Net ₹{net_loan:,.0f}",
                "detail": f"Loan To: ₹{loan_to:,.0f} | Loan From: ₹{loan_from:,.0f}.",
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
                        key=lambda t: abs(t.amount),
                        reverse=True,
                    )[:3]
                    anomalies.append(
                        {
                            "ym": ym,
                            "expense": round(val, 2),
                            "z_score": round(z, 2),
                            "vs_avg_pct": round((val - mean_e) / mean_e * 100.0, 1),
                            "top_drivers": [
                                {"category": t.category, "payee": t.payee, "amount": round(abs(t.amount), 2)}
                                for t in top_tx
                            ],
                        }
                    )
            anomalies = anomalies[:8]
        else:
            day_exp: dict[str, float] = defaultdict(float)
            for t in txns:
                if t.amount < 0:
                    day_exp[t.date_str] += abs(t.amount)
            d_vals = list(day_exp.values())
            if d_vals:
                mean_d = statistics.mean(d_vals)
                std_d = statistics.pstdev(d_vals) or 1.0
                for ds, val in sorted(day_exp.items(), key=lambda x: x[1], reverse=True)[:6]:
                    top_tx = sorted([t for t in txns if t.date_str == ds and t.amount < 0], key=lambda t: abs(t.amount), reverse=True)[:2]
                    anomalies.append({
                        "ym": ds, "is_date": True, "expense": round(val, 2),
                        "z_score": round((val - mean_d) / std_d, 2),
                        "vs_avg_pct": round((val - mean_d) / max(mean_d, 1.0) * 100.0, 1),
                        "top_drivers": [{"category": t.category, "payee": t.payee, "amount": round(abs(t.amount), 2)} for t in top_tx],
                    })

        payee_months: dict[str, set[str]] = defaultdict(set)
        payee_amounts: dict[str, list[float]] = defaultdict(list)
        payee_cat: dict[str, Counter[str]] = defaultdict(Counter)
        for t in txns:
            if t.amount < 0 and t.payee != "(No Payee)":
                payee_months[t.payee].add(t.ym)
                payee_amounts[t.payee].append(abs(t.amount))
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
                wd_totals[t.weekday] += abs(t.amount)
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
            if t.amount >= 0:
                continue
            v = abs(t.amount)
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
        classify_bucket = self.profile.classify_pillar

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
            if t.amount > 0:
                total_income += t.amount
                continue
            v = abs(t.amount)
            b = classify_bucket(t.category)
            bucket_totals[b] += v
            cat_bucket_amt[(b, t.category)] += v
            cat_bucket_cnt[(b, t.category)] += 1

        total_outflow = sum(bucket_totals.values()) or 1.0
        # Yearly evolution across all years (respecting account/transfer/loan toggles)
        all_txns = self._filter_txns(
            account=account,
            exclude_transfers=exclude_transfers,
            exclude_loans=exclude_loans,
        )
        yr_bk: dict[int, Counter[str]] = defaultdict(Counter)
        for t in all_txns:
            if t.amount < 0:
                yr_bk[t.year][classify_bucket(t.category)] += abs(t.amount)

        yearly_evolution = [
            {
                "year": yr,
                "Needs": round(yr_bk[yr]["Needs"], 2),
                "Wants": round(yr_bk[yr]["Wants"], 2),
                "Luxury": round(yr_bk[yr]["Luxury"], 2),
                "Savings": round(yr_bk[yr]["Savings"], 2),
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
            "total_outflow": round(total_outflow, 2),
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
            if t.amount < 0:
                v = abs(t.amount)
                cat_totals[t.category] += v
                yr_cat[t.year][t.category] += v
                ym_exp[t.ym] += v
            else:
                ym_inc[t.ym] += t.amount

        top8 = [c for c, _ in cat_totals.most_common(8)]
        stream_rows = []
        for yr in self.years:
            row: dict[str, Any] = {"year": yr}
            for c in top8:
                row[c] = round(yr_cat[yr].get(c, 0.0), 2)
            stream_rows.append(row)

        # 2) Radial Seasonality: Jan..Dec average monthly income & expense
        mo_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        mo_e: dict[int, list[float]] = defaultdict(list)
        mo_i: dict[int, list[float]] = defaultdict(list)
        for ym in sorted(set(ym_exp.keys()) | set(ym_inc.keys())):
            m = int(ym.split("-")[1])
            mo_e[m].append(ym_exp.get(ym, 0.0))
            mo_i[m].append(ym_inc.get(ym, 0.0))
        radial = [
            {
                "month": m,
                "label": mo_names[m],
                "avg_expense": round(sum(mo_e[m]) / len(mo_e[m]), 2) if mo_e[m] else 0.0,
                "avg_income": round(sum(mo_i[m]) / len(mo_i[m]), 2) if mo_i[m] else 0.0,
            }
            for m in range(1, 13)
        ]

        # 3) Slopegraph: Prior 12M vs Recent 12M for top 10 categories
        all_yms = sorted(set(ym_exp.keys()) | set(ym_inc.keys()))
        complete = all_yms[:-1] if len(all_yms) > 13 else all_yms
        r12_set = set(complete[-12:])
        p12_set = set(complete[-24:-12])
        c_r12: Counter[str] = Counter()
        c_p12: Counter[str] = Counter()
        for t in txns:
            if t.amount >= 0:
                continue
            if t.ym in r12_set:
                c_r12[t.category] += abs(t.amount)
            elif t.ym in p12_set:
                c_p12[t.category] += abs(t.amount)
        top_slope_cats = [c for c, _ in (c_r12 + c_p12).most_common(10)]
        slopegraph = [
            {
                "category": c,
                "prior": round(c_p12.get(c, 0.0), 2),
                "recent": round(c_r12.get(c, 0.0), 2),
                "delta": round(c_r12.get(c, 0.0) - c_p12.get(c, 0.0), 2),
            }
            for c in top_slope_cats
        ]

        # 4) Yearly Monthly-Spend Boxplot (Min, Q25, Median, Q75, Max per year)
        yr_months: dict[int, list[float]] = defaultdict(list)
        for ym, val in ym_exp.items():
            yr_months[int(ym.split("-")[0])].append(val)

        def qtl(s: list[float], q: float) -> float:
            pos = (len(s) - 1) * q
            lo = int(math.floor(pos))
            hi = min(len(s) - 1, lo + 1)
            return s[lo] * (1.0 - (pos - lo)) + s[hi] * (pos - lo)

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
            if t.year == cal_year and (month is None or t.month == month) and t.amount < 0:
                rec = cal_map.get(t.date_str)
                if rec is None:
                    rec = {"date": t.date_str, "expense": 0.0, "count": 0}
                    cal_map[t.date_str] = rec
                rec["expense"] += abs(t.amount)
                rec["count"] += 1
        calendar_days = [
            {"date": r["date"], "expense": round(r["expense"], 2), "count": r["count"]}
            for r in sorted(cal_map.values(), key=lambda x: x["date"])
        ]

        # 6) Dumbbell: Avg Active Month vs Peak Single-Month per top 12 categories (respecting Year/Month/Account)
        scoped_cat_totals: Counter[str] = Counter()
        cat_ym_map: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for t in scoped_txns:
            if t.amount < 0:
                scoped_cat_totals[t.category] += abs(t.amount)
                cat_ym_map[t.category][t.ym] += abs(t.amount)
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
            "boxplots": boxplots,
            "calendar_year": cal_year,
            "calendar_days": calendar_days,
            "dumbbell": dumbbell,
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
            val = abs(t.amount)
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
        filtered = []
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
            if note is not None and note != "":
                t_note = t.note if t.note else "(No Note)"
                if t_note != note:
                    continue
            if kind and t.kind != kind:
                continue
            if flow == "expense" and t.amount >= 0:
                continue
            if flow == "income" and t.amount <= 0:
                continue
            if q and not (
                q in t.category.lower()
                or q in t.payee.lower()
                or q in t.description.lower()
                or q in t.account.lower()
                or q in t.note.lower()
            ):
                continue
            filtered.append(t)

        total = len(filtered)
        page = filtered[offset : offset + limit]
        return {
            "total": total,
            "sum": round(sum(t.amount for t in filtered), 2),
            "items": [
                {
                    "date": t.date_str,
                    "account": t.account,
                    "category": t.category,
                    "payee": t.payee,
                    "description": t.description,
                    "amount": round(t.amount, 2),
                    "note": t.note,
                    "kind": t.kind,
                }
                for t in page
            ],
        }

