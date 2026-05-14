"""Console and rotating file logging with an in-memory ring for the terminal UI."""

from __future__ import annotations

import logging
import logging.handlers
import os
from collections import deque
from threading import Lock
from typing import Optional


class RingBufferHandler(logging.Handler):
    """Keeps the last N formatted log lines for the Rich dashboard."""

    def __init__(self, maxlen: int = 200) -> None:
        super().__init__()
        self._buffer: deque[str] = deque(maxlen=maxlen)
        self._lock = Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            with self._lock:
                self._buffer.append(msg)
        except Exception:
            self.handleError(record)

    def tail(self, n: int) -> list[str]:
        with self._lock:
            return list(self._buffer)[-n:]


_ring: Optional[RingBufferHandler] = None


def get_ring_handler() -> Optional[RingBufferHandler]:
    return _ring


def setup_logging(
    *,
    log_file: str,
    save_logs: bool,
    log_max_bytes: int,
    log_backup_count: int,
    console_level: int = logging.INFO,
    ring_maxlen: int = 400,
) -> RingBufferHandler:
    """Configure root logger: console, optional rotating file, ring buffer for UI."""
    global _ring
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.DEBUG)

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", datefmt="%H:%M:%S")

    ch = logging.StreamHandler()
    ch.setLevel(console_level)
    ch.setFormatter(fmt)
    root.addHandler(ch)

    _ring = RingBufferHandler(maxlen=ring_maxlen)
    _ring.setLevel(logging.INFO)
    _ring.setFormatter(fmt)
    root.addHandler(_ring)

    if save_logs and log_file:
        os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=log_max_bytes,
            backupCount=log_backup_count,
            encoding="utf-8",
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        root.addHandler(fh)

    return _ring


def redact_secrets(obj: object) -> str:
    """Safe string for logs (avoid dumping raw secrets)."""
    s = str(obj)
    for key in ("api_secret", "api_key", "signature", "telegram_bot_token"):
        if key in s.lower():
            return "<redacted>"
    return s
