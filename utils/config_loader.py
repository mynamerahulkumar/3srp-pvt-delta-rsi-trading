"""Load and validate YAML config; Delta API key/secret come from .env only."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from utils.helpers import TIMEFRAME_TO_RESOLUTION

REPO_ROOT = Path(__file__).resolve().parent.parent


def _env_credential(raw: str | None) -> str:
    """Normalize API key/secret from the environment (trim whitespace, strip UTF-8 BOM)."""
    v = str(raw or "").strip()
    if v.startswith("\ufeff"):
        v = v.lstrip("\ufeff")
    return v


@dataclass
class ExchangeConfig:
    api_key: str
    api_secret: str
    base_url: str


@dataclass
class TradingConfig:
    symbol: str
    timeframe: str
    quantity: int
    leverage: int
    margin_mode: str


@dataclass
class StrategyConfig:
    rsi_period: int
    buy_rsi_level: float
    sell_rsi_level: float


@dataclass
class RiskConfig:
    enable_bracket_tp_sl: bool
    take_profit_percent: float
    stop_loss_percent: float
    tp_limit_buffer_percent: float
    sl_limit_buffer_percent: float
    bracket_stop_trigger_method: str


@dataclass
class ExecutionConfig:
    order_type: str
    cooldown_seconds: float
    max_open_positions: int
    enable_long: bool
    enable_short: bool
    reduce_only: bool
    dry_run: bool
    poll_interval_seconds: float
    api_max_retries: int
    api_retry_base_delay_seconds: float


@dataclass
class LoggingConfig:
    save_logs: bool
    log_file: str
    log_max_bytes: int
    log_backup_count: int


@dataclass
class DashboardConfig:
    enable_terminal_ui: bool
    refresh_interval: float
    log_tail_lines: int


@dataclass
class BonusConfig:
    telegram_enabled: bool
    telegram_bot_token: str
    telegram_chat_id: str
    trade_history_csv: str
    daily_pnl_json: str


@dataclass
class AppConfig:
    exchange: ExchangeConfig
    trading: TradingConfig
    strategy: StrategyConfig
    risk_management: RiskConfig
    execution: ExecutionConfig
    logging: LoggingConfig
    dashboard: DashboardConfig
    bonus: BonusConfig


def _req(d: dict[str, Any], key: str) -> Any:
    if key not in d:
        raise KeyError(f"Missing config key: {key}")
    return d[key]


def resolve_config_path(config_str: str | Path) -> Path | None:
    """Resolve a config path: cwd-relative first, then repo root (same idea as run_bot_once)."""
    p = Path(config_str).expanduser()
    if p.is_file():
        return p.resolve()
    q = REPO_ROOT / Path(config_str).expanduser()
    if q.is_file():
        return q.resolve()
    return None


def load_config(path: str | Path) -> AppConfig:
    load_dotenv(REPO_ROOT / ".env")
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Config not found: {p}")

    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError("Invalid YAML root")

    ex = raw.get("exchange") or {}
    tr = raw.get("trading") or {}
    st = raw.get("strategy") or {}
    rk = raw.get("risk_management") or {}
    exn = raw.get("execution") or {}
    lg = raw.get("logging") or {}
    db = raw.get("dashboard") or {}
    bn = raw.get("bonus") or {}

    api_key = _env_credential(os.getenv("DELTA_API_KEY"))
    api_secret = _env_credential(os.getenv("DELTA_API_SECRET"))
    base_url = str(ex.get("base_url", "https://api.delta.exchange"))

    cfg = AppConfig(
        exchange=ExchangeConfig(api_key=api_key, api_secret=api_secret, base_url=base_url),
        trading=TradingConfig(
            symbol=str(_req(tr, "symbol")),
            timeframe=str(_req(tr, "timeframe")),
            quantity=int(tr.get("quantity", 1)),
            leverage=int(tr.get("leverage", 1)),
            margin_mode=str(tr.get("margin_mode", "isolated")),
        ),
        strategy=StrategyConfig(
            rsi_period=int(st.get("rsi_period", 14)),
            buy_rsi_level=float(st.get("buy_rsi_level", 30)),
            sell_rsi_level=float(st.get("sell_rsi_level", 70)),
        ),
        risk_management=RiskConfig(
            enable_bracket_tp_sl=bool(rk.get("enable_bracket_tp_sl", True)),
            take_profit_percent=float(rk.get("take_profit_percent", 5)),
            stop_loss_percent=float(rk.get("stop_loss_percent", 3)),
            tp_limit_buffer_percent=float(rk.get("tp_limit_buffer_percent", 0.1)),
            sl_limit_buffer_percent=float(rk.get("sl_limit_buffer_percent", 0.1)),
            bracket_stop_trigger_method=str(rk.get("bracket_stop_trigger_method", "mark_price")),
        ),
        execution=ExecutionConfig(
            order_type=str(exn.get("order_type", "market")).lower(),
            cooldown_seconds=float(exn.get("cooldown_seconds", 20)),
            max_open_positions=int(exn.get("max_open_positions", 1)),
            enable_long=bool(exn.get("enable_long", True)),
            enable_short=bool(exn.get("enable_short", True)),
            reduce_only=bool(exn.get("reduce_only", False)),
            dry_run=bool(exn.get("dry_run", False)),
            poll_interval_seconds=float(exn.get("poll_interval_seconds", 5)),
            api_max_retries=int(exn.get("api_max_retries", 3)),
            api_retry_base_delay_seconds=float(exn.get("api_retry_base_delay_seconds", 1.0)),
        ),
        logging=LoggingConfig(
            save_logs=bool(lg.get("save_logs", True)),
            log_file=str(lg.get("log_file", "logs/bot.log")),
            log_max_bytes=int(lg.get("log_max_bytes", 1_048_576)),
            log_backup_count=int(lg.get("log_backup_count", 5)),
        ),
        dashboard=DashboardConfig(
            enable_terminal_ui=bool(db.get("enable_terminal_ui", True)),
            refresh_interval=float(db.get("refresh_interval", 2)),
            log_tail_lines=int(db.get("log_tail_lines", 12)),
        ),
        bonus=BonusConfig(
            telegram_enabled=bool(bn.get("telegram_enabled", False)),
            telegram_bot_token=str(bn.get("telegram_bot_token", "") or os.getenv("TELEGRAM_BOT_TOKEN", "")),
            telegram_chat_id=str(bn.get("telegram_chat_id", "") or os.getenv("TELEGRAM_CHAT_ID", "")),
            trade_history_csv=str(bn.get("trade_history_csv", "data/trade_history.csv")),
            daily_pnl_json=str(bn.get("daily_pnl_json", "data/daily_pnl.json")),
        ),
    )
    validate_app_config(cfg)
    return cfg


def validate_app_config(cfg: AppConfig) -> None:
    if cfg.execution.order_type != "market":
        raise ValueError("Only market orders are supported (execution.order_type must be 'market').")
    if cfg.strategy.rsi_period < 2:
        raise ValueError("strategy.rsi_period must be >= 2")
    if cfg.strategy.buy_rsi_level >= cfg.strategy.sell_rsi_level:
        raise ValueError("buy_rsi_level must be less than sell_rsi_level")
    if not cfg.execution.dry_run:
        if not cfg.exchange.api_key or not cfg.exchange.api_secret:
            raise ValueError(
                "DELTA_API_KEY and DELTA_API_SECRET must be set in .env (repo root) unless execution.dry_run is true"
            )
    if cfg.trading.quantity < 1:
        raise ValueError("trading.quantity must be >= 1")
    if cfg.execution.max_open_positions < 1:
        raise ValueError("execution.max_open_positions must be >= 1")
    tf = cfg.trading.timeframe.strip().lower()
    if tf not in TIMEFRAME_TO_RESOLUTION:
        allowed = ", ".join(sorted(TIMEFRAME_TO_RESOLUTION))
        raise ValueError(f"trading.timeframe must be one of: {allowed} (got {cfg.trading.timeframe!r})")
