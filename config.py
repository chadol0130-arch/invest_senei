"""Central configuration for the minervini_senei trading-journal app.

All paths, cache TTLs, moving-average windows, trend-template parameters and
feature flags live here so the rest of the codebase imports a single source of
truth (`import config`).
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # python-dotenv is optional at import time (e.g. minimal test envs)
    from dotenv import load_dotenv
except Exception:  # pragma: no cover - fallback when dependency missing
    def load_dotenv(*_args, **_kwargs):  # type: ignore
        return False

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# --- storage paths -----------------------------------------------------------
DATA_DIR = Path(os.getenv("MINERVINI_DATA_DIR", str(BASE_DIR / "data")))
SAMPLES_DIR = DATA_DIR / "samples"
DB_PATH = Path(os.getenv("MINERVINI_DB_PATH", str(DATA_DIR / "journal.db")))

# --- price/fundamentals caching ---------------------------------------------
# How much daily history to keep cached (~38 months covers 24-month charts plus
# the 12-month monthly-MA warm-up and the 200-day daily-MA warm-up).
PRICE_LOOKBACK_DAYS = 1150
FUNDAMENTALS_TTL_DAYS = int(os.getenv("FUNDAMENTALS_TTL_DAYS", "7"))

# --- moving averages ---------------------------------------------------------
# Daily MAs follow Minervini's classic 50/150/200; weekly/monthly approximate them.
DAILY_MA_WINDOWS = (50, 150, 200)
WEEKLY_MA_WINDOWS = (10, 30, 40)  # ~50/150/200 trading days
MONTHLY_MA_WINDOWS = (3, 6, 12)

# --- chart lookback ----------------------------------------------------------
DEFAULT_LOOKBACK_MONTHS = 12
MIN_LOOKBACK_MONTHS = 6
MAX_LOOKBACK_MONTHS = 24

# --- Minervini trend template ------------------------------------------------
TT_PCT_ABOVE_52W_LOW = 30.0     # price must be >= 52w low * 1.30
TT_PCT_WITHIN_52W_HIGH = 25.0   # price must be within 25% of 52w high (>= high*0.75)
TT_RS_THRESHOLD = 70.0          # relative-strength percentile threshold (approx)
TT_MA200_TREND_DAYS = 22        # 200-day MA must be rising over ~1 month

# --- decisions ---------------------------------------------------------------
DECISIONS = ("undecided", "selected", "passed", "watch")

# --- DART / fundamentals -----------------------------------------------------
OPENDART_API_KEY = os.getenv("OPENDART_API_KEY", "").strip()
HAS_DART_KEY = bool(OPENDART_API_KEY)

# --- Toss Securities Open API (읽기 전용 계좌 동기화) -------------------------
# Keys are read at call time (not cached) so saving them from the in-app
# settings UI takes effect without restarting the process. See core/brokers/toss.py.
TOSS_BASE_URL = os.getenv("TOSS_BASE_URL", "https://openapi.tossinvest.com").rstrip("/")


def toss_credentials() -> tuple[str, str]:
    """Live ``(app_key, app_secret)`` from the environment/.env."""
    return os.getenv("TOSS_APP_KEY", "").strip(), os.getenv("TOSS_APP_SECRET", "").strip()


def has_toss_keys() -> bool:
    key, secret = toss_credentials()
    return bool(key and secret)


def trading_accounts() -> tuple[float, float]:
    """Live (KRW account size, USD account size) for position-sizing analysis.
    0 means 'not provided'. Read at call time so in-app edits take effect."""
    def _f(name: str) -> float:
        try:
            return float(os.getenv(name, "0") or 0)
        except ValueError:
            return 0.0
    return _f("TRADING_ACCOUNT_KRW"), _f("TRADING_ACCOUNT_USD")

# --- optional LLM lesson summary (future hook) -------------------------------
ENABLE_LLM_SUMMARY = os.getenv("ENABLE_LLM_SUMMARY", "false").lower() == "true"

# --- AI agent analysis (persona reports on selected names) -------------------
# Provider resolution: "auto" prefers the Anthropic API when a key is set and
# otherwise falls back to the local `claude` CLI (Claude Code subscription).
AGENT_PROVIDER = os.getenv("AGENT_PROVIDER", "auto").lower()  # auto | api | cli
AGENT_MODEL = os.getenv("AGENT_MODEL", "claude-sonnet-5")
AGENT_TIMEOUT_SECONDS = int(os.getenv("AGENT_TIMEOUT_SECONDS", "180"))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
