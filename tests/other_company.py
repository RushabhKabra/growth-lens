"""Run the whole app as a different (invented) company, and write what it answered to a JSON file.

A separate program because the data folder is fixed when growthlens is imported. test_other_company.py
runs it; by hand:  python tests/other_company.py DEMO_RAW_FOLDER NEW_FOLDER all|market|bare OUT.json

all     every file, with a premium brand set
market  the market data and product list only
bare    the least the app accepts: the required market columns only, one brand of ours, no private
        label, a region the holiday calendar doesn't know, and no optional product columns

The numbers are the demo's, with every company, brand, retailer and segment renamed, loaded the way a
person would: make the folder, fill in the product list, then upload each file on Sources and mapping.
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

RENAMED = {"Maple Hearth Bakeries": "Acme Snacks Ltd", "Maple Hearth": "Acme", "Hearthstone": "Acme Gold",
           "Sunfield": "Rival A", "Prairie Oven": "Rival B", "Pantry Select": "Own Label",
           "Northway Grocers": "FoodCo", "ValuMax": "SaveCo", "Lakeshore Foods": "LakeCo", "Cedar Market": "TreeCo",
           "White Loaf": "Potato Chips", "Whole Wheat Loaf": "Tortilla Chips", "Multigrain Loaf": "Corn Puffs",
           "Sourdough": "Kettle Chips", "Ancient Grains": "Veggie Chips", "Hamburger Buns": "Party Mix",
           "Hot Dog Buns": "Pretzels", "Bagels": "Popcorn", "English Muffins": "Rice Cakes",
           "White Sandwich Loaf": "Potato Chips", "100% Whole Wheat Loaf": "Tortilla Chips", " Loaf ": " ",
           "Sliced Bread": "Snacks", "Buns & Rolls": "Snacks", "Breakfast Bakery": "Snacks"}
FILES = [("syndicated", "syndicated_market.csv"), ("pos", "pos_store_weekly.csv"), ("shipments", "shipments.xlsx"),
         ("panel", "panel_brand.csv"), ("switching", "panel_switching.csv")]


def rename(text: str) -> str:
    for a in sorted(RENAMED, key=len, reverse=True):
        text = text.replace(a, RENAMED[a]).replace(a.upper(), RENAMED[a].upper())
    return text


def main(demo: Path, folder: Path, mode: str, out: Path) -> None:
    from growthlens.company import main as setup          # paths aren't used by this command
    assert setup(["new", str(folder), "--name", RENAMED["Maple Hearth Bakeries"]]
                 + (["--premium", "Acme Gold"] if mode == "all" else [])) == 0
    for m in [m for m in sys.modules if m.startswith("growthlens")]:
        del sys.modules[m]                                # import it again, on the new folder
    os.environ.update(GL_DATA_DIR=str(folder), GL_WARM="0", GL_AS_OF="2026-12-20")
    os.environ.pop("GL_DB_PATH", None)
    import pandas as pd
    from fastapi.testclient import TestClient

    from api.main import app
    from growthlens import config, mapping

    from reportlab.platypus import Paragraph
    printed: list[str] = []                               # every piece of text put into the PDF reports
    write = Paragraph.__init__
    Paragraph.__init__ = lambda self, text, *a, **k: (printed.append(str(text)), write(self, text, *a, **k))[1]

    got: dict = {"before": {}, "get": {}, "load": {}}
    with TestClient(app, raise_server_exceptions=False) as c:
        for p in ("/api/health", "/api/filters", "/api/hub/sources", "/api/overview"):
            r = c.get(p)
            got["before"][p] = [r.status_code, r.json()]

        def load(source: str, name: str, body: bytes):
            up = c.post("/api/hub/preview", files={"file": (name, body)}).json()
            r = c.post("/api/hub/commit", json={
                "upload_id": up["upload_id"], "filename": name, "source_type": source,
                "mapping": {f: m["column"] for f, m in up["proposal"]["mapping"].items()}})
            return [r.status_code, r.json()]

        def renamed_file(name: str) -> bytes:
            if name.endswith(".csv"):
                return rename((demo / name).read_text()).encode()
            buf = io.BytesIO()
            pd.read_excel(demo / name, dtype=str).map(lambda v: rename(v) if isinstance(v, str) else v).to_excel(buf, index=False)
            return buf.getvalue()

        market = renamed_file("syndicated_market.csv")
        if mode == "bare":
            m = pd.read_csv(io.BytesIO(market), dtype=str)[["Market", "UPC", "Period Ending", "Dollar Sales", "Unit Sales"]]
            m["Market"] = m.Market.str.replace(" - West", " - Prairies")
            market = m.to_csv(index=False).encode()
        got["before"]["no product list"] = load("syndicated", "market.csv", market)
        for name in ("product_master.csv", "store_master.csv"):
            if mode == "all" or name.startswith("product"):
                (config.RAW_DIR / name).write_text(rename((demo / name).read_text()))
        if mode == "bare":
            p = pd.read_csv(config.RAW_DIR / "product_master.csv", dtype=str)
            p["is_ours"], p["is_private_label"] = (p.brand == "Acme").astype(str), "False"
            p[["upc", "description", "brand", "segment", "is_ours", "is_private_label"]].to_csv(
                config.RAW_DIR / "product_master.csv", index=False)
        if mode == "all":
            got["before"]["pos first"] = load("pos", "stores.csv", renamed_file("pos_store_weekly.csv"))
        for source, name in FILES[:None if mode == "all" else 1]:
            got["load"][source] = load(source, name, market if source == "syndicated" else renamed_file(name))

        fx = c.get("/api/filters").json()
        paths = sorted({r.path for r in app.routes if "GET" in getattr(r, "methods", ()) and r.path.startswith("/api")
                        and "{" not in r.path and "auth" not in r.path and r.path not in ("/api/deck", "/api/quality/stream", "/api/datasets/view", "/api/datasets/report")})
        paths += [f"/api/assortment?banner={b}" for b in fx["banners"]]
        paths += [f"/api/pricing?brand={b}&segment={s}" for b, s in (x.split("|") for x in fx["our_segments"])]
        paths += [f"/api/quality/stream?banner={b}&region={r}" for b, r in (m.split(" - ") for m in fx["markets"][:2])]
        for q in ("our sales by retailer", "Acme Gold sales in 2026", "acme snacks ltd share last 13 weeks", "are we doing better or worse than the market", "how are Acme Gold sales in March 2026"):
            r = c.post("/api/ask", json={"question": q})
            got["get"][f"ask: {q}"] = [r.status_code, r.json()]
        from growthlens import askpages, nlq
        offered = [q for _k, q in askpages.catalogue(nlq._vocab())]
        got["offers"] = {q: c.post("/api/ask", json={"question": q}).status_code for q in offered}
        for p in paths:
            r = c.get(p)
            got["get"][p] = [r.status_code, r.json() if "json" in r.headers["content-type"] else r.text]

        for p in ("/api/report", "/api/powerbi"):
            r = c.post(p)
            got["get"][f"POST {p}"] = [r.status_code, r.json()]
        rep = got["get"]["POST /api/report"][1]
        got["report_download"] = c.get(f"/api/files/{rep['pdf']}").status_code if "pdf" in rep else None
        got["decks"] = {}
        from pptx import Presentation
        for b in fx["banners"]:
            r = c.get(f"/api/deck?banner={b}")
            got["decks"][b] = [r.status_code, r.text if r.status_code != 200 else [
                t for s in Presentation(io.BytesIO(r.content)).slides
                for t in [sh.text_frame.text for sh in s.shapes if sh.has_text_frame] + [s.notes_slide.notes_text_frame.text]]]
    got["pdf_text"] = printed
    got["files"] = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
    from growthlens import mcp_server
    got["mcp"] = mcp_server._about()
    got["sources"] = list(mapping.SCHEMAS)
    out.write_text(json.dumps(got, default=str))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3], Path(sys.argv[4]))
