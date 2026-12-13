"""Multi-timeframe robustness benchmark (1d / 4h / 1h) with minimum trade count warnings."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.backtester import BacktestConfig, run_backtest
from app.db import init_db, load_candles
from app.market_data import candles_to_df
from app.script_loader import registry
from app.script_sdk import ScriptContext, resolve_inputs

MIN_TRADES = 30

CHAMPIONS = [
    "bench_ema_chop",
    "bench_ema_adx",
    "ema_crossover",
    "bench_donchian_breakout",
    "bench_supertrend_chop",
    "bench_sma200_trend",
    "bench_rsi_pullback",
]


def main() -> None:
    init_db()
    registry.reload_all()
    cfg = BacktestConfig(
        initial_capital=10000.0,
        fee_pct=0.1,
        slippage_pct=0.05,
        fill_on="next_open",
        allow_short=False,
    )

    sym, prov = "BTC/USDT", "binance"
    tfs = [("1d", 1_000_000), ("4h", 1_000_000), ("1h", 1_000_000)]

    print(f"=== ROBUSTESSE MULTI-TIMEFRAMES — {sym} (min {MIN_TRADES} trades) ===")
    for sid in CHAMPIONS:
        sc = registry.get_strategy(sid)
        if not sc:
            continue
        print(f"\n[{sid}]")
        for tf, lim in tfs:
            rows = load_candles(sym, prov, tf, limit=lim)
            if len(rows) < 50:
                print(f"  {tf:3s}: données insuffisantes ({len(rows)} barres)")
                continue
            df = candles_to_df(rows)
            ctx = ScriptContext(
                df=df, symbol=sym, provider=prov, timeframe=tf, inputs=resolve_inputs(sc.inputs, {})
            )
            m = run_backtest(df, sc.module.generate_signals(ctx), cfg)["metrics"]
            warn = " [WARN <30 trades]" if m["total_trades"] < MIN_TRADES else ""
            print(
                f"  {tf:3s} ({len(df):4d} bars) | Profit: {m['net_profit_pct']:11.1f}% | "
                f"MaxDD: -{m['max_drawdown_pct']:5.1f}% | Sharpe: {m['sharpe_ratio']:5.2f} | "
                f"PF: {m['profit_factor']:5.2f} | Win: {m['win_rate_pct']:4.1f}% | Trades: {m['total_trades']:3d}{warn}"
            )


if __name__ == "__main__":
    main()
