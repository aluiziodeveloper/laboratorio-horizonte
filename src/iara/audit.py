"""Audit log: one JSON line per decision, on stdout (lesson 05-09, logs and observability).

Free text is always masked before it is logged, whatever the DLP control says: an audit log that stores
personal data becomes the next leak. The log keeps what an investigator needs (who, what, which control
decided) and leaves out what an attacker wants.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from iara import dlp

_LOGGER_NAME = "iara.audit"


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event = getattr(record, "event", {})
        return json.dumps(
            {
                "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "level": record.levelname.lower(),
                "msg": record.getMessage(),
                **event,
            },
            ensure_ascii=False,
            default=str,
        )


class _StdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to whatever ``sys.stdout`` is at emit time (survives redirection by servers and tests)."""

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stdout  # not setStream(): it would flush a stream that may already be closed
        super().emit(record)


def configure(level: int = logging.INFO) -> None:
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        handler = _StdoutHandler()
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False


def _sanitize(value: Any) -> Any:
    if isinstance(value, str):
        return dlp.mask(value)
    if isinstance(value, Mapping):
        return {k: _sanitize(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_sanitize(v) for v in value]
    return value


def log(msg: str, **fields: Any) -> None:
    logging.getLogger(_LOGGER_NAME).info(msg, extra={"event": _sanitize(fields)})
