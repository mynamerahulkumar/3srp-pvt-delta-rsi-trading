"""Typed wrapper around vendored DeltaRestClient: products, candles, market+bracket orders, retries."""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Optional

import requests

from exchange.delta_rest_client.delta_rest_client import DeltaRestClient

logger = logging.getLogger(__name__)


@dataclass
class ProductInfo:
    product_id: int
    symbol: str
    tick_size: float


@dataclass
class PositionView:
    side: str  # "long" | "short" | "flat"
    size: float
    entry_price: Optional[float]
    mark_price: Optional[float]
    realized_pnl: Optional[float]
    unrealized_pnl: Optional[float]


class DeltaExchangeClient:
    """High-level REST operations used by the RSI bot."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        api_secret: str,
        max_retries: int = 3,
        base_delay_seconds: float = 1.0,
    ) -> None:
        self._max_retries = max(0, int(max_retries))
        self._base_delay = float(base_delay_seconds)
        self._client = DeltaRestClient(
            base_url.rstrip("/"),
            api_key=api_key or None,
            api_secret=api_secret or None,
            raise_for_status=True,
        )

    def _sleep_backoff(self, attempt: int) -> None:
        delay = self._base_delay * (2**attempt) + random.uniform(0, 0.25)
        time.sleep(delay)

    def _with_retries(self, fn: Any, op_name: str) -> Any:
        retry_http = (429, 500, 502, 503, 504)
        for attempt in range(self._max_retries + 1):
            try:
                return fn()
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
                logger.warning("[%s] network error: %s (attempt %s)", op_name, e, attempt)
                if attempt >= self._max_retries:
                    raise
                self._sleep_backoff(attempt)
            except requests.exceptions.HTTPError as e:
                resp = e.response
                code = resp.status_code if resp is not None else None
                if code in retry_http and attempt < self._max_retries:
                    logger.warning("[%s] HTTP %s retrying...", op_name, code)
                    self._sleep_backoff(attempt)
                else:
                    raise

    def connectivity_check(self) -> None:
        self._with_retries(lambda: self._client.get_products(query=None, auth=False), "get_products")

    def verify_authenticated_access(self) -> Any:
        """Lightweight authenticated call; raises if API key/secret are wrong for this base_url."""
        return self._with_retries(
            lambda: self._client.get_all_wallet_balances(),
            "get_all_wallet_balances",
        )

    def resolve_product(self, symbol: str) -> ProductInfo:
        products = self._with_retries(
            lambda: self._client.get_products(query=None, auth=False),
            "get_products",
        )
        sym = symbol.strip().upper()
        candidates = [sym]
        if sym == "BTCUSD":
            candidates.append("BTCUSDT")
        if sym == "ETHUSD":
            candidates.append("ETHUSDT")
        for cand in candidates:
            for p in products:
                if str(p.get("symbol", "")).upper() == cand:
                    ts = p.get("tick_size") or p.get("quoting_tick_size") or "0.01"
                    return ProductInfo(
                        product_id=int(p["id"]),
                        symbol=str(p["symbol"]),
                        tick_size=float(ts),
                    )
        raise ValueError(f"Unknown or inactive symbol: {symbol}")

    def get_ticker(self, symbol: str) -> dict[str, Any]:
        return self._with_retries(
            lambda: self._client.get_ticker(symbol, auth=False),
            "get_ticker",
        )

    def get_candles(
        self,
        symbol: str,
        resolution: str,
        start_ts: int,
        end_ts: int,
    ) -> Any:
        return self._with_retries(
            lambda: self._client.get_candles(symbol, resolution, start_ts, end_ts, auth=False),
            "get_candles",
        )

    def set_leverage(self, product_id: int, leverage: int) -> Any:
        return self._with_retries(
            lambda: self._client.set_leverage(product_id, leverage),
            "set_leverage",
        )

    def change_margin_mode(self, margin_mode: str) -> Any:
        return self._with_retries(
            lambda: self._client.change_margin_mode(margin_mode),
            "change_margin_mode",
        )

    def get_margined_position(self, product_id: int) -> Optional[dict[str, Any]]:
        return self._with_retries(
            lambda: self._client.get_margined_position(product_id),
            "get_margined_position",
        )

    def create_order(self, order: dict[str, Any]) -> Any:
        return self._with_retries(
            lambda: self._client.create_order(order),
            "create_order",
        )

    @staticmethod
    def position_view(raw: Optional[dict[str, Any]]) -> PositionView:
        if not raw:
            return PositionView("flat", 0.0, None, None, None, None)
        size = float(raw.get("size", 0) or 0)
        if abs(size) < 1e-12:
            return PositionView("flat", 0.0, None, None, None, None)
        side_raw = str(raw.get("side", "")).lower()
        if side_raw in ("long", "buy"):
            side = "long"
        elif side_raw in ("short", "sell"):
            side = "short"
        else:
            side = "long" if size > 0 else "short"
        return PositionView(
            side=side,
            size=abs(size),
            entry_price=_f(raw.get("entry_price")),
            mark_price=_f(raw.get("mark_price")),
            realized_pnl=_f(raw.get("realized_pnl")),
            unrealized_pnl=_f(raw.get("unrealized_pnl")),
        )


def _f(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build_market_bracket_order(
    *,
    product_id: int,
    side: str,
    size: int,
    reduce_only: bool,
    bracket: dict[str, str],
    trigger_method: str,
) -> dict[str, Any]:
    """
    Single market entry with bracket TP/SL (strings for prices per Delta API).
    `bracket` keys: tp_trigger, tp_limit, sl_trigger, sl_limit.
    """
    order: dict[str, Any] = {
        "product_id": product_id,
        "order_type": "market_order",
        "size": int(size),
        "side": side,
        "reduce_only": bool(reduce_only),
        "bracket_take_profit_price": bracket["tp_trigger"],
        "bracket_take_profit_limit_price": bracket["tp_limit"],
        "bracket_stop_loss_price": bracket["sl_trigger"],
        "bracket_stop_loss_limit_price": bracket["sl_limit"],
        "bracket_stop_trigger_method": trigger_method,
    }
    return order


def build_market_order(
    *,
    product_id: int,
    side: str,
    size: int,
    reduce_only: bool,
) -> dict[str, Any]:
    return {
        "product_id": product_id,
        "order_type": "market_order",
        "size": int(size),
        "side": side,
        "reduce_only": bool(reduce_only),
    }


def price_to_str(price: float) -> str:
    p = f"{price:.12f}".rstrip("0").rstrip(".")
    return p if p else "0"
