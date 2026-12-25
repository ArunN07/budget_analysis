"""Regression tests. Everything runs on synthetic data in a temporary directory.

The BUDGET_* overrides must be set before any app module is imported, so real files in data/ are never read or written.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

if "app.config" in sys.modules:
    raise RuntimeError("Import tests before any app module; otherwise the tests would write to the real data folder.")

TMP_DATA = Path(tempfile.mkdtemp(prefix="budget_tests_"))
atexit.register(shutil.rmtree, TMP_DATA, ignore_errors=True)

os.environ.update({
    "BUDGET_DATA_DIR": str(TMP_DATA),
    "BUDGET_PROFILE_PATH": str(TMP_DATA / "profile.json"),
    "BUDGET_IMPORTED_CSV_PATH": str(TMP_DATA / "imported_ledger.csv"),
    "BUDGET_EXPORT_CSV_PATH": str(TMP_DATA / "budgetpulse_full_export.csv"),
    "BUDGET_BALANCES_CSV_PATH": str(TMP_DATA / "account_initial_balances.csv"),
    "BUDGETPULSE_EMAIL": "test@example.com",
    "BUDGETPULSE_PASSWORD": "not-a-real-password",
    "BUDGET_PASSWORD_HASH": "",  # Empty wins over a value in .env.
    "BUDGET_PUBLIC_HOST": "",
})
