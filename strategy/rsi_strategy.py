"""RSI signal generation, cooldown, position guards, and dry-run execution."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Literal, Optional

from exchange.delta_client import PositionView, price_to_str
from utils.config_loader import AppConfig
from utils.helpers import cooldown_remaining

logger = logging.getLogger(__name__)

SignalSide = Literal["long", "short"]


@dataclass
class StrategyState:
    last_trade_monotonic: float = 0.0
    last_signal: Optional[SignalSide] = None
    last_tp: Optional[float] = None
    last_sl: Optional[float] = None


def compute_signal(rsi: Optional[float], cfg: AppConfig) -> Optional[SignalSide]:
    if rsi is None:
        return None
    if cfg.execution.enable_long and rsi <= cfg.strategy.buy_rsi_level:
        return "long"
    if cfg.execution.enable_short and rsi >= cfg.strategy.sell_rsi_level:
        return "short"
    return None


def should_enter(
    signal: Optional[SignalSide],
    position: PositionView,
    cfg: AppConfig,
    state: StrategyState,
) -> tuple[bool, str]:
    if signal is None:
        return False, "no_signal"

    rem = cooldown_remaining(state.last_trade_monotonic, cfg.execution.cooldown_seconds)
    if rem > 0:
        return False, f"cooldown_{rem:.1f}s"

    if position.side != "flat":
        return False, "position_open"

    return True, "ok"


def record_trade(state: StrategyState, side: SignalSide) -> None:
    state.last_trade_monotonic = time.monotonic()
    state.last_signal = side


@dataclass
class OrderPlan:
    side: str  # "buy" / "sell"
    strategy_side: SignalSide
    bracket_strings: Optional[dict[str, str]]


def plan_market_order(
    signal: SignalSide,
    entry_price: float,
    cfg: AppConfig,
    tick_size: float,
) -> OrderPlan:
    from utils.risk_management import compute_bracket_prices

    side = "buy" if signal == "long" else "sell"
    strat_side = "long" if signal == "long" else "short"

    if not cfg.risk_management.enable_bracket_tp_sl:
        return OrderPlan(side=side, strategy_side=strat_side, bracket_strings=None)

    bp = compute_bracket_prices(
        entry_price,
        strat_side,
        cfg.risk_management.take_profit_percent,
        cfg.risk_management.stop_loss_percent,
        cfg.risk_management.tp_limit_buffer_percent,
        cfg.risk_management.sl_limit_buffer_percent,
        tick_size,
    )
    bracket = {
        "tp_trigger": price_to_str(bp.take_profit_trigger),
        "tp_limit": price_to_str(bp.take_profit_limit),
        "sl_trigger": price_to_str(bp.stop_loss_trigger),
        "sl_limit": price_to_str(bp.stop_loss_limit),
    }
    return OrderPlan(side=side, strategy_side=strat_side, bracket_strings=bracket)
