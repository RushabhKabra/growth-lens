"""Build the demo data and model once per test session."""
import pytest

from growthlens import config, generate, pipeline


@pytest.fixture(scope="session", autouse=True)
def model():
    if not (config.RAW_DIR / "syndicated_market.csv").exists():
        generate.main()
    pipeline.run()
    yield
