from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "tradingview.db"
SCRIPTS_DIR = ROOT_DIR / "scripts"
INDICATORS_DIR = SCRIPTS_DIR / "indicators"
STRATEGIES_DIR = SCRIPTS_DIR / "strategies"

DATA_DIR.mkdir(parents=True, exist_ok=True)
INDICATORS_DIR.mkdir(parents=True, exist_ok=True)
STRATEGIES_DIR.mkdir(parents=True, exist_ok=True)

# Supported timeframes mapped cleanly across providers
SUPPORTED_TIMEFRAMES = [
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "8h", "12h",
    "1d", "2d", "3d", "1w", "1M",
]

# Default watchlist built directly from the user's screenshots
# (sections + flags + UCITS ETFs)
DEFAULT_WATCHLIST = [
    # Top / Macro & Majors
    {"symbol": "^GSPC", "display_name": "S&P 500", "provider": "yahoo", "asset_class": "index", "section": "MARCHES", "flag": "orange", "sort_order": 1},
    {"symbol": "BTC/USDT", "display_name": "Bitcoin", "provider": "binance", "asset_class": "crypto", "section": "MARCHES", "flag": None, "sort_order": 2},
    {"symbol": "ETH/BTC", "display_name": "ETHBTC", "provider": "binance", "asset_class": "crypto", "section": "MARCHES", "flag": None, "sort_order": 3},
    {"symbol": "ATOM/ETH", "display_name": "ATOMETH", "provider": "binance", "asset_class": "crypto", "section": "MARCHES", "flag": None, "sort_order": 4},

    # EN COURS
    {"symbol": "ETH/USDT", "display_name": "Ethereum", "provider": "binance", "asset_class": "crypto", "section": "EN COURS", "flag": None, "sort_order": 10},
    {"symbol": "ATOM/USDT", "display_name": "ATOMUSD", "provider": "binance", "asset_class": "crypto", "section": "EN COURS", "flag": None, "sort_order": 11},
    {"symbol": "NEXO/USDT", "display_name": "NEXOUSD", "provider": "binance", "asset_class": "crypto", "section": "EN COURS", "flag": None, "sort_order": 12},

    # SURVEILLANCE AVANT C
    {"symbol": "OSMO/USDT", "display_name": "OSMOUSD", "provider": "binance", "asset_class": "crypto", "section": "SURVEILLANCE AVANT C", "flag": "blue", "sort_order": 20},

    # C
    {"symbol": "GC=F", "display_name": "GOLD", "provider": "yahoo", "asset_class": "commodity", "section": "C", "flag": "orange", "sort_order": 30},
    {"symbol": "SOL/USDT", "display_name": "SOLUSDT", "provider": "binance", "asset_class": "crypto", "section": "C", "flag": None, "sort_order": 31},
    {"symbol": "SPCX", "display_name": "SPCX", "provider": "yahoo", "asset_class": "etf", "section": "C", "flag": None, "sort_order": 32},

    # ETF UCITS (from user's Scalable Capital screenshot)
    {"symbol": "SCWX.DE", "display_name": "Scalable MSCI AC World", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 40},
    {"symbol": "SC2X.DE", "display_name": "Scalable MSCI AC World 2x", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 41},
    {"symbol": "PAIW.DE", "display_name": "WisdomTree Physical AI", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 42},
    {"symbol": "VVSM.DE", "display_name": "VanEck Semiconductor", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 43},
    {"symbol": "2B70.DE", "display_name": "iShares Nasdaq Biotech", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 44},
    {"symbol": "G2X.DE", "display_name": "First Trust Smart Grid", "provider": "yahoo", "asset_class": "etf", "section": "ETF UCITS", "flag": None, "sort_order": 45},

    # Actions US / Forex classiques
    {"symbol": "NVDA", "display_name": "NVDA", "provider": "yahoo", "asset_class": "stock", "section": "ACTIONS & FOREX", "flag": None, "sort_order": 50},
    {"symbol": "AAPL", "display_name": "AAPL", "provider": "yahoo", "asset_class": "stock", "section": "ACTIONS & FOREX", "flag": None, "sort_order": 51},
    {"symbol": "EURUSD=X", "display_name": "EUR/USD", "provider": "yahoo", "asset_class": "forex", "section": "ACTIONS & FOREX", "flag": None, "sort_order": 52},
]
