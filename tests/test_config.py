"""Synthetic dotenv tests: BOM, override priority, working directory, and safe CLI output."""
from pathlib import Path
from types import SimpleNamespace
import src.config as config
import src.llm_client as llm_client

SYNTHETIC_ENV = ("LLM_BASE_URL=https://synthetic-provider.invalid/v1\n"
                 "LLM_MODEL=synthetic-dotenv-model\n"
                 "LLM_API_KEY=synthetic-dotenv-credential\n")


def test_root_path_is_resolved_from_module():
    assert config.ROOT == Path(config.__file__).resolve().parents[1]


def test_bom_override_and_working_directory(tmp_path, monkeypatch):
    config.DOTENV_PATH.write_text(SYNTHETIC_ENV, encoding="utf-8-sig")
    for name in config.LLM_VARIABLES:
        monkeypatch.setenv(name, "stale-synthetic-value")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("LLM_MODEL=wrong-synthetic-model\n", encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    actual_load = config.load_dotenv
    calls = []
    def tracked(**kwargs):
        calls.append(kwargs)
        return actual_load(**kwargs)
    monkeypatch.setattr(config, "load_dotenv", tracked)
    settings = config.get_settings()
    assert settings.base_url == "https://synthetic-provider.invalid/v1"
    assert settings.model == "synthetic-dotenv-model"
    assert settings.api_key.get_secret_value() == "synthetic-dotenv-credential"
    assert calls == [{"dotenv_path": config.DOTENV_PATH, "override": True, "encoding": "utf-8-sig"}]


def test_loaded_names_excludes_environment_only_and_bare_names(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://environment-only.invalid")
    config.DOTENV_PATH.write_text("LLM_MODEL=\nLLM_API_KEY\nEXTRA_TEST_OPTION=synthetic\n", encoding="utf-8-sig")
    metadata = config.load_environment()
    assert metadata.found is True
    assert metadata.loaded_names == ("LLM_MODEL",)
    assert config.configuration_status(load_env=False) == {"LLM_BASE_URL": "set", "LLM_MODEL": "unset", "LLM_API_KEY": "unset"}


def test_check_loads_dotenv_before_status_and_request(tmp_path, monkeypatch, capsys):
    config.DOTENV_PATH.write_text(SYNTHETIC_ENV, encoding="utf-8-sig")
    monkeypatch.setenv("LLM_MODEL", "stale-synthetic-model")
    monkeypatch.setenv("CACHE_PATH", str(tmp_path / "cache.sqlite"))
    calls = []
    def create(**kwargs):
        assert kwargs["model"] == "synthetic-dotenv-model"
        calls.append(kwargs)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok":true}'))])
    def provider(**kwargs):
        assert kwargs["base_url"] == "https://synthetic-provider.invalid/v1"
        assert kwargs["api_key"] == "synthetic-dotenv-credential"
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm_client, "OpenAI", provider)
    assert llm_client.main(["--check"]) == 0
    output = capsys.readouterr().out
    assert output.splitlines() == [".env: found", "Loaded names: LLM_BASE_URL, LLM_MODEL, LLM_API_KEY",
                                   "LLM_BASE_URL: set", "LLM_MODEL: set", "LLM_API_KEY: set", "OK"]
    assert len(calls) == 1
    assert "synthetic" not in output
