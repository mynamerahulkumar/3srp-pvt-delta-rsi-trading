# FULL GITHUB COPILOT PROMPT — RSI TRADING BOT FOR DELTA EXCHANGE

Create a professional production-ready Python crypto trading bot using the Delta Exchange API.

The bot must implement an RSI (Relative Strength Index) trading strategy for:

* BTCUSD
* ETHUSD

The symbol must be configurable from config.yaml.

Use these reference files while implementing:

* bkp/code_template_delta.md
* bkp/python-rest-client-master/delta_rest_client/delta_rest_client.py
* bkp/tp_sl_delta.md

The bot must support:

* LONG entry when RSI reaches oversold level
* SHORT entry when RSI reaches overbought level

Example:

* RSI <= 30 → BUY/LONG
* RSI >= 70 → SELL/SHORT

All RSI levels must be configurable.

IMPORTANT:
The bot must ALWAYS execute MARKET ORDERS only.
Never place LIMIT orders.

---

## PROJECT REQUIREMENTS

Create a clean modular project structure:

project/
│
├── main.py
├── config.yaml
├── requirements.txt
├── README.md
├── strategy/
│   └── rsi_strategy.py
├── exchange/
│   └── delta_client.py
├── utils/
│   ├── logger.py
│   ├── indicators.py
│   ├── risk_management.py
│   └── helpers.py
├── logs/
│   └── bot.log
└── data/

---

## CONFIGURATION

Everything must be configurable from config.yaml.

Example:

exchange:
api_key: "YOUR_API_KEY"
api_secret: "YOUR_API_SECRET"
base_url: "https://api.delta.exchange"

trading:
symbol: "BTCUSD"
timeframe: "1m"
quantity: 1
leverage: 5
margin_mode: "isolated"

strategy:
rsi_period: 14
buy_rsi_level: 30
sell_rsi_level: 70

risk_management:
take_profit_percent: 5
stop_loss_percent: 3

execution:
order_type: "market"
cooldown_seconds: 20
max_open_positions: 1
enable_long: true
enable_short: true
reduce_only: false

logging:
save_logs: true
log_file: "logs/bot.log"

dashboard:
enable_terminal_ui: true
refresh_interval: 2

---

## RSI STRATEGY LOGIC

Implement RSI strategy using:

* pandas
* numpy
* ta library OR manual RSI calculation

Bot should continuously:

1. Fetch latest candles
2. Calculate RSI
3. Detect signals
4. Execute trade automatically

LONG ENTRY:

* If RSI <= buy_rsi_level
* Place MARKET BUY order

SHORT ENTRY:

* If RSI >= sell_rsi_level
* Place MARKET SELL order

Avoid duplicate entries:

* Do not repeatedly enter same direction continuously
* Use signal state tracking
* Use cooldown_seconds after trade execution

---

## MARKET ORDER EXECUTION

The bot must ALWAYS:

* Execute MARKET orders only
* Use current live market price

Never use:

* limit order
* stop limit order

Use Delta Exchange REST API client from:
bkp/python-rest-client-master/delta_rest_client/delta_rest_client.py

---

## TP/SL PERCENTAGE LOGIC

Take Profit and Stop Loss must be calculated automatically using percentages.

Example:

Entry Price = 100000
TP = 5%
SL = 3%

LONG:
TP = 105000
SL = 97000

SHORT:
TP = 95000
SL = 103000

Implement dynamic calculation.

Formula:

LONG:
tp_price = entry_price * (1 + tp_percent/100)
sl_price = entry_price * (1 - sl_percent/100)

SHORT:
tp_price = entry_price * (1 - tp_percent/100)
sl_price = entry_price * (1 + sl_percent/100)

---

## BRACKET TP/SL ORDER

After MARKET order execution:

* Automatically attach TP/SL
* Use Delta Exchange bracket order mechanism

Use implementation reference:
bkp/tp_sl_delta.md

The bot should:

* Place entry order
* Instantly place TP/SL protection

Everything should happen automatically.

---

## LIVE TERMINAL DASHBOARD

Create a professional sci-fi style terminal dashboard suitable for YouTube live trading.

Use:

* rich
* colorama
* tabulate

Display continuously:

==================================================
LIVE MARKET DATA
================

Symbol:
Current Price:
Timeframe:
Candle Time:

==================================================
RSI DATA
========

RSI Period:
Current RSI:
Buy RSI Level:
Sell RSI Level:

==================================================
CURRENT CANDLE
==============

Open:
High:
Low:
Close:

==================================================
POSITION DETAILS
================

Current Position:
Entry Price:
Take Profit:
Stop Loss:
Quantity:
Leverage:
PNL:

==================================================
BOT STATUS
==========

API Status:
Strategy Status:
Last Signal:
Last Trade:
Cooldown Timer:

==================================================
LOG STREAM
==========

Show colorful live logs.

Example:
[INFO] Fetching candles...
[INFO] RSI = 72.45
[SIGNAL] SHORT SIGNAL DETECTED
[ORDER] MARKET SELL EXECUTED
[TP/SL] TP AND SL ATTACHED
[SUCCESS] Trade Active

---

## ERROR HANDLING

Implement robust error handling.

If:

* API key invalid
* insufficient balance
* exchange error
* symbol invalid
* leverage invalid
* network timeout
* TP/SL placement fails

Then:

* print clear error
* save error in logs
* continue safely OR stop bot if critical

Example:

[ERROR] Invalid API Key
[ERROR] Failed placing TP order
[ERROR] Network timeout retrying...

---

## LOGGING SYSTEM

Implement detailed logging:

* console logging
* file logging

Save all:

* RSI values
* trade entries
* TP/SL prices
* API responses
* errors

Use rotating logs.

---

## README REQUIREMENTS

Generate professional README.md including:

1. Features
2. Installation
3. Virtual environment setup
4. requirements.txt install
5. Config setup
6. How to run bot
7. Example config.yaml
8. Strategy explanation
9. TP/SL percentage explanation
10. Delta Exchange API setup
11. Risk warning

Example run command:

python main.py

---

## REQUIREMENTS.TXT

Generate requirements.txt including:

pandas
numpy
pyyaml
requests
rich
colorama
tabulate
ta
python-dotenv

---

## MAIN LOOP

The bot should run continuously:

while True:
fetch candles
calculate RSI
detect signal
place trade
manage cooldown
update dashboard
sleep

---

## IMPORTANT IMPLEMENTATION RULES

1. Use clean modular architecture
2. Write production-quality code
3. Add comments everywhere
4. Use type hints
5. Use retry mechanism for APIs
6. Keep code AWS Lightsail compatible
7. Low RAM optimized
8. Compatible with Python 3.10+
9. No hardcoded values
10. Everything configurable from YAML

---

## BONUS FEATURES

Also implement:

1. Telegram alerts
2. Trade history CSV export
3. Daily PNL tracking
4. Auto reconnect
5. Position checker
6. Prevent duplicate positions
7. Graceful shutdown using CTRL+C
8. Startup validation checks
9. Exchange connectivity test
10. Dry-run/paper-trading mode

---

## FINAL OUTPUT EXPECTATION

Generate:

* complete Python source code
* config.yaml
* requirements.txt
* README.md
* modular architecture
* production-ready implementation
* beautiful terminal UI
* TP/SL market execution logic
* RSI strategy engine
* Delta Exchange API integration

The code should be fully runnable after adding API keys into config.yaml.
