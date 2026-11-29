import pytest
from tenacity import wait_none

from maguta.config import get_settings
from maguta.ingest import http


@pytest.fixture(autouse=True)
def _hermetic(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test from an empty directory so no developer ``.env`` leaks into settings."""
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
    for var in ("MAGUTA_USE_SYSTEM_TRUST_STORE", "MAGUTA_HTTP_USER_AGENT", "MAGUTA_DATA_DIR"):
        monkeypatch.delenv(var, raising=False)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep retry behaviour under test, without real backoff sleeps."""
    monkeypatch.setattr(http.get.retry, "wait", wait_none())
