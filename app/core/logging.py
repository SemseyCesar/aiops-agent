"""JSON logging with defense-in-depth redaction for common credential formats.

Never log request bodies, environment dumps, credentials, or Kubernetes logs.
Pattern redaction is a fallback, not a guarantee for arbitrary secret strings.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime

_CREDENTIAL = re.compile(
    r"(?i)([\"']?(?:authorization|password|passwd|token|api[_-]?key|secret|"
    r"access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|(?:Bearer\s+|Basic\s+)?[^\s,;}]+)"
)
_BEARER = re.compile(r"(?i)\b(Bearer|Basic)\s+[^\s,;\"'}]+")
_URL_PASSWORD = re.compile(r"(://[^\s/:@]+:)[^\s/@]+(@)")


def redact(text: str) -> str:
    text = _CREDENTIAL.sub(r"\1[REDACTED]", text)
    text = _BEARER.sub(r"\1 [REDACTED]", text)
    return _URL_PASSWORD.sub(r"\1[REDACTED]\2", text)


def _strip_access_query_string(record: logging.LogRecord) -> bool:
    # Uvicorn passes (client, method, request target, HTTP version, status).
    args = record.args
    if isinstance(args, tuple) and len(args) == 5:
        client, method, target, version, status = args
        if isinstance(target, str):
            path = target.partition("?")[0]
            record.args = (client, method, path, version, status)
    return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if record.exc_info:
            # Tracebacks may contain secrets. Retain the type without exception text.
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    # Route Uvicorn records through the same redacting JSON formatter.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").addFilter(_strip_access_query_string)
