"""Product attributes: the team's own tags on products (better-for-you, breakfast, new this year).

A product can carry any number of tags. Tags live in data/product_attributes.json, outside the
DuckDB model, so rebuilding the model never wipes them. Pages take a tag as a filter
(`attr=<name>`) and Sales can break down by tag.

The first time the file doesn't exist it is created with a few starter tags built from segments,
marked as starters so nobody mistakes them for retailer data.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime

from . import config
from .db import connect

PATH = config.DATA_DIR / "product_attributes.json"
MAX_TAGS = 30
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &/+'().-]{0,39}$")
RESERVED = {"all", "no tag"}
_LOCK = threading.Lock()

STARTERS = [
    ("Better-for-you", "Whole grain, multigrain, ancient grains and sourdough.",
     {"Whole Wheat Loaf", "Multigrain Loaf", "Ancient Grains", "Sourdough"}),
    ("Breakfast", "Bagels and English muffins.", {"Bagels", "English Muffins"}),
    ("Barbecue season", "Buns that sell with grilling weather.", {"Hamburger Buns", "Hot Dog Buns"}),
]


def products() -> list[dict]:
    con = connect(read_only=True)
    try:
        df = con.execute("SELECT upc, description, brand, segment, is_ours, is_private_label "
                         "FROM dim_product ORDER BY is_ours DESC, brand, segment, description").df()
    finally:
        con.close()
    return df.to_dict(orient="records")


def _starter() -> dict:
    ps = products()
    tags = [{"name": n, "description": d, "starter": True,
             "upcs": sorted(p["upc"] for p in ps if p["segment"] in segs)} for n, d, segs in STARTERS]
    return {"attributes": [t for t in tags if t["upcs"]],       # another category: start with no tags
            "updated_at": None, "updated_by": None}


def load() -> dict:
    if PATH.exists():
        return json.loads(PATH.read_text())
    reg = _starter()
    _save(reg)
    return reg


def _save(reg: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, indent=1))
    tmp.replace(PATH)


def _find(reg: dict, name: str) -> dict | None:
    return next((a for a in reg["attributes"] if a["name"].lower() == name.lower()), None)


def _stamp(reg: dict, who: str) -> None:
    reg["updated_at"] = datetime.now().isoformat(timespec="seconds")
    reg["updated_by"] = who


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not NAME_RE.match(name) or name.lower() in RESERVED:
        raise ValueError("A tag name is 1 to 40 letters, numbers, spaces or & / + ' ( ) . - and can't be 'All' or 'No tag'")
    return name


def names() -> list[str]:
    return [a["name"] for a in load()["attributes"]]


def members(name: str) -> list[str]:
    """UPCs carrying this tag. Raises ValueError for an unknown tag."""
    a = _find(load(), name)
    if a is None:
        raise ValueError(f"Unknown tag '{name}'")
    return list(a["upcs"])


def pairs() -> tuple[list[str], list[str]]:
    """(upcs, names) in parallel, one pair per product-tag, for SQL that breaks down by tag."""
    ups, ns = [], []
    for a in load()["attributes"]:
        for u in a["upcs"]:
            ups.append(u)
            ns.append(a["name"])
    return ups, ns


def overview() -> dict:
    reg = load()
    ps = products()
    tags = {p["upc"]: [] for p in ps}
    for a in reg["attributes"]:
        for u in a["upcs"]:
            tags.setdefault(u, []).append(a["name"])
    ours = {p["upc"] for p in ps if p["is_ours"]}
    return {
        "attributes": [{"name": a["name"], "description": a.get("description", ""), "starter": a.get("starter", False),
                        "products": len(a["upcs"]), "our_products": len(set(a["upcs"]) & ours)}
                       for a in reg["attributes"]],
        "products": [{**p, "tags": tags.get(p["upc"], [])} for p in ps],
        "updated_at": reg.get("updated_at"), "updated_by": reg.get("updated_by"),
    }


def create(name: str, description: str, who: str) -> dict:
    name = clean_name(name)
    description = " ".join((description or "").split())[:200]
    with _LOCK:
        reg = load()
        a = _find(reg, name)
        if a is not None:
            raise ValueError(f"There is already a tag called '{a['name']}'")
        if len(reg["attributes"]) >= MAX_TAGS:
            raise ValueError(f"At most {MAX_TAGS} tags")
        a = {"name": name, "description": description, "starter": False, "upcs": []}
        reg["attributes"].append(a)
        _stamp(reg, who)
        _save(reg)
    return a


def assign(name: str, upcs: list[str], on: bool, who: str) -> dict:
    """Add (on=True) or remove these products from a tag."""
    known = {p["upc"] for p in products()}
    bad = [u for u in upcs if u not in known]
    if bad or not upcs:
        raise ValueError(f"Unknown product: {', '.join(bad[:3])}" if bad else "No products given")
    with _LOCK:
        reg = load()
        a = _find(reg, name)
        if a is None:
            raise ValueError(f"Unknown tag '{name}'")
        s = set(a["upcs"])
        s = s | set(upcs) if on else s - set(upcs)
        a["upcs"] = sorted(s)
        a["starter"] = False
        _stamp(reg, who)
        _save(reg)
    return a


def delete(name: str, who: str) -> None:
    with _LOCK:
        reg = load()
        a = _find(reg, name)
        if a is None:
            raise ValueError(f"Unknown tag '{name}'")
        reg["attributes"].remove(a)
        _stamp(reg, who)
        _save(reg)


def sql_filter(attr: str) -> list[str]:
    """The `$attr_upcs` parameter for a query filtered to one tag. [''] means no filter ('All').
    DuckDB can't type an empty list parameter, so a tag with no products yet becomes a UPC
    that can't exist, which matches nothing (not [''], which would mean everything)."""
    if attr == "All":
        return [""]
    return members(attr) or ["(no products)"]
