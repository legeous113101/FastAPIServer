import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def enable_synthetic_data_for_isolated_tests(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "test")
    monkeypatch.setattr(settings, "synthetic_data_enabled", True)
