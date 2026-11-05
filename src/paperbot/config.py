"""Settings: API keys come from .env (never committed); strategy and risk limits live here."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

LOG_DIR = ROOT / "logs"
JOURNAL_DIR = ROOT / "journal"

# Start of the head-to-head; the scoreboard measures SPY buy-and-hold from this date.
START_DATE = "2026-11-05"  # $5k account PA30N8TY6 started trading this evening


@dataclass(frozen=True)
class AccountCfg:
    name: str
    key: str
    secret: str
    number: str


def account(name: str) -> AccountCfg:
    p = name.upper()
    try:
        return AccountCfg(name.lower(), os.environ[f"{p}_API_KEY"], os.environ[f"{p}_API_SECRET"],
                          os.environ.get(f"{p}_ACCOUNT", ""))
    except KeyError as e:
        raise SystemExit(f"missing {e.args[0]} in .env (or env vars)") from None


ACCOUNTS = ("bot", "claude")

# Hard guardrails, enforced for both accounts on every order.
RISK = dict(
    max_trade_risk_pct=0.03,     # max loss of any single options position, % of equity
    max_options_risk_pct=0.25,   # total max loss across all option positions, % of equity
    allow_naked_short=False,     # short options only as part of a defined-risk spread
    allow_short_stock=False,
    allow_margin=False,          # stock buys must be covered by cash
)
