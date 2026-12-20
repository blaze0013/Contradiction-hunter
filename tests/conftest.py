"""Keep all tests isolated from the user's real dotenv file and credentials."""
import os
import pytest
import src.config as config


@pytest.fixture(autouse=True)
def isolated_dotenv(tmp_path, monkeypatch):
    """Redirect dotenv to a synthetic path and restore any variables tests load."""
    monkeypatch.setattr(config, "DOTENV_PATH", tmp_path / ".env")
    for name in (*config.LLM_VARIABLES, "LLM_TIMEOUT_SECONDS", "CACHE_PATH", "OFFLINE_MODE",
                 "PYTHON_DOTENV_DISABLED", "EXTRA_TEST_OPTION"):
        # Register both initially present and initially absent names for restoration.
        monkeypatch.setenv(name, os.getenv(name, ""))
        monkeypatch.delenv(name, raising=False)
