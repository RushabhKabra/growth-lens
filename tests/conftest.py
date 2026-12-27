"""Tests run on their own copy of the demo data (a temp folder), so they never change
the data you demo with. Build the demo data and model once per test session."""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="growthlens-test-")
os.environ["GL_WARM"] = "0"
os.environ["GL_DATA_DIR"] = _TMP
os.environ["GL_DB_PATH"] = os.path.join(_TMP, "growth_lens.duckdb")
os.environ.setdefault("GL_AS_OF", "2026-12-20")

if os.getenv("GL_TEST_SHARED"):                           # run any of these tests as one of several API servers would (tests/pg.py)
    import atexit

    from pg import new_database, server
    _pg = server()
    os.environ["GL_STATE_URL"] = new_database(_pg.__enter__())
    os.environ["GL_LOCAL_DIR"] = os.path.join(_TMP, "local")
    atexit.register(_pg.__exit__, None, None, None)

import pytest  # noqa: E402

from growthlens import generate, pipeline  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def model():
    generate.main()
    pipeline.run()
    yield


@pytest.fixture(autouse=True)
def no_fitted_promo_priors(monkeypatch, tmp_path):
    """Tests see the planner's assumptions (lift holds, no traffic) whether or not a fitted
    growthlens/priors/promo_priors.json is on this machine. Tests of the fitted path set their own."""
    from growthlens import frat
    monkeypatch.setattr(frat, "OUT_JSON", tmp_path / "no_promo_priors.json")
