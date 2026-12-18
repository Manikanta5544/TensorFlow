import json
import logging
import sys
import uuid
from datetime import UTC, datetime

from src.shared.logging.logging_config import JSONFormatter


def _record(message="hello", **attrs):
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)
    for key, value in attrs.items():
        setattr(record, key, value)
    return record


def test_formats_one_json_object_per_line():
    out = JSONFormatter().format(_record("hello"))
    assert "\n" not in out
    payload = json.loads(out)
    assert payload["message"] == "hello"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "test"
    assert "timestamp" in payload and "request_id" in payload


def test_extra_fields_are_merged_and_non_json_values_do_not_raise():
    uid, now = uuid.uuid4(), datetime(2026, 12, 18, tzinfo=UTC)
    out = JSONFormatter().format(_record(extra_fields={"user_id": uid, "at": now, "n": 3}))
    payload = json.loads(out)
    assert payload["user_id"] == str(uid)
    assert payload["at"] == str(now)
    assert payload["n"] == 3


def test_keeps_non_ascii_text_readable():
    out = JSONFormatter().format(_record("नमस्ते"))
    assert "नमस्ते" in out


def test_includes_exception_text():
    try:
        raise ValueError("boom")
    except ValueError:
        record = _record("failed", exc_info=sys.exc_info())
    assert "ValueError: boom" in json.loads(JSONFormatter().format(record))["exception"]
