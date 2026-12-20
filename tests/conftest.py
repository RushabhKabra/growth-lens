"""Tests run on their own copy of the demo data (a temp folder), so they never change
the data you demo with. Build the demo data and model once per test session."""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="growthlens-test-")
os.environ["GL_WARM"] = "0"
os.environ["GL_DATA_DIR"] = _TMP
os.environ["GL_DB_PATH"] = os.path.join(_TMP, "growth_lens.duckdb")
os.environ.setdefault("GL_AS_OF", "2026-12-20")

import pytest  # noqa: E402

from growthlens import config, generate, pipeline  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def model():
    generate.main()
    pipeline.run()
    yield
