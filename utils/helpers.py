"""Timeframe mapping, cooldowns, CSV/PNL, Telegram notifications."""

from __future__ import annotations

import csv
import json
import logging
import os
import time
from datetime import date, datetime, timezone
from typing import Any, Mapping, Optional

import requests

logger = logging.getLogger(__name__)

# Delta REST /history/candles resolution strings (minutes-style labels).
TIMEFRAME_TO_RESOLUTION: dict[str, str] = {
    "1m": "1m",
    "3m": "3m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "1d": "1d",
}

TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "1d": 86400,
}


def timeframe_to_resolution(timeframe: str) -> str:
    tf = timeframe.strip().lower()
    if tf in TIMEFRAME_TO_RESOLUTION:
        return TIMEFRAME_TO_RESOLUTION[tf]
    return tf


def lookback_seconds(timeframe: str, rsi_period: int, min_bars: int = 400) -> int:
    tf = timeframe.strip().lower()
    sec = TIMEFRAME_SECONDS.get(tf, 60)
    bars = max(min_bars, rsi_period * 25)
    return bars * sec


def cooldown_remaining(last_trade_ts: float, cooldown_seconds: float) -> float:
    if last_trade_ts <= 0:
        return 0.0
    elapsed = time.monotonic() - last_trade_ts
    return max(0.0, cooldown_seconds - elapsed)


def append_trade_csv(path: str, row: Mapping[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    file_exists = os.path.isfile(path)
    fieldnames = list(row.keys())
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            w.writeheader()
        w.writerow(dict(row))


def update_daily_pnl(path: str, pnl_delta: float) -> None:
    """Merge today's realized/unrealized delta into a simple JSON ledger."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    today = date.today().isoformat()
    data: dict[str, Any] = {}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            data = {}
    day = data.get(today, {"pnl": 0.0})
    day["pnl"] = float(day.get("pnl", 0.0)) + float(pnl_delta)
    day["updated_utc"] = datetime.now(timezone.utc).isoformat()
    data[today] = day
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def send_telegram(token: str, chat_id: str, text: str, timeout: float = 8.0) -> None:
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        requests.post(
            url,
            json={"chat_id": chat_id, "text": text[:4000]},
            timeout=timeout,
        )
    except requests.RequestException as e:
        logger.warning("Telegram send failed: %s", e)
