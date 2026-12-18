"""Export all BudgetPulse transactions across all accounts into a single CSV.

BudgetPulse's `/tools/export_submit` endpoint returns HTTP 500 Internal Server
Error when exporting "All Accounts" at once for large histories. This script
logs in, discovers every individual account from `/tools`, exports each account
separately (falling back to separate `expense` + `income` exports if any single
account ever returns HTTP 500), and merges everything into one full CSV file.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from shutil import which

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

BASE_URL = "https://www.budgetpulse.com"
LOGIN_URL = f"{BASE_URL}/users/login"
ACCOUNTS_URL = f"{BASE_URL}/accounts"
TOOLS_URL = f"{BASE_URL}/tools"
EXPORT_URL = f"{BASE_URL}/tools/export_submit"

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
ACCOUNTS_DIR = DATA_DIR / "accounts"
FULL_EXPORT_PATH = DATA_DIR / "budgetpulse_full_export.csv"
INITIAL_BALANCES_PATH = DATA_DIR / "account_initial_balances.csv"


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
        signed_start = -abs(raw_start) if is_credit and raw_start != 0 else raw_start
        signed_cur = -abs(raw_cur) if is_credit and raw_cur != 0 else raw_cur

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
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    return output_path


def _sanitize_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def _parse_accounts_from_tools_html(tools_html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(tools_html, "html.parser")
    select = soup.find("select", {"name": "data[Tools][account]"})
    if select is None:
        raise RuntimeError(
            "Could not find account selector on /tools. Login may have failed."
        )
    accounts: list[tuple[str, str]] = []
    for option in select.find_all("option"):
        acc_id = (option.get("value") or "").strip()
        acc_name = html.unescape(option.get_text(strip=True))
        if acc_id and acc_id.lower() != "all":
            accounts.append((acc_id, acc_name))
    return accounts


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
    return sorted(accounts_dir.glob(f"{acc_id}_*.csv"))


def _download_via_requests(
    email: str,
    password: str,
    accounts_dir: Path,
    prev_balances: dict[str, str],
    force_full: bool = False,
) -> tuple[list[tuple[str, str, list[Path], bool]], str]:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})

    session.get(LOGIN_URL, timeout=30).raise_for_status()
    session.post(
        LOGIN_URL,
        data={
            "_method": "POST",
            "data[User][email]": email,
            "data[User][password]": password,
        },
        timeout=30,
    ).raise_for_status()

    r_accounts = session.get(ACCOUNTS_URL, timeout=30)
    r_accounts.raise_for_status()
    balance_records = parse_initial_balances_from_accounts_html(r_accounts.text)

    results: list[tuple[str, str, list[Path], bool]] = []
    for rec in balance_records:
        acc_id = rec["Account ID"]
        acc_name = rec["Account Name"]
        sig = f"{rec['Initial Balance']}|{rec['BudgetPulse Current Balance']}"
        cached = _cached_account_csvs(accounts_dir, acc_id)

        if not force_full and prev_balances.get(acc_id) == sig and cached:
            print(f"  [CACHED] {acc_name} ({acc_id}) — balance unchanged")
            results.append((acc_id, acc_name, cached, False))
            continue

        for old in cached:
            old.unlink()
        safe_name = _sanitize_filename(acc_name)
        csv_paths: list[Path] = []
        resp = session.post(
            EXPORT_URL,
            data={
                "_method": "POST",
                "data[Tools][account]": acc_id,
                "data[Tools][transaction]": "all",
            },
            timeout=120,
        )
        if resp.status_code == 200:
            out_path = accounts_dir / f"{acc_id}_{safe_name}.csv"
            out_path.write_bytes(resp.content)
            csv_paths.append(out_path)
            print(f"  [UPDATED] {acc_name} ({acc_id}) -> {len(resp.content):,} bytes")
        elif resp.status_code == 500:
            print(
                f"  [FALLBACK] {acc_name} ({acc_id}) returned 500 for 'all'; "
                "splitting into expense + income..."
            )
            for txn_type in ("expense", "income"):
                sub_resp = session.post(
                    EXPORT_URL,
                    data={
                        "_method": "POST",
                        "data[Tools][account]": acc_id,
                        "data[Tools][transaction]": txn_type,
                    },
                    timeout=120,
                )
                sub_resp.raise_for_status()
                out_path = accounts_dir / f"{acc_id}_{safe_name}_{txn_type}.csv"
                out_path.write_bytes(sub_resp.content)
                csv_paths.append(out_path)
                print(
                    f"    [UPDATED] {acc_name} ({txn_type}) -> {len(sub_resp.content):,} bytes"
                )
        else:
            resp.raise_for_status()

        results.append((acc_id, acc_name, csv_paths, True))
    return results, r_accounts.text


def _download_via_powershell_sspi(
    email: str,
    password: str,
    accounts_dir: Path,
    proxy_url: str,
    prev_balances: dict[str, str],
    force_full: bool = False,
) -> tuple[list[tuple[str, str, list[Path], bool]], str]:
    """Fallback downloader for Windows corporate proxies requiring NTLM/Kerberos SSPI."""
    ps_script = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$proxy = $env:BP_PROXY; $email = $env:BP_EMAIL; $password = $env:BP_PASSWORD
$outDir = $env:BP_OUT_DIR; $forceFull = ($env:BP_FORCE_FULL -eq '1')
$prevMap = @{}
if ($env:BP_PREV_BALANCES_JSON) {
    foreach ($p in ($env:BP_PREV_BALANCES_JSON | ConvertFrom-Json).PSObject.Properties) { $prevMap[$p.Name] = [string]$p.Value }
}
$proxyArgs = @{}
if ($proxy) { $proxyArgs['Proxy'] = $proxy; $proxyArgs['ProxyUseDefaultCredentials'] = $true }

$null = Invoke-WebRequest -Uri 'https://www.budgetpulse.com/users/login' -UseBasicParsing @proxyArgs -SessionVariable sess
$null = Invoke-WebRequest -Uri 'https://www.budgetpulse.com/users/login' -Method Post -Body @{ '_method'='POST'; 'data[User][email]'=$email; 'data[User][password]'=$password } -UseBasicParsing @proxyArgs -WebSession $sess

$accountsResp = Invoke-WebRequest -Uri 'https://www.budgetpulse.com/accounts' -UseBasicParsing @proxyArgs -WebSession $sess
$accountsResp.Content | Out-File -FilePath (Join-Path $outDir '_accounts_page.html') -Encoding utf8

$divMatch = [regex]::Match($accountsResp.Content, '<div[^>]*id="manage_accounts"[^>]*>(.*?)</table>', [System.Text.RegularExpressions.RegexOptions]::Singleline)
if (-not $divMatch.Success) { throw "Could not find #manage_accounts on /accounts." }

$trMatches = [regex]::Matches($divMatch.Groups[1].Value, '<tr[^>]*>(.*?)</tr>', [System.Text.RegularExpressions.RegexOptions]::Singleline)
$inv = [System.Globalization.CultureInfo]::InvariantCulture
$manifest = @()

foreach ($tr in $trMatches) {
    $rowHtml = $tr.Groups[1].Value
    $nm = [regex]::Match($rowHtml, '<span[^>]*id="Account-name-(\d+)"[^>]*>([^<]+)</span>')
    if (-not $nm.Success) { continue }
    $accId = $nm.Groups[1].Value.Trim()
    $accName = [System.Net.WebUtility]::HtmlDecode($nm.Groups[2].Value).Trim()

    $sm = [regex]::Match($rowHtml, '<span[^>]*id="Account-starting_balance-' + $accId + '"[^>]*>([^<]+)</span>')
    $rs = if ($sm.Success) { [regex]::Replace([System.Net.WebUtility]::HtmlDecode($sm.Groups[1].Value), '[^0-9.\-]', '') } else { '0' }
    if (-not $rs) { $rs = '0' }
    $startVal = [string]::Format($inv, '{0:F2}', [double]$rs)

    $tds = [regex]::Matches($rowHtml, '<td[^>]*>(.*?)</td>', [System.Text.RegularExpressions.RegexOptions]::Singleline)
    $rc = if ($tds.Count -gt 5) { [regex]::Replace([System.Net.WebUtility]::HtmlDecode([regex]::Replace($tds[5].Groups[1].Value, '<[^>]+>', '')), '[^0-9.\-]', '') } else { '0' }
    if (-not $rc) { $rc = '0' }
    $curVal = [string]::Format($inv, '{0:F2}', [double]$rc)
    $sig = "$startVal|$curVal"

    $cached = @(Get-ChildItem -LiteralPath $outDir -Filter "${accId}_*.csv" -ErrorAction SilentlyContinue | Sort-Object Name | ForEach-Object { $_.FullName })
    if ((-not $forceFull) -and ($prevMap[$accId] -eq $sig) -and ($cached.Count -gt 0)) {
        [Console]::Error.WriteLine("  [CACHED] $accName ($accId)")
        $manifest += [PSCustomObject]@{ id = $accId; name = $accName; files = $cached; updated = $false }
        continue
    }

    foreach ($cf in $cached) { Remove-Item -LiteralPath $cf -Force -ErrorAction SilentlyContinue }
    $safeName = ($accName -replace '[^A-Za-z0-9._-]+', '_').Trim('_')
    $files = @()
    try {
        $outFile = Join-Path $outDir "${accId}_${safeName}.csv"
        $null = Invoke-WebRequest -Uri 'https://www.budgetpulse.com/tools/export_submit' -Method Post -Body @{ '_method'='POST'; 'data[Tools][account]'=$accId; 'data[Tools][transaction]'='all' } -UseBasicParsing @proxyArgs -WebSession $sess -TimeoutSec 120 -OutFile $outFile
        [Console]::Error.WriteLine("  [UPDATED] $accName ($accId) -> $((Get-Item $outFile).Length) bytes")
        $files += $outFile
    } catch {
        foreach ($txnType in @('expense', 'income')) {
            $outFile = Join-Path $outDir "${accId}_${safeName}_${txnType}.csv"
            $null = Invoke-WebRequest -Uri 'https://www.budgetpulse.com/tools/export_submit' -Method Post -Body @{ '_method'='POST'; 'data[Tools][account]'=$accId; 'data[Tools][transaction]'=$txnType } -UseBasicParsing @proxyArgs -WebSession $sess -TimeoutSec 120 -OutFile $outFile
            [Console]::Error.WriteLine("    [UPDATED] $accName ($txnType) -> $((Get-Item $outFile).Length) bytes")
            $files += $outFile
        }
    }
    $manifest += [PSCustomObject]@{ id = $accId; name = $accName; files = $files; updated = $true }
}
$manifest | ConvertTo-Json -Depth 4
"""
    env = os.environ.copy()
    env.update({
        "BP_PROXY": proxy_url, "BP_EMAIL": email, "BP_PASSWORD": password,
        "BP_OUT_DIR": str(accounts_dir), "BP_FORCE_FULL": "1" if force_full else "0",
        "BP_PREV_BALANCES_JSON": json.dumps(prev_balances),
    })
    shell = "pwsh" if which("pwsh") else "powershell"
    proc = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", ps_script], env=env, capture_output=True, text=True, check=False)
    if proc.stderr:
        print(proc.stderr, end="")
    if proc.returncode != 0:
        raise RuntimeError(f"PowerShell export failed (exit {proc.returncode}): {proc.stderr}")

    raw = json.loads(proc.stdout)
    if isinstance(raw, dict):
        raw = [raw]
    accounts_html_path = accounts_dir / "_accounts_page.html"
    accounts_html = accounts_html_path.read_text(encoding="utf-8")
    accounts_html_path.unlink(missing_ok=True)
    return ([(item["id"], item["name"], [Path(p) for p in item["files"]], bool(item.get("updated", True))) for item in raw], accounts_html)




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
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(clean_header)
        writer.writerows(all_rows)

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
) -> dict:
    """Fetch /accounts first and only re-download accounts whose balance changed."""
    t0 = time.perf_counter()
    load_dotenv(PROJECT_DIR / ".env")
    email = os.getenv("BUDGETPULSE_EMAIL", "").strip()
    password = os.getenv("BUDGETPULSE_PASSWORD", "").strip()
    if not email or not password:
        raise RuntimeError(
            "Set BUDGETPULSE_EMAIL and BUDGETPULSE_PASSWORD in .env or environment variables."
        )

    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    prev_balances = {} if force_full else _load_previous_balances(balances_path)
    mode = "full" if force_full else "smart"
    print(f"Running {mode.upper()} sync from BudgetPulse...")

    try:
        raw_exports, accounts_html = _download_via_requests(
            email, password, ACCOUNTS_DIR, prev_balances, force_full=force_full
        )
    except requests.exceptions.ProxyError as exc:
        if sys.platform == "win32" and "407" in str(exc):
            proxy_url = (
                os.getenv("HTTPS_PROXY")
                or os.getenv("https_proxy")
                or os.getenv("HTTP_PROXY")
                or os.getenv("http_proxy")
                or ""
            )
            print("Corporate proxy requires Windows SSPI auth (HTTP 407)...")
            raw_exports, accounts_html = _download_via_powershell_sspi(
                email, password, ACCOUNTS_DIR, proxy_url, prev_balances, force_full=force_full
            )
        else:
            raise

    balance_records = parse_initial_balances_from_accounts_html(accounts_html)
    save_initial_balances_csv(balance_records, balances_path)

    updated_count = sum(1 for _, _, _, upd in raw_exports if upd)
    skipped_count = len(raw_exports) - updated_count
    merge_inputs = [(aid, aname, paths) for aid, aname, paths, _ in raw_exports]

    if updated_count > 0 or not output_path.exists():
        summary = merge_account_csvs(merge_inputs, output_path)
    else:
        with output_path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = list(csv.reader(fh))
        data_rows = rows[1:] if len(rows) > 1 else []
        summary = {
            "total_rows": len(data_rows),
            "accounts": len(raw_exports),
            "unique_categories": len({r[2].strip() for r in data_rows if len(r) > 2}),
            "min_date": None,
            "max_date": data_rows[0][0] if data_rows else None,
            "output_path": output_path,
        }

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


def run_full_sync(
    output_path: Path = FULL_EXPORT_PATH,
    balances_path: Path = INITIAL_BALANCES_PATH,
    keep_accounts: bool = True,
) -> dict:
    return run_smart_sync(
        output_path=output_path, balances_path=balances_path, force_full=True
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smart/Full BudgetPulse exporter for transactions and initial balances."
    )
    parser.add_argument("-o", "--output", type=Path, default=FULL_EXPORT_PATH)
    parser.add_argument("-b", "--balances-output", type=Path, default=INITIAL_BALANCES_PATH)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Force re-downloading all accounts instead of incremental smart sync.",
    )
    args = parser.parse_args()

    try:
        summary = run_smart_sync(
            output_path=args.output,
            balances_path=args.balances_output,
            force_full=args.full,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"\n=== {summary['mode'].title()} Sync Complete ({summary['elapsed_sec']}s) ===")
    print(f"Accounts updated   : {summary['updated_accounts']} | Cached: {summary['skipped_accounts']}")
    print(f"Initial balances   : {summary['balances_path']} ({summary['balances_count']} accounts)")
    print(f"Full CSV file      : {summary['output_path']} ({summary['total_rows']:,} txns)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
