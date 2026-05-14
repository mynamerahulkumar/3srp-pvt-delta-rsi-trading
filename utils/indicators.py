"""OHLC from Delta candles and RSI (ta library)."""

from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np
import pandas as pd
import ta

logger = logging.getLogger(__name__)


def candles_to_dataframe(candles: Any) -> pd.DataFrame:
    """
    Normalize Delta `get_candles` result into a DataFrame with columns:
    time (UTC datetime), open, high, low, close, volume.
    """
    if candles is None:
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []

    if isinstance(candles, list):
        for c in candles:
            if isinstance(c, (list, tuple)) and len(c) >= 5:
                # [time, open, high, low, close, vol?]
                t, o, h, low, cl = c[0], c[1], c[2], c[3], c[4]
                vol = c[5] if len(c) > 5 else 0
                rows.append(
                    {
                        "time": pd.to_datetime(int(t), unit="s", utc=True),
                        "open": float(o),
                        "high": float(h),
                        "low": float(low),
                        "close": float(cl),
                        "volume": float(vol),
                    }
                )
            elif isinstance(c, dict):
                rows.append(
                    {
                        "time": pd.to_datetime(
                            int(c.get("time", c.get("t", 0))), unit="s", utc=True
                        ),
                        "open": float(c.get("open", c.get("o", 0))),
                        "high": float(c.get("high", c.get("h", 0))),
                        "low": float(c.get("low", c.get("l", 0))),
                        "close": float(c.get("close", c.get("c", 0))),
                        "volume": float(c.get("volume", c.get("v", 0))),
                    }
                )

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.sort_values("time").reset_index(drop=True)
    return df


def compute_rsi(df: pd.DataFrame, period: int) -> pd.Series:
    if df.empty or len(df) < period + 1:
        return pd.Series(dtype=float)
    close = df["close"].astype(float)
    rsi = ta.momentum.RSIIndicator(close=close, window=period).rsi()
    return rsi


def latest_rsi_and_candle(
    df: pd.DataFrame, rsi: pd.Series, closed_only: bool = True
) -> tuple[Optional[float], Optional[pd.Series]]:
    """
    Return (rsi_value, candle_row) for the last *closed* candle by default
    (drop the latest forming bar if we have at least two rows).
    """
    if df.empty or rsi.empty:
        return None, None
    if closed_only and len(df) >= 2:
        idx = -2
    else:
        idx = -1
    r = rsi.iloc[idx]
    rsi_val = float(r) if pd.notna(r) else None
    candle = df.iloc[idx]
    return rsi_val, candle
