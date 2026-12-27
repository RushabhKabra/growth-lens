"""Load any sales or price file, whatever its layout, as a dataset of its own.

The rest of the app is one company's model: weekly market data, fixed regions, a product list. This is the other way
in. A file only needs a number worth measuring (units, sales or a price); everything else is optional, and
growthlens/anyview.py shows the analyses the columns allow. Datasets never touch that model or each other: each is a
folder in data/datasets/ holding tidy facts and what was decided about the columns.

    python -m growthlens.anydata look FILE                     what the columns seem to be; changes nothing
    python -m growthlens.anydata add FILE [FILE...] --name N   load it (--set price=VALUE corrects a guess)
    python -m growthlens.anydata list
"""
from __future__ import annotations

import argparse
import codecs
import csv
import difflib
import hashlib
import json
import re
import shutil
import unicodedata
import uuid
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

from . import config

SUFFIXES = (".csv", ".tsv", ".txt", ".xlsx", ".parquet")
SAMPLE = 20_000
MEASURES = ("units", "sales", "price")
DIMS = ("product", "brand", "category", "store", "region")
SURE = 0.75                                  # below this, the page asks the person to check the column

# role: (what it is called on the page, clear names, names that only hint at it)
ROLES = {
    "date": ("Date", ["date", "week ending", "week end", "week", "day", "dt", "month", "period", "invoice date", "order date",
                      "ordered on", "sale date", "transaction date", "ref date", "week start", "timestamp", "time"],
             ["period end", "year month", "yearmonth", "year week", "quarter", "year", "created at", "nowtime"]),
    "part": ("Month or week number, when the date is only a year", ["month", "week", "month no", "week no", "month number", "week number", "wk"], []),
    "product": ("Product or its code", ["product", "product id", "upc", "sku", "item", "item id", "item no", "item number", "gtin", "ean",
                                        "barcode", "stock code", "article", "material", "product code"], ["id", "code", "plu", "asin"]),
    "product_name": ("Product name", ["product name", "product description", "item name", "item description", "description", "title"],
                     ["name", "desc", "im desc", "long description"]),
    "brand": ("Brand or supplier", ["brand", "brand name"], ["manufacturer", "supplier", "vendor name", "maker", "vendor", "brand owner"]),
    "category": ("Category", ["category", "category name", "department", "dept", "subcategory", "segment", "product line", "product group",
                              "product category", "product type"], ["class", "family", "cat", "type", "group", "first category"]),
    "store": ("Store or retailer", ["store", "store id", "store no", "store number", "shop", "outlet", "branch", "retailer", "banner",
                                    "location"], ["chain", "customer", "account", "warehouse", "channel", "vendor", "site"]),
    "store_name": ("Store name", ["store name", "shop name", "outlet name", "retailer name"], ["location name", "customer name", "branch name"]),
    "region": ("Region", ["region", "province", "state", "country", "geography", "geo", "market", "territory", "county", "county name"],
               ["city", "area", "district", "zone"]),
    "units": ("Units sold", ["unit", "units sold", "unit sales", "quantity", "qty", "sales units", "volume", "sales volume", "sales bottles",
                             "items sold", "pieces", "quantity sold", "sales qty", "quantity ordered"],
              ["cases", "count", "sold", "servings", "sales liters", "kg", "litres", "demand", "orders"]),
    "sales": ("Sales value", ["sales", "revenue", "sales dollars", "dollar sales", "dollars", "sales value", "net sales", "gross sales",
                              "turnover", "sales $", "total sales", "sales amount", "total amount", "total price", "line total", "amount"],
              ["value", "total", "sale amount", "net", "gross"]),
    "price": ("Price", ["price", "unit price", "current price", "sell price", "selling price", "retail price", "avg price", "average price",
                        "shelf price", "price each"], ["sale price", "net price", "state bottle retail"]),
    "old_price": ("Price before a sale", ["old price", "regular price", "list price", "original price", "base price", "was price", "normal price"],
                  ["msrp", "rrp"]),
    "discount": ("Discount", ["discount", "discount %", "discount pct", "discount percent", "markdown"], ["discount rate", "pct off"]),
    "size": ("Pack size, such as 675 g", ["size", "pack size", "package size", "net weight", "product size", "item size", "weight"], []),
    "promo": ("On promotion (yes or no)", ["promo", "promotion", "on promo", "on promotion", "promo flag", "on sale", "is promo"],
              ["feature", "display", "promo type", "special"]),
}
NUMERIC = ("units", "sales", "price", "old_price", "discount")
NEUTRAL = set("name id code no number num key desc description the of in sold to nbr".split())
CODEY = set("id code no number num key nbr fip".split())
NOT_IN = {                                   # words that make a column something else, however well the rest matches
    "units": "price cost stock inventory hand hour per value revenue dollar pct % share rank id code no flag available",
    "sales": "unit liter litre gallon bottle qty quantity case volume count rank pct % share id code no price per hour rep person flag date tax cost",
    "price": "cost per margin change index id code level range tier old regular list",
    "old_price": "cost per id code",
    "discount": "id code type name",
}
SEPARATE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
TOTALS = (r"(grand |sub[- ]?)?totals?|(all|total) (products?|items?|stores?|outlets?|brands?|regions?|markets?|categor(y|ies)|"
          r"retailers?|channels?|provinces?|states?|countries)")
CURRENCY = {"$": r"\$|\bdollars?\b|\busd\b|\bcad\b", "£": r"£|\bgbp\b|\bpounds? sterling\b", "€": r"€|\beur(os?)?\b", "₹": r"₹|\binr\b",
            "¥": r"¥|\bcny\b|\bjpy\b|\brmb\b"}

ISO = ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y%m%d", "%Y-%m", "%Y/%m", "%Y%m", "%Y"]
WORDS = ["%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%b %Y", "%B %Y", "%b-%Y", "%b-%y", "%d%b%Y", "%d-%B-%Y"]
_TIMES = ["", " %H:%M", " %H:%M:%S", " %I:%M %p", " %I:%M:%S %p"]
MONTH_FIRST = [f"%m{s}%d{s}{y}{t}" for s in "/-." for y in ("%Y", "%y") for t in _TIMES]
DAY_FIRST = [f"%d{s}%m{s}{y}{t}" for s in "/-." for y in ("%Y", "%y") for t in _TIMES]
STEP_COLUMN = re.compile(r"^(d|day|w|wk|week|m|month|p|period)[ _-]?(\d{1,4})$", re.I)


class CantRead(ValueError):
    """The file can't be used as it is. The message says why, in words for the person who chose it."""


def root() -> Path:
    return config.DATA_DIR / "datasets"


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def lit(text) -> str:
    return "'" + str(text).replace("'", "''") + "'"


# ---------------------------------------------------------------- reading the file

def _header_row(rows: list[list[str]]) -> int:
    """Reports often start with a title and a few notes. The header is the first row about as wide as the widest."""
    wide = max((sum(1 for c in r if str(c).strip()) for r in rows), default=0)
    if not wide:
        raise CantRead("The file is empty")
    return next(i for i, r in enumerate(rows) if sum(1 for c in r if str(c).strip()) >= 0.8 * wide)


def _unique(names: list[str]) -> list[str]:
    out, seen = [], set()
    for i, n in enumerate(names):
        n = re.sub(r"\s+", " ", str(n).replace("\ufeff", "")).strip().strip('"') or f"column {i + 1}"
        base, k = n, 2
        while n.lower() in seen:
            n, k = f"{base} ({k})", k + 1
        seen.add(n.lower())
        out.append(n)
    return out


def _excel_to_csv(path: Path) -> tuple[Path, int]:
    """Sheets with the same header are one table split over years or months; otherwise the fullest sheet is used.
    Sheets like that can overlap, so a dated row that an earlier sheet already has is left out, and counted."""
    tables: dict[tuple, list[pd.DataFrame]] = {}
    for df in pd.read_excel(path, sheet_name=None, header=None, dtype=str).values():
        df = df.dropna(how="all")
        if df.empty:
            continue
        head = _header_row(df.head(30).fillna("").astype(str).values.tolist())
        names = tuple(_unique(df.iloc[head].fillna("").tolist()))
        body = df.iloc[head + 1:]
        body.columns = list(names)
        tables.setdefault(names, []).append(body)
    if not tables:
        raise CantRead("The workbook has no filled-in sheet")
    out = path.with_name(path.stem + "-sheet.csv")
    names, sheets = max(tables.items(), key=lambda t: sum(map(len, t[1])))
    seen, again = set(), 0
    if len(sheets) > 1 and any(name_score(n, "date") for n in names):
        for i, sheet in enumerate(sheets):
            keys = pd.util.hash_pandas_object(sheet.fillna(""), index=False)
            repeat = keys.isin(seen)
            again += int(repeat.sum())
            sheets[i] = sheet[~repeat.to_numpy()]
            seen.update(keys)
    pd.concat(sheets, ignore_index=True).to_csv(out, index=False)
    return out, again


def _as_utf8(path: Path) -> Path:
    with path.open("rb") as fh:
        head = fh.read(4)
    enc = "utf-16" if head[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE) else None
    if not enc:
        check = codecs.getincrementaldecoder("utf-8")()
        try:
            with path.open("rb") as fh:
                while chunk := fh.read(1 << 22):
                    check.decode(chunk)
            return path
        except UnicodeDecodeError:
            enc = "cp1252"
    out = path.with_name(path.stem + "-utf8.csv")
    with path.open(encoding=enc, errors="replace", newline="") as src, out.open("w", encoding="utf-8", newline="") as dst:
        shutil.copyfileobj(src, dst, 1 << 22)
    return out


class Source:
    """One table, from one file or several with the same columns, as something DuckDB can select from."""

    def __init__(self, paths: list[Path]):
        self.paths, parts, first = [Path(p) for p in paths], [], None
        self.made: list[Path] = []                       # converted copies; tidy() removes them
        self.repeated = 0                                # rows given twice, in overlapping sheets
        try:
            for p in self.paths:
                sql, cols = self._one(p)
                if first is not None and cols != first:
                    raise CantRead(f"{p.name} has different columns from {self.paths[0].name}")
                first = cols
                parts.append(f"SELECT * FROM {sql}")
        except BaseException:
            self.tidy()
            raise
        self.columns: list[str] = first or []
        self.sql = "(" + " UNION ALL ".join(parts) + ")"

    def tidy(self) -> None:
        for p in self.made:
            p.unlink(missing_ok=True)

    def _one(self, p: Path) -> tuple[str, list[str]]:
        if p.suffix.lower() == ".parquet":
            rel = f"read_parquet({lit(p)})"
            cols = [r[0] for r in duckdb.connect().execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]
            kept = ", ".join(f"CAST({q(c)} AS VARCHAR) AS {q(c)}" for c in cols)
            return f"(SELECT {kept} FROM {rel})", cols
        made = None
        if p.suffix.lower() == ".xlsx":
            made, again = _excel_to_csv(p)
            self.repeated += again
            self.made.append(made)
        text = _as_utf8(made or p)
        if text not in (p, made):
            self.made.append(text)
        with text.open(encoding="utf-8-sig", newline="") as fh:
            lines = [line for _, line in zip(range(30), fh)]
        if not any(line.strip() for line in lines):
            raise CantRead("The file is empty")
        delim = max(",;\t|", key=lambda d: sorted(len(r) for r in csv.reader(lines, delimiter=d))[(len(lines) - 1) // 2])
        rows = list(csv.reader(lines, delimiter=delim))
        head = _header_row(rows)
        cols = _unique(rows[head])
        skip = head + 1                                  # in rows, as DuckDB counts them: a line break inside quotes is not a new one
        spec = "{" + ", ".join(f"{lit(c)}: 'VARCHAR'" for c in cols) + "}"
        return (f"read_csv({lit(text)}, delim={lit(delim)}, quote='\"', escape='\"', header=false, skip={skip}, columns={spec}, "
                "auto_detect=false, null_padding=true, store_rejects=true, strict_mode=false, parallel=false)"), cols


def _unreadable(con) -> int:
    """Lines the reader had to skip, for example with too many columns."""
    try:
        return con.execute("SELECT count(*) FROM (SELECT DISTINCT file_id, line FROM reject_errors)").fetchone()[0]
    except duckdb.Error:                     # nothing was rejected, or the file isn't text
        return 0


# ---------------------------------------------------------------- numbers and dates

def number_sql(col: str, comma: bool = False, multibuy: bool = False) -> str:
    v = f"regexp_replace(trim({col}), '[\\s$£€¥₹%]|CAD|USD|EUR|GBP', '', 'g')"
    v = f"replace(replace({v}, '.', ''), ',', '.')" if comma else f"replace({v}, ',', '')"
    v = f"regexp_replace({v}, '^\\((.*)\\)$', '-\\1')"
    n = f"TRY_CAST({v} AS DOUBLE)"
    if multibuy:                             # "2/$7.00" and "2 for $7" are 3.50 each
        pair = f"regexp_extract(trim({col}), '^(\\d+)\\s*(?:/|for)\\s*\\$\\s*([0-9.]+)', "
        n = f"coalesce({n}, TRY_CAST({pair}2) AS DOUBLE) / nullif(TRY_CAST({pair}1) AS DOUBLE), 0))"
    return f"(CASE WHEN isfinite({n}) THEN {n} END)"


def _date_text(col: str) -> str:
    v = f"regexp_replace(trim({col}), '(?i)^(w/?e|week ending)\\s*', '')"
    v = f"regexp_replace(replace({v}, ',', ' '), '\\s+', ' ', 'g')"
    v = f"regexp_replace({v}, '^(\\d{{4}}-\\d\\d-\\d\\d)T', '\\1 ')"
    return f"regexp_replace({v}, '(\\d\\d:\\d\\d:\\d\\d)(\\.\\d+)?(Z|[+-]\\d\\d:?\\d\\d)?$', '\\1')"


def _week_start(year: str, week: str) -> str:
    """The Monday of an ISO week."""
    return f"CAST(date_trunc('week', make_date(TRY_CAST({year} AS INT), 1, 4)) AS DATE) + 7 * (TRY_CAST({week} AS INT) - 1)"


def date_sql(col: str, order: str = "month") -> str:
    v = _date_text(col)
    fmts = ISO + WORDS + (DAY_FIRST if order == "day" else MONTH_FIRST)
    listed = "[" + ", ".join(map(lit, fmts)) + "]"
    part = f"regexp_extract({v}, '^(\\d{{4}})[- ]?[Ww](\\d{{1,2}})$', "
    iso_week = f"CASE WHEN {part}2) <> '' THEN {_week_start(part + '1)', part + '2)')} END"
    serial = f"CASE WHEN regexp_matches({v}, '^[3-5]\\d{{4}}(\\.0+)?$') THEN DATE '1899-12-30' + CAST(TRY_CAST({v} AS DOUBLE) AS INT) END"
    d = f"CAST(coalesce({serial}, {iso_week}, CAST(try_strptime({v}, {listed}) AS DATE)) AS DATE)"
    return f"(CASE WHEN year({d}) BETWEEN 1950 AND 2100 THEN {d} END)"


def _year_and_part_sql(year: str, part: str, weekly: bool) -> str:
    y = f"regexp_extract(trim({year}), '^(\\d{{4}})(\\.0+)?$', 1)"
    n = f"CAST(coalesce(TRY_CAST({part} AS DOUBLE), month(try_strptime(trim({part}), ['%b', '%B']))) AS INT)"
    if weekly:
        return f"(CASE WHEN {y} <> '' AND {n} BETWEEN 1 AND 53 THEN {_week_start(y, n)} END)"
    return f"(CASE WHEN {y} <> '' AND {n} BETWEEN 1 AND 12 THEN make_date(TRY_CAST({y} AS INT), {n}, 1) END)"


# ---------------------------------------------------------------- what each column is

def words(name: str) -> list[str]:
    text = SEPARATE.sub(" ", str(name)).lower()
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    parts = re.sub(r"[^a-z0-9$%]+", " ", text).split()
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in parts]


def name_score(col: str, role: str) -> float:
    w = words(col)
    text = " ".join(w)
    if not w:
        return 0.0
    if text in {" ".join(words(s)) for s in ROLES[role][1]}:
        best = 1.0
    elif set(w) & set(NOT_IN.get(role, "").split()) or role == "part":
        return 0.0
    elif role == "store" and "customer" in w and set(w) & CODEY:
        return 0.0                           # a shopper's number, far more often than a shop's
    else:
        best = 0.0
        for clear, exact, inside in ((True, 1.0, 0.8), (False, 0.65, 0.55)):
            for syn in ROLES[role][1 if clear else 2]:
                s = " ".join(words(syn))
                if text == s:
                    best = max(best, exact)
                elif f" {s} " in f" {text} ":
                    if role in NUMERIC or role == "date" or set(w) - set(s.split()) <= NEUTRAL:
                        best = max(best, inside)
                elif clear and len(s) > 4 and difflib.SequenceMatcher(None, text, s).ratio() >= 0.88:
                    best = max(best, 0.75)
    if role in ("region", "category", "brand", "product_name", "store_name") and set(w) & CODEY:
        best *= 0.85                         # "category name" is better reading than "category code"
    return best


def _profile(con, cols: list[str]) -> dict[str, dict]:
    """From the sample: how much of each column reads as a number, and how its decimals are written."""
    out = {}
    for i in range(0, len(cols), 60):
        part = cols[i:i + 60]
        row = con.execute("SELECT " + ", ".join(
            f"count(nullif(trim({q(c)}), '')), count({number_sql(q(c), multibuy=True)}), count({number_sql(q(c), comma=True)}), "
            f"count(CASE WHEN regexp_matches({q(c)}, '^\\D{{0,3}}-?\\d{{1,3}}(\\.?\\d{{3}})*,\\d{{1,2}}\\D{{0,3}}$') THEN 1 END), "
            f"count(CASE WHEN regexp_matches({q(c)}, '\\d\\.\\d{{1,2}}$') THEN 1 END)" for c in part) + " FROM sample").fetchone()
        for j, c in enumerate(part):
            n, plain, comma, comma_like, dot_like = row[j * 5:j * 5 + 5]
            as_comma = comma_like > 0.05 * max(n, 1) and dot_like == 0
            out[c] = {"filled": n, "comma": as_comma, "number": (comma if as_comma else plain) / n if n else 0}
    return out


def _wide(con, cols: list[str]) -> dict | None:
    """One column per day, week or month instead of one row. The headers are dates, or count up: d_1, d_2..."""
    con.execute("CREATE OR REPLACE TEMP TABLE heads AS SELECT unnest(?) AS h", [cols])
    dated = {r[0] for r in con.execute(f"SELECT h FROM heads WHERE {date_sql('h')} IS NOT NULL").fetchall()}
    if len(dated) >= 4:
        return {"columns": [c for c in cols if c in dated], "kind": "dates"}
    groups: dict[str, list[tuple[int, str]]] = {}
    for c in cols:
        if m := STEP_COLUMN.match(c.strip()):
            groups.setdefault(m[1].lower()[0], []).append((int(m[2]), c))
    if groups:
        kind, found = max(groups.items(), key=lambda g: len(g[1]))
        if len(found) >= 6:
            return {"columns": [c for _, c in sorted(found)], "kind": {"d": "day", "w": "week", "m": "month", "p": "period"}[kind],
                    "first": min(n for n, _ in found)}
    return None


def look(src: Source) -> dict:
    """What the file holds and what each column seems to be. Changes nothing."""
    con = duckdb.connect()
    con.execute(f"CREATE TEMP TABLE sample AS SELECT * FROM {src.sql} USING SAMPLE reservoir({SAMPLE} ROWS) REPEATABLE (7)")
    rows = con.execute(f"SELECT count(*) FROM {src.sql}").fetchone()[0]
    if not rows:
        raise CantRead("The file has a header but no rows")
    wide = _wide(con, src.columns)
    in_wide = set(wide["columns"]) if wide else set()
    cols = [c for c in src.columns if c not in in_wide]
    prof = _profile(con, cols)
    dates = {c: _date_order(con, src, c) for c in cols if name_score(c, "date") and prof[c]["filled"]}
    pairs = []
    for i, role in enumerate(ROLES):
        if role == "part" or (wide and role == "date"):
            continue
        for j, c in enumerate(cols):
            s = name_score(c, role)
            if not s or not prof[c]["filled"]:
                continue
            if (role in NUMERIC and prof[c]["number"] < 0.8) or (role == "date" and dates[c]["read"] < 0.8) \
                    or (role in ("product_name", "store_name") and prof[c]["number"] > 0.9):
                continue
            pairs.append((-s, i, j, role, c))
    mapping, used = {}, set()
    for s, _, _, role, c in sorted(pairs):
        if role not in mapping and c not in used:
            mapping[role] = {"column": c, "confidence": round(-s, 2)}
            used.add(c)
    if "date" in mapping and dates[mapping["date"]["column"]]["years"]:       # a year alone, with the month beside it
        beside = next((c for c in cols if c not in used and name_score(c, "part")), None)
        if beside:
            mapping["part"] = {"column": beside, "confidence": 1.0}
    if "product" not in mapping and "product_name" in mapping:
        mapping["product"] = mapping.pop("product_name")
    if "store" not in mapping and "store_name" in mapping:
        mapping["store"] = mapping.pop("store_name")
    picked = [mapping[r]["column"] for r in NUMERIC if r in mapping]
    options = {"comma": any(prof[c]["comma"] for c in picked), "currency": _currency(con, picked, cols),
               "order": "month", "start": "", "wide_measure": "units" if wide else ""}
    ask_order = False
    if "date" in mapping:
        d = dates[mapping["date"]["column"]]
        options["order"], ask_order = d["order"], d["unsure"]
    shown = cols[:30] + (wide["columns"][:3] if wide else [])
    first = con.execute(f"SELECT {', '.join(map(q, shown))} FROM {src.sql} LIMIT 5").fetchall()
    return {"rows": rows, "columns": cols, "wide": wide and {**wide, "columns": len(wide["columns"]), "from": wide["columns"][0], "to": wide["columns"][-1]},
            "mapping": mapping, "options": options, "ask_order": ask_order, "shown": shown,
            "sample": [["" if v is None else v[:80] for v in r] for r in first], "layout": layout(src.columns)}


def layout(columns: list[str]) -> str:
    return hashlib.sha1("|".join(sorted(c.lower() for c in columns)).encode()).hexdigest()[:12]


def _date_order(con, src: Source, col: str) -> dict:
    """Is 03/04 March 4 or 3 April? Read every different date in the file both ways. If both work, the right one is
    usually the one that spans less time, and the page asks."""
    n, m, d, span_m, span_d, differ, years = con.execute(f"""
        WITH d AS (SELECT DISTINCT {q(col)} AS v FROM {src.sql} WHERE trim({q(col)}) <> '' LIMIT 200000),
        r AS (SELECT v, {date_sql('v', 'month')} AS m, {date_sql('v', 'day')} AS d FROM d)
        SELECT count(*), count(m), count(d), date_diff('day', min(m), max(m)), date_diff('day', min(d), max(d)),
               count(*) FILTER (WHERE m IS DISTINCT FROM d), count(*) FILTER (WHERE regexp_matches(trim(v), '^\\d{{4}}(\\.0+)?$')) FROM r""").fetchone()
    if not n:
        return {"read": 0, "order": "month", "unsure": False, "years": False}
    unsure = bool(differ) and m == d
    order = "day" if d > m or (unsure and (span_d or 0) < (span_m or 0)) else "month"
    return {"read": max(m, d) / n, "order": order, "unsure": unsure, "years": years == n}


def _currency(con, picked: list[str], cols: list[str]) -> str:
    text = [" ".join(words(c)) for c in picked]
    asked = picked + [c for c in cols if words(c) in (["uom"], ["currency"], ["unit", "of", "measure"])]
    for c in asked:
        text += [str(v) for (v,) in con.execute(f"SELECT DISTINCT {q(c)} FROM sample LIMIT 20").fetchall()]
    joined = " ".join(text).lower()
    return next((sign for sign, pat in CURRENCY.items() if re.search(pat, joined)), "")


# ---------------------------------------------------------------- loading it

def _check(src: Source, mapping: dict[str, str], options: dict, wide: dict | None) -> None:
    for role, col in mapping.items():
        if role not in ROLES:
            raise CantRead(f"Unknown field: {role}")
        if col not in src.columns:
            raise CantRead(f"The file has no column called {col}")
        if list(mapping.values()).count(col) > 1:
            raise CantRead(f"{col} is chosen for two things. Pick it once")
    if wide:
        if options.get("wide_measure") not in MEASURES:
            raise CantRead("Say what the numbers in the date columns are: units, sales or prices")
        if "date" in mapping:
            raise CantRead("The dates are the column headings in this file, so no column can be the date too")
        if wide["kind"] != "dates" and not options.get("start"):
            raise CantRead(f"The columns count {wide['kind']}s without saying when they start. Give the date of the first one")
    elif not any(m in mapping for m in MEASURES):
        raise CantRead("There is nothing to measure yet. Choose the column that holds units sold, sales value or the price")
    if options.get("start"):
        try:
            date.fromisoformat(options["start"])
        except (TypeError, ValueError):
            raise CantRead("The first date must look like 2024-01-31")


def _tidy(con, col: str) -> int:
    """One spelling for "DIMPFLMEIER" and "Dimpflmeier", "Rudolph's" and "Rudolphs": the most used one."""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE spell AS
        WITH c AS (SELECT {col} AS v, count(*) AS n FROM line WHERE {col} IS NOT NULL GROUP BY 1),
        k AS (SELECT v, n, CASE WHEN regexp_matches(v, '\\pL') THEN regexp_replace(strip_accents(lower(v)), '[\\s''’`.®™©]+', '', 'g') ELSE v END AS key FROM c)
        SELECT v, key, n, arg_max(v, (n, v)) OVER (PARTITION BY key) AS best FROM k""")
    if col == "brand":                      # one letter off a much bigger brand: "County Harvest" for "Country Harvest"
        con.execute("""UPDATE spell SET best = t.best FROM (WITH g AS (SELECT key, best, sum(n) AS n FROM spell WHERE length(key) >= 8 GROUP BY 1, 2)
            SELECT a.key, arg_max(b.best, (b.n, b.best)) AS best FROM g a JOIN g b ON a.n * 5 <= b.n AND a.key[1] = b.key[1] AND abs(length(a.key) - length(b.key)) <= 1
                AND NOT regexp_matches(a.key || b.key, '\\d') AND levenshtein(a.key, b.key) = 1 GROUP BY 1) t WHERE spell.key = t.key""")
    changed = con.execute("SELECT count(*) FROM spell WHERE v <> best").fetchone()[0]
    if changed:
        con.execute(f"UPDATE line SET {col} = spell.best FROM spell WHERE line.{col} = spell.v AND spell.v <> spell.best")
    return changed


def _barcodes(con) -> int:
    """063400050105 in one shop and 63400050105 in another are the same loaf."""
    con.execute("""CREATE OR REPLACE TEMP TABLE bar AS SELECT product AS v, ltrim(product, '0') AS best FROM (SELECT DISTINCT product FROM line)
        WHERE regexp_full_match(product, '0+[1-9][0-9]{7,12}')""")
    both = con.execute("SELECT count(*) FROM bar WHERE best IN (SELECT product FROM line)").fetchone()[0]
    if both:
        con.execute("UPDATE line SET product = bar.best FROM bar WHERE line.product = bar.v")
    return both


def _brands_from_names(con, name: str, coded: bool) -> int:
    """Some shops leave the brand column empty and start the name with it: "Wonder - White Bread". A brand that is
    also an ordinary first word ("White") is not used: most branded products starting that way belong to others."""
    if not con.execute(f"SELECT count(*) FROM line WHERE brand IS NULL AND {name} IS NOT NULL").fetchone()[0]:
        return 0
    n = 0
    if coded:
        n = con.execute("""UPDATE line SET brand = b.brand FROM (SELECT product, mode(brand ORDER BY brand) AS brand FROM line WHERE product IS NOT NULL AND brand IS NOT NULL GROUP BY 1) b
            WHERE line.brand IS NULL AND line.product = b.product""").fetchone()[0]
    plain = "regexp_replace(strip_accents(lower({})), '[''’`.®™]+', '', 'g')"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE named AS WITH
        p AS (SELECT DISTINCT {name} AS product_name, brand, regexp_extract_all({plain.format(name)}, '[\\pL\\d&!]+') AS w FROM line WHERE {name} IS NOT NULL),
        s AS (SELECT product_name, brand, k, array_to_string(w[1:k], '') AS start FROM p, range(1, 6) t(k) WHERE len(w) >= k),
        b AS (SELECT min(brand) AS known, array_to_string(regexp_extract_all({plain.format('brand')}, '[\\pL\\d&!]+'), '') AS key FROM (SELECT DISTINCT brand FROM line WHERE brand IS NOT NULL) GROUP BY key),
        hit AS (SELECT s.*, known FROM s JOIN b ON s.start = b.key WHERE length(key) >= 3),
        good AS (SELECT known FROM hit GROUP BY 1 HAVING count(DISTINCT product_name) FILTER (WHERE brand IS NOT NULL AND brand <> known)
                 <= count(DISTINCT product_name) FILTER (WHERE brand = known))
        SELECT product_name, arg_max(known, k) AS brand FROM hit WHERE brand IS NULL AND known IN (SELECT known FROM good) GROUP BY 1""")
    return n + con.execute(f"UPDATE line SET brand = named.brand FROM named WHERE line.brand IS NULL AND line.{name} = named.product_name").fetchone()[0]


GRAMS = {"kg": 1000, "kilogram": 1000, "g": 1, "gr": 1, "gm": 1, "gram": 1, "lb": 453.592, "oz": 28.3495}


def grams(text: str | None) -> float | None:
    """The weight in "675g", "6 un - 450 g", "6 x 75 g" or "1.5 lb". Of several, the largest: "20g protein bagels, 340 g"."""
    text = re.sub(r"\s+", " ", (text or "").lower())
    unit = r"(\d+(?:[.,]\d{1,3})?) ?(" + "|".join(sorted(GRAMS, key=len, reverse=True)) + r")s?(?![a-z])"
    many = re.search(r"(\d{1,2}) ?[x×] ?" + unit, text)
    found = [float(a.replace(",", ".")) * GRAMS[u] for a, u in re.findall(unit, text)]
    if many:
        found.append(int(many[1]) * float(many[2].replace(",", ".")) * GRAMS[many[3]])
    best = max(found, default=0)
    return round(best, 1) if 20 <= best <= 25_000 else None


def _grams(con, cols: dict) -> bool:
    """Pack size, from its own column or else the product's name, so prices can be compared by weight."""
    name = "product_name" if "product_name" in cols else "product" if "product" in cols else None
    if not name and "size" not in cols:
        return False
    name = name or "NULL::VARCHAR"
    pairs = con.execute(f"SELECT DISTINCT size, {name} FROM line").fetchall()
    con.execute("ALTER TABLE line ADD COLUMN grams DOUBLE")
    found = [(f"{s or ''}\x1f{p or ''}", g) for s, p in pairs if (g := grams(s) or grams(p))]
    if not found:
        return False
    known = pd.DataFrame(found, columns=["key", "g"])
    con.register("known", known)
    n = con.execute(f"UPDATE line SET grams = known.g FROM known WHERE coalesce(size, '') || chr(31) || coalesce({name}, '') = known.key").fetchone()[0]
    con.unregister("known")
    return n >= 0.3 * con.execute("SELECT count(*) FROM line").fetchone()[0]


def _label(con, code: str, name: str) -> None:
    """Show codes by name. A name shared by two codes keeps the code beside it, so they stay two products."""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE label AS
        WITH c AS (SELECT {code} AS id, {name} AS nm, count(*) AS n FROM line WHERE {code} IS NOT NULL AND {name} IS NOT NULL GROUP BY 1, 2),
        b AS (SELECT id, arg_max(nm, (n, nm)) AS nm FROM c GROUP BY 1)
        SELECT id, CASE WHEN count(*) OVER (PARTITION BY nm) > 1 THEN nm || ' (' || id || ')' ELSE nm END AS nm FROM b""")
    con.execute(f"UPDATE line SET {code} = label.nm FROM label WHERE line.{code} = label.id")
    con.execute(f"UPDATE line SET {code} = {name} WHERE {code} IS NULL")


def load(src: Source, name: str, mapping: dict[str, str], options: dict, who: str = "", files: list[str] | None = None) -> dict:
    """Turn the file into facts and save them. Every row left out is counted, with the reason."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]
    if not name:
        raise CantRead("Give the dataset a name")
    folder = root() / f"{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40].strip('-') or 'dataset'}-{uuid.uuid4().hex[:6]}"
    tmp = folder.with_name("." + folder.name)
    tmp.mkdir(parents=True)
    con = duckdb.connect(str(tmp / "work.duckdb"))
    try:
        got = _read(con, src, mapping, options, tmp / "lines-1.parquet")
        now = datetime.now().isoformat(timespec="milliseconds")
        files = files or [p.name for p in src.paths]
        kept = options | got["options"]
        parts = [{"part": 1, "files": files, "by": who, "at": now, "replaces": False, **got["part"]}]
        meta = {"name": name, "id": folder.name, "by": who, "files": files, "loaded_at": now, "layout": layout(src.columns), "mapping": mapping, "options": kept,
                "roles": got["roles"], "parts": parts} | _build(con, tmp, parts, got["roles"], kept)
        con.close()
        for p in tmp.glob("work.duckdb*"):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        (tmp / "meta.json").write_text(json.dumps(meta, indent=2, default=str))
        tmp.rename(folder)
        return meta
    except BaseException:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def _when(con, cols: dict[str, str], mapping: dict[str, str], options: dict, wide: dict | None, table: str) -> str:
    order = "day" if options.get("order") == "day" else "month"
    if wide and wide["kind"] != "dates":
        n = f"(CAST(regexp_extract(_when, '(\\d+)$', 1) AS INT) - {int(options.get('first', wide['first']))})"
        step = {"day": f"to_days({n})", "week": f"to_days(7 * {n})", "period": f"to_days(28 * {n})", "month": f"to_months({n})"}[wide["kind"]]
        return f"CAST(DATE {lit(options['start'])} + {step} AS DATE)"
    if wide:
        return date_sql("_when", order)
    if "date" not in cols:
        return "NULL::DATE"
    if "part" in cols:
        return _year_and_part_sql(cols["date"], cols["part"], options["weekly"])
    return date_sql(cols["date"], order)


TEXT = ("product", "product_name", "brand", "category", "store", "store_name", "region", "size", "promo")


def _read(con, src: Source, mapping: dict[str, str], options: dict, to: Path) -> dict:
    """The file's rows with dates and numbers read, and nothing left out yet. Kept beside the dataset, so that a file
    added later gives exactly what loading them all together would."""
    wide = _wide(con, src.columns)
    _check(src, mapping, options, wide)
    comma = bool(options.get("comma"))
    table, cols, extra = src.sql, {r: q(c) for r, c in mapping.items()}, {}
    if wide:
        table = (f"(SELECT * FROM (SELECT {', '.join([*cols.values(), *map(q, wide['columns'])])} FROM {src.sql}) "
                 f"UNPIVOT (_value FOR _when IN ({', '.join(map(q, wide['columns']))})))")
        cols[options["wide_measure"]] = "_value"
        if wide["kind"] != "dates":
            extra["first"] = options.get("first", wide["first"])             # the number that the start date belongs to
    if "part" in cols and "weekly" not in options:
        top = con.execute(f"SELECT max(TRY_CAST({cols['part']} AS DOUBLE)) FROM {table}").fetchone()[0]
        extra["weekly"] = bool({"week", "wk"} & set(words(mapping["part"]))) or (top or 0) > 12
    if {"sales", "units", "price"} <= set(cols) and "old_price" not in cols:
        del cols["price"]                    # what was really paid is sales over units; a list price would only compete
    picks = [f"{_when(con, cols, mapping, options | extra, wide, table)} AS d"]
    picks += [f"nullif(trim({cols[r]}), '') AS {r}" if r in cols else f"NULL::VARCHAR AS {r}" for r in TEXT]
    picks += [f"{number_sql(cols[r], comma, 'price' in r)} AS {r}" if r in cols else f"NULL::DOUBLE AS {r}" for r in NUMERIC]
    con.execute(f"COPY (SELECT {', '.join(picks)} FROM {table}) TO {lit(to)} (FORMAT parquet, COMPRESSION zstd)")
    bad = _unreadable(con)
    rows, first, last = con.execute(f"SELECT count(*), min(d), max(d) FROM read_parquet({lit(to)})").fetchone()
    return {"roles": [*cols, *(["date"] if wide else [])], "options": extra,
            "part": {"rows": rows, "bad": bad, "repeated": src.repeated, "first": first and str(first), "last": last and str(last)}}


def _lines(folder: Path, parts: list[dict]) -> str:
    """Every row that counts. A part that replaces takes the place of earlier rows for the same day in the same shop."""
    out = []
    for i, p in enumerate(parts):
        mine = f"SELECT * FROM read_parquet({lit(folder / f'lines-{p["part"]}.parquet')})"
        for later in (x for x in parts[i + 1:] if x["replaces"]):
            mine = (f"SELECT a.* FROM ({mine}) a WHERE NOT EXISTS (SELECT 1 FROM (SELECT DISTINCT d, store, region FROM read_parquet({lit(folder / f'lines-{later["part"]}.parquet')})) b "
                    "WHERE a.d IS NOT DISTINCT FROM b.d AND a.store IS NOT DISTINCT FROM b.store AND a.region IS NOT DISTINCT FROM b.region)")
        out.append(mine)
    return " UNION ALL ".join(f"({x})" for x in out)


def _build(con, tmp: Path, parts: list[dict], roles: list[str], options: dict) -> dict:
    """Clean all the rows together and save the facts the page reads. Every row left out is counted, with the reason."""
    cols = {r: r for r in roles}
    con.execute(f"CREATE TABLE line AS {_lines(tmp, parts)}")
    total = sum(p["rows"] + p["bad"] + p["repeated"] for p in parts)
    left_out: list[dict] = []
    notes: list[str] = []
    if n := sum(p["bad"] for p in parts):
        left_out.append({"rows": n, "text": "didn't have the same columns as the header"})
    if n := sum(p["repeated"] for p in parts):
        left_out.append({"rows": n, "text": "were already in an earlier sheet of the workbook"})
    if n := sum(p["rows"] for p in parts) - con.execute("SELECT count(*) FROM line").fetchone()[0]:
        left_out.append({"rows": n, "text": "were replaced by a file added later"})

    def drop(where: str, why: str) -> None:
        if n := con.execute(f"DELETE FROM line WHERE {where}").fetchone()[0]:
            left_out.append({"rows": n, "text": why})

    has = {m: m in cols for m in MEASURES}
    nothing = " AND ".join(f"{m} IS NULL" for m in MEASURES)
    drop(nothing, "had no number to measure")
    if "date" in cols:
        drop("d IS NULL", "had no date that could be read")
    named = [r for r in TEXT[:-2] if r in cols]
    if named:
        drop(" OR ".join(f"coalesce(regexp_full_match(lower({r}), {lit(TOTALS)}), false)" for r in named),
             "were totals of other rows, which would count sales twice")
    if not con.execute("SELECT count(*) FROM line").fetchone()[0]:
        raise CantRead("None of the rows can be used: " + "; ".join(f"{x['rows']:,} {x['text']}" for x in left_out))

    for col in ("brand", "category", "region"):
        if col in cols and (n := _tidy(con, col)):
            notes.append(f"{n:,} other spellings of the same {col} were joined to the most used one, such as different capitals.")
    if "product" in cols and (n := _barcodes(con)):
        notes.append(f"{n:,} barcodes were written both with and without leading zeros. Each pair is one product.")
    called = "product_name" if "product_name" in cols else "product"
    if "brand" in cols and called in cols and (n := _brands_from_names(con, called, "product_name" in cols and "product" in cols)):
        notes.append(f"{n:,} rows had no brand but the product's name or barcode gives it, so it was filled in.")
    sized = has["price"] and _grams(con, cols)
    for code, label in (("product", "product_name"), ("store", "store_name")):
        if label in cols:
            _label(con, code, label)
            cols.setdefault(code, cols[label])

    if has["price"] and "product" in cols and not (has["units"] or has["sales"]):    # one shop's $298 for a $2.98 loaf would swamp every average
        if n := con.execute("""UPDATE line SET price = NULL, old_price = NULL FROM (SELECT product, median(price) AS m FROM line WHERE price > 0 GROUP BY 1) t
            WHERE line.product = t.product AND (price > 20 * m OR price < m / 20)""").fetchone()[0]:
            notes.append(f"{n:,} prices were more than 20 times above or below that product's usual price. They look like errors, so they are not used.")
    if has["price"] and has["units"] and not has["sales"]:
        con.execute("UPDATE line SET sales = units * price")
        has["sales"] = True
        notes.append("Sales value is units times price, because the file has no sales column.")
    con.execute(f"DELETE FROM line WHERE {nothing}")         # the errors just noted, so they aren't reported twice
    if n := con.execute("SELECT count(*) FROM line WHERE units < 0 OR sales < 0").fetchone()[0]:
        notes.append(f"{n:,} rows are negative. They are treated as returns and taken off the totals.")

    promo = _on_sale(con, cols, notes)
    grain = _grain(con)
    period = PERIOD.get(grain, "NULL::DATE")
    _drop_hidden_totals(con, cols, "sales" if has["sales"] else "units" if has["units"] else None, period, left_out)
    used, first, last = con.execute("SELECT count(*), min(d), max(d) FROM line").fetchone()
    dims = [d for d in DIMS if d in cols]
    repeats = _repeats(con, dims, used)

    by = "".join(f"{d}, " for d in [*dims, *(["grams"] if sized else [])])
    con.execute(f"""COPY (SELECT {period} AS period, {by} sum(units) AS units, sum(sales) AS sales,
        sum(price) AS price_sum, count(price) AS price_n, count(*) AS n, count(*) FILTER (WHERE on_sale) AS sale_n,
        sum(units) FILTER (WHERE on_sale) AS sale_units, sum(off) FILTER (WHERE on_sale) AS off_sum, count(off) FILTER (WHERE on_sale) AS off_n
        FROM line GROUP BY ALL ORDER BY period) TO {lit(tmp / 'facts.parquet')} (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"COPY (SELECT d, sum(units) AS units, sum(sales) AS sales, count(*) AS n FROM line WHERE d IS NOT NULL GROUP BY 1 ORDER BY 1) "
                f"TO {lit(tmp / 'days.parquet')} (FORMAT parquet)")
    counts = {d: con.execute(f"SELECT count(DISTINCT {d}) FROM line").fetchone()[0] for d in dims}
    return {"rows": total, "used": used, "left_out": left_out, "notes": notes,
            "measures": [m for m in ("sales", "units", "price") if has[m] or (m == "price" and has["sales"] and has["units"])],
            "dims": dims, "counts": counts, "grain": grain, "first": first and str(first), "last": last and str(last),
            "promo": promo, "sized": bool(sized), "one_row_each": repeats is not None and repeats < 0.05, "currency": str(options.get("currency") or "")[:3]}


# Daily data is read by the week, ending on Saturday like the rest of the app.
PERIOD = {"day": "d", "week": "d", "days": "(d + CAST(6 - dayofweek(d) AS INTEGER))", "month": "CAST(date_trunc('month', d) AS DATE)",
          "quarter": "CAST(date_trunc('quarter', d) AS DATE)", "year": "CAST(date_trunc('year', d) AS DATE)"}


def _grain(con) -> str:
    n, gap, span, weekdays = con.execute("""WITH u AS (SELECT DISTINCT d FROM line WHERE d IS NOT NULL), g AS (SELECT d, date_diff('day', lag(d) OVER (ORDER BY d), d) AS gap FROM u)
        SELECT count(*), median(gap), date_diff('day', min(d), max(d)), count(DISTINCT dayofweek(d)) FROM g""").fetchone()
    if not n:
        return "none"
    if n == 1:
        return "day"
    for size, grain in ((300, "year"), (80, "quarter"), (27, "month")):
        if gap >= size:
            return grain
    if gap == 7 and weekdays == 1:
        return "week"
    return "day" if span < 28 else "days"


def _on_sale(con, cols: dict, notes: list[str]) -> bool:
    tests, offs = [], []
    if "promo" in cols:
        tests.append("coalesce(lower(promo) NOT IN ('0', '0.0', 'n', 'no', 'false', 'f', 'none', 'nan', 'null', '-'), false)")
    if "old_price" in cols and "price" in cols:
        tests.append("coalesce(old_price > price * 1.001 AND price > 0, false)")
        offs.append("CASE WHEN old_price > price * 1.001 AND price > 0 THEN 1 - price / old_price END")
    if "discount" in cols:
        top, usual = con.execute("SELECT quantile_cont(discount, 0.99), mode(discount) FROM line").fetchone()   # a few odd values don't decide
        if top is not None and top <= 1.0001 and usual > 0.5:          # 1 = full price, 0.8 = 20% off
            notes.append("The discount column holds the share of the price that is paid, so 0.8 is read as 20% off.")
            tests.append("coalesce(discount < 0.995, false)")
            offs.append("CASE WHEN discount BETWEEN 0 AND 0.995 THEN 1 - discount END")
        elif top is not None:
            tests.append("coalesce(discount > 0, false)")
            if top <= 100:
                offs.append(f"CASE WHEN discount > 0 THEN discount / {1 if top <= 1 else 100} END")
    con.execute("ALTER TABLE line ADD COLUMN on_sale BOOLEAN")
    con.execute("ALTER TABLE line ADD COLUMN off DOUBLE")
    if not tests:
        return False
    con.execute(f"UPDATE line SET on_sale = {' OR '.join(tests)}, off = {'coalesce(' + ', '.join(offs) + ')' if offs else 'NULL'}")
    return bool(con.execute("SELECT count(*) FROM line WHERE on_sale").fetchone()[0])


def _drop_hidden_totals(con, cols: dict, measure: str | None, period: str, left_out: list[dict]) -> None:
    """A "Canada" row beside its provinces, or "National" beside the regions, equals the others added up."""
    for dim in ("region", "store", "category", "brand") if measure else ():
        if dim not in cols:
            continue
        top = con.execute(f"""WITH t AS (SELECT {dim} AS v, sum({measure}) AS s FROM line WHERE {dim} IS NOT NULL GROUP BY 1)
            SELECT v FROM t WHERE (SELECT count(*) FROM t) >= 4 AND abs(s - (SELECT sum(s) FROM t) / 2) < 0.02 * s ORDER BY s DESC LIMIT 1""").fetchone()
        if not top:
            continue
        same, periods = con.execute(f"""WITH p AS (SELECT {period} AS p, sum({measure}) FILTER (WHERE {dim} = ?) AS a, sum({measure}) FILTER (WHERE {dim} <> ?) AS b FROM line GROUP BY 1)
            SELECT count(*) FILTER (WHERE abs(a - b) <= 0.03 * abs(b)), count(*) FROM p""", [top[0], top[0]]).fetchone()
        if periods >= 3 and same >= 0.9 * periods:
            n = con.execute(f"DELETE FROM line WHERE {dim} = ?", [top[0]]).fetchone()[0]
            left_out.append({"rows": n, "text": f"were \"{top[0]}\", which is every other {dim} added up"})


def _repeats(con, dims: list[str], used: int) -> float | None:
    """Share of rows beyond the first for the same day, product and place. Near zero: one row is one reading."""
    if used > 5_000_000 or "product" not in dims:
        return None
    return 1 - con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {', '.join(['d', *dims])} FROM line)").fetchone()[0] / used


# ---------------------------------------------------------------- the saved ones

def saved() -> list[dict]:
    found = [json.loads(p.read_text()) for p in root().glob("*/meta.json") if not p.parent.name.startswith(".")]
    return sorted(found, key=lambda m: m["loaded_at"], reverse=True)


def folder_of(dataset_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{1,60}", dataset_id or "") or not (root() / dataset_id / "meta.json").is_file():
        raise CantRead("There is no such dataset")
    return root() / dataset_id


def remember(layout_id: str) -> dict | None:
    """How the last file with these same columns was read."""
    return next(({"mapping": m["mapping"], "options": m["options"], "name": m["name"]} for m in saved() if m["layout"] == layout_id), None)


def _parts(dataset_id: str) -> tuple[Path, dict]:
    folder = folder_of(dataset_id)
    meta = json.loads((folder / "meta.json").read_text())
    if not meta.get("parts"):
        raise CantRead("This dataset was loaded before files could be added to it. Load its file again as a new dataset, then add to that one")
    return folder, meta


def _fit(con, src: Source, meta: dict) -> tuple[dict, dict]:
    """The dataset's own way of reading, for a new file: the same columns, whatever their order or capitals."""
    have = {" ".join(words(c)) or c: c for c in src.columns}
    mapping = {r: next((x for x in (c, have.get(" ".join(words(c)) or c)) if x in src.columns), None) for r, c in meta["mapping"].items()}
    if gone := [f"{meta['mapping'][r]} ({ROLES[r][0].lower()})" for r, c in mapping.items() if not c]:
        raise CantRead(f"This file doesn't fit {meta['name']}. It has no column called {', '.join(gone)}")
    wide = _wide(con, src.columns)
    if bool(wide) != bool(meta["options"].get("wide_measure")):
        raise CantRead(f"This file doesn't fit {meta['name']}. One has a column for each date and the other doesn't")
    options = dict(meta["options"])
    if "date" in mapping:
        found = _date_order(con, src, mapping["date"])
        if found["read"] and not found["unsure"]:
            options["order"] = found["order"]              # a few dates that read both ways follow the dataset
    return mapping, options


KEYS = ("d", "product", "product_name", "brand", "category", "store", "region")


def check_more(dataset_id: str, src: Source) -> dict:
    """What a new file would add to a dataset, and whether it covers days that are already there. Changes nothing."""
    folder, meta = _parts(dataset_id)
    tmp = root() / f".check-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    con = duckdb.connect()
    try:
        got = _read(con, src, *_fit(con, src, meta), tmp / "new.parquet")
        dated = "d IS NOT NULL" if "date" in meta["roles"] else "true"
        con.execute(f"CREATE VIEW new AS SELECT * FROM read_parquet({lit(tmp / 'new.parquet')}) WHERE {dated} AND ({' OR '.join(f'{m} IS NOT NULL' for m in MEASURES)})")
        con.execute(f"CREATE VIEW old AS {_lines(folder, meta['parts'])}")
        usable, first, last = con.execute("SELECT count(*), min(d), max(d) FROM new").fetchone()
        if not usable:
            raise CantRead("None of the rows in this file can be used. Check that it has dates and numbers in the same columns as before")
        con.execute("CREATE TEMP TABLE met AS SELECT DISTINCT d, store, region FROM new")
        join = "a.d IS NOT DISTINCT FROM b.d AND a.store IS NOT DISTINCT FROM b.store AND a.region IS NOT DISTINCT FROM b.region"
        con.execute(f"CREATE TEMP TABLE hit AS SELECT a.* FROM old a SEMI JOIN met b ON {join}")
        there, days = con.execute("SELECT count(*), count(DISTINCT d) FROM hit").fetchone()
        same = con.execute(f"SELECT count(*) FROM (SELECT {', '.join(KEYS)} FROM new) a SEMI JOIN (SELECT DISTINCT {', '.join(KEYS)} FROM hit) b ON "
                           + " AND ".join(f"a.{k} IS NOT DISTINCT FROM b.{k}" for k in KEYS)).fetchone()[0] if there else 0
        inside = con.execute("SELECT count(*) FROM new a SEMI JOIN hit b ON " + join).fetchone()[0] if there else 0
        what = next((r for r in ("product", "product_name", "brand", "store") if r in meta["roles"]), None)
        known = con.execute(f"SELECT avg(CASE WHEN {what} IN (SELECT DISTINCT {what} FROM old WHERE {what} IS NOT NULL) THEN 1.0 ELSE 0 END) FROM new WHERE {what} IS NOT NULL").fetchone()[0] if what else None
        return {"rows": got["part"]["rows"] + got["part"]["bad"], "usable": usable, "first": first and str(first), "last": last and str(last), "have_first": meta["first"], "have_last": meta["last"],
                "overlap": {"days": days, "rows": there, "same": same} if there else None,
                "suggest": "replace" if there and same >= 0.5 * inside else "add", "stranger": known is not None and known < 0.1}
    finally:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)


def _again(folder: Path, meta: dict, parts: list[dict], tmp: Path) -> dict:
    """Build the dataset from these parts and put it in place of the old one. Readers see the old one until then."""
    for p in parts:
        if not (tmp / f"lines-{p['part']}.parquet").exists():
            (tmp / f"lines-{p['part']}.parquet").symlink_to(folder / f"lines-{p['part']}.parquet")
    con = duckdb.connect(str(tmp / "work.duckdb"))
    try:
        made = _build(con, tmp, parts, meta["roles"], meta["options"])
    finally:
        con.close()
    now = json.loads((folder / "meta.json").read_text())
    if now["loaded_at"] != meta["loaded_at"]:
        raise CantRead("Someone else changed this dataset at the same time. Try again")
    new = now | made | {"parts": parts, "files": [f for p in parts for f in p["files"]], "loaded_at": datetime.now().isoformat(timespec="milliseconds")}
    (tmp / "meta.json").write_text(json.dumps(new, indent=2, default=str))
    fresh = tmp / f"lines-{parts[-1]['part']}.parquet"
    for name in ([] if fresh.is_symlink() else [fresh.name]) + ["facts.parquet", "days.parquet", "meta.json"]:
        (tmp / name).replace(folder / name)
    return new


def add_more(dataset_id: str, src: Source, how: str, who: str = "", files: list[str] | None = None) -> dict:
    """Add a file to a dataset. how: "add" counts its rows beside the ones there, "replace" puts them in the place of
    earlier rows for the same days in the same shops."""
    if how not in ("add", "replace"):
        raise CantRead("Say whether to add to the days already there or replace them")
    folder, meta = _parts(dataset_id)
    tmp = root() / f".more-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    con = duckdb.connect()
    try:
        n = meta["parts"][-1]["part"] + 1
        got = _read(con, src, *_fit(con, src, meta), tmp / f"lines-{n}.parquet")
        part = {"part": n, "files": files or [p.name for p in src.paths], "by": who, "at": datetime.now().isoformat(timespec="milliseconds"), "replaces": how == "replace", **got["part"]}
        return _again(folder, meta, [*meta["parts"], part], tmp)
    finally:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)


def undo_more(dataset_id: str) -> dict:
    """Take the file added last out again."""
    folder, meta = _parts(dataset_id)
    if len(meta["parts"]) < 2:
        raise CantRead("Nothing has been added to this dataset since it was loaded")
    tmp = root() / f".more-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    try:
        new = _again(folder, meta, meta["parts"][:-1], tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    (folder / f"lines-{meta['parts'][-1]['part']}.parquet").unlink(missing_ok=True)
    return new


def choose_brands(dataset_id: str, brands: list[str]) -> dict:
    """Which brands are "ours" on the brand prices page. Kept with the dataset."""
    path = folder_of(dataset_id) / "meta.json"
    meta = json.loads(path.read_text())
    have = {b for (b,) in duckdb.execute(f"SELECT DISTINCT brand FROM read_parquet({lit(path.with_name('facts.parquet'))})").fetchall()} if "brand" in meta["dims"] else set()
    if unknown := [b for b in brands if b not in have]:
        raise CantRead(f"This dataset has no brand called {unknown[0]}")
    meta["ours"] = sorted(set(brands))
    new = path.with_name(".meta.json")
    new.write_text(json.dumps(meta, indent=2, default=str))
    new.replace(path)
    return meta


def remove(dataset_id: str) -> str:
    folder = folder_of(dataset_id)
    name = json.loads((folder / "meta.json").read_text())["name"]
    shutil.rmtree(folder)
    return name


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    for cmd in ("look", "add"):
        p = sub.add_parser(cmd)
        p.add_argument("files", nargs="+", type=Path)
        p.add_argument("--set", action="append", default=[], metavar="FIELD=COLUMN", help="correct a guess; FIELD= leaves it out")
        p.add_argument("--option", action="append", default=[], metavar="NAME=VALUE", help="order=day, start=2024-01-31, currency=£, wide_measure=sales")
        if cmd == "add":
            p.add_argument("--name", required=True)
    p = sub.add_parser("more", help="add files to a dataset that is already loaded")
    p.add_argument("dataset", help="its name or id")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--overlap", choices=("add", "replace"), help="what to do with days that are already there")
    p = sub.add_parser("undo", help="take the files added last out again")
    p.add_argument("dataset", help="its name or id")
    sub.add_parser("list")
    args = a.parse_args()
    if args.cmd == "list":
        for m in saved():
            print(f"{m['id']:<50} {m['used']:>12,} rows  {m['first'] or ''} to {m['last'] or ''}")
        return
    src = None
    try:
        if args.cmd in ("more", "undo"):
            found = [m for m in saved() if args.dataset in (m["id"], m["name"])]
            if len(found) != 1:
                raise CantRead(f"{'More than one' if found else 'No'} dataset is called {args.dataset}. Use its id from the list")
            which = found[0]
        if args.cmd == "undo":
            m = undo_more(which["id"])
            print(f"Took out {', '.join(which['parts'][-1]['files'])}. {m['name']} has {m['used']:,} rows, {m['first'] or ''} to {m['last'] or ''}")
            return
        for f in args.files:
            if not f.is_file():
                raise CantRead(f"{f} is not a file")
        src = Source(args.files)
        if args.cmd == "more":
            c = check_more(which["id"], src)
            print(f"{c['usable']:,} rows" + (f", {c['first']} to {c['last']}" if c["first"] else ""))
            if c["stranger"]:
                print("  Hardly anything in it is in this dataset already. Is it the right file?")
            if c["overlap"]:
                print(f"  {c['overlap']['rows']:,} rows are already there for the same {'days' if c['first'] else 'shops'}")
                if not args.overlap:
                    raise CantRead(f"Say what to do with them: --overlap replace or --overlap add. This file looks like \"{c['suggest']}\"")
            m = add_more(which["id"], src, args.overlap or "add")
            print(f"{m['name']} now has {m['used']:,} rows, {m['first'] or ''} to {m['last'] or ''}")
            return
        found = look(src)
        mapping = {r: m["column"] for r, m in found["mapping"].items()}
        for role, _, col in (s.partition("=") for s in args.set):
            mapping = {r: c for r, c in mapping.items() if c != col and r != role} | ({role: col} if col else {})
        options = found["options"] | dict(o.split("=", 1) for o in args.option)
        print(f"{found['rows']:,} rows" + (f", one column per {found['wide']['kind']}" if found["wide"] else ""))
        for role, col in mapping.items():
            sure = found["mapping"].get(role, {})
            print(f"  {ROLES.get(role, [role])[0]:<26} {col}" + ("   (please check)" if sure.get("column") == col and sure["confidence"] < SURE else ""))
        if args.cmd == "add":
            m = load(src, args.name, mapping, options)
            print(f"Loaded {m['used']:,} of {m['rows']:,} rows as {m['id']}")
            for x in m["left_out"]:
                print(f"  Left out: {x['rows']:,} rows {x['text']}")
            for n in m["notes"]:
                print(f"  {n}")
    except CantRead as e:
        raise SystemExit(f"Not loaded. {e}")
    finally:
        if src:
            src.tidy()


if __name__ == "__main__":
    main()
