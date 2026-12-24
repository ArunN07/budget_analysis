"""Export all BudgetPulse transactions across all accounts into a single CSV.

BudgetPulse's `/tools/export_submit` endpoint returns HTTP 500 when exporting
"All Accounts" at once for large histories. This script logs in, reads every
account from `/accounts`, downloads each account that needs refreshing as two
requests (`expense` + `income`), and merges everything into one full CSV file.

Safety rules: downloads are staged and validated before they replace the cache,
an account is replaced only when both files are good, and the balances snapshot
(which marks accounts as up to date) is written last.
"""

from __future__ import annotations

import argparse
import csv
import html
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from shutil import which

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from app.config import settings
from app.files import replace_file

BASE_URL = os.getenv("BUDGETPULSE_BASE_URL", "https://www.budgetpulse.com").rstrip("/")
LOGIN_URL = f"{BASE_URL}/users/login"
ACCOUNTS_URL = f"{BASE_URL}/accounts"
EXPORT_URL = f"{BASE_URL}/tools/export_submit"

PROJECT_DIR = Path(__file__).resolve().parent
ACCOUNTS_DIR = settings.data_dir / "accounts"
FULL_EXPORT_PATH = settings.budgetpulse_export_path
INITIAL_BALANCES_PATH = settings.budgetpulse_balances_path

TXN_TYPES = ("expense", "income")
# Edits that keep the balance unchanged (e.g. a new category) are invisible in /accounts, so accounts with
# recent activity are always refreshed and every other cache entry expires.
RECENT_ACTIVITY_DAYS = 35
CACHE_MAX_AGE_DAYS = 7


def _parse_amount(text: str) -> float:
    cleaned = re.sub(r"[^0-9.\-]", "", text or "")
    return float(cleaned) if cleaned else 0.0


def parse_initial_balances_from_accounts_html(accounts_html: str) -> list[dict]:
    """Parse each account's opening/initial balance and current balance from /accounts."""
    soup = BeautifulSoup(accounts_html, "html.parser")
    div = soup.find("div", id="manage_accounts")
    if div is None:
        raise RuntimeError(
            "Could not find #manage_accounts table on /accounts. Login may have failed."
        )

    records: list[dict] = []
    for tr in div.find_all("tr"):
        name_el = tr.find("span", id=re.compile(r"^Account-name-\d+$"))
        if not name_el:
            continue
        acc_id = name_el["id"].split("-")[-1]
        name = html.unescape(name_el.get_text(strip=True))
        type_el = tr.find("span", id=f"Account-account_type_id-{acc_id}")
        acc_type = html.unescape(type_el.get_text(strip=True)) if type_el else "Savings Accounts"
        date_el = tr.find("span", id=f"Account-opening_date-{acc_id}")
        opening_date = date_el.get_text(strip=True) if date_el else ""
        start_el = tr.find("span", id=f"Account-starting_balance-{acc_id}")
        raw_start = _parse_amount(start_el.get_text(strip=True) if start_el else "0")

        tds = tr.find_all("td")
        raw_cur = _parse_amount(tds[5].get_text(strip=True) if len(tds) > 5 else "0")

        # BudgetPulse displays Credit Card balances as positive debt owed
        is_credit = "credit" in acc_type.lower()
        # (a negative value is an overpaid card, i.e. money owed to you).
        signed_start = -raw_start if is_credit and raw_start != 0 else raw_start
        signed_cur = -raw_cur if is_credit and raw_cur != 0 else raw_cur

        records.append(
            {
                "Account ID": acc_id,
                "Account Name": name,
                "Account Type": acc_type,
                "Opening Date": opening_date,
                "Initial Balance": f"{raw_start:.2f}",
                "Signed Initial Balance": f"{signed_start:.2f}",
                "BudgetPulse Current Balance": f"{raw_cur:.2f}",
                "Signed Current Balance": f"{signed_cur:.2f}",
            }
        )
    return records


def save_initial_balances_csv(records: list[dict], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "Account ID",
        "Account Name",
        "Account Type",
        "Opening Date",
        "Initial Balance",
        "Signed Initial Balance",
        "BudgetPulse Current Balance",
        "Signed Current Balance",
    ]
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    replace_file(tmp_path, output_path)
    return output_path


def _sanitize_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def _load_previous_balances(balances_path: Path) -> dict[str, str]:
    """Return {account_id: '<initial>|<current>'} from the last saved balances CSV."""
    prev: dict[str, str] = {}
    if not balances_path.exists():
        return prev
    with balances_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            acc_id = (row.get("Account ID") or "").strip()
            if acc_id:
                prev[acc_id] = (
                    f"{row.get('Initial Balance', '0.00').strip()}|"
                    f"{row.get('BudgetPulse Current Balance', '0.00').strip()}"
                )
    return prev


def _cached_account_csvs(accounts_dir: Path, acc_id: str) -> list[Path]:
    """Return the cached [expense, income] pair, or [] when either file is missing or invalid."""
    pair: list[Path] = []
    for txn_type in TXN_TYPES:
        found = sorted(accounts_dir.glob(f"{acc_id}_*_{txn_type}.csv"))
        if len(found) != 1 or _csv_problem(found[0].read_bytes()):
            return []
        pair.append(found[0])
    return pair


def _csv_problem(content: bytes) -> str | None:
    """Explain why an export response is not a transaction CSV (e.g. a login page sent with HTTP 200)."""
    text = content.decode("utf-8", errors="replace").lstrip("\ufeff").lstrip()
    if not text:
        return "empty response"
    if text.startswith("<"):
        return "received a web page instead of a CSV (the session may have expired)"
    header = [c.strip() for c in next(csv.reader(text.splitlines()[:1]), [])]
    missing = [c for c in ("Date", "Account Name", "Category", "Amount") if c not in header]
    return f"missing column(s): {', '.join(missing)}" if missing else None


def _needs_refresh(cached: list[Path], balance_changed: bool, now: datetime) -> str | None:
    """Return the reason an account must be downloaded again, or None when its cache can be trusted."""
    if not cached:
        return "no complete cache"
    if balance_changed:
        return "balance changed"
    if now - datetime.fromtimestamp(min(p.stat().st_mtime for p in cached)) > timedelta(days=CACHE_MAX_AGE_DAYS):
        return f"cache older than {CACHE_MAX_AGE_DAYS} days"
    cutoff = now - timedelta(days=RECENT_ACTIVITY_DAYS)
    for path in cached:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = csv.reader(fh)
            next(rows, None)
            if any(r and _parse_date_key(r[0]) >= cutoff for r in rows):
                return "recent activity"
    return None


class RequestsTransport:
    """Default transport (macOS, Linux, and Windows without an authenticating proxy)."""

    def __init__(self, email: str, password: str) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0"})
        self.session.get(LOGIN_URL, timeout=30).raise_for_status()
        self.session.post(
            LOGIN_URL,
            data={"_method": "POST", "data[User][email]": email, "data[User][password]": password},
            timeout=30,
        ).raise_for_status()

    def accounts_html(self) -> str:
        resp = self.session.get(ACCOUNTS_URL, timeout=30)
        resp.raise_for_status()
        return resp.text

    def download(self, acc_ids: list[str], staging_dir: Path) -> None:
        for acc_id in acc_ids:
            for txn_type in TXN_TYPES:
                resp = self.session.post(
                    EXPORT_URL,
                    data={"_method": "POST", "data[Tools][account]": acc_id, "data[Tools][transaction]": txn_type},
                    timeout=120,
                )
                resp.raise_for_status()
                (staging_dir / f"{acc_id}_{txn_type}.csv").write_bytes(resp.content)


class PowerShellTransport:
    """Windows corporate proxies that require NTLM/Kerberos SSPI. Only transfers bytes; all decisions stay in Python."""

    _SCRIPT = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$base = $env:BP_BASE_URL; $outDir = $env:BP_OUT_DIR
$proxyArgs = @{}
if ($env:BP_PROXY) { $proxyArgs['Proxy'] = $env:BP_PROXY; $proxyArgs['ProxyUseDefaultCredentials'] = $true }
$null = Invoke-WebRequest -Uri "$base/users/login" -UseBasicParsing @proxyArgs -SessionVariable sess
$null = Invoke-WebRequest -Uri "$base/users/login" -Method Post -Body @{ '_method'='POST'; 'data[User][email]'=$env:BP_EMAIL; 'data[User][password]'=$env:BP_PASSWORD } -UseBasicParsing @proxyArgs -WebSession $sess
if (-not $env:BP_ACCOUNT_IDS) {
    $null = Invoke-WebRequest -Uri "$base/accounts" -UseBasicParsing @proxyArgs -WebSession $sess -OutFile (Join-Path $outDir '_accounts_page.html')
    exit 0
}
foreach ($accId in $env:BP_ACCOUNT_IDS.Split(',')) {
    foreach ($txnType in @('expense', 'income')) {
        $null = Invoke-WebRequest -Uri "$base/tools/export_submit" -Method Post -Body @{ '_method'='POST'; 'data[Tools][account]'=$accId; 'data[Tools][transaction]'=$txnType } -UseBasicParsing @proxyArgs -WebSession $sess -TimeoutSec 120 -OutFile (Join-Path $outDir "${accId}_${txnType}.csv")
    }
}
"""

    def __init__(self, email: str, password: str, proxy_url: str) -> None:
        self.env = {"BP_BASE_URL": BASE_URL, "BP_EMAIL": email, "BP_PASSWORD": password, "BP_PROXY": proxy_url}

    def _run(self, out_dir: Path, acc_ids: list[str]) -> None:
        env = {**os.environ, **self.env, "BP_OUT_DIR": str(out_dir), "BP_ACCOUNT_IDS": ",".join(acc_ids)}
        shell = "pwsh" if which("pwsh") else "powershell"
        proc = subprocess.run(
            [shell, "-NoProfile", "-NonInteractive", "-Command", self._SCRIPT],
            env=env, capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"PowerShell export failed (exit {proc.returncode}): {proc.stderr.strip()}")

    def accounts_html(self) -> str:
        with tempfile.TemporaryDirectory(prefix="bp_accounts_") as tmp:
            self._run(Path(tmp), [])
            return (Path(tmp) / "_accounts_page.html").read_text(encoding="utf-8", errors="replace")

    def download(self, acc_ids: list[str], staging_dir: Path) -> None:
        self._run(staging_dir, acc_ids)


def _connect(email: str, password: str) -> tuple[RequestsTransport | PowerShellTransport, str]:
    """Log in and return (transport, /accounts HTML), falling back to Windows SSPI on proxy HTTP 407."""
    try:
        transport = RequestsTransport(email, password)
        return transport, transport.accounts_html()
    except requests.exceptions.ProxyError as exc:
        if sys.platform != "win32" or "407" not in str(exc):
            raise
        print("Corporate proxy requires Windows SSPI auth (HTTP 407)...")
        proxy_url = next((v for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy") if (v := os.getenv(k))), "")
        fallback = PowerShellTransport(email, password, proxy_url)
        return fallback, fallback.accounts_html()


def _sync_account_files(
    transport: RequestsTransport | PowerShellTransport,
    records: list[dict],
    accounts_dir: Path,
    prev_balances: dict[str, str],
    force_full: bool,
) -> list[tuple[str, str, list[Path], bool]]:
    """Refresh the per-account cache. The existing cache is untouched unless a whole account downloads cleanly."""
    now = datetime.now()
    stale: set[str] = set()
    for rec in records:
        acc_id = rec["Account ID"]
        cached = _cached_account_csvs(accounts_dir, acc_id)
        changed = prev_balances.get(acc_id) != f"{rec['Initial Balance']}|{rec['BudgetPulse Current Balance']}"
        reason = "full sync" if force_full else _needs_refresh(cached, changed, now)
        if reason:
            stale.add(acc_id)
        print(f"  [{'REFRESH' if reason else 'CACHED'}] {rec['Account Name']} ({acc_id}) — {reason or 'unchanged'}")

    # Staging lives beside the cache so the final replace_file() stays on one filesystem.
    with tempfile.TemporaryDirectory(prefix=".staging_", dir=accounts_dir) as tmp:
        staging = Path(tmp)
        if stale:
            transport.download([r["Account ID"] for r in records if r["Account ID"] in stale], staging)
        for rec in records:
            if rec["Account ID"] not in stale:
                continue
            for txn_type in TXN_TYPES:
                path = staging / f"{rec['Account ID']}_{txn_type}.csv"
                problem = _csv_problem(path.read_bytes()) if path.exists() else "no file was downloaded"
                if problem:
                    raise RuntimeError(f"{rec['Account Name']} ({txn_type}): {problem}. Existing data was kept.")

        results: list[tuple[str, str, list[Path], bool]] = []
        for rec in records:
            acc_id, name = rec["Account ID"], rec["Account Name"]
            if acc_id not in stale:
                results.append((acc_id, name, _cached_account_csvs(accounts_dir, acc_id), False))
                continue
            targets = [accounts_dir / f"{acc_id}_{_sanitize_filename(name)}_{t}.csv" for t in TXN_TYPES]
            for txn_type, target in zip(TXN_TYPES, targets):
                replace_file(staging / f"{acc_id}_{txn_type}.csv", target)
            for old in accounts_dir.glob(f"{acc_id}_*.csv"):
                if old not in targets:
                    old.unlink()
            results.append((acc_id, name, targets, True))
    return results


def _parse_date_key(date_str: str) -> datetime:
    for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return datetime.min


def merge_account_csvs(
    account_exports: list[tuple[str, str, list[Path]]], output_path: Path
) -> dict:
    clean_header: list[str] | None = None
    all_rows: list[list[str]] = []
    categories: Counter[str] = Counter()

    for _acc_id, _acc_name, csv_paths in account_exports:
        for path in csv_paths:
            with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.reader(fh))
            if not rows:
                continue
            header = [col.strip() for col in rows[0]]
            if clean_header is None:
                clean_header = header
            for row in rows[1:]:
                if not any(cell.strip() for cell in row):
                    continue
                all_rows.append(row)
                if len(row) > 2:
                    categories[row[2].strip() or "(Uncategorized)"] += 1

    if clean_header is None:
        raise RuntimeError("No CSV data was downloaded from BudgetPulse.")

    all_rows.sort(
        key=lambda r: _parse_date_key(r[0]) if r else datetime.min, reverse=True
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(clean_header)
        writer.writerows(all_rows)
    replace_file(tmp_path, output_path)

    valid_dates = [
        d
        for d in (_parse_date_key(r[0]) for r in all_rows if r and r[0].strip())
        if d != datetime.min
    ]
    return {
        "total_rows": len(all_rows),
        "accounts": len(account_exports),
        "unique_categories": len(categories),
        "top_categories": categories.most_common(10),
        "min_date": min(valid_dates).strftime("%Y-%m-%d") if valid_dates else None,
        "max_date": max(valid_dates).strftime("%Y-%m-%d") if valid_dates else None,
        "output_path": output_path,
    }


def run_smart_sync(
    output_path: Path = FULL_EXPORT_PATH,
    balances_path: Path = INITIAL_BALANCES_PATH,
    force_full: bool = False,
    progress: Callable[[str], None] = lambda text: None,
) -> dict:
    """Refresh changed, recently active, or expired accounts, then rebuild the merged ledger."""
    t0 = time.perf_counter()
    load_dotenv(PROJECT_DIR / ".env")
    email = os.getenv("BUDGETPULSE_EMAIL", "").strip()
    password = os.getenv("BUDGETPULSE_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError(
            "Set BUDGETPULSE_EMAIL and BUDGETPULSE_PASSWORD in .env or environment variables."
        )

    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    prev_balances = _load_previous_balances(balances_path)
    mode = "full" if force_full else "smart"
    print(f"Running {mode.upper()} sync from BudgetPulse...")

    progress("Signing in to BudgetPulse…")
    transport, accounts_html = _connect(email, password)
    balance_records = parse_initial_balances_from_accounts_html(accounts_html)
    if not balance_records:
        raise RuntimeError("BudgetPulse returned no accounts. Existing data was kept.")
    progress(f"Checking {len(balance_records)} accounts and downloading what changed…")
    raw_exports = _sync_account_files(transport, balance_records, ACCOUNTS_DIR, prev_balances, force_full)

    updated_count = sum(1 for _, _, _, upd in raw_exports if upd)
    skipped_count = len(raw_exports) - updated_count
    progress("Joining all accounts…")
    summary = merge_account_csvs([(aid, name, paths) for aid, name, paths, _ in raw_exports], output_path)
    # Written last: a matching balance is what marks an account as up to date on the next run.
    save_initial_balances_csv(balance_records, balances_path)

    summary.update(
        {
            "mode": mode,
            "balances_path": balances_path,
            "balances_count": len(balance_records),
            "updated_accounts": updated_count,
            "skipped_accounts": skipped_count,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smart/Full BudgetPulse exporter for transactions and initial balances."
    )
    parser.add_argument("-o", "--output", type=Path, default=FULL_EXPORT_PATH)
    parser.add_argument("-b", "--balances-output", type=Path, default=INITIAL_BALANCES_PATH)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Re-download every account instead of only changed, recently active, or expired ones.",
    )
    args = parser.parse_args()

    try:
        summary = run_smart_sync(
            output_path=args.output,
            balances_path=args.balances_output,
            force_full=args.full,
        )
    except (RuntimeError, requests.RequestException) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"\n=== {summary['mode'].title()} Sync Complete ({summary['elapsed_sec']}s) ===")
    print(f"Accounts updated   : {summary['updated_accounts']} | Cached: {summary['skipped_accounts']}")
    print(f"Initial balances   : {summary['balances_path']} ({summary['balances_count']} accounts)")
    print(f"Full CSV file      : {summary['output_path']} ({summary['total_rows']:,} txns)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
