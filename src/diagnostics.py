"""Sanitized user errors and complete stack traces without credentials or headers."""
import json
import logging
import re
import traceback
from pathlib import Path
from openai import APIError
from pydantic import ValidationError
from src.config import ROOT, Settings, redaction_values

LOG_PATH = ROOT / "logs/app.log"


def sanitize_text(text: str, settings: Settings | None = None) -> str:
    """Redact configured values, credential patterns, URLs and embedded header dumps."""
    for value in redaction_values(settings):
        for spelling in (value, json.dumps(value)[1:-1]):
            text = text.replace(spelling, "[redacted]")
    # Do not render any portion of a provider-echoed header block.
    text = re.sub(r"(?is)(?<!\[)\b(?:request[ _-]?|response[ _-]?)?headers\b[\s\"':=]*.*", "[headers redacted]", text)
    text = re.sub(r"(?im)(?:authorization|proxy-authorization|cookie|set-cookie|x-[\w-]+)\s*[\"']?\s*[:=].*$", "[header redacted]", text)
    text = re.sub(r"(?i)\b(?:bearer|basic)\s+[^\s,;\"'}]+", "[credential redacted]", text)
    text = re.sub(r"(?i)(\b(?:api[ _-]?key|access[ _-]?token|secret|password)\b[\"']?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;}]+)", r"\1[redacted]", text)
    text = re.sub(r"\b(?:sk-|sk_|gsk_|AIza)[A-Za-z0-9_.*-]+", "[credential redacted]", text)
    text = re.sub(r"https?://[^\s<>\"']+", "[URL redacted]", text)
    # Remove terminal control sequences, including ANSI escape sequences.
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    return "".join(char for char in text if char in "\n\t" or ord(char) >= 32)


def _message(error: BaseException) -> str:
    if isinstance(error, APIError):
        body = error.body
        if isinstance(body, dict):
            detail = body.get("error", body)
            if isinstance(detail, dict) and isinstance(detail.get("message"), str):
                return detail["message"]
            if isinstance(detail, str):
                return detail
            return "Provider returned no readable error message."
        return error.message or "Provider request failed."
    if isinstance(error, ValidationError):
        return "Structured data failed schema validation."
    return str(error) or "Operation failed."


def sanitized_reason(error: BaseException, settings: Settings | None = None, limit: int | None = 280) -> str:
    """Return exception type, HTTP status and a short redacted provider/message detail."""
    if getattr(error, "safe_reason", None):
        return sanitize_text(error.safe_reason, settings)
    status = getattr(error, "status_code", None)
    status_text = str(status) if isinstance(status, int) else "n/a"
    message = " ".join(sanitize_text(_message(error), settings).split())
    if limit is not None and len(message) > limit:
        message = message[:limit - 3] + "..."
    return f"{type(error).__name__} (HTTP {status_text}): {message}"


def _write_log_record(message: str, level: int, path: Path | None = None) -> bool:
    destination = path or LOG_PATH
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Use a dedicated handler; never propagate raw exceptions to console/root loggers.
        handler = logging.FileHandler(destination, encoding="utf-8")
        try:
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            record = logging.LogRecord("contradiction_hunter.diagnostics", level, "", 0, message, (), None)
            handler.handle(record)
        finally:
            handler.close()
        return True
    except OSError:
        return False


def log_diagnostic(message: str, settings: Settings | None = None, path: Path | None = None,
                   level: int = logging.WARNING) -> bool:
    """Append a sanitized diagnostic line to logs/app.log without credentials or headers."""
    return _write_log_record(sanitize_text(message, settings), level, path)


def log_exception(error: BaseException, settings: Settings | None = None, path: Path | None = None) -> bool:
    """Append all stack frames and chained errors, excluding locals, headers and raw bodies."""
    entries, seen = [], set()
    def collect(current: BaseException) -> None:
        if id(current) in seen:
            return
        seen.add(id(current))
        previous = current.__cause__ or current.__context__
        if previous:
            collect(previous)
            entries.append("The above exception preceded the following exception:")
        entries.append("Traceback (most recent call last):")
        for frame in traceback.extract_tb(current.__traceback__):
            entries.append(sanitize_text(f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}', settings))
        entries.append(sanitized_reason(current, settings, limit=None))
    collect(error)
    return _write_log_record("\n".join(entries), logging.ERROR, path)


def report_error(error: BaseException, settings: Settings | None = None) -> str:
    """Log the sanitized traceback and provide an actionable short UI/CLI message."""
    logged = log_exception(error, settings)
    suffix = "Details: logs/app.log." if logged else "Could not write logs/app.log."
    return f"{sanitized_reason(error, settings)} {suffix}"
