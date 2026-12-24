"""Shared configuration: paths, the fictional demo company, and business assumptions.

Every name in this file is FICTIONAL. Nothing here describes a real company,
brand, retailer or data provider. A real company's data lives in a folder of its own
with a company.json in it (growthlens/company.py); point GL_DATA_DIR at that folder.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("GL_DATA_DIR", ROOT / "data")).expanduser().absolute()
COMPANY_PATH = DATA_DIR / "company.json"
PROFILE = json.loads(COMPANY_PATH.read_text()) if COMPANY_PATH.exists() else {}
IS_DEMO = not COMPANY_PATH.exists()   # no company.json: the made-up demo company
if not IS_DEMO and not str(PROFILE.get("name") or "").strip():
    raise ValueError(f'{COMPANY_PATH} needs a "name"')
RAW_DIR = DATA_DIR / "raw"            # the 4 source files, as a vendor would send them
UPLOAD_DIR = DATA_DIR / "uploads"     # files added through the Data hub
MAPPING_DIR = DATA_DIR / "mappings"   # saved column mappings (JSON)
RUNS_DIR = DATA_DIR / "runs"
SAMPLE_DIR = DATA_DIR / "samples"     # demo files to try in the Data hub
INBOX_DIR = DATA_DIR / "inbox"        # drop new vendor files here, then run `make weekly`
OUT_ROOT = ROOT if IS_DEMO else DATA_DIR    # a real company's reports stay with its data, outside the code
REPORT_DIR = OUT_ROOT / "reports"
EXPORT_DIR = OUT_ROOT / "exports"
SQL_DIR = ROOT / "sql"
DB_PATH = Path(os.getenv("GL_DB_PATH", DATA_DIR / "growth_lens.duckdb")).expanduser()

# The made-up demo on a public address (docs/FREE_HOSTING.md): sign-in is required, and no files can be loaded.
PUBLIC_DEMO = os.getenv("GL_PUBLIC_DEMO", "0").strip().lower() in ("1", "true", "yes", "on")
if PUBLIC_DEMO:
    os.environ.setdefault("MPLCONFIGDIR", str(DATA_DIR / "matplotlib"))     # keep the font list the build made

SYNTHETIC_LABEL = "Synthetic demo data. Not real NielsenIQ, Numerator or retailer data."

OUR_MANUFACTURER = "Maple Hearth Bakeries"   # the demo's fictional "our company"

SEED = 20261219
N_WEEKS = 104
LAST_WEEK = "2026-12-12"                    # Saturday week-ending date

# Business assumptions used by promo ROI and the opportunity finder.
# They are assumptions, not facts, and every report prints them.
ASSUMPTIONS = {
    "gross_margin_pct": 0.38,          # our gross margin on net revenue at list price
    "retailer_margin_pct": 0.30,       # retailer margin: shelf price -> our net price
    "promo_fixed_fee": 250.0,          # flat fee per promo event per market (C$); about $1,000 per banner event
    "trade_funded_pct": 0.5,           # share of the shelf discount we fund (rest: retailer)
    "baseline_window_weeks": 8,        # non-promo weeks used for the rolling baseline
    "post_promo_weeks": 2,             # weeks after a promo counted as the dip, kept out of baseline
    "pos_vs_shipment_tolerance": 0.15, # flag weekly POS/shipment gaps above 15 %
    "syndicated_vs_pos_tolerance": 0.10,
    "feed_level_tolerance": 0.10,      # a feed's usual POS/shipment ratio vs the other feeds'
    "recon_window_weeks": 13,          # each week is judged against the previous 13 weeks
    "acv_target_percentile": 0.75,     # opportunity finder: distribution target
    "listing_fee_per_item_market": 2000.0,  # one-time fee to list one item in one banner-region (C$)
}

# The demo's brands, and its items that trade shoppers between them (a promo on one pulls from the
# others). Used to generate the demo; the app reads both through growthlens/company.py.
OUR_BRANDS = ("Maple Hearth", "Hearthstone")
SIBLING_GROUP = {"Hamburger Buns": "buns", "Hot Dog Buns": "buns",
                 "White Loaf": "loaves", "Whole Wheat Loaf": "loaves", "Multigrain Loaf": "loaves",
                 "Bagels": "breakfast", "English Muffins": "breakfast"}

# Model settings chosen by `make tune` (growthlens/tune.py) on held-out weeks, when that has run.
# The values above and below are the defaults it starts from.
SEASONAL = {"fourier_k": 3, "warm_normal_c": 12.0}
ASSUMPTIONS["baseline_trend"] = False
# A data folder can carry its own copy of these two, so real item codes and results
# never have to go into config/, which is published with the code.
# config/tuned.json was measured on the demo, so another company starts from the defaults above.
TUNED_PATH = (DATA_DIR / "tuned.json" if (DATA_DIR / "tuned.json").exists() or not IS_DEMO
              else ROOT / "config" / "tuned.json")


def _own_or_config(name: str) -> Path:
    own = DATA_DIR / name
    return own if own.exists() else ROOT / "config" / name


def alias_path() -> Path:
    return _own_or_config("sku_aliases.csv")


def rules_path() -> Path:
    return _own_or_config("alert_rules.json")


# The baseline error every series shares (share of units, + = baseline too high), from make tune's
# held-out weeks. band = |mean| + 1.96 x its standard error; it widens portfolio ROI ranges.
BASELINE_BIAS = {"mean": 0.0, "se": 0.0, "weeks": 0, "band": 0.0}
if TUNED_PATH.exists():
    _tj = json.loads(TUNED_PATH.read_text())
    BASELINE_BIAS.update(_tj.get("baseline_bias", {}))
    _t = _tj["chosen"]
    for _k in ("baseline_window_weeks", "post_promo_weeks", "baseline_trend"):
        ASSUMPTIONS[_k] = _t[_k]
    SEASONAL.update({k: _t[k] for k in SEASONAL})
# a real company's own margins, fees and funding share ("assumptions" in company.json) win over both
_own = PROFILE.get("assumptions") or {}
if _wrong := [k for k, v in _own.items() if k not in ASSUMPTIONS or isinstance(v, str)]:
    raise ValueError(f"{COMPANY_PATH}: under assumptions, {', '.join(_wrong)} isn't a setting with a number. "
                     f"The settings are {', '.join(ASSUMPTIONS)}")
ASSUMPTIONS.update(_own)

# When each feed is due: the period it covers (days) and how many days after the period ends
# the file normally arrives. Assumptions about vendor schedules, used by the freshness panel.
FEED_SCHEDULE = {
    "syndicated": {"label": "NielsenIQ-style market data", "period_days": 7, "lag_days": 10},
    "pos": {"label": "Retailer POS", "period_days": 7, "lag_days": 3},
    "shipments": {"label": "Internal shipments", "period_days": 7, "lag_days": 2},
    "panel": {"label": "Numerator-style household panel", "period_days": 28, "lag_days": 21},
}


def rel(path) -> str:
    """Path relative to the repo, or to a real company's data folder, when it is inside it
    (data dirs can live elsewhere, e.g. in tests)."""
    path = Path(path)
    for base in (OUT_ROOT, ROOT):
        if path.is_relative_to(base):
            return str(path.relative_to(base))
    return str(path)
