"""The app as another company: every file, market data only, and the barest file it accepts (tests/other_company.py)."""
import json
import os
import subprocess
import sys

import pytest

from growthlens import company, config

MODES = ("all", "market", "bare")
DEMO_NAMES = ("Maple", "Hearth", "Sunfield", "Prairie Oven", "Pantry Select", "Northway", "ValuMax", "Lakeshore", "Cedar Market",
              "White Loaf", "Buns", "Sourdough", "bread", "Bread", "bakery", "fictional", "synthetic demo", "Synthetic demo",
              "SYNTHETIC")


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    base = tmp_path_factory.mktemp("acme")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GL_")} | {"PYTHONPATH": str(config.ROOT)}
    procs = {m: subprocess.Popen([sys.executable, "-W", "ignore", str(config.ROOT / "tests" / "other_company.py"), str(config.RAW_DIR),
                                  str(base / m), m, str(base / f"{m}.json")], cwd=config.ROOT, env=env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for m in MODES}
    logs = {m: p.communicate(timeout=300)[0] for m, p in procs.items()}
    for m, p in procs.items():
        assert p.returncode == 0, f"{m}: {logs[m][-3000:]}"
    return {m: json.loads((base / f"{m}.json").read_text()) for m in MODES}


def status(run) -> dict:
    return {k: v[0] for k, v in run["get"].items() if v[0] != 200}


@pytest.mark.parametrize("mode", MODES)
def test_no_demo_names_anywhere(runs, mode):
    r = runs[mode]
    text = json.dumps([r["get"], r["decks"], r["pdf_text"], r["mcp"]])
    assert [n for n in DEMO_NAMES if n in text] == []
    assert "Acme Snacks Ltd" in r["mcp"] and any("Acme Snacks Ltd" in t for t in r["pdf_text"])


def test_with_every_file_every_page_answers(runs):
    assert status(runs["all"]) == {}
    co = runs["all"]["get"]["/api/filters"][1]["company"]
    assert co["missing"] == [] and co["premium_brand"] == "Acme Gold" and co["our_brands"] == ["Acme", "Acme Gold"]
    assert runs["all"]["get"]["/api/premium"][1]["brand"] == "Acme Gold"


def test_market_data_alone_is_enough_and_pages_name_the_missing_file(runs):
    assert status(runs["market"]) == {"/api/availability": 409, "/api/stores": 409, "/api/premium": 409}
    assert "store sales" in runs["market"]["get"]["/api/availability"][1]["detail"]
    a = runs["market"]["get"]["/api/assortment"][1]                        # no switching file: no claim about who keeps what
    assert not a["switching_known"] and "would lose $" not in " ".join(a["lines"]) and "up to $" in " ".join(a["lines"])


def test_same_numbers_with_or_without_the_other_files(runs):
    a, m = (runs[k]["get"]["/api/overview"][1] for k in ("all", "market"))
    assert a["our_dollars_l52"] == pytest.approx(m["our_dollars_l52"]) and a["our_yoy"] == pytest.approx(m["our_yoy"])


def test_a_file_without_promotions_or_distribution_is_not_read_as_none(runs):
    r = runs["bare"]
    assert status(r).keys() >= {"/api/promotions", "/api/promotions/portfolio", "/api/trade-spend", "/api/plan", "/api/opportunities",
                                "/api/assortment"}
    assert set(status(r).values()) == {409}
    said = " ".join(r["pdf_text"]) + json.dumps(r["decks"])
    assert "doesn't mark promotions" in said and "no distribution (%ACV)" in said
    for false_claim in ("No promotions of ours", "No listing gaps", "elasticity -", "Private label gained", "three asks"):
        assert false_claim not in said, false_claim
    assert r["get"]["/api/pricing"][1]["elasticity"] is None and r["get"]["/api/pricing"][1]["margin"] == {}
    assert all(len(v[1]) for v in r["decks"].values())
    assert r["get"]["/api/overview"][1]["pl_share_l52"] is None


@pytest.mark.parametrize("mode", MODES)
def test_everything_is_written_inside_the_company_folder(runs, mode):
    r = runs[mode]
    assert r["report_download"] == 200
    top = {f.split("/")[0] for f in r["files"]}
    assert {"reports", "exports", "uploads", "raw", "growth_lens.duckdb"} <= top
    assert sum(f.startswith("exports/decks/") for f in r["files"]) == 4


def test_before_any_data(runs):
    b = runs["all"]["before"]
    assert b["/api/overview"][0] == 409 and b["/api/hub/sources"][0] == 200 and b["/api/filters"][1]["company"]["empty"]
    assert b["no product list"][0] == 409 and "product list is empty" in b["no product list"][1]["detail"]
    assert b["pos first"][0] == 409 and "market data first" in b["pos first"][1]["detail"]


def test_a_company_folder_stays_out_of_the_published_code(tmp_path):
    with pytest.raises(ValueError, match="outside"):
        company.new(config.ROOT / "data" / "acme", "Acme")
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / "notes.txt").write_text("mine")
    with pytest.raises(ValueError, match="already has files"):
        company.new(tmp_path / "used", "Acme")
    assert (tmp_path / "used" / "notes.txt").read_text() == "mine"


def run_with(folder, module, *args):
    return subprocess.run([sys.executable, "-m", module, *args], cwd=config.ROOT, text=True, capture_output=True,
                          env={**os.environ, "GL_DATA_DIR": str(folder), "GL_DB_PATH": str(folder / "m.duckdb")})


def test_the_demo_generator_refuses_a_company_folder(tmp_path):
    folder = company.new(tmp_path / "acme", "Acme")
    r = run_with(folder, "growthlens.generate")
    assert r.returncode == 1 and "won't write into it" in r.stderr
    assert not (folder / "raw" / "syndicated_market.csv").exists()


def test_real_products_in_a_folder_without_company_json_are_not_labelled_demo(tmp_path):
    (tmp_path / "raw").mkdir()
    for f in ("syndicated_market.csv", "store_master.csv"):
        (tmp_path / "raw" / f).write_bytes((config.RAW_DIR / f).read_bytes())
    (tmp_path / "raw" / "product_master.csv").write_text(
        (config.RAW_DIR / "product_master.csv").read_text().replace("Maple Hearth", "Acme"))
    r = run_with(tmp_path, "growthlens.pipeline")
    assert r.returncode == 1 and "has no company.json" in r.stderr and not (tmp_path / "m.duckdb").exists()


def test_company_json_sets_assumptions_and_catches_typos(tmp_path):
    folder = company.new(tmp_path / "acme", "Acme")
    f = folder / "company.json"
    show = ("import sys; from growthlens import config; print(config.ASSUMPTIONS['gross_margin_pct'])")
    env = {**os.environ, "GL_DATA_DIR": str(folder)}
    f.write_text(json.dumps({"name": "Acme", "assumptions": {"gross_margin_pct": 0.42}}))
    r = subprocess.run([sys.executable, "-c", show], cwd=config.ROOT, env=env, text=True, capture_output=True)
    assert r.stdout.strip() == "0.42"
    f.write_text(json.dumps({"name": "Acme", "assumptions": {"gross_margin": 0.42}}))
    r = subprocess.run([sys.executable, "-c", show], cwd=config.ROOT, env=env, text=True, capture_output=True)
    assert r.returncode == 1 and "gross_margin isn't a setting" in r.stderr


def test_every_question_the_assistant_offers_works_here(runs):
    for mode, r in runs.items():
        assert len(r["offers"]) >= 5 and {q: s for q, s in r["offers"].items() if s != 200} == {}, mode
