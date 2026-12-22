"""Centralized path & runtime configuration loaded from config.json with environment overrides."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.json"


def _resolve(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_DIR / p).resolve()


@dataclass(frozen=True, slots=True)
class AppConfig:
    config_path: Path
    data_dir: Path
    profile_path: Path
    imported_ledger_path: Path
    budgetpulse_export_path: Path
    budgetpulse_balances_path: Path


def load_config(config_path: Path | None = None) -> AppConfig:
    load_dotenv(PROJECT_DIR / ".env")
    cfg_file = config_path or _resolve(os.getenv("BUDGET_CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))
    paths_cfg: dict[str, str] = {}
    if cfg_file.exists():
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("paths"), dict):
                paths_cfg = {str(k): str(v) for k, v in raw["paths"].items()}
        except (OSError, json.JSONDecodeError):
            pass

    data_dir = _resolve(os.getenv("BUDGET_DATA_DIR") or paths_cfg.get("data_dir", "data"))
    profile_path = _resolve(os.getenv("BUDGET_PROFILE_PATH") or paths_cfg.get("profile_file", str(data_dir / "profile.json")))
    imported_path = _resolve(os.getenv("BUDGET_IMPORTED_CSV_PATH") or paths_cfg.get("imported_ledger_file", str(data_dir / "imported_ledger.csv")))
    bp_export = _resolve(os.getenv("BUDGET_EXPORT_CSV_PATH") or paths_cfg.get("budgetpulse_export_file", str(data_dir / "budgetpulse_full_export.csv")))
    bp_balances = _resolve(os.getenv("BUDGET_BALANCES_CSV_PATH") or paths_cfg.get("budgetpulse_balances_file", str(data_dir / "account_initial_balances.csv")))

    return AppConfig(
        config_path=cfg_file,
        data_dir=data_dir,
        profile_path=profile_path,
        imported_ledger_path=imported_path,
        budgetpulse_export_path=bp_export,
        budgetpulse_balances_path=bp_balances,
    )


settings = load_config()
