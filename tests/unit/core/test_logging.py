import json
import logging
import sys

import pytest
import uvicorn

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


@pytest.mark.parametrize("access_log", [True, False])
def test_configuration_is_idempotent_and_routes_server_logs(capsys, access_log):
    root = logging.getLogger()
    old_handlers, old_level = root.handlers[:], root.level
    server_names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    server_state = {
        name: (
            logging.getLogger(name).handlers[:],
            logging.getLogger(name).filters[:],
            logging.getLogger(name).propagate,
        )
        for name in server_names
    }
    try:
        configure_logging("INFO")
        configure_logging("INFO")
        uvicorn.Config("example:app", log_config=None, access_log=access_log)
        logging.getLogger("uvicorn.error").warning("token=%s", "hunter2")
        access = logging.getLogger("uvicorn.access")
        for target in ("/incidents?ref=private&flag=1", "/other%3Fpath?x=1", "/health"):
            access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:4500", "GET", target, "1.1", 200)

        records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        assert records[0]["logger"] == "uvicorn.error"
        assert records[0]["message"] == "token=[REDACTED]"
        expected_paths = ["/incidents", "/other%3Fpath", "/health"] if access_log else []
        assert [(record["logger"], record["message"]) for record in records[1:]] == [
            ("uvicorn.access", f'127.0.0.1:4500 - "GET {path} HTTP/1.1" 200')
            for path in expected_paths
        ]
    finally:
        root.handlers = old_handlers
        root.setLevel(old_level)
        for name, (handlers, filters, propagate) in server_state.items():
            logger = logging.getLogger(name)
            logger.handlers, logger.filters, logger.propagate = handlers, filters, propagate
