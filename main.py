#!/usr/bin/env python3
"""Delta Exchange RSI bot entrypoint: config-driven loop, dashboard, graceful shutdown."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import colorama
import requests
from rich.console import Console
from rich.live import Live

from exchange.delta_client import (
    DeltaExchangeClient,
    PositionView,
    build_market_bracket_order,
    build_market_order,
)
from strategy.rsi_strategy import (
    StrategyState,
    compute_signal,
    plan_market_order,
    record_trade,
    should_enter,
)
from utils.config_loader import AppConfig, load_config, resolve_config_path
from utils.dashboard import DashboardModel, build_dashboard
from utils.helpers import (
    append_trade_csv,
    lookback_seconds,
    send_telegram,
    timeframe_to_resolution,
)
from utils.indicators import candles_to_dataframe, compute_rsi, latest_rsi_and_candle
from utils.logger import get_ring_handler, setup_logging

logger = logging.getLogger(__name__)


def _log_delta_auth_401_hints(base_url: str, err: requests.exceptions.HTTPError) -> None:
    """Explain common causes when Delta returns 401 / invalid_api_key (credentials are never logged)."""
    body = ""
    try:
        if err.response is not None and err.response.text:
            body = err.response.text[:500]
    except Exception:
        body = ""
    logger.critical(
        "Delta API rejected credentials (HTTP 401). Response snippet: %s",
        body if body else "(empty body)",
    )
    logger.critical(
        "Checklist: (1) Keys must be created on the same environment as exchange.base_url — "
        "Global production: https://api.delta.exchange ; India production: https://api.india.delta.exchange ; "
        "testnet keys only work on testnet hosts. "
        "(2) Copy DELTA_API_KEY and DELTA_API_SECRET from the Delta dashboard again; revoke old keys if unsure. "
        "(3) Repo root .env only; no extra spaces. Current base_url=%s",
        base_url.rstrip("/"),
    )


def _pick_price(ticker: dict[str, Any], fallback: float) -> float:
    for k in ("mark_price", "spot_price", "close", "last_price"):
        v = ticker.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return float(fallback)


def _run_iteration(
    cfg: AppConfig,
    client: DeltaExchangeClient,
    product_id: int,
    api_symbol: str,
    display_symbol: str,
    tick_size: float,
    state: StrategyState,
    last_human: dict[str, str],
) -> DashboardModel:
    sym = api_symbol
    res = timeframe_to_resolution(cfg.trading.timeframe)
    end = int(time.time())
    start = end - lookback_seconds(cfg.trading.timeframe, cfg.strategy.rsi_period)

    logger.debug("Fetching candles %s %s %s-%s", sym, res, start, end)
    candles = client.get_candles(sym, res, start, end)
    df = candles_to_dataframe(candles)
    rsi_series = compute_rsi(df, cfg.strategy.rsi_period)
    rsi_val, candle = latest_rsi_and_candle(df, rsi_series, closed_only=True)

    if rsi_val is not None:
        logger.info("RSI = %.2f", rsi_val)

    ticker = client.get_ticker(sym)
    close_fb = float(candle["close"]) if candle is not None else 0.0
    price = _pick_price(ticker, close_fb)

    if cfg.execution.dry_run:
        pos = PositionView("flat", 0.0, None, None, None, None)
    else:
        raw_pos = client.get_margined_position(product_id)
        pos = DeltaExchangeClient.position_view(raw_pos)

    signal_side = compute_signal(rsi_val, cfg)
    if signal_side:
        last_human["last_signal"] = signal_side.upper()
    ok, reason = should_enter(signal_side, pos, cfg, state)
    cooldown_s = ""
    if state.last_trade_monotonic > 0:
        from utils.helpers import cooldown_remaining

        rem = cooldown_remaining(state.last_trade_monotonic, cfg.execution.cooldown_seconds)
        cooldown_s = f"{rem:.1f}s" if rem > 0 else "ready"

    strat = "RUNNING"
    if rsi_val is None:
        strat = "WARMUP (need more candles)"

    if not ok and signal_side and reason != "no_signal":
        logger.debug("Skip trade: %s", reason)

    if ok and signal_side is not None:
        logger.info("[SIGNAL] %s signal detected", signal_side.upper())
        plan = plan_market_order(signal_side, price, cfg, tick_size)
        try:
            if cfg.execution.dry_run:
                logger.info("[ORDER] DRY-RUN market %s size=%s", plan.side, cfg.trading.quantity)
                if plan.bracket_strings:
                    logger.info("[TP/SL] bracket %s", plan.bracket_strings)
                last_human["last_trade"] = f"DRY-RUN {plan.side}"
                record_trade(state, signal_side)
            else:
                if plan.bracket_strings:
                    order = build_market_bracket_order(
                        product_id=product_id,
                        side=plan.side,
                        size=cfg.trading.quantity,
                        reduce_only=cfg.execution.reduce_only,
                        bracket=plan.bracket_strings,
                        trigger_method=cfg.risk_management.bracket_stop_trigger_method,
                    )
                else:
                    order = build_market_order(
                        product_id=product_id,
                        side=plan.side,
                        size=cfg.trading.quantity,
                        reduce_only=cfg.execution.reduce_only,
                    )
                result = client.create_order(order)
                logger.info("[ORDER] MARKET %s EXECUTED response=%s", plan.side, result)
                if plan.bracket_strings:
                    logger.info("[TP/SL] TP AND SL ATTACHED")
                    state.last_tp = float(plan.bracket_strings["tp_trigger"])
                    state.last_sl = float(plan.bracket_strings["sl_trigger"])
                else:
                    state.last_tp = None
                    state.last_sl = None
                last_human["last_trade"] = f"{plan.side} @ ~{price:.4f}"
                record_trade(state, signal_side)
                logger.info("[SUCCESS] Trade flow completed")
                append_trade_csv(
                    cfg.bonus.trade_history_csv,
                    {
                        "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "symbol": sym,
                        "side": plan.side,
                        "size": cfg.trading.quantity,
                        "rsi": rsi_val,
                        "price": price,
                    },
                )
                if cfg.bonus.telegram_enabled:
                    send_telegram(
                        cfg.bonus.telegram_bot_token,
                        cfg.bonus.telegram_chat_id,
                        f"Order {plan.side} {sym} size {cfg.trading.quantity} RSI {rsi_val}",
                    )
        except requests.exceptions.HTTPError as e:
            logger.error("[ERROR] Order failed: %s", e)
            strat = "ORDER ERROR"
        except Exception as e:
            logger.error("[ERROR] Unexpected: %s", e)
            strat = "ERROR"

    candle_time = "—"
    o = h = low = c = None
    if candle is not None:
        candle_time = str(candle["time"])
        o, h, low, c = float(candle["open"]), float(candle["high"]), float(candle["low"]), float(candle["close"])

    pnl = pos.unrealized_pnl
    if pnl is None and pos.realized_pnl is not None:
        pnl = pos.realized_pnl

    tp_disp = state.last_tp if pos.side != "flat" else None
    sl_disp = state.last_sl if pos.side != "flat" else None

    ring = get_ring_handler()
    log_lines = ring.tail(cfg.dashboard.log_tail_lines) if ring else []

    return DashboardModel(
        symbol=display_symbol if display_symbol == api_symbol else f"{display_symbol} → {api_symbol}",
        current_price=price,
        timeframe=cfg.trading.timeframe,
        candle_time=candle_time,
        rsi_period=cfg.strategy.rsi_period,
        current_rsi=rsi_val,
        buy_rsi_level=cfg.strategy.buy_rsi_level,
        sell_rsi_level=cfg.strategy.sell_rsi_level,
        o=o,
        h=h,
        low=low,
        c=c,
        position_side=pos.side.upper(),
        entry_price=pos.entry_price,
        take_profit=tp_disp,
        stop_loss=sl_disp,
        quantity=pos.size if pos.side != "flat" else None,
        leverage=cfg.trading.leverage,
        pnl=pnl,
        api_status="CONNECTED",
        strategy_status=strat,
        last_signal=last_human.get("last_signal", "—"),
        last_trade=last_human.get("last_trade", "—"),
        cooldown_timer=cooldown_s or "—",
        dry_run=cfg.execution.dry_run,
        log_lines=log_lines,
    )


def run_bot(cfg: AppConfig, *, config_path: Path | None = None) -> int:
    colorama.init()
    ring = setup_logging(
        log_file=cfg.logging.log_file,
        save_logs=cfg.logging.save_logs,
        log_max_bytes=cfg.logging.log_max_bytes,
        log_backup_count=cfg.logging.log_backup_count,
        ring_maxlen=500,
    )
    _ = ring
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)

    if config_path is not None:
        logger.info(
            "Config file=%s base_url=%s symbol=%s timeframe=%s dry_run=%s",
            config_path.resolve(),
            cfg.exchange.base_url.rstrip("/"),
            cfg.trading.symbol,
            cfg.trading.timeframe,
            cfg.execution.dry_run,
        )

    shutdown = threading.Event()

    def _stop(*_: Any) -> None:
        logger.info("Shutdown requested (SIGINT/SIGTERM)")
        shutdown.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    client = DeltaExchangeClient(
        cfg.exchange.base_url,
        cfg.exchange.api_key,
        cfg.exchange.api_secret,
        max_retries=cfg.execution.api_max_retries,
        base_delay_seconds=cfg.execution.api_retry_base_delay_seconds,
    )

    try:
        client.connectivity_check()
    except Exception as e:
        logger.critical("[ERROR] Exchange connectivity failed: %s", e)
        return 1

    if not cfg.execution.dry_run:
        try:
            client.verify_authenticated_access()
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 401:
                _log_delta_auth_401_hints(cfg.exchange.base_url, e)
                return 1
            logger.critical("[ERROR] Authenticated API check failed: %s", e)
            return 1
        except Exception as e:
            logger.critical("[ERROR] Authenticated API check failed: %s", e)
            return 1

    try:
        product = client.resolve_product(cfg.trading.symbol)
    except Exception as e:
        logger.critical("[ERROR] Symbol resolution failed: %s", e)
        return 1

    if not cfg.execution.dry_run:
        try:
            client.set_leverage(product.product_id, int(cfg.trading.leverage))
            client.change_margin_mode(cfg.trading.margin_mode)
            logger.info("Leverage %s and margin mode %s applied", cfg.trading.leverage, cfg.trading.margin_mode)
        except requests.exceptions.HTTPError as e:
            logger.error("[ERROR] Leverage or margin mode failed (continuing): %s", e)

    state = StrategyState()
    last_human: dict[str, str] = {"last_signal": "—", "last_trade": "—"}

    console = Console()
    live_holder: dict[str, Any] = {}

    def tick() -> None:
        try:
            model = _run_iteration(
                cfg,
                client,
                product.product_id,
                product.symbol,
                cfg.trading.symbol,
                product.tick_size,
                state,
                last_human,
            )
            if cfg.dashboard.enable_terminal_ui and "live" in live_holder:
                live_holder["live"].update(build_dashboard(model))
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
        ) as e:
            logger.warning("[ERROR] Network timeout retrying... %s", e)
            time.sleep(cfg.execution.api_retry_base_delay_seconds * 2)
        except requests.exceptions.HTTPError as e:
            logger.error("[ERROR] HTTP: %s", e)
            time.sleep(cfg.execution.poll_interval_seconds)
        except Exception as e:
            logger.error("[ERROR] Loop: %s", e)
            time.sleep(cfg.execution.poll_interval_seconds)

    if cfg.dashboard.enable_terminal_ui:
        refresh = max(0.25, float(cfg.dashboard.refresh_interval))
        rps = min(4.0, 1.0 / refresh)
        with Live(console=console, refresh_per_second=rps) as live:
            live_holder["live"] = live
            while not shutdown.is_set():
                tick()
                if shutdown.is_set():
                    break
                time.sleep(cfg.execution.poll_interval_seconds)
    else:
        while not shutdown.is_set():
            try:
                model = _run_iteration(
                    cfg,
                    client,
                    product.product_id,
                    product.symbol,
                    cfg.trading.symbol,
                    product.tick_size,
                    state,
                    last_human,
                )
                logger.info(
                    "Price=%s RSI=%s pos=%s",
                    model.current_price,
                    model.current_rsi,
                    model.position_side,
                )
            except Exception as e:
                logger.error("[ERROR] %s", e)
            time.sleep(cfg.execution.poll_interval_seconds)

    logging.shutdown()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Delta RSI trading bot")
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to config YAML (default: config.yaml)",
    )
    args = parser.parse_args()
    resolved = resolve_config_path(args.config)
    if resolved is None:
        print(
            f"Config not found: {args.config!r}\n"
            "Tried current working directory and repository root next to main.py.\n"
            "Copy config.example.yaml to config.yaml and set keys, or pass --config with an absolute path.",
            file=sys.stderr,
        )
        return 1
    try:
        cfg = load_config(resolved)
    except Exception as e:
        print(f"Invalid config: {e}", file=sys.stderr)
        return 1
    return run_bot(cfg, config_path=resolved)


if __name__ == "__main__":
    raise SystemExit(main())
