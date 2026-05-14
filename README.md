# Delta Exchange RSI Trading Bot

Production-style Python bot for **Delta Exchange** perpetual futures. It trades a configurable symbol (for example **BTCUSD** / **ETHUSD** in config; on the **global** API these resolve to **BTCUSDT** / **ETHUSDT** when needed), uses **market orders only** for entries, and can attach **bracket take-profit / stop-loss** in one request as described in Delta’s API.

> **Risk:** Trading crypto futures can lose more than your deposit. This software is provided as-is with no warranty. Test on **testnet** or with **`dry_run: true`** before live trading.

## Features

- RSI oversold / overbought signals with configurable levels and period  
- **Market** entries only (no limit entry orders)  
- Optional **bracket TP/SL** from percentage settings (`risk_management`)  
- **Configurable YAML** (`config.yaml`) — symbol, timeframe, leverage, cooldown, long/short toggles, logging, dashboard  
- **Rich** terminal dashboard (optional) plus rotating **file logs**  
- **Dry-run** mode (no authenticated order calls; public candles/tickers only)  
- Retries on transient network / HTTP errors  
- Optional **Telegram** alerts and **CSV** trade history (see `bonus` in config)  
- Graceful shutdown on **Ctrl+C** / SIGTERM  

**Note:** The original spec referenced `bkp/code_template_delta.md`, which is **not present** in this repository. Implementation follows [`project_requirements.md`](project_requirements.md), [`bkp/tp_sl_delta.md`](bkp/tp_sl_delta.md), and the vendored client under [`exchange/delta_rest_client/`](exchange/delta_rest_client/).

## Requirements

- **Python 3.10+** (tested with 3.13)  
- Delta Exchange account and **API key** (global vs India use different `base_url` and keys — see client docstring in `exchange/delta_rest_client/delta_rest_client.py`)

## Installation

```bash
cd /path/to/3srp-pvt-delta-rsi-trading
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

1. Copy the example file:

   ```bash
   cp config.example.yaml config.yaml
   ```

2. Create a **`.env`** file in the repository root with **`DELTA_API_KEY`** and **`DELTA_API_SECRET`** (the bot does not read these from `config.yaml`).

3. Edit **`config.yaml`**:

   - Set `exchange.base_url` (for example `https://api.delta.exchange` for global, or `https://api.india.delta.exchange` for India)  
   - Set `trading.symbol` (e.g. `BTCUSD`, `ETHUSD`, or directly `BTCUSDT` on global)  
   - Tune `strategy`, `risk_management`, `execution`, `logging`, `dashboard`, `bonus`

### Example `config.yaml` (structure)

See [`config.example.yaml`](config.example.yaml) for a full nested example (valid YAML).

### Strategy

- **LONG (buy):** RSI ≤ `strategy.buy_rsi_level` (default 30)  
- **SHORT (sell):** RSI ≥ `strategy.sell_rsi_level` (default 70)  
- Uses the **last closed** candle for RSI to avoid repainting the forming bar  
- **Cooldown** (`execution.cooldown_seconds`) and **flat position** check reduce repeat entries  

### TP / SL (percentages)

With `risk_management.enable_bracket_tp_sl: true`, TP/SL **trigger** and **limit** prices are derived from the reference price and your percentages (see [`bkp/tp_sl_delta.md`](bkp/tp_sl_delta.md)). Bracket **exit** orders use limit prices required by the exchange; **entry** remains a **market** order.

## How to run

```bash
source .venv/bin/activate
python main.py
```

Custom config path:

```bash
python main.py --config /path/to/config.yaml
```

Start with **`execution.dry_run: true`** to verify connectivity, candles, RSI, and UI without placing orders.

## Delta API setup

1. Create API keys in the Delta dashboard for the same environment as `base_url` (global vs India vs testnet).  
2. Enable trading permissions as required by your account.  
3. Fund the wallet and choose **isolated** or **cross** margin consistently with `trading.margin_mode`.

## Project layout

```
main.py
config.example.yaml
requirements.txt
README.md
strategy/rsi_strategy.py
exchange/delta_client.py
exchange/delta_rest_client/   # vendored REST client
utils/
  config_loader.py
  logger.py
  indicators.py
  risk_management.py
  helpers.py
  dashboard.py
data/
logs/
```

## AWS Lightsail / low-RAM notes

- Use a **venv** on the instance; avoid loading huge history windows (lookback is capped by timeframe and RSI period).  
- Prefer a modest `dashboard.refresh_interval` and `execution.poll_interval_seconds` to limit API rate.

## License / compliance

Ensure your use complies with Delta Exchange terms and local regulations. **Do not** commit real `config.yaml` or `.env` with secrets (they are listed in `.gitignore`).
