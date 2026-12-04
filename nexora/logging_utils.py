"""Structured JSON-lines logging with credential redaction."""

from __future__ import annotations

import json
import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Any

from .security import redact_url_credentials

_RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename", "module",
    "exc_info", "exc_text", "stack_info", "lineno", "funcName", "created", "msecs",
    "relativeCreated", "thread", "threadName", "processName", "process", "taskName",
    "message", "asctime",
}


class RedactionFilter(logging.Filter):
    """Scrubs `user:password@` from messages and exception text."""

    def __init__(self, secrets: set[str] | None = None) -> None:
        super().__init__()
        self._secrets = {s for s in (secrets or set()) if s}

    def add_secret(self, secret: str) -> None:
        if secret:
            self._secrets.add(secret)

    def _clean(self, value: str) -> str:
        value = redact_url_credentials(value)
        for secret in self._secrets:
            if secret in value:
                value = value.replace(secret, "***")
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = self._clean(str(record.msg))
            if isinstance(record.args, dict):
                record.args = {k: self._clean(str(v)) for k, v in record.args.items()}
            elif record.args:
                record.args = tuple(self._clean(str(a)) for a in record.args)
        except Exception:
            pass
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED and not k.startswith("_")}
        if extra:
            payload["extra"] = extra
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


_redactor = RedactionFilter()


def configure_logging(log_dir: Path, level: int = logging.INFO) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "nexora.log", maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(JsonFormatter())
    file_handler.addFilter(_redactor)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    console.addFilter(_redactor)

    root.addHandler(file_handler)
    root.addHandler(console)
    logging.getLogger("nexora").info("logging initialised", extra={"log_dir": str(log_dir)})
    return logging.getLogger("nexora")


def register_secret(secret: str) -> None:
    _redactor.add_secret(secret)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"nexora.{name}")
