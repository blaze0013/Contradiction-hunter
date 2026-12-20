"""The sole LLM gateway: validated JSON, SQLite cache, retries and offline fixtures."""
import hashlib
import argparse
import json
import logging
import re
import sqlite3
import time
from collections import deque
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Literal
from openai import OpenAI, APIStatusError, APIConnectionError, APITimeoutError
from pydantic import BaseModel, TypeAdapter, ValidationError
from src.config import ROOT, Settings, get_settings, configuration_status, load_environment
from src.diagnostics import sanitized_reason, report_error, log_diagnostic

logger = logging.getLogger(__name__)
DEFAULT_MAX_TOKENS = 2048
RATE_LIMIT_MAX_ATTEMPTS = 6
_PARSE_SNIPPET_LIMIT = 300


class LLMError(RuntimeError):
    """Safe public error that excludes provider headers and credentials."""

    def __init__(self, message: str, *, safe_reason: str | None = None) -> None:
        super().__init__(safe_reason or message)
        self.safe_reason = safe_reason


class CheckResponse(BaseModel):
    """Tiny validated response for checking live provider access."""
    ok: Literal[True]


def cache_key(model: str, system: str, user: str) -> str:
    """Hash an unambiguous serialized request, not credentials."""
    return hashlib.sha256(json.dumps([model, system, user], ensure_ascii=False).encode()).hexdigest()


def _strip_reasoning_tags(text: str) -> str:
    """Remove <think>...</think> or <reasoning>...</reasoning> blocks from text."""
    return re.sub(r"<(?:think|reasoning)>.*?</(?:think|reasoning)>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def _strip_code_fences(text: str) -> str:
    """Remove Markdown code fence delimiters (e.g. ```json and ```)."""
    lines = [line for line in text.splitlines() if not re.match(r"^\s*```[a-zA-Z0-9_-]*\s*$", line)]
    cleaned = "\n".join(lines).strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
    return re.sub(r"\s*```$", "", cleaned).strip()


def _extract_content(message: Any) -> str:
    """Extract non-empty message content, preferring reasoning-stripped fields if present."""
    extra = getattr(message, "model_extra", None) or {}
    for candidate in (
        getattr(message, "reasoning_stripped", None),
        extra.get("reasoning_stripped") if isinstance(extra, dict) else None,
        getattr(message, "content", None),
    ):
        if isinstance(candidate, str) and candidate.strip():
            stripped = _strip_reasoning_tags(candidate)
            if stripped:
                return stripped
    return ""


def parse_json(raw: str) -> Any:
    """Strip reasoning/code fences and parse the first balanced {...} or [...] JSON block."""
    cleaned = _strip_code_fences(_strip_reasoning_tags(raw.strip()))
    if not cleaned:
        raise ValueError("Empty JSON response.")
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(cleaned, index)
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("No valid JSON object or array found.")


def _parse_retry_after(error: BaseException, default: float = 10.0) -> float:
    """Parse 'try again in Ns' or 'Nms' from a 429 error message, defaulting to 10s."""
    detail = f"{getattr(error, 'body', '')} {getattr(error, 'message', '')}"
    match = re.search(r"try\s+again\s+in\s+(\d+(?:\.\d+)?)\s*(ms|s)\b", detail, re.IGNORECASE)
    if not match:
        return default
    value = float(match.group(1))
    return value / 1000.0 if match.group(2).lower() == "ms" else value


class LLMClient:
    """Validate every provider/cache/golden response before exposing it."""

    def __init__(self, settings: Settings | None = None, golden_dir: Path | None = None,
                 progress: Callable[[str], None] | None = None) -> None:
        self.settings = settings or get_settings()
        self.golden_dir = golden_dir or ROOT / "data/golden"
        self.stats = {"cached": 0, "fresh": 0, "golden": 0, "tokens": 0}
        self._provider: OpenAI | None = None
        self._use_reasoning_effort = True
        self._use_response_format = True
        self._last_finish_reason: str | None = None
        self._progress = progress
        self._token_history: deque[tuple[float, int]] = deque()
        self.settings.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.settings.cache_path)) as db:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def set_progress(self, progress: Callable[[str], None] | None) -> None:
        """Set or update the progress callback used for rate-limit notifications."""
        self._progress = progress

    def _notify_progress(self, message: str) -> None:
        if self._progress:
            self._progress(message)

    def _throttle_tpm(self, system: str, user: str, max_tokens: int) -> None:
        budget = self.settings.tpm_budget
        if budget <= 0:
            return
        estimated = (len(system) + len(user)) // 4 + max_tokens
        now = time.monotonic()
        cutoff = now - 60.0
        while self._token_history and self._token_history[0][0] <= cutoff:
            self._token_history.popleft()
        used = sum(tokens for _, tokens in self._token_history)
        if self._token_history and used + estimated > budget:
            wait_seconds = max(0.0, 60.0 - (now - self._token_history[0][0])) + 0.1
            if wait_seconds > 0:
                self._notify_progress("Waiting for rate limit...")
                time.sleep(wait_seconds)
                now = time.monotonic()
                cutoff = now - 60.0
                while self._token_history and self._token_history[0][0] <= cutoff:
                    self._token_history.popleft()
        self._token_history.append((now, estimated))

    def _log_parse_failure(self, raw: str) -> None:
        preview = " ".join(raw[:_PARSE_SNIPPET_LIMIT].split())
        log_diagnostic(
            f"LLM reply parse failure: finish_reason={self._last_finish_reason!r} "
            f"content_length={len(raw)} content_preview={preview!r}",
            self.settings,
        )

    def _create_completion(self, system: str, user: str, max_tokens: int) -> Any:
        while True:
            kwargs: dict[str, Any] = {
                "model": self.settings.model,
                "temperature": 0,
                "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            }
            if self._use_reasoning_effort:
                kwargs["reasoning_effort"] = "low"
            if self._use_response_format:
                kwargs["response_format"] = {"type": "json_object"}
            try:
                return self._provider.chat.completions.create(**kwargs)
            except APIStatusError as error:
                if getattr(error, "status_code", None) != 400:
                    raise
                detail = f"{getattr(error, 'body', '')} {getattr(error, 'message', '')}".lower()
                if self._use_response_format and ("response_format" in detail or "json_object" in detail):
                    self._use_response_format = False
                elif self._use_reasoning_effort:
                    self._use_reasoning_effort = False
                elif self._use_response_format:
                    self._use_response_format = False
                else:
                    raise

    def _request(self, system: str, user: str, *, attempts: int = 3, max_tokens: int | None = None) -> str:
        if not self.settings.model or not self.settings.api_key.get_secret_value():
            raise LLMError("Live API access is not configured. Set environment variables or use --offline.")
        if self._provider is None:
            self._provider = OpenAI(api_key=self.settings.api_key.get_secret_value(),
                                    base_url=self.settings.base_url or None,
                                    timeout=self.settings.timeout, max_retries=0)
        self._last_finish_reason = None
        effective_max_tokens = max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS
        empty_retried = False
        rate_limit_retries = 0
        other_retries = 0
        max_429_retries = 0 if attempts == 1 else RATE_LIMIT_MAX_ATTEMPTS - 1
        max_other_retries = max(0, attempts - 1)
        while True:
            started = time.perf_counter()
            try:
                self._throttle_tpm(system, user, effective_max_tokens)
                self.stats["fresh"] += 1
                response = self._create_completion(system, user, effective_max_tokens)
                tokens = response.usage.total_tokens if response.usage else 0
                self.stats["tokens"] += tokens
                choice = response.choices[0]
                self._last_finish_reason = getattr(choice, "finish_reason", None)
                logger.info("LLM latency=%.3fs tokens=%d finish_reason=%s",
                            time.perf_counter() - started, tokens, self._last_finish_reason)
                content = _extract_content(choice.message)
                if not content and not empty_retried:
                    empty_retried = True
                    continue
                return content
            except (APIStatusError, APIConnectionError, APITimeoutError) as error:
                status = getattr(error, "status_code", None)
                if status == 429:
                    if rate_limit_retries >= max_429_retries:
                        raise LLMError("LLM request failed", safe_reason=sanitized_reason(error, self.settings)) from error
                    rate_limit_retries += 1
                    wait_seconds = _parse_retry_after(error) + 1.0
                    self._notify_progress("Waiting for rate limit...")
                    time.sleep(wait_seconds)
                    continue
                retryable = status is None or status >= 500
                if not retryable or other_retries >= max_other_retries:
                    raise LLMError("LLM request failed", safe_reason=sanitized_reason(error, self.settings)) from error
                time.sleep(2 ** other_retries)
                other_retries += 1

    def check_connection(self) -> None:
        """Make one tiny live call, bypassing caches, retries and JSON repair."""
        raw = self._request('Return only JSON: {"ok": true}', "Connectivity check.",
                            attempts=1, max_tokens=DEFAULT_MAX_TOKENS)
        try:
            CheckResponse.model_validate(parse_json(raw))
        except (ValueError, IndexError) as error:
            self._log_parse_failure(raw)
            raise LLMError("Provider responded, but the connectivity check did not return valid JSON.") from error

    def chat_json(self, system: str, user: str, schema: Any = None, *, max_tokens: int | None = None) -> Any:
        """Return schema-validated JSON; repair malformed output once, then fail safely."""
        if schema is None:
            raise LLMError("A Pydantic response schema is required.")
        adapter = TypeAdapter(schema)
        key = cache_key(self.settings.model, system, user)
        with closing(sqlite3.connect(self.settings.cache_path)) as db:
            row = db.execute("SELECT payload FROM responses WHERE key=?", (key,)).fetchone()
        if row:
            try:
                result = adapter.validate_json(row[0])
                self.stats["cached"] += 1
                return result
            except ValidationError:
                logger.warning("Invalid cached response ignored")
        if self.settings.offline:
            # Golden requests deliberately use a fixed model marker, independent of provider.
            path = self.golden_dir / (cache_key("golden-v1", system, user) + ".json")
            try:
                result = adapter.validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValidationError) as error:
                raise LLMError("Offline response missing or invalid. Generate golden data for this exact request.") from error
            self.stats["golden"] += 1
            return result
        for repair in range(2):
            request = user if repair == 0 else user + "\nPrevious output was invalid. Return only valid JSON matching the supplied schema."
            raw = self._request(system, request, max_tokens=max_tokens) if max_tokens is not None else self._request(system, request)
            try:
                result = adapter.validate_python(parse_json(raw))
            except (ValueError, ValidationError, IndexError) as error:
                self._log_parse_failure(raw)
                if repair == 1:
                    raise LLMError("LLM returned malformed JSON twice; no unvalidated result was used.") from error
                continue
            payload = adapter.dump_json(result).decode()
            with closing(sqlite3.connect(self.settings.cache_path)) as db:
                with db:
                    db.execute("INSERT OR REPLACE INTO responses VALUES (?, ?)", (key, payload))
            return result
        raise LLMError("No validated response available.")


def main(argv: list[str] | None = None) -> int:
    """Check process configuration and live access without displaying configuration values."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Make one tiny live request; print only safe diagnostics.")
    args = parser.parse_args(argv)
    if not args.check:
        parser.error("Specify --check to test live provider access.")
    settings = None
    try:
        environment = load_environment()
        print(f".env: {'found' if environment.found else 'not found'}")
        print("Loaded names: " + (", ".join(environment.loaded_names) or "none"))
        for name, status in configuration_status(load_env=False).items():
            print(f"{name}: {status}")
        settings = get_settings(load_env=False)
        LLMClient(settings).check_connection()
    except Exception as error:
        print(report_error(error, settings))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
