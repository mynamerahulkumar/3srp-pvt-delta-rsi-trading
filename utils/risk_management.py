"""Percentage TP/SL and bracket limit prices with tick-size rounding."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from exchange.delta_rest_client.delta_rest_client import round_by_tick_size

Side = Literal["long", "short"]


@dataclass
class BracketPrices:
    take_profit_trigger: float
    take_profit_limit: float
    stop_loss_trigger: float
    stop_loss_limit: float


def validate_percentages(tp_pct: float, sl_pct: float) -> None:
    if tp_pct <= 0 or sl_pct <= 0:
        raise ValueError("take_profit_percent and stop_loss_percent must be positive")


def validate_bracket_vs_entry(side: Side, entry: float, bp: BracketPrices) -> None:
    eps = max(abs(entry) * 1e-9, 1e-12)
    if side == "long":
        if not (bp.take_profit_trigger > entry + eps and bp.stop_loss_trigger < entry - eps):
            raise ValueError("Invalid TP/SL vs entry for LONG")
    else:
        if not (bp.take_profit_trigger < entry - eps and bp.stop_loss_trigger > entry + eps):
            raise ValueError("Invalid TP/SL vs entry for SHORT")


def compute_bracket_prices(
    entry_price: float,
    side: Side,
    take_profit_percent: float,
    stop_loss_percent: float,
    tp_limit_buffer_percent: float,
    sl_limit_buffer_percent: float,
    tick_size: float,
) -> BracketPrices:
    """
    LONG: TP above entry, SL below. SHORT: TP below, SL above.
    Limit prices offset by buffer % from triggers (bracket exit mechanics).
    """
    validate_percentages(take_profit_percent, stop_loss_percent)
    e = float(entry_price)
    tp = take_profit_percent / 100.0
    sl = stop_loss_percent / 100.0
    tpb = tp_limit_buffer_percent / 100.0
    slb = sl_limit_buffer_percent / 100.0

    if side == "long":
        tp_trig = e * (1 + tp)
        sl_trig = e * (1 - sl)
        tp_lim = tp_trig * (1 - tpb)
        sl_lim = sl_trig * (1 - slb)
    else:
        tp_trig = e * (1 - tp)
        sl_trig = e * (1 + sl)
        tp_lim = tp_trig * (1 + tpb)
        sl_lim = sl_trig * (1 + slb)

    floor_or_ceil_tp = "floor" if side == "long" else "ceil"
    floor_or_ceil_sl = "ceil" if side == "long" else "floor"

    tp_trig = float(round_by_tick_size(tp_trig, tick_size, floor_or_ceil_tp))
    sl_trig = float(round_by_tick_size(sl_trig, tick_size, floor_or_ceil_sl))
    tp_lim = float(round_by_tick_size(tp_lim, tick_size, floor_or_ceil_tp))
    sl_lim = float(round_by_tick_size(sl_lim, tick_size, floor_or_ceil_sl))

    bp = BracketPrices(
        take_profit_trigger=tp_trig,
        take_profit_limit=tp_lim,
        stop_loss_trigger=sl_trig,
        stop_loss_limit=sl_lim,
    )
    validate_bracket_vs_entry(side, e, bp)
    return bp
