"""KPI alerts: rules on sales, share, price and promotion results, checked against the model.

Rules live in config/alert_rules.json (edit the thresholds there). Each rule looks at one
metric for every member of one dimension (every retailer, every segment...) over the latest
N weeks against the same weeks a year earlier, like-for-like (v_sales_lfl).

Alerts keep a memory across checks in data/alert_register.json, keyed by rule and scope.
Status is tied to the data week, not to how often someone checks, so checking twice in a
week changes nothing:

- new           first fired in the latest data week
- ongoing       fired in an earlier data week and still firing
- acknowledged  someone took ownership (owner + note); stays so while it keeps firing
- cleared       no longer firing (cleared_week is set); fires again as new

Why: NIQ Discover (KPI alerts) and Crisp (Missions) both watch business KPIs; Growth Lens
only watched data quality (replica/recon.md, gap 1).
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
from datetime import datetime

import pandas as pd

from . import company, config, db

RULES_PATH = config.rules_path()
REGISTER_PATH = config.DATA_DIR / "alert_register.json"

METRICS = {
    "sales_yoy": "our sales against a year ago",
    "share_chg_pts": "our dollar share change, pts",
    "price_index": "our price index against the category (100 = same price)",
    "price_index_chg": "our price index change against a year ago, pts",
    "promo_net": "promotion margin after trade spend",
    "oos_lost": "sales lost to possible out-of-stocks (store POS)",
}
SALES_BY = {"banner", "segment", "region", "total"}
PROMO_BY = {"segment", "market"}
OOS_BY = {"banner", "market"}
_LOCK = threading.Lock()


# ------------------------------------------------------------------ rules
def validate(rule: dict) -> dict:
    """Return the rule with defaults filled in, or raise ValueError saying what is wrong."""
    r = {"weeks": 4, "min_dollars_ya": 0, "high": None, **rule}
    rid = r.get("id")
    if not rid or not isinstance(rid, str):
        raise ValueError("Every alert rule needs an id")
    if r.get("metric") not in METRICS:
        raise ValueError(f"Rule {rid}: metric must be one of {', '.join(METRICS)}")
    allowed = {"promo_net": PROMO_BY, "oos_lost": OOS_BY}.get(r["metric"], SALES_BY)
    if r.get("by") not in allowed:
        raise ValueError(f"Rule {rid}: by must be one of {', '.join(sorted(allowed))} for {r['metric']}")
    if r.get("op") not in ("<", ">"):
        raise ValueError(f"Rule {rid}: op must be < or >")
    if not isinstance(r.get("threshold"), (int, float)) or isinstance(r.get("threshold"), bool):
        raise ValueError(f"Rule {rid}: threshold must be a number")
    if isinstance(r["weeks"], bool) or not isinstance(r["weeks"], int) or not 1 <= r["weeks"] <= 52:
        raise ValueError(f"Rule {rid}: weeks must be a whole number from 1 to 52")
    if r["high"] is not None:
        if not isinstance(r["high"], (int, float)):
            raise ValueError(f"Rule {rid}: high must be a number")
        if (r["op"] == "<" and r["high"] > r["threshold"]) or (r["op"] == ">" and r["high"] < r["threshold"]):
            raise ValueError(f"Rule {rid}: high must be further past the threshold than the threshold itself")
    r.setdefault("label", f"{METRICS[r['metric']]}, by {r['by']}")
    return r


def load_rules(path=None) -> list[dict]:
    rules = json.loads((path or RULES_PATH).read_text())["rules"]
    out = [validate(r) for r in rules]
    ids = [r["id"] for r in out]
    if len(ids) != len(set(ids)):
        raise ValueError("Alert rule ids must be unique")
    return out


# ------------------------------------------------------------------ metrics
def _ratio(a, b) -> float:
    if a is None or b is None or pd.isna(a) or pd.isna(b) or not b:
        return math.nan
    return a / b


def sales_metrics(by: str, weeks: int, con=None) -> pd.DataFrame:
    """One row per scope member with sales_yoy, share_chg_pts, price_index and price_index_chg."""
    d = db.q("alert_metrics", con, by=by, weeks=weeks)
    if d.empty:
        return d
    pi = lambda o, ou, c, cu: _ratio(_ratio(o, ou), _ratio(c, cu)) * 100
    d["sales_yoy"] = [_ratio(a, b) - 1 for a, b in zip(d.our_dollars, d.our_dollars_ya)]
    d["cat_yoy"] = [_ratio(a, b) - 1 for a, b in zip(d.cat_dollars, d.cat_dollars_ya)]
    d["share_chg_pts"] = [(_ratio(o, c) - _ratio(oy, cy)) * 100 for o, c, oy, cy in
                          zip(d.our_dollars, d.cat_dollars, d.our_dollars_ya, d.cat_dollars_ya)]
    d["price_index"] = [pi(*r) for r in zip(d.our_dollars, d.our_units, d.cat_dollars, d.cat_units)]
    d["price_index_ya"] = [pi(*r) for r in zip(d.our_dollars_ya, d.our_units_ya, d.cat_dollars_ya, d.cat_units_ya)]
    d["price_index_chg"] = d.price_index - d.price_index_ya
    d["latest_week"] = d.latest_week.astype(str)
    return d


def promo_metrics(by: str, weeks: int) -> pd.DataFrame:
    from . import analytics
    p = analytics.promo_portfolio(weeks)
    rows = pd.DataFrame(p["pnl"].get("by_segment" if by == "segment" else "by_market", []))
    if rows.empty:
        return rows
    return rows.rename(columns={by: "scope", "net": "promo_net"})


def _fires(value: float, op: str, limit: float) -> bool:
    return not math.isnan(value) and (value < limit if op == "<" else value > limit)


def _fmt(metric: str, v: float) -> str:
    if metric == "sales_yoy":
        return f"{v * 100:+.1f}%"
    if metric in ("share_chg_pts", "price_index_chg"):
        return f"{v:+.1f} pts"
    if metric == "price_index":
        return f"{v:.0f}"
    return f"{'-' if v < 0 else ''}${abs(v):,.0f}"


def oos_metrics(by: str, weeks: int) -> pd.DataFrame:
    from . import availability
    return availability.alert_metrics(by, weeks)


def _message(rule: dict, row: dict) -> str:
    m, w = rule["metric"], rule["weeks"]
    scope = "All banners" if row["scope"] == "All" else row["scope"]
    v = _fmt(m, row[m])
    if m == "sales_yoy":
        return f"{scope}: our sales {v} against the same {w} weeks a year ago (category {_fmt(m, row['cat_yoy'])})."
    if m == "share_chg_pts":
        return f"{scope}: our dollar share {v} against the same {w} weeks a year ago, now {_ratio(row['our_dollars'], row['cat_dollars']) * 100:.1f}%."
    if m == "price_index":
        return f"{scope}: our price index is {v} against the category over the latest {w} weeks (100 = same price per unit)."
    if m == "price_index_chg":
        return (f"{scope}: our price index against the category moved {v} to {row['price_index']:.0f} "
                f"against the same {w} weeks a year ago. Part of this can be mix"
                f"{' or deals' if company.lacks('promotions') else ''}, not shelf price.")
    if m == "oos_lost":
        n, now = int(row.get("store_items", 0)), int(row.get("out_now", 0))
        still = f"; {now} still out in the latest week" if now else ""
        return (f"{scope}: about {v} of sales lost to empty or near-empty shelves in the latest {w} weeks, "
                f"{n} store-item{'s' if n != 1 else ''}{still}. See Availability.")
    return f"{scope}: promotions in the latest {w} weeks made {v} after trade spend over {int(row.get('events', 0))} events."


def check(rules: list[dict] | None = None) -> tuple[str | None, list[dict]]:
    """Evaluate every rule. Returns (latest data week, firing alerts). Does not touch the register."""
    rules = rules if rules is not None else load_rules()
    latest, firing, cache = None, [], {}
    con = db.connect(read_only=True)
    try:
        for r in rules:
            kind = r["metric"] if r["metric"] in ("promo_net", "oos_lost") else "sales"
            k = (kind, r["by"], r["weeks"])
            if k not in cache:
                cache[k] = (promo_metrics(r["by"], r["weeks"]) if kind == "promo_net"
                            else oos_metrics(r["by"], r["weeks"]) if kind == "oos_lost"
                            else sales_metrics(r["by"], r["weeks"], con))
            df = cache[k]
            if kind == "sales" and len(df):
                latest = latest or df.latest_week.iloc[0]
            for row in df.to_dict("records"):
                if r["min_dollars_ya"] and not (row.get("our_dollars_ya", math.inf) >= r["min_dollars_ya"]):
                    continue
                raw = row.get(r["metric"])
                v = math.nan if raw is None or pd.isna(raw) else float(raw)
                if not _fires(v, r["op"], r["threshold"]):
                    continue
                high = r["high"] is not None and _fires(v, r["op"], r["high"])
                firing.append({"alert_key": alert_key(r["id"], row["scope"]), "rule_id": r["id"],
                               "label": r["label"], "metric": r["metric"], "by": r["by"], "scope": row["scope"],
                               "value": v, "threshold": r["threshold"], "severity": "high" if high else "medium",
                               "message": _message(r, row)})
        if latest is None:
            row = con.execute("SELECT max(week_ending) FROM v_sales_lfl").fetchone()
            latest = str(row[0]) if row and row[0] else None
    finally:
        con.close()
    return latest, firing


# ------------------------------------------------------------------ register
def alert_key(rule_id: str, scope: str) -> str:
    return hashlib.sha1(f"{rule_id}|{scope}".encode()).hexdigest()[:12]


def _load() -> dict:
    return json.loads(REGISTER_PATH.read_text()) if REGISTER_PATH.exists() else {}


def _save(reg: dict) -> None:
    REGISTER_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTER_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, indent=1, sort_keys=True))
    tmp.replace(REGISTER_PATH)


def sync(latest: str | None, firing: list[dict]) -> list[dict]:
    """Record this check in the register; return the firing alerts with status columns added."""
    with _LOCK:
        reg = _load()
        present = set()
        for a in firing:
            k = a["alert_key"]
            present.add(k)
            e = reg.get(k)
            if e is None or e.get("status") == "cleared":
                e = reg[k] = {"rule_id": a["rule_id"], "scope": a["scope"], "first_week": latest, "status": "new",
                              "owner": None, "note": None, "acknowledged_at": None, "fired_before": e is not None}
            elif e["status"] != "acknowledged":
                e["status"] = "new" if e["first_week"] == latest else "ongoing"
            e.pop("cleared_week", None)
            e.update(last_week=latest, value=a["value"], severity=a["severity"], message=a["message"], label=a["label"])
        for k, e in reg.items():
            if k not in present and e.get("status") != "cleared":
                e.update(status="cleared", cleared_week=latest)
        _save(reg)
    keep = ("status", "first_week", "owner", "note", "acknowledged_at", "fired_before")
    return [{**a, **{c: reg[a["alert_key"]].get(c) for c in keep}} for a in firing]


def acknowledge(key: str, owner: str, note: str = "") -> dict:
    owner = (owner or "").strip()[:80]
    if not owner:
        raise ValueError("Owner is required")
    with _LOCK:
        reg = _load()
        if key not in reg:
            raise KeyError(key)
        if reg[key]["status"] == "cleared":
            raise ValueError("This alert has cleared; there is nothing to acknowledge")
        reg[key].update(status="acknowledged", owner=owner, note=(note or "").strip()[:300] or None,
                        acknowledged_at=datetime.now().isoformat(timespec="seconds"))
        _save(reg)
    return {"alert_key": key, **reg[key]}


def counts() -> dict:
    out: dict[str, int] = {}
    for e in _load().values():
        out[e["status"]] = out.get(e["status"], 0) + 1
    return out


SEVERITY_ORDER = {"high": 0, "medium": 1}


def evaluate() -> dict:
    """Check every rule, update the register, and return what the app and the report show."""
    rules = load_rules()
    latest, firing = check(rules)
    alerts = sync(latest, firing)
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["status"] == "acknowledged", a["rule_id"], a["scope"]))
    cleared = sorted(({"alert_key": k, **e} for k, e in _load().items() if e.get("status") == "cleared"),
                     key=lambda e: e.get("cleared_week") or "", reverse=True)[:20]
    return {"latest_week": latest, "alerts": alerts, "cleared": cleared, "counts": counts(),
            "rules": rules, "rules_file": config.rel(RULES_PATH)}


if __name__ == "__main__":
    out = evaluate()
    print(f"KPI alerts, data to week ending {out['latest_week']}:")
    for a in out["alerts"]:
        print(f"  [{a['severity']:6}] [{a['status']:12}] {a['message']}")
    if not out["alerts"]:
        print("  none firing")
