"""Growth Lens API (FastAPI). Thin layer: every endpoint calls growthlens.* and returns JSON.

Run:  uvicorn api.main:app --reload --port 8000
"""
from __future__ import annotations

import json
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from growthlens import analytics, config, mapping, nlq, pipeline, powerbi, report

@asynccontextmanager
async def lifespan(_app):
    if not config.DB_PATH.exists():   # first start: build the model from the raw files
        pipeline.run()
    yield


app = FastAPI(title="Growth Lens API", version="0.4.0", lifespan=lifespan,
              description=f"{config.SYNTHETIC_LABEL} All endpoints are read-only except the pipeline, "
                          "report and export runners.")

PENDING = config.DATA_DIR / "pending"


@app.get("/api/health")
def health():
    return {"ok": True, "db": config.DB_PATH.exists(), "label": config.SYNTHETIC_LABEL}


@app.get("/api/filters")
def filters():
    return analytics.filters()


@app.get("/api/overview")
def overview():
    return analytics.overview()


@app.get("/api/sales")
def sales(dim: str = "brand", scope: str = "ours", brand: str = "All"):
    if dim not in ("brand", "banner", "region", "segment", "product"):
        raise HTTPException(400, "dim must be brand, banner, region, segment or product")
    return analytics.sales(dim, scope, brand)


@app.get("/api/share")
def share(segment: str = "All", region: str = "All"):
    return analytics.share(segment, region)


@app.get("/api/pricing")
def pricing(brand: str = "Maple Hearth", segment: str = "White Loaf"):
    return analytics.pricing(brand, segment)


@app.get("/api/promotions")
def promotions(brand: str = "Maple Hearth", segment: str = "Hamburger Buns", market: str = "Northway Grocers - Ontario"):
    return analytics.promotions(brand, segment, market)


@app.get("/api/promotions/portfolio")
def promotions_portfolio():
    return analytics.promo_portfolio(52)["summary"]


@app.get("/api/quality")
def quality():
    return analytics.quality()


class Ack(BaseModel):
    issue_key: str
    owner: str
    note: str = ""


@app.post("/api/quality/ack")
def quality_ack(body: Ack):
    from growthlens import register
    try:
        return register.acknowledge(body.issue_key, body.owner, body.note)
    except KeyError:
        raise HTTPException(404, "Unknown issue")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/quality/stream")
def quality_stream(banner: str, region: str):
    return analytics.recon_stream(banner, region)


@app.get("/api/sql/{name}")
def sql_source(name: str):
    """The SQL behind a screen, so reviewers can read it. Only files in sql/ are served."""
    candidates = [config.SQL_DIR / "analytics" / f"{name}.sql", config.SQL_DIR / f"{name}.sql"]
    path = next((p for p in candidates if p.is_file() and p.resolve().is_relative_to(config.SQL_DIR.resolve())), None)
    if path is None:
        raise HTTPException(404, "No such SQL file")
    return {"name": name, "path": str(path.relative_to(config.ROOT)), "sql": path.read_text()}


@app.post("/api/pipeline/run")
def run_pipeline():
    return pipeline.run()


@app.get("/api/panel")
def panel():
    return analytics.panel()


@app.get("/api/opportunities")
def opportunities(limit: int = 25):
    return analytics.opportunities(limit)


class Ask(BaseModel):
    question: str
    sql: str | None = None


@app.post("/api/ask")
def ask(body: Ask):
    try:
        return nlq.ask(body.question, body.sql)
    except nlq.UnsafeSQL as e:
        raise HTTPException(400, f"Blocked: {e}")
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # bad SQL from a user edit
        raise HTTPException(400, f"Query failed: {e}")


@app.post("/api/report")
def run_report():
    return report.run()


@app.get("/api/report/latest")
def report_latest():
    p = config.REPORT_DIR / "latest.json"
    return json.loads(p.read_text()) if p.exists() else {}


@app.post("/api/powerbi")
def run_powerbi():
    return powerbi.run()


@app.get("/api/files/{path:path}")
def download(path: str):
    """Serves report and export files only."""
    target = (config.ROOT / path).resolve()
    allowed = [config.REPORT_DIR.resolve(), config.EXPORT_DIR.resolve()]
    if not any(target.is_relative_to(a) for a in allowed) or not target.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(target, filename=target.name)


# ------------------------------------------------------------------ data hub (A)
@app.get("/api/hub/sources")
def hub_sources():
    saved = [json.loads(p.read_text()) for p in sorted(config.MAPPING_DIR.glob("*.json"))]
    q = analytics.quality()
    return {"loads": q["loads"], "mappings": [{"source_type": m["source_type"], "signature": m["signature"],
                                               "columns": m["columns"], "saved_at": m.get("saved_at"),
                                               "mapping": m["mapping"]} for m in saved],
            "schemas": {k: list(v) for k, v in mapping.SCHEMAS.items()}, "required": mapping.REQUIRED}


@app.post("/api/hub/preview")
async def hub_preview(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".csv", ".xlsx"):
        raise HTTPException(400, "Upload a .csv or .xlsx file")
    PENDING.mkdir(parents=True, exist_ok=True)
    upload_id = uuid.uuid4().hex[:10]
    dest = PENDING / f"{upload_id}{suffix}"
    with dest.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    df = mapping.read_any(dest)
    cols = list(df.columns)
    saved = mapping.load_saved(cols)
    proposal = saved or mapping.detect(cols)
    return {"upload_id": upload_id, "filename": file.filename, "rows": len(df), "columns": cols,
            "sample": df.head(5).fillna("").to_dict(orient="records"),
            "proposal": proposal, "saved_mapping_found": saved is not None}


class Commit(BaseModel):
    upload_id: str
    filename: str
    source_type: str
    mapping: dict[str, str]   # canonical field -> file column


@app.post("/api/hub/commit")
def hub_commit(body: Commit):
    src = next(PENDING.glob(f"{body.upload_id}.*"), None)
    if src is None:
        raise HTTPException(404, "Upload expired; upload the file again")
    if body.source_type not in mapping.SCHEMAS:
        raise HTTPException(400, "Unknown source type")
    missing = [f for f in mapping.REQUIRED[body.source_type] if f not in body.mapping]
    if missing:
        raise HTTPException(400, f"Map the required fields first: {', '.join(missing)}")
    cols = list(mapping.read_any(src).columns)
    proposal = {"source_type": body.source_type, "missing_required": [], "unmapped_columns": [],
                "mapping": {f: {"column": c, "confidence": 1.0} for f, c in body.mapping.items()}, "score": 1.0}
    mapping.save_mapping(cols, proposal)
    dest_dir = config.UPLOAD_DIR / body.source_type
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch for ch in Path(body.filename).stem if ch.isalnum() or ch in "-_")[:40] or "upload"
    dest = dest_dir / f"{safe_name}_{body.upload_id}{src.suffix}"
    shutil.move(src, dest)
    try:
        result = pipeline.run()
    except Exception as e:
        shutil.move(dest, src)  # roll back: the file stays pending, the model is untouched
        raise HTTPException(400, f"Load failed, nothing changed: {e}")
    return {"saved_to": config.rel(dest), "pipeline": result}
