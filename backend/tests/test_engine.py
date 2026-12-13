import sys
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import pine_ta as ta
from app.backtester import BacktestConfig, run_backtest
from app.main import app
from app.script_loader import registry
from app.script_sdk import ScriptContext, resolve_inputs


def _make_synthetic_df(n: int = 400, step_sec: int = 3600) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    t0 = 1700000000
    times = np.arange(n, dtype="int64") * step_sec + t0
    returns = rng.normal(0.0005, 0.012, size=n)
    close = 100.0 * np.exp(np.cumsum(returns))
    open_ = np.concatenate([[100.0], close[:-1]])
    high = np.maximum(open_, close) * (1.0 + rng.uniform(0.001, 0.01, size=n))
    low = np.minimum(open_, close) * (1.0 - rng.uniform(0.001, 0.01, size=n))
    vol = rng.uniform(100.0, 1000.0, size=n)
    return pd.DataFrame(
        {"time": times, "open": open_, "high": high, "low": low, "close": close, "volume": vol}
    )


def test_pine_ta_primitives():
    df = _make_synthetic_df(120)
    # Population stdev matches ddof=0
    s = ta.stdev(df["close"], 20)
    expected = df["close"].iloc[:20].std(ddof=0)
    assert abs(s.iloc[19] - expected) < 1e-9

    # RSI bounded [0, 100]
    r = ta.rsi(df["close"], 14).dropna()
    assert (r >= 0.0).all() and (r <= 100.0).all()

    # Linreg on exact linear series returns exact value
    lin = pd.Series(np.arange(30, dtype="float64") * 2.5 + 10.0)
    lr = ta.linreg(lin, 10, 0)
    assert abs(lr.iloc[-1] - lin.iloc[-1]) < 1e-9

    # Supertrend produces finite values after ATR warmup
    st, direction = ta.supertrend(df["high"], df["low"], df["close"], 2.0, 10)
    assert st.dropna().shape[0] > 100
    assert set(direction.dropna().unique()).issubset({-1.0, 1.0})


def test_security_zero_lookahead():
    # Base 1h bars from t=0..7h; HTF 4h bars at t=0 (closes at t=4h) and t=4h (closes at t=8h)
    base_times = np.array([i * 3600 for i in range(8)], dtype="int64")
    base_df = pd.DataFrame(
        {
            "time": base_times,
            "open": np.ones(8) * 100.0,
            "high": np.ones(8) * 105.0,
            "low": np.ones(8) * 95.0,
            "close": np.ones(8) * 100.0,
            "volume": np.ones(8) * 10.0,
        }
    )
    htf_df = pd.DataFrame(
        {
            "time": np.array([0, 4 * 3600], dtype="int64"),
            "open": [100.0, 200.0],
            "high": [110.0, 210.0],
            "low": [90.0, 190.0],
            "close": [111.0, 222.0],
            "volume": [100.0, 100.0],
        }
    )
    ctx = ScriptContext(
        df=base_df,
        symbol="TEST",
        provider="binance",
        timeframe="1h",
        inputs={},
        mtf_cache={"4h": htf_df},
    )
    htf_close = ctx.security("4h", lambda d: d["close"])
    # Bars 0,1,2 (close_ts = 1h, 2h, 3h) MUST NOT see the 4h bar closing at 4h!
    assert np.isnan(htf_close.iloc[0])
    assert np.isnan(htf_close.iloc[1])
    assert np.isnan(htf_close.iloc[2])
    # Bar 3 (close_ts = 4h) sees the first closed 4h bar (111.0)
    assert htf_close.iloc[3] == 111.0
    # Bar 6 (close_ts = 7h) still sees 111.0, NOT 222.0 (which closes at 8h)
    assert htf_close.iloc[6] == 111.0
    # Bar 7 (close_ts = 8h) sees 222.0
    assert htf_close.iloc[7] == 222.0


def test_artemis_indicator_and_strategy():
    registry.reload_all()
    artemis = registry.get_indicator("artemis_momentum")
    assert artemis is not None

    df = _make_synthetic_df(300, step_sec=3600)
    # Pre-populate MTF cache so test is 100% offline/deterministic
    mtf_cache = {
        "15m": _make_synthetic_df(300, step_sec=900),
        "4h": _make_synthetic_df(200, step_sec=14400),
        "1w": _make_synthetic_df(100, step_sec=604800),
    }
    resolved = resolve_inputs(artemis.inputs, {})
    ctx = ScriptContext(
        df=df,
        symbol="BTC/USDT",
        provider="binance",
        timeframe="1h",
        inputs=resolved,
        overlay=artemis.overlay,
        mtf_cache=mtf_cache,
    )
    artemis.module.calculate(ctx)
    out = ctx.export()
    assert len(out["plots"]) >= 4
    assert len(out["fills"]) >= 2
    assert len(out["statusTags"]) >= 1

    # Strategy execution + backtest
    strat = registry.get_strategy("artemis_strategy")
    assert strat is not None
    s_ctx = ScriptContext(
        df=df,
        symbol="BTC/USDT",
        provider="binance",
        timeframe="1h",
        inputs=resolve_inputs(strat.inputs, {}),
        mtf_cache=mtf_cache,
    )
    signals = strat.module.generate_signals(s_ctx)
    bt = run_backtest(df, signals, BacktestConfig(initial_capital=10000.0, fill_on="next_open"))
    assert "metrics" in bt and len(bt["equity_curve"]) == len(df)


def test_backtester_next_open_and_sl():
    df = pd.DataFrame(
        {
            "time": [1000, 2000, 3000, 4000, 5000],
            "open": [100.0, 102.0, 105.0, 90.0, 95.0],
            "high": [103.0, 106.0, 106.0, 96.0, 98.0],
            "low": [99.0, 101.0, 88.0, 89.0, 94.0],
            "close": [101.0, 105.0, 90.0, 95.0, 97.0],
            "volume": [10.0, 10.0, 10.0, 10.0, 10.0],
        }
    )
    signals = {
        "long_entry": pd.Series([True, False, False, False, False]),
        "short_entry": pd.Series([False] * 5),
        "long_exit": pd.Series([False] * 5),
        "short_exit": pd.Series([False] * 5),
    }
    bt = run_backtest(
        df,
        signals,
        BacktestConfig(initial_capital=1000.0, fee_pct=0.0, slippage_pct=0.0, fill_on="next_open", stop_loss_pct=5.0),
    )
    assert len(bt["trades"]) == 1
    tr = bt["trades"][0]
    # Entry queued on bar 0 -> filled on bar 1 open = 102.0
    assert tr["entry_price"] == 102.0
    # SL at 102 * 0.95 = 96.9 hit on bar 2 (low = 88.0)
    assert tr["exit_reason"] == "SL"
    assert abs(tr["exit_price"] - 96.9) < 1e-6


def test_api_endpoints():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        wl = client.get("/api/watchlist")
        assert wl.status_code == 200
        assert len(wl.json()["items"]) >= 15

        inds = client.get("/api/scripts/indicators")
        assert inds.status_code == 200
        ids = {i["id"] for i in inds.json()["indicators"]}
        assert "artemis_momentum" in ids
        assert "ema" in ids
        assert "rsi" in ids

        strats = client.get("/api/scripts/strategies")
        assert strats.status_code == 200
        sids = {s["id"] for s in strats.json()["strategies"]}
        assert "artemis_strategy" in sids
        assert "ema_crossover" in sids
