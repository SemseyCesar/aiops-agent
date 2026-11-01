import json
import logging
import sys

import pytest

from app.core.logging import JsonFormatter, configure_logging


@pytest.mark.parametrize(
    "message",
    [
        "password=hunter2",
        "Authorization: Bearer hunter2",
        "Bearer hunter2",
        "Basic hunter2",
        '{"api_key": "hunter2"}',
        "{'client_secret': 'hunter2'}",
        "token=hunter2&ignored=value",
        "https://user:hunter2@example.com",
    ],
)
def test_secrets_are_redacted(message):
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "%s", (message,), None)
    output = JsonFormatter().format(record)
    assert "hunter2" not in output
    payload = json.loads(output)
    assert "[REDACTED]" in payload["message"]
    assert payload["level"] == "INFO"
    assert payload["logger"] == "test"
    assert payload["timestamp"].endswith("+00:00")


def test_exception_text_is_not_logged():
    try:
        raise ValueError("an unlabelled sensitive value")
    except ValueError:
        record = logging.LogRecord("test", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    payload = json.loads(JsonFormatter().format(record))
    assert payload["exception_type"] == "ValueError"
    assert "sensitive" not in json.dumps(payload)


def test_configuration_is_idempotent_and_routes_server_logs(capsys):
    root = logging.getLogger()
    old_handlers, old_level = root.handlers[:], root.level
    server_names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    server_state = {
        name: (
            logging.getLogger(name).handlers[:],
            logging.getLogger(name).propagate,
            logging.getLogger(name).disabled,
        )
        for name in server_names
    }
    try:
        configure_logging("INFO")
        configure_logging("INFO")
        logging.getLogger("uvicorn.error").warning("token=%s", "hunter2")
        lines = capsys.readouterr().out.splitlines()
        assert len(lines) == 1
        assert json.loads(lines[0])["message"] == "token=[REDACTED]"
        assert logging.getLogger("uvicorn.access").disabled
    finally:
        root.handlers = old_handlers
        root.setLevel(old_level)
        for name, (handlers, propagate, disabled) in server_state.items():
            logger = logging.getLogger(name)
            logger.handlers, logger.propagate, logger.disabled = handlers, propagate, disabled
