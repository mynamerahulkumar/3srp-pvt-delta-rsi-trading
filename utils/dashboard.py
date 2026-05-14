"""Rich terminal dashboard for live RSI bot status."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.text import Text
from tabulate import tabulate


@dataclass
class DashboardModel:
    symbol: str
    current_price: float
    timeframe: str
    candle_time: str
    rsi_period: int
    current_rsi: Optional[float]
    buy_rsi_level: float
    sell_rsi_level: float
    o: Optional[float]
    h: Optional[float]
    low: Optional[float]
    c: Optional[float]
    position_side: str
    entry_price: Optional[float]
    take_profit: Optional[float]
    stop_loss: Optional[float]
    quantity: Optional[float]
    leverage: int
    pnl: Optional[float]
    api_status: str
    strategy_status: str
    last_signal: str
    last_trade: str
    cooldown_timer: str
    dry_run: bool
    log_lines: list[str]


def _title(s: str) -> Text:
    return Text(s, style="bold cyan")


def _panel(title: str, body: str) -> Panel:
    return Panel(Text(body), title=_title(title), border_style="blue", box=box.DOUBLE)


def build_dashboard(m: DashboardModel) -> Group:
    tbl_mkt = tabulate(
        [
            ["Symbol", m.symbol],
            ["Current Price", f"{m.current_price:,.4f}"],
            ["Timeframe", m.timeframe],
            ["Candle Time", m.candle_time],
        ],
        tablefmt="plain",
    )
    tbl_rsi = tabulate(
        [
            ["RSI Period", m.rsi_period],
            ["Current RSI", f"{m.current_rsi:.2f}" if m.current_rsi is not None else "—"],
            ["Buy RSI Level", m.buy_rsi_level],
            ["Sell RSI Level", m.sell_rsi_level],
        ],
        tablefmt="plain",
    )
    if m.o is not None and m.h is not None and m.low is not None and m.c is not None:
        tbl_cnd = tabulate(
            [
                ["Open", m.o],
                ["High", m.h],
                ["Low", m.low],
                ["Close", m.c],
            ],
            tablefmt="plain",
        )
    else:
        tbl_cnd = "—"

    pos_rows = [
        ["Current Position", m.position_side],
        ["Entry Price", m.entry_price if m.entry_price is not None else "—"],
        ["Take Profit", m.take_profit if m.take_profit is not None else "—"],
        ["Stop Loss", m.stop_loss if m.stop_loss is not None else "—"],
        ["Quantity", m.quantity if m.quantity is not None else "—"],
        ["Leverage", m.leverage],
        ["PNL", f"{m.pnl:,.4f}" if m.pnl is not None else "—"],
    ]
    tbl_pos = tabulate(pos_rows, tablefmt="plain")

    tbl_bot = tabulate(
        [
            ["API Status", m.api_status],
            ["Strategy Status", m.strategy_status],
            ["Dry run", "yes" if m.dry_run else "no"],
            ["Last Signal", m.last_signal],
            ["Last Trade", m.last_trade],
            ["Cooldown Timer", m.cooldown_timer],
        ],
        tablefmt="plain",
    )

    log_text = Text()
    for line in m.log_lines:
        if "[ERROR]" in line or "| ERROR |" in line:
            log_text.append(line + "\n", style="bold red")
        elif "[SIGNAL]" in line or "| SIGNAL |" in line:
            log_text.append(line + "\n", style="bold yellow")
        elif "[ORDER]" in line or "| ORDER |" in line:
            log_text.append(line + "\n", style="bold green")
        elif "[TP/SL]" in line:
            log_text.append(line + "\n", style="bold magenta")
        elif "[SUCCESS]" in line:
            log_text.append(line + "\n", style="bold green")
        else:
            log_text.append(line + "\n", style="dim")

    return Group(
        _panel("LIVE MARKET DATA", tbl_mkt),
        _panel("RSI DATA", tbl_rsi),
        _panel("CURRENT CANDLE", tbl_cnd),
        _panel("POSITION DETAILS", tbl_pos),
        _panel("BOT STATUS", tbl_bot),
        Panel(log_text, title=_title("LOG STREAM"), border_style="blue", box=box.DOUBLE),
    )
