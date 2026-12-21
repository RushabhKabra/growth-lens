"""Shared configuration: paths, the fictional company, and business assumptions.

Every name in this file is FICTIONAL. Nothing here describes a real company,
brand, retailer or data provider.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("GL_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"            # the 4 source files, as a vendor would send them
UPLOAD_DIR = DATA_DIR / "uploads"     # files added through the Data hub
MAPPING_DIR = DATA_DIR / "mappings"   # saved column mappings (JSON)
RUNS_DIR = DATA_DIR / "runs"
SAMPLE_DIR = DATA_DIR / "samples"     # demo files to try in the Data hub
INBOX_DIR = DATA_DIR / "inbox"        # drop new vendor files here, then run `make weekly`          # methods notes, one per pipeline run
REPORT_DIR = ROOT / "reports"
EXPORT_DIR = ROOT / "exports"
SQL_DIR = ROOT / "sql"
DB_PATH = Path(os.getenv("GL_DB_PATH", DATA_DIR / "growth_lens.duckdb"))

SYNTHETIC_LABEL = "Synthetic demo data. Not real NielsenIQ, Numerator or retailer data."

COMPANY = "Maple Hearth Bakeries"          # fictional "our company"
OUR_MANUFACTURER = "Maple Hearth Bakeries"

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

# Our brands, and our items that trade shoppers between them (a promo on one pulls from the
# others). sql/00_macros.sql has the same groups as sibling_group(); keep the two in step.
OUR_BRANDS = ("Maple Hearth", "Hearthstone")
SIBLING_GROUP = {"Hamburger Buns": "buns", "Hot Dog Buns": "buns",
                 "White Loaf": "loaves", "Whole Wheat Loaf": "loaves", "Multigrain Loaf": "loaves",
                 "Bagels": "breakfast", "English Muffins": "breakfast"}

# Model settings chosen by `make tune` (growthlens/tune.py) on held-out weeks, when that has run.
# The values above and below are the defaults it starts from.
SEASONAL = {"fourier_k": 3, "warm_normal_c": 12.0}
ASSUMPTIONS["baseline_trend"] = False
TUNED_PATH = ROOT / "config" / "tuned.json"
# The baseline error every series shares (share of units, + = baseline too high), from make tune's
# held-out weeks. band = |mean| + 1.96 x its standard error; it widens portfolio ROI ranges.
BASELINE_BIAS = {"mean": 0.0, "se": 0.0, "weeks": 0, "band": 0.0}
if TUNED_PATH.exists():
    import json as _json
    _tj = _json.loads(TUNED_PATH.read_text())
    BASELINE_BIAS.update(_tj.get("baseline_bias", {}))
    _t = _tj["chosen"]
    for _k in ("baseline_window_weeks", "post_promo_weeks", "baseline_trend"):
        ASSUMPTIONS[_k] = _t[_k]
    SEASONAL.update({k: _t[k] for k in SEASONAL})

# When each feed is due: the period it covers (days) and how many days after the period ends
# the file normally arrives. Assumptions about vendor schedules, used by the freshness panel.
FEED_SCHEDULE = {
    "syndicated": {"label": "NielsenIQ-style market data", "period_days": 7, "lag_days": 10},
    "pos": {"label": "Retailer POS", "period_days": 7, "lag_days": 3},
    "shipments": {"label": "Internal shipments", "period_days": 7, "lag_days": 2},
    "panel": {"label": "Numerator-style household panel", "period_days": 28, "lag_days": 21},
}


def rel(path) -> str:
    """Path relative to the repo when it is inside it (data dirs can live elsewhere, e.g. in tests)."""
    path = Path(path)
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
