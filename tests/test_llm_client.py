"""No-network validation, cache, repair and offline checks."""
import json
import pytest
from src.config import Settings
from src.llm_client import LLMClient, LLMError, cache_key
from src.models import JudgeResponse

PAYLOAD = {"verdict": "uncertain", "explanation": "Needs review.", "severity_hint": "low"}


def test_repair_cache_and_no_network(tmp_path, monkeypatch) -> None:
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite"))
    replies = iter(["broken", "```json\n" + json.dumps(PAYLOAD) + "\n```"])
    monkeypatch.setattr(client, "_request", lambda *args: next(replies))
    assert client.chat_json("s", "u", JudgeResponse).verdict == "uncertain"
    assert client.chat_json("s", "u", JudgeResponse).verdict == "uncertain"
    assert client.stats["cached"] == 1


def test_malformed_fails_gracefully(tmp_path, monkeypatch) -> None:
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite"))
    monkeypatch.setattr(client, "_request", lambda *args: '{"verdict":"invalid"}')
    with pytest.raises(LLMError, match="malformed JSON twice"):
        client.chat_json("s", "u", JudgeResponse)


def test_offline_golden_and_missing(tmp_path, monkeypatch) -> None:
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite", offline=True), tmp_path)
    monkeypatch.setattr(client, "_request", lambda *args: pytest.fail("Network forbidden"))
    with pytest.raises(LLMError, match="Offline response missing"):
        client.chat_json("s", "u", JudgeResponse)
    (tmp_path / (cache_key("golden-v1", "s", "u") + ".json")).write_text(json.dumps(PAYLOAD))
    assert client.chat_json("s", "u", JudgeResponse).verdict == "uncertain"


@pytest.mark.parametrize("status,expected_calls,expected_delays", [
    (429, 6, [11.0, 11.0, 11.0, 11.0, 11.0]),
    (500, 3, [1, 2]),
    (400, 3, []),
])
def test_bounded_retry(tmp_path, monkeypatch, status, expected_calls, expected_delays) -> None:
    from types import SimpleNamespace
    import httpx
    from openai import APIStatusError
    import src.llm_client as module
    calls, delays = [], []
    def create(**kwargs):
        calls.append(1)
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
        raise APIStatusError("Synthetic provider failure", response=response, body=None)
    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    monkeypatch.setattr(module.time, "sleep", lambda delay: delays.append(delay))
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite", model="synthetic-model", api_key="synthetic-placeholder", tpm_budget=0))
    with pytest.raises(LLMError, match=f"APIStatusError.*HTTP {status}"):
        client.chat_json("s", "u", JudgeResponse)
    assert len(calls) == expected_calls
    assert delays == expected_delays


def test_parse_json_tolerant_fences_and_prose() -> None:
    from src.llm_client import parse_json

    fenced = "Sure, here is the JSON:\n```json\n" + json.dumps(PAYLOAD) + "\n```\nHope that helps!"
    assert parse_json(fenced) == PAYLOAD

    prose_obj = "Thinking complete. Result: " + json.dumps(PAYLOAD) + " (verified)"
    assert parse_json(prose_obj) == PAYLOAD

    prose_arr = 'Here are the items:\n[{"a": 1}, {"b": 2}]\nDone.'
    assert parse_json(prose_arr) == [{"a": 1}, {"b": 2}]

    think_wrapped = "<think>Maybe {not json</think>\n" + json.dumps(PAYLOAD)
    assert parse_json(think_wrapped) == PAYLOAD


def test_empty_content_retries_once_and_reads_reasoning_stripped(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import src.llm_client as module

    calls = []
    replies = iter([
        SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="length", message=SimpleNamespace(content=""))]),
        SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="", reasoning_stripped=json.dumps(PAYLOAD)))]),
    ])
    def create(**kwargs):
        calls.append(kwargs)
        return next(replies)
    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite", model="synthetic-model", api_key="synthetic-placeholder", tpm_budget=0))
    result = client.chat_json("s", "u", JudgeResponse)
    assert result.verdict == "uncertain"
    assert len(calls) == 2
    assert calls[0]["max_tokens"] >= 2000


def test_400_falls_back_without_reasoning_effort_and_response_format(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import httpx
    from openai import APIStatusError
    import src.llm_client as module

    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        if "reasoning_effort" in kwargs or "response_format" in kwargs:
            response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
            msg = "Unsupported parameter: reasoning_effort" if "reasoning_effort" in kwargs else "Unsupported response_format"
            raise APIStatusError(msg, response=response, body={"error": {"message": msg}})
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(PAYLOAD)))])

    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite", model="synthetic-model", api_key="synthetic-placeholder", tpm_budget=0))
    assert client.chat_json("s", "u", JudgeResponse).verdict == "uncertain"
    assert len(calls) == 3
    assert "reasoning_effort" in calls[0] and "response_format" in calls[0]
    assert "reasoning_effort" not in calls[1] and "response_format" in calls[1]
    assert "reasoning_effort" not in calls[2] and "response_format" not in calls[2]


def test_parse_failure_logs_sanitized_snippet(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import src.diagnostics as diagnostics
    import src.llm_client as module

    log_file = tmp_path / "app.log"
    monkeypatch.setattr(diagnostics, "LOG_PATH", log_file)
    secret = "sk-synthetic-secret-value-999"
    long_bad = f"bad reply {secret} " + ("x" * 400)

    def create(**kwargs):
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="length", message=SimpleNamespace(content=long_bad))])

    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    client = LLMClient(Settings(cache_path=tmp_path / "cache.sqlite", model="synthetic-model", api_key=secret))
    with pytest.raises(LLMError, match="did not return valid JSON"):
        client.check_connection()

    logged = log_file.read_text(encoding="utf-8")
    assert "finish_reason='length'" in logged
    assert f"content_length={len(long_bad)}" in logged
    assert secret not in logged
    assert "xxxx" in logged


def test_429_retry_after_hint_progress_and_immediate_cache(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import httpx
    from openai import APIStatusError
    import src.llm_client as module

    calls, delays, progress_events = [], [], []
    def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            response = httpx.Response(429, request=httpx.Request("POST", "https://example.invalid"))
            msg = "Rate limit reached. Please try again in 3.5s."
            raise APIStatusError(msg, response=response, body={"error": {"message": msg}})
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(PAYLOAD)))])

    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    monkeypatch.setattr(module.time, "sleep", lambda delay: delays.append(delay))
    cache_path = tmp_path / "cache.sqlite"
    client = LLMClient(Settings(cache_path=cache_path, model="synthetic-model", api_key="synthetic-placeholder"),
                       progress=progress_events.append)
    result = client.chat_json("s", "u", JudgeResponse, max_tokens=600)
    assert result.verdict == "uncertain"
    assert len(calls) == 2
    assert calls[0]["max_tokens"] == 600
    assert delays == [4.5]
    assert progress_events == ["Waiting for rate limit..."]

    # A fresh client instance immediately resumes from the on-disk SQLite cache.
    resumed = LLMClient(Settings(cache_path=cache_path, model="synthetic-model", api_key="synthetic-placeholder"))
    assert resumed.chat_json("s", "u", JudgeResponse, max_tokens=600).verdict == "uncertain"
    assert resumed.stats["cached"] == 1
    assert resumed.stats["fresh"] == 0


def test_tpm_throttle_sleeps_when_budget_exceeded(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    import src.llm_client as module

    delays, progress_events = [], []
    clock = iter([100.0, 100.0, 160.5])
    monkeypatch.setattr(module.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(module.time, "sleep", lambda delay: delays.append(delay))

    def create(**kwargs):
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(PAYLOAD)))])

    provider = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: provider)
    client = LLMClient(
        Settings(cache_path=tmp_path / "cache.sqlite", model="synthetic-model", api_key="synthetic-placeholder", tpm_budget=800),
        progress=progress_events.append,
    )
    assert client.chat_json("s", "u1", JudgeResponse, max_tokens=600).verdict == "uncertain"
    assert client.chat_json("s", "u2", JudgeResponse, max_tokens=600).verdict == "uncertain"
    assert len(delays) == 1 and delays[0] >= 60.0
    assert progress_events == ["Waiting for rate limit..."]


def test_judge_request_sends_only_quotes_normalized_values_and_rule() -> None:
    from src.judge import judge_request
    from src.models import Case, Statement, Fact, Hypothesis, ContradictionType

    case = Case(id="c1", title="T", summary="S", date="2026-01-01", fictional=True, statements=[
        Statement(id="S1", speaker="A", role="witness", text="Long surrounding text A. At 9:00 PM he left."),
        Statement(id="S2", speaker="B", role="witness", text="Long surrounding text B. At 11:00 PM he left."),
    ])
    fa = Fact(id="S1-F01", statement_id="S1", speaker="A", subject="he", predicate="left", quote="At 9:00 PM he left.", char_start=25, char_end=43)
    fb = Fact(id="S2-F01", statement_id="S2", speaker="B", subject="he", predicate="left", quote="At 11:00 PM he left.", char_start=25, char_end=44)
    hyp = Hypothesis(type="time", rule="time_conflict", normalized_a="21:00", normalized_b="23:00", strength="hard")
    _, user = judge_request(fa, fb, case, hyp)
    data = json.loads(user)
    assert set(data.keys()) == {"quote_a", "quote_b", "normalized_a", "normalized_b", "rule"}
    assert "Long surrounding text" not in user
