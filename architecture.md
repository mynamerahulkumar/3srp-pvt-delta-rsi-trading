# Architecture — Delta RSI Trading Bot

This document describes how the bot is structured, how data flows on each loop, and where to change behavior. It complements [README.md](README.md) and [project_requirements.md](project_requirements.md).

## System overview

The application is a **single-process** Python program. [main.py](main.py) loads configuration, wires logging and optional Rich UI, and runs a **poll loop**: fetch candles, compute RSI, evaluate the strategy, optionally place a **market** order with optional **bracket TP/SL**, then sleep.

```mermaid
flowchart TB
  subgraph entry [Entry]
    mainPy[main.py]
  end
  subgraph config [Configuration]
    yaml[config.yaml]
    loader[utils/config_loader.py]
  end
  subgraph exchange [Exchange]
    wrapper[exchange/delta_client.py]
    vendor[exchange/delta_rest_client]
  end
  subgraph strategy [Strategy]
    rsi[strategy/rsi_strategy.py]
  end
  subgraph utils [Utilities]
    ind[utils/indicators.py]
    risk[utils/risk_management.py]
    log[utils/logger.py]
    dash[utils/dashboard.py]
    hlp[utils/helpers.py]
  end
  mainPy --> loader
  loader --> yaml
  mainPy --> wrapper
  wrapper --> vendor
  mainPy --> rsi
  mainPy --> ind
  rsi --> risk
  mainPy --> log
  mainPy --> dash
  mainPy --> hlp
```

## Module responsibilities

| Layer | Module | Role |
|--------|--------|------|
| Entry | `main.py` | CLI, shutdown signals, startup checks, loop orchestration, order submission, dashboard refresh |
| Config | `utils/config_loader.py` | YAML → typed `AppConfig`; Delta API key/secret from repo-root `.env` only; validation |
| Exchange | `exchange/delta_client.py` | Retries, product resolution (e.g. BTCUSD→BTCUSDT on global), candles, ticker, positions, `create_order` payloads |
| Exchange | `exchange/delta_rest_client/` | Vendored Delta REST client (signing, HTTP) |
| Strategy | `strategy/rsi_strategy.py` | RSI thresholds → side signal; cooldown; flat-position guard; `OrderPlan` + bracket price strings |
| Indicators | `utils/indicators.py` | Candles → `pandas` DataFrame; RSI via `ta` |
| Risk | `utils/risk_management.py` | Percentage TP/SL; tick rounding; sanity checks vs entry |
| Ops | `utils/logger.py` | Console + rotating file + ring buffer for UI log tail |
| UI | `utils/dashboard.py` | Rich + tabulate layout from `DashboardModel` |
| Ops | `utils/helpers.py` | Timeframe mapping, CSV append, Telegram stub, cooldown math |

## Runtime sequence (one iteration)

```mermaid
sequenceDiagram
  participant Main as main.py
  participant Client as DeltaExchangeClient
  participant API as Delta REST API
  participant Ind as indicators.py
  participant Strat as rsi_strategy.py
  participant Risk as risk_management.py
  Main->>Client: get_candles
  Client->>API: GET /v2/history/candles
  API-->>Client: OHLC rows
  Client-->>Main: candles
  Main->>Ind: candles_to_dataframe, compute_rsi
  Ind-->>Main: rsi_val, last closed candle
  Main->>Client: get_ticker
  Client->>API: GET /v2/tickers/{symbol}
  API-->>Main: mark/spot price
  Main->>Client: get_margined_position
  Client->>API: GET /v2/positions/margined
  API-->>Main: PositionView
  Main->>Strat: compute_signal, should_enter
  Strat->>Risk: compute_bracket_prices when bracket on
  Risk-->>Strat: trigger and limit prices
  Strat-->>Main: allow / deny trade
  alt trade allowed and not dry_run
    Main->>Client: create_order market plus bracket
    Client->>API: POST /v2/orders
  end
  Main->>Main: build_dashboard, sleep poll_interval
```

## Directory layout (logical)

```
main.py
config.example.yaml
requirements.txt
README.md
architecture.md
exchange/
  __init__.py
  delta_client.py          # wrapper + order builders
  delta_rest_client/       # vendored SDK
strategy/
  rsi_strategy.py
utils/
  config_loader.py
  logger.py
  indicators.py
  risk_management.py
  helpers.py
  dashboard.py
data/                       # CSV / JSON outputs
logs/                       # rotating bot.log
```

## Code snippets (from the codebase)

### 1. Main loop iteration (data → signal → order)

The iteration ties public market data, optional authenticated position read, and strategy gates together:

```58:95:main.py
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
```

### 2. Strategy signal and entry guard

RSI compares against YAML levels; entries are blocked during cooldown or when a position is already open:

```27:53:strategy/rsi_strategy.py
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
```

### 3. Exchange wrapper: retries and symbol alias

Network failures and selected HTTP statuses retry with exponential backoff. Configured `BTCUSD` / `ETHUSD` can resolve to `BTCUSDT` / `ETHUSDT` on the global API:

```59:100:exchange/delta_client.py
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
```

## Sample configuration (excerpt)

Minimal illustration of how thresholds and execution flags drive behavior (see [config.example.yaml](config.example.yaml) for the full file):

```yaml
trading:
  symbol: "BTCUSD"
  timeframe: "1m"
  quantity: 1
  leverage: 5

strategy:
  rsi_period: 14
  buy_rsi_level: 30
  sell_rsi_level: 70

execution:
  cooldown_seconds: 20
  dry_run: true
  enable_long: true
  enable_short: true

risk_management:
  enable_bracket_tp_sl: true
  take_profit_percent: 5
  stop_loss_percent: 3
```

**Example interpretation:** with `buy_rsi_level: 30`, a **long** signal is considered when the last closed candle’s RSI is at or below 30. With `dry_run: true`, the bot logs the bracket math and would-be order but does not call authenticated order endpoints.

## Sample log lines (illustrative)

With `logging` at INFO, a dry-run cycle might produce lines similar to:

```text
14:02:01 | INFO | RSI = 28.40
14:02:01 | INFO | [SIGNAL] LONG signal detected
14:02:01 | INFO | [ORDER] DRY-RUN market buy size=1
14:02:01 | INFO | [TP/SL] bracket {'tp_trigger': '...', 'tp_limit': '...', 'sl_trigger': '...', 'sl_limit': '...'}
```

## Extension points

- **Strategy:** change rules in `strategy/rsi_strategy.py` (e.g. add confirmation bars or trend filter) while keeping `compute_signal` / `should_enter` boundaries clear.
- **Sizing / risk:** today size comes from `trading.quantity`; position sizing or max notional could live in `utils/risk_management.py` or a new module.
- **Execution:** add order types only if the product requirements change; the current contract is **market entries only** with optional bracket exits.

## Related documents

- [bkp/tp_sl_delta.md](bkp/tp_sl_delta.md) — bracket field semantics and percentage examples  
- [bkp/processstart.md](bkp/processstart.md) — optional multi-script process control (not wired into this repo by default)
