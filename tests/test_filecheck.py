"""Real files: say what would be left out before loading, and keep them out of the public repository."""
import subprocess

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import config, db, filecheck, mapping, pipeline, weekly

client = TestClient(app)
POS = {"BANNER": "LAKESHORE FOODS", "STORE_NBR": "LON002", "PROVINCE": "ON", "ITEM_UPC": "06234500107",
       "WK_END_DT": "2026-12-12", "POS_QTY": "5", "POS_AMT": "17.45"}


def pos(tmp_path, *changes, name="real.csv"):
    path = tmp_path / name
    pd.DataFrame([{**POS, **c} for c in changes]).to_csv(path, index=False)
    return path


def check(path):
    mapped, prop = mapping.map_file(path, "pos", save=False)
    return filecheck.check(mapped, prop["source_type"])


@pytest.mark.parametrize("source", list(pipeline.DEFAULT_FILES))
def test_demo_files_pass_apart_from_their_planted_errors(source):
    mapped, _ = mapping.map_file(config.RAW_DIR / pipeline.DEFAULT_FILES[source], source, save=False)
    r = filecheck.check(mapped, source)
    assert r["usable"] == r["rows"], r["problems"]


@pytest.mark.parametrize("change,said,example", [
    ({"BANNER": "SOMEONE NEW"}, "retailer the app doesn't know", "SOMEONE NEW"),
    ({"PROVINCE": "Ontario"}, "two-letter code", "Ontario"),
    ({"ITEM_UPC": "999999999999"}, "isn't in the product list", "999999999999"),
    ({"WK_END_DT": "2026-12-13"}, "doesn't end on a Saturday", "2026-12-13"),
    ({"WK_END_DT": "2026-12-26"}, "outside the weeks in the market data", "2026-12-26"),
    ({"WK_END_DT": "week 50"}, "no week the app can read", None),
    ({"POS_QTY": "n/a"}, "no readable unit count", None),
])
def test_each_reason_a_row_would_vanish_is_named(tmp_path, change, said, example):
    r = check(pos(tmp_path, {}, change))
    assert (r["rows"], r["usable"], len(r["problems"])) == (2, 1, 1), r
    assert said in r["problems"][0]["text"]
    assert r["problems"][0]["examples"] == ([example] if example else [])


def test_command_line_check_changes_nothing(tmp_path, capsys):
    before = sorted(p.name for p in config.MAPPING_DIR.iterdir())
    path = pos(tmp_path, {}, {"BANNER": "SOMEONE NEW"})
    path.write_text(path.read_text().replace("POS_AMT", "POS_AMT_NET"))      # a layout never seen before
    assert filecheck.main([str(path)]) == 1
    out = capsys.readouterr().out
    assert "1 of 2 rows can be used" in out and "SOMEONE NEW" in out
    assert "17.45" not in out                                                 # never the sales figures
    assert sorted(p.name for p in config.MAPPING_DIR.iterdir()) == before


def body(path):
    with path.open("rb") as fh:
        p = client.post("/api/hub/preview", files={"file": (path.name, fh, "text/csv")}).json()
    return {"upload_id": p["upload_id"], "filename": path.name, "source_type": "pos",
            "mapping": {f: m["column"] for f, m in p["proposal"]["mapping"].items()}}


def test_a_file_with_no_usable_row_is_refused_and_the_model_is_untouched(tmp_path):
    b = body(pos(tmp_path, {"BANNER": "SOMEONE NEW"}))
    assert client.post("/api/hub/check", json=b).json()["usable"] == 0
    built = config.DB_PATH.stat().st_mtime
    r = client.post("/api/hub/commit", json=b)
    assert r.status_code == 400 and "SOMEONE NEW" in r.json()["detail"]
    assert config.DB_PATH.stat().st_mtime == built


def test_a_column_that_is_not_in_the_file_is_a_clear_error(tmp_path):
    b = body(pos(tmp_path, {}))
    b["mapping"]["units"] = "Nope"
    r = client.post("/api/hub/check", json=b)
    assert r.status_code == 400 and "units" in r.json()["detail"]


def test_monday_run_leaves_an_unusable_file_in_the_inbox(tmp_path):
    config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
    path = pos(config.INBOX_DIR, {"BANNER": "SOMEONE NEW"}, name="new_retailer.csv")
    try:
        out = weekly.sort_inbox()
        assert out["loaded"] == [] and "SOMEONE NEW" in out["needs_mapping"][0]["reason"]
        assert path.exists()
    finally:
        path.unlink()


def test_rows_that_reach_no_page_are_in_the_data_health_log(tmp_path):
    """One good row and one from an unknown retailer: the log names it, instead of calling its weeks missing."""
    dest = config.UPLOAD_DIR / "pos"
    dest.mkdir(parents=True, exist_ok=True)
    path = pos(dest, {}, {"BANNER": "SOMEONE NEW"}, name="mixed.csv")
    try:
        pipeline.run()
        con = db.connect(read_only=True)
        rows = con.execute("SELECT check_name, rows_affected FROM dq_issues WHERE entity LIKE 'SOMEONE NEW%'").fetchall()
        con.close()
        assert rows == [("rows_not_used", 1)]
    finally:
        path.unlink()
        pipeline.run()


@pytest.mark.parametrize("path,ignored", [
    ("real.csv", True), ("real.xlsx", True), ("docs/real.xls", True), ("data/inbox/real.csv", True),
    ("data/sku_aliases.csv", True), ("data/tuned.json", True), ("data/anything.txt", True), ("data/raw/product_master.csv", True),
    ("config/sku_aliases.csv", False), ("data/reference/weather_daily.csv", False), ("replica/features.csv", False)])
def test_git_ignores_data_files_wherever_they_are_saved(path, ignored):
    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=config.ROOT)
    if r.returncode not in (0, 1):
        pytest.skip("not a git checkout")
    assert (r.returncode == 0) is ignored
