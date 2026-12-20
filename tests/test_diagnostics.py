"""Provider diagnostics never expose configuration, headers, or unvalidated payloads."""
import json
from types import SimpleNamespace
import httpx
import pytest
from openai import AuthenticationError, APIStatusError
from src.config import ROOT, Settings
from src.diagnostics import sanitized_reason, sanitize_text, log_exception
from src.llm_client import LLMClient, LLMError

SYNTHETIC_KEY = "sk-synthetic-test-credential-123456"


def provider_error(status: int = 401) -> APIStatusError:
    """Construct a fake provider error with deliberately unsafe extra metadata."""
    request = httpx.Request("POST", "https://example.invalid", headers={"Authorization": "Bearer " + SYNTHETIC_KEY})
    response = httpx.Response(status, request=request, headers={"X-Test-Private": "synthetic-header-value"})
    body = {"error": {"message": f"Invalid API key: {SYNTHETIC_KEY}",
                      "headers": {"X-Test-Private": "synthetic-body-header-value"}}}
    cls = AuthenticationError if status == 401 else APIStatusError
    return cls("Unsafe SDK dump " + json.dumps(body), response=response, body=body)


def test_provider_summary_selects_only_message():
    summary = sanitized_reason(provider_error(), Settings(api_key=SYNTHETIC_KEY))
    assert "AuthenticationError (HTTP 401)" in summary
    assert "Invalid API key" in summary
    assert SYNTHETIC_KEY not in summary
    assert "synthetic-header-value" not in summary
    assert "synthetic-body-header-value" not in summary
    assert "Unsafe SDK dump" not in summary


def test_traceback_chain_is_complete_but_redacted(tmp_path):
    settings = Settings(api_key=SYNTHETIC_KEY)
    def fail_provider():
        raise provider_error()
    def wrapped_request():
        try:
            fail_provider()
        except AuthenticationError as error:
            raise LLMError("Request failed", safe_reason=sanitized_reason(error, settings)) from error
    try:
        wrapped_request()
    except LLMError as error:
        assert log_exception(error, settings, tmp_path / "app.log")
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "Traceback (most recent call last)" in text
    assert "fail_provider" in text and "wrapped_request" in text
    assert "preceded the following exception" in text
    assert "AuthenticationError (HTTP 401)" in text
    assert SYNTHETIC_KEY not in text
    assert "synthetic-header-value" not in text and "synthetic-body-header-value" not in text
    assert "Authorization" not in text


def test_provider_echoed_header_dump_and_credentials_are_removed():
    settings = Settings(api_key=SYNTHETIC_KEY, model="synthetic-private-model", base_url="https://example.invalid")
    text = sanitize_text('Model synthetic-private-model at https://example.invalid: failure. '
                         'Bearer synthetic-bearer-token\nX-Trace-Secret: synthetic-header-token\n'
                         'Request headers: {"Cookie": "synthetic-cookie"}', settings)
    for value in ("synthetic-private-model", "https://example.invalid", "synthetic-bearer-token", "synthetic-header-token", "synthetic-cookie"):
        assert value not in text


def _configure_check(monkeypatch, tmp_path, create):
    import src.llm_client as module
    import src.diagnostics as diagnostics
    monkeypatch.setenv("LLM_API_KEY", SYNTHETIC_KEY)
    monkeypatch.setenv("LLM_MODEL", "synthetic-private-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("CACHE_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("OFFLINE_MODE", "true")
    monkeypatch.setattr(diagnostics, "LOG_PATH", tmp_path / "app.log")
    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    return module


def test_check_one_tiny_live_call_even_in_offline_mode(tmp_path, monkeypatch, capsys):
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok":true}'))])
    module = _configure_check(monkeypatch, tmp_path, create)
    assert module.main(["--check"]) == 0
    assert len(calls) == 1 and calls[0]["max_tokens"] >= 2000
    assert capsys.readouterr().out.splitlines() == [".env: not found", "Loaded names: none", "LLM_BASE_URL: set", "LLM_MODEL: set", "LLM_API_KEY: set", "OK"]


@pytest.mark.parametrize("status", [401, 429, 500])
def test_check_failure_has_no_retries_or_secret_output(tmp_path, monkeypatch, capsys, status):
    calls = []
    def create(**kwargs):
        calls.append(1)
        raise provider_error(status)
    module = _configure_check(monkeypatch, tmp_path, create)
    assert module.main(["--check"]) == 1
    assert len(calls) == 1
    output = capsys.readouterr().out
    assert f"HTTP {status}" in output and "Invalid API key" in output
    for text in (output, (tmp_path / "app.log").read_text(encoding="utf-8")):
        assert SYNTHETIC_KEY not in text
        assert "synthetic-header-value" not in text
        assert "synthetic-private-model" not in text


def test_check_missing_config_reports_only_status(tmp_path, monkeypatch, capsys):
    module = _configure_check(monkeypatch, tmp_path, lambda **kwargs: pytest.fail("No request without credentials"))
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert module.main(["--check"]) == 1
    output = capsys.readouterr().out
    assert output.splitlines()[:5] == [".env: not found", "Loaded names: none", "LLM_BASE_URL: unset", "LLM_MODEL: unset", "LLM_API_KEY: unset"]
    assert "LLMError (HTTP n/a)" in output


def test_check_malformed_json_is_not_repaired(tmp_path, monkeypatch, capsys):
    calls = []
    def create(**kwargs):
        calls.append(1)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content="not JSON"))])
    module = _configure_check(monkeypatch, tmp_path, create)
    assert module.main(["--check"]) == 1
    assert len(calls) == 1
    assert "did not return valid JSON" in capsys.readouterr().out


def test_ui_displays_provider_reason_and_logs(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import src.pipeline as pipeline
    import src.diagnostics as diagnostics
    monkeypatch.setenv("LLM_API_KEY", SYNTHETIC_KEY)
    monkeypatch.setattr(diagnostics, "LOG_PATH", tmp_path / "app.log")
    def failed_pipeline(*args, **kwargs):
        raise provider_error()
    monkeypatch.setattr(pipeline, "run_pipeline", failed_pipeline)
    app = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=30).run()
    app.button(key="run_analysis").click().run()
    assert not app.exception
    assert "AuthenticationError (HTTP 401)" in app.error[0].value
    assert "Invalid API key" in app.error[0].value
    assert SYNTHETIC_KEY not in app.error[0].value
    log = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "failed_pipeline" in log and SYNTHETIC_KEY not in log
