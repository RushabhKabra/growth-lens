"""Data hub: read a CSV/Excel file, guess what kind of source it is, and map its
columns onto the canonical model (product, geography, retailer, week, measures).

Mappings are saved as JSON keyed by the file's header "signature", so the next
file with the same layout maps itself with no clicks.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import config

# canonical field -> synonyms seen in real-world vendor files (lower-case, normalized)
SCHEMAS: dict[str, dict[str, list[str]]] = {
    "syndicated": {
        "market": ["market", "geography", "geo", "mkt", "market description"],
        "upc": ["upc", "upc code", "item upc", "barcode", "gtin"],
        "description": ["product description", "product", "item description", "desc"],
        "brand": ["brand", "brand name", "brand low"],
        "manufacturer": ["manufacturer", "mfr", "vendor", "parent company"],
        "week_ending": ["period ending", "week ending", "period", "time", "wk end"],
        "dollars": ["dollar sales", "$", "sales $", "$ sales", "value sales", "dollars"],
        "units": ["unit sales", "units", "volume units", "qty"],
        "avg_price": ["avg unit price", "average price", "price per unit", "avg price"],
        "acv": ["%acv dist", "acv", "% acv", "acv weighted distribution", "pct acv"],
        "promo_flag": ["any promo flag", "promo flag", "on promo", "any promo"],
        "base_price": ["base unit price", "base price", "regular price"],
    },
    "pos": {
        "banner": ["banner", "retailer", "chain", "account"],
        "store": ["store nbr", "store", "store number", "store id", "site", "site #"],
        "province": ["province", "prov", "state", "region"],
        "upc": ["item upc", "upc", "barcode", "gtin"],
        "week_ending": ["wk end dt", "week end date", "week ending", "week end date", "fiscal week"],
        "units": ["pos qty", "units", "qty", "sales units", "scan units"],
        "dollars": ["pos amt", "sales $", "dollars", "amount", "scan dollars"],
    },
    "shipments": {
        "customer": ["customer", "ship to", "sold to", "account"],
        "sku": ["sku", "item", "material", "product code", "item number"],
        "week_ending": ["fiscal week ending", "week ending", "ship week", "week"],
        "cases": ["cases shipped", "cases", "qty cases", "shipped cases"],
        "net_dollars": ["net sales $", "net sales", "net $", "invoice $", "revenue"],
    },
    "panel": {
        "brand": ["brand"],
        "region": ["geography", "region", "market"],
        "period": ["period", "time period"],
        "period_end": ["period end date", "period ending", "end date"],
        "penetration_pct": ["household penetration %", "penetration", "hh penetration", "% buyers"],
        "buy_rate": ["buy rate $", "buy rate", "spend per buyer"],
        "trips_per_buyer": ["trips per buyer", "purchase occasions per buyer", "trips"],
        "spend_per_trip": ["spend per trip $", "spend per trip", "$ per trip"],
        "buyers_000": ["projected buyers (000)", "buyers", "projected buyers"],
    },
    "switching": {
        "region": ["geography", "region"],
        "comparison": ["comparison", "period"],
        "from_brand": ["from brand", "from"],
        "to_brand": ["to brand", "to"],
        "share_pct": ["share of lost volume %", "share %", "switching %"],
    },
}
REQUIRED = {
    "syndicated": ["market", "upc", "week_ending", "dollars", "units"],
    "pos": ["banner", "store", "upc", "week_ending", "units"],
    "shipments": ["customer", "sku", "week_ending", "cases"],
    "panel": ["brand", "region", "period", "penetration_pct", "buy_rate"],
    "switching": ["from_brand", "to_brand", "share_pct"],
}
TEXT_FIELDS = {"upc", "sku", "store", "market", "banner", "customer", "brand", "description",
               "manufacturer", "province", "region", "period", "comparison", "from_brand",
               "to_brand", "promo_flag"}
DATE_FIELDS = {"week_ending", "period_end"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%$ ]", " ", str(s).lower().replace("_", " ")).strip().replace("  ", " ")


def read_any(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path, dtype=str)
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])


def signature(columns) -> str:
    return hashlib.sha1("|".join(sorted(norm(c) for c in columns)).encode()).hexdigest()[:12]


def score_column(col: str, synonyms: list[str]) -> float:
    c = re.sub(r"\s+", " ", norm(col))
    if c in synonyms:
        return 1.0
    return max(difflib.SequenceMatcher(None, c, s).ratio() for s in synonyms)


def propose(columns: list[str], source_type: str) -> dict:
    """Greedy best-match of file columns to canonical fields, with a confidence score."""
    schema = SCHEMAS[source_type]
    pairs = sorted(((score_column(col, syn), field, col)
                    for field, syn in schema.items() for col in columns), reverse=True)
    mapping, used_cols = {}, set()
    for score, field, col in pairs:
        if field in mapping or col in used_cols or score < 0.6:
            continue
        mapping[field] = {"column": col, "confidence": round(score, 2)}
        used_cols.add(col)
    missing = [f for f in REQUIRED[source_type] if f not in mapping]
    conf = sum(m["confidence"] for m in mapping.values()) / max(len(schema), 1)
    return {"source_type": source_type, "mapping": mapping, "missing_required": missing,
            "unmapped_columns": [c for c in columns if c not in used_cols],
            "score": round(conf - 0.5 * len(missing), 3)}


def detect(columns: list[str]) -> dict:
    """Try every source type; the best-scoring proposal wins."""
    return max((propose(columns, t) for t in SCHEMAS), key=lambda p: p["score"])


def mapping_path(source_type: str, sig: str) -> Path:
    return config.MAPPING_DIR / f"{source_type}__{sig}.json"


def load_saved(columns: list[str]) -> dict | None:
    sig = signature(columns)
    for p in config.MAPPING_DIR.glob(f"*__{sig}.json"):
        return json.loads(p.read_text())
    return None


def save_mapping(columns: list[str], proposal: dict) -> Path:
    config.MAPPING_DIR.mkdir(parents=True, exist_ok=True)
    sig = signature(columns)
    body = {**proposal, "signature": sig, "columns": list(columns),
            "saved_at": datetime.now().isoformat(timespec="seconds")}
    path = mapping_path(proposal["source_type"], sig)
    path.write_text(json.dumps(body, indent=2))
    return path


def parse_date(s: pd.Series) -> pd.Series:
    """Handles 'W/E 12/21/24', '2024-12-21', '12/21/2024' and Excel datetimes."""
    cleaned = s.astype(str).str.replace(r"(?i)^w/?e\s*", "", regex=True).str.strip()
    cleaned = cleaned.str.replace(r"\s00:00:00$", "", regex=True)
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for fmt in ("%Y-%m-%d", "%m/%d/%y", "%m/%d/%Y", "%d-%b-%Y"):
        miss = out.isna()
        if not miss.any():
            break
        out[miss] = pd.to_datetime(cleaned[miss], format=fmt, errors="coerce")
    return out.dt.date


def apply_mapping(df: pd.DataFrame, proposal: dict) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for field, m in proposal["mapping"].items():
        col = df[m["column"]]
        if field in DATE_FIELDS:
            out[field] = parse_date(col)
        elif field in TEXT_FIELDS:
            out[field] = col.astype("string").str.strip()
        else:
            out[field] = pd.to_numeric(col.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
    return out


def map_file(path: Path, source_type: str | None = None, save: bool = True) -> tuple[pd.DataFrame, dict]:
    df = read_any(path)
    cols = list(df.columns)
    proposal = load_saved(cols)
    reused = proposal is not None
    if proposal is None:
        proposal = propose(cols, source_type) if source_type else detect(cols)
        if save and not proposal["missing_required"]:
            save_mapping(cols, proposal)
    proposal = {**proposal, "reused_saved_mapping": reused, "file": path.name, "rows": len(df)}
    return apply_mapping(df, proposal), proposal
