"""Central configuration for the minervibi_senei trading-journal app.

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
DATA_DIR = Path(os.getenv("MINERVIBI_DATA_DIR", str(BASE_DIR / "data")))
SAMPLES_DIR = DATA_DIR / "samples"
DB_PATH = Path(os.getenv("MINERVIBI_DB_PATH", str(DATA_DIR / "journal.db")))

# --- price/fundamentals caching ---------------------------------------------
# How much daily history to keep cached (~14 months covers 12-month charts plus
# the 200-day moving average warm-up).
PRICE_LOOKBACK_DAYS = 430
FUNDAMENTALS_TTL_DAYS = int(os.getenv("FUNDAMENTALS_TTL_DAYS", "7"))

# --- moving averages ---------------------------------------------------------
# Daily MAs follow Minervini's classic 50/150/200; weekly approximates them.
DAILY_MA_WINDOWS = (50, 150, 200)
WEEKLY_MA_WINDOWS = (10, 30, 40)  # ~50/150/200 trading days

# --- chart lookback ----------------------------------------------------------
DEFAULT_LOOKBACK_MONTHS = 9
MIN_LOOKBACK_MONTHS = 6
MAX_LOOKBACK_MONTHS = 12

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

# --- optional LLM lesson summary (future hook) -------------------------------
ENABLE_LLM_SUMMARY = os.getenv("ENABLE_LLM_SUMMARY", "false").lower() == "true"
