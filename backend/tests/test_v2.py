import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
import pytest
from app.backtester import BacktestConfig, run_backtest
from app.lab_engine import run_monte_carlo
from app import lab_engine as lab


def bars(n=100):
    return pd.DataFrame(dict(time=[1700000000+3600*i for i in range(n)], open=100.,
                             high=101., low=99., close=100., volume=1.))


def test_open_is_causal():
    df = bars()
    cfg = BacktestConfig(fill_on="next_open", atr_sl_mult=2, risk_per_trade_pct=1)
    def qty():
        return run_backtest(df, {"long_entry":df.index==18},cfg)["trades"][0]["qty"]
    before = qty()
    df.loc[19,"high"] = 121
    assert qty() == before


def test_monthly_close_uses_calendar_month():
    from app.market_data import candle_close_times
    timestamps = pd.Series(pd.to_datetime(["2024-01-01", "2024-02-01"], utc=True).as_unit("s").astype("int64"))
    expected = pd.Series(pd.to_datetime(["2024-02-01", "2024-03-01"], utc=True).as_unit("s").astype("int64"))
    pd.testing.assert_series_equal(candle_close_times(timestamps, "1M"), expected)


def test_research_candles_exclude_open_bars_and_preserve_missing_intervals():
    from app.market_data import closed_candles_to_df
    rows = bars(4).to_dict("records")
    # Keep bars at 0h, 2h, and 3h to represent a real data gap at 1h.
    rows = [rows[0], rows[2], rows[3]]
    result = closed_candles_to_df(rows, "1h", now=int(rows[-1]["time"]) + 3599)
    assert result.time.tolist() == [rows[0]["time"], rows[1]["time"]]
    assert result.time.iloc[1] - result.time.iloc[0] == 2 * 3600
    assert result.time.dtype == "int64"  # UTC epoch seconds; no local-time conversion.


def test_research_candles_include_bar_at_exact_close_boundary():
    from app.market_data import closed_candles_to_df
    rows = bars(2).to_dict("records")
    result = closed_candles_to_df(rows, "1h", now=int(rows[1]["time"]) + 3600)
    assert result.time.tolist() == [row["time"] for row in rows]


def test_backtest_route_passes_only_closed_candles_to_strategy(monkeypatch):
    from types import SimpleNamespace
    from app import main
    from app import market_data
    rows = bars(4).to_dict("records")
    seen = {}
    monkeypatch.setattr(market_data.time, "time", lambda: int(rows[-1]["time"]) + 3599)
    script = SimpleNamespace(
        id="closed_fixture", name="Closed fixture", inputs=[],
        module=SimpleNamespace(generate_signals=lambda ctx: {"long_entry": pd.Series(False, index=ctx.df.index)}),
    )
    monkeypatch.setattr(main.registry, "get_strategy", lambda _: script)
    monkeypatch.setattr(main, "load_candles", lambda *args, **kwargs: rows)
    monkeypatch.setattr(main, "run_backtest_with_split", lambda frame, signals, cfg, **kwargs: (
        seen.update(times=frame.time.tolist()) or {"metrics": {}, "trades": [], "equity_curve": []}
    ))
    request = main.BacktestRunRequest(strategy_id=script.id, symbol="TEST", timeframe="1h", save_run=False)
    main.run_backtest_endpoint(request)
    assert seen["times"] == [row["time"] for row in rows[:-1]]


def test_cached_higher_timeframe_obeys_cutoff():
    from app.script_sdk import ScriptContext, cutoff
    frame = bars(20)
    frame["time"] = frame.time.iloc[0] + frame.index * 14400
    ctx = ScriptContext(df=bars(80), symbol="TEST", provider="auto", timeframe="1h", inputs={}, mtf_cache={"4h":frame})
    limit = int(frame.time.iloc[5])
    token = cutoff.set(limit)
    try:
        assert len(ctx._get_tf_df("4h")) == 5
    finally:
        cutoff.reset(token)
    assert len(ctx._get_tf_df("4h")) == 20


def test_fee_once():
    df = bars()
    r = run_backtest(df, {"long_entry":df.index==18},BacktestConfig(slippage_pct=0))
    assert r["metrics"]["net_profit"] == r["trades"][0]["pnl"]


@pytest.mark.parametrize("side, expected_pnl", [("long_entry", -200.0), ("short_entry", -200.0)])
def test_end_of_history_fee_accounting_against_reference(side, expected_pnl):
    frame = bars(4)
    result = run_backtest(frame, {side: frame.index == 0},
        BacktestConfig(initial_capital=10100, fee_pct=1, slippage_pct=0))
    trade = result["trades"][0]
    assert trade["exit_reason"] == "EOD"
    assert trade["fees"] == 200
    assert trade["pnl"] == expected_pnl
    assert result["metrics"]["final_equity"] == 9900


@pytest.mark.parametrize("side", ["long_entry", "short_entry"])
def test_reference_fill_with_slippage(side):
    df = bars(3)
    df.loc[1, ["open", "high", "low", "close"]] = [110, 110, 110, 110]
    df.loc[2, ["open", "high", "low", "close"]] = [110, 110, 110, 110]
    # Entry 101 or 99 with 1% slippage, then mark the position at 110.
    result = run_backtest(df, {side: df.index == 0},
        BacktestConfig(initial_capital=1000, position_size_mode="fixed", position_size_value=100,
                       fee_pct=0, slippage_pct=1), liquidate=False)
    entry = 101 if side == "long_entry" else 99
    quantity = 100 / entry
    equity = 1000 + (110 - entry) * quantity * (1 if side == "long_entry" else -1)
    assert result["metrics"]["final_equity"] == pytest.approx(round(equity, 2))


@pytest.mark.parametrize("problem", ["unordered", "bad_low", "nonfinite", "signal_length", "bad_fee"])
def test_invalid_backtest_data_rejected(problem):
    frame = bars(4)
    signals = {"long_entry": [False] * 4}
    cfg = BacktestConfig()
    if problem == "unordered": frame.loc[2, "time"] = frame.loc[1, "time"]
    if problem == "bad_low": frame.loc[1, "low"] = 101
    if problem == "nonfinite": frame.loc[1, "close"] = float("nan")
    if problem == "signal_length": signals["long_entry"] = [False]
    if problem == "bad_fee": cfg.fee_pct = -1
    with pytest.raises(ValueError):
        run_backtest(frame, signals, cfg)


@pytest.mark.parametrize("side,opening,high,low", [(1, 120, 122, 85), (-1, 80, 115, 78)])
def test_take_profit_gap_precedes_later_intrabar_stop(side, opening, high, low):
    df = bars(4)
    df.loc[2, ["open", "high", "low", "close"]] = [opening, high, low, opening]
    signals = {"long_entry" if side == 1 else "short_entry": df.index == 0}
    cfg = BacktestConfig(fee_pct=0, slippage_pct=0, stop_loss_pct=10, take_profit_pct=10)
    result = run_backtest(df, signals, cfg)
    assert result["trades"][0]["exit_reason"] == "TP"
    assert result["trades"][0]["exit_price"] == opening


@pytest.mark.parametrize("fill_on", ["close", "next_open"])
def test_reversal_closes_then_opens_opposite_position(fill_on):
    frame = bars(6)
    result = run_backtest(frame, {"long_entry": frame.index == 0, "short_entry": frame.index == 2},
        BacktestConfig(fill_on=fill_on, fee_pct=0, slippage_pct=0))
    assert [t["side"] for t in result["trades"]] == ["LONG", "SHORT"]
    assert result["trades"][0]["exit_reason"] == "REV"
    assert result["trades"][0]["exit_time"] == result["trades"][1]["entry_time"]
    assert result["metrics"]["final_equity"] == 10000


@pytest.mark.parametrize("side,opening,high,low", [(1, 80, 120, 79), (-1, 120, 121, 80)])
def test_gap_stop_is_filled_at_open_before_later_take_profit(side, opening, high, low):
    frame = bars(4)
    frame.loc[2, ["open", "high", "low", "close"]] = [opening, high, low, opening]
    result = run_backtest(frame, {"long_entry" if side == 1 else "short_entry": frame.index == 0},
        BacktestConfig(fee_pct=0, slippage_pct=0, stop_loss_pct=10, take_profit_pct=10))
    assert result["trades"][0]["exit_reason"] == "SL"
    assert result["trades"][0]["exit_price"] == opening


def test_bootstrap():
    r = run_monte_carlo([{"pnl_pct":p} for p in (10,-5,4,-3)])
    assert r["p5_return_pct"] < r["p95_return_pct"]


def test_monte_carlo_one_trade_matches_known_account_return():
    result = run_monte_carlo([{"pnl_pct": 10, "account_return_pct": 2}], initial_capital=10000)
    assert result["median_return_pct"] == 2
    assert result["p5_return_pct"] == 2
    assert result["p95_max_dd_pct"] == 0
    assert result["prob_profit_pct"] == 100


def test_sharpe_uses_observed_hourly_interval():
    import math
    import numpy as np
    frame = bars(5)
    frame["close"] = [100, 101, 100, 102, 102]
    frame["high"] = frame[["open", "close"]].max(axis=1) + 1
    frame["low"] = frame[["open", "close"]].min(axis=1) - 1
    result = run_backtest(frame, {"long_entry": frame.index == 0},
        BacktestConfig(fee_pct=0, slippage_pct=0), liquidate=False)
    equity = np.array([row["equity"] for row in result["equity_curve"]])
    returns = np.diff(equity) / equity[:-1]
    expected = round(float(returns.mean() / returns.std()) * math.sqrt(365.2425 * 24), 2)
    assert result["metrics"]["sharpe_ratio"] == expected


def test_reserved_period(monkeypatch, tmp_path):
    from app import db
    connect = db.get_db
    monkeypatch.setattr(db,"get_db",lambda: connect(tmp_path/"lab.db"))
    df = bars()
    def select(frames,symbol,tf,cfg,**opts):
        assert len(frames[tf]) == 80
        assert frames[tf].close.max() == 100
        return {"podium":[{"mc":None,"_evaluation":(lambda ctx: {"long_entry":ctx.close>100},{},cfg)}]}
    monkeypatch.setattr(lab,"_select_wizard",select)
    for i in range(2):
        df.loc[80:,"close"] += 1
        df.loc[80:,"high"] = df.loc[80:,"close"]
        report = lab.run_auto_wizard({"1h":df},"TEST","1h",BacktestConfig())
        assert ("réutilisée" in report["final_test"]["status"]) == bool(i)


def test_worker_survives_unknown_script():
    from app.main import IndicatorRunRequest, run_indicator_endpoint
    from fastapi import HTTPException
    for _ in range(2):
        with pytest.raises(HTTPException) as error:
            run_indicator_endpoint(IndicatorRunRequest(script_id="missing",symbol="TEST"))
        assert error.value.status_code == 404


def test_replay_indicator_uses_visible_candle_and_closed_htf_only(monkeypatch, tmp_path):
    import os
    from types import SimpleNamespace
    from app import main
    path = tmp_path / "indicator.py"
    path.write_text("# fixture", encoding="utf-8")
    rows = bars(8)
    selected = rows.iloc[5].to_dict()
    selected.update(high=105., close=104.)
    selected_time = int(selected["time"])
    closed_at = selected_time + 3600
    htf = bars(2)
    htf["time"] = [closed_at - 14400, closed_at - 14399]
    observed = {}
    def calculate(ctx):
        observed["close"] = ctx.close.iloc[-1]
        def capture(data):
            observed["htf_rows"] = len(data)
            return data.close
        ctx.security("4h", capture)
    script = SimpleNamespace(path=path, mtime=os.path.getmtime(path), inputs=[], overlay=True,
                             id="fixture", name="fixture", module=SimpleNamespace(calculate=calculate))
    monkeypatch.setattr(main.registry, "get_indicator", lambda _: script)
    monkeypatch.setattr(main, "_history", lambda *a: rows[rows.time < selected_time + 1].to_dict("records"))
    monkeypatch.setattr(main.market_data, "get_dataframe", lambda *a, **k: htf)
    payload = main.IndicatorRunRequest(script_id="fixture", symbol="TEST", provider="yahoo", timeframe="1h",
                                       before=selected_time + 1, latest=selected)
    main._indicator(payload)
    assert observed == {"close": 104., "htf_rows": 1}


def test_replay_indicator_rejects_candle_after_cursor(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from app import main
    from fastapi import HTTPException
    path = tmp_path / "indicator.py"
    path.write_text("# fixture", encoding="utf-8")
    script = SimpleNamespace(path=path, mtime=path.stat().st_mtime, inputs=[], overlay=True,
                             id="fixture", name="fixture", module=SimpleNamespace(calculate=lambda _: None))
    monkeypatch.setattr(main.registry, "get_indicator", lambda _: script)
    monkeypatch.setattr(main, "_history", lambda *a: [])
    bar = bars(1).iloc[0].to_dict()
    payload = main.IndicatorRunRequest(script_id="fixture", symbol="TEST", before=int(bar["time"]), latest=bar)
    with pytest.raises(HTTPException) as exc:
        main._indicator(payload)
    assert exc.value.status_code == 422


def test_websocket_persists_only_closed_candles(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    saved = []
    async def stream(symbol, timeframe):
        bar = bars(1).iloc[0].to_dict()
        yield {**bar, "is_closed": False}
        yield {**bar, "is_closed": True}
        yield {**bar, "time": int(bar["time"]) + 3600, "is_closed": False}
    monkeypatch.setattr(main.market_data, "stream_binance_kline", stream)
    monkeypatch.setattr(main, "upsert_candles", lambda *args: saved.append(args))
    with TestClient(main.app).websocket_connect('/ws/live?symbol=TEST&timeframe=1h&provider=binance') as socket:
        assert [socket.receive_json()["candle"]["is_closed"] for _ in range(3)] == [False, True, False]
    assert len(saved) == 1 and saved[0][0:3] == ("TEST", "binance", "1h")


def test_walk_forward():
    from types import SimpleNamespace
    from app.script_sdk import Input
    def signals(ctx):
        return {"long_entry":ctx.close>ctx.inputs["level"]}
    script = SimpleNamespace(inputs=[Input("level","Level","int",99)], module=SimpleNamespace(generate_signals=signals))
    r=lab.run_walk_forward(script,bars(500),"TEST","auto","1h",{},BacktestConfig())
    assert len(r["folds"]) == 5
    assert all("inputs" in f for f in r["folds"])


def test_walk_forward_constant_no_signal_matches_independent_reference():
    from types import SimpleNamespace
    script = SimpleNamespace(inputs=[], module=SimpleNamespace(
        generate_signals=lambda ctx: {"long_entry": pd.Series(False, index=ctx.df.index)}
    ))
    result = lab.run_walk_forward(script, bars(240), "TEST", "auto", "1h", {}, BacktestConfig(), folds=3)
    assert len(result["folds"]) == 3
    assert [fold["oos_trades"] for fold in result["folds"]] == [0, 0, 0]
    assert [fold["oos_profit_pct"] for fold in result["folds"]] == [0, 0, 0]
    assert [fold["oos_sharpe"] for fold in result["folds"]] == [0, 0, 0]
    assert result["avg_oos_sharpe"] == result["avg_oos_profit_pct"] == 0


def test_incremental_smoothing():
    from app import pine_ta as ta
    for fn in (ta.ema, ta.rma):
        values=pd.Series([float("nan"),1.,2.,3.,4.,5.])
        a=fn(values,3)
        assert a.iloc[3]==2
        a.iloc[3]=90
        values.iloc[-1]=8
        b=fn(values,3)
        ta._smooth_prefix.cache_clear()
        pd.testing.assert_series_equal(b,fn(values,3))
        assert b.iloc[3]==2


def test_paper_keeps_position():
    df=bars()
    r=run_backtest(df,{"long_entry":df.index==2},liquidate=False)
    assert r["open_quantity"]>0 and not r["trades"]
    assert r["metrics"]["final_equity"]>9900


def test_forward_tracking_rejects_changed_code_and_configuration(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app import main, experiments
    frame = bars(100)
    path = tmp_path / "strategy.py"
    path.write_text("# stable script", encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    script = SimpleNamespace(path=path, loaded_digest=digest, inputs=[],
        module=SimpleNamespace(generate_signals=lambda ctx: {"long_entry": ctx.close > 0}))
    monkeypatch.setattr(main.registry, "get_strategy", lambda _: script)
    monkeypatch.setattr(main, "load_candles", lambda *a, **k: frame.to_dict("records"))
    monkeypatch.setattr(experiments, "script_tree", lambda: {"strategy.py": digest})
    saved = main.BacktestRunRequest(strategy_id="test", symbol="TEST", provider="yahoo", timeframe="1h")
    meta = {"snapshot_format": 2, "components": experiments.current_components(),
            "environment": experiments.runtime_environment(), "script_tree": {"strategy.py": digest},
            "script": digest, "provider": "yahoo", "request": saved.model_dump()}
    monkeypatch.setattr(main, "get_backtest_run", lambda _: {"strategy_id": "test", "symbol": "TEST",
        "timeframe": "1h", "params": {"_v2": meta}})
    request = saved.model_copy(update={"save_run": False, "forward_start": int(frame.time.iloc[70]),
                                       "forward_run_id": 1, "script_digest": digest})
    assert main.run_backtest_endpoint(request)["open_quantity"] > 0
    with pytest.raises(HTTPException) as exc:
        main.run_backtest_endpoint(request.model_copy(update={"fee_pct": 5}))
    assert exc.value.status_code == 409
    def mutate_during_run(ctx):
        path.write_text("# changed script", encoding="utf-8")
        return {"long_entry": ctx.close > 0}
    script.module.generate_signals = mutate_during_run
    with pytest.raises(HTTPException) as exc:
        main.run_backtest_endpoint(request)
    assert exc.value.status_code == 409
    path.write_text("# stable script", encoding="utf-8")
    meta["components"] = {"changed": "yes"}
    with pytest.raises(HTTPException) as exc:
        main.run_backtest_endpoint(request)
    assert exc.value.status_code == 409


def test_wizard_end_to_end(monkeypatch,tmp_path):
    from app import db
    from test_engine import _make_synthetic_df
    connect=db.get_db
    monkeypatch.setattr(db,"get_db",lambda:connect(tmp_path/"wizard.db"))
    r=lab.run_auto_wizard({"1h":_make_synthetic_df(1200)},"TEST","1h",BacktestConfig(),
        min_trades=1,min_oos_sharpe=-100,min_oos_pf=0,locked_entry="ema_9_21",
        locked_filter="none",locked_exit="rsi_70",locked_htf_filter="htf_none")
    assert r["podium"] and r["final_test"]["metrics"]
    assert r["monte_carlo"] == r["podium"][0]["mc"]


@pytest.mark.parametrize("mode", ["long_only", "short_only", "both"])
def test_exported_wizard_matches_selected_metrics(mode, monkeypatch, tmp_path):
    from app import db
    from app.script_sdk import ScriptContext, resolve_inputs
    from test_engine import _make_synthetic_df
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    df = _make_synthetic_df(1200)
    cfg = BacktestConfig(fee_pct=.12, slippage_pct=.04, position_size_value=50)
    result = lab.run_auto_wizard({"1h": df}, "TEST", "1h", cfg, mode=mode,
        min_trades=1, min_oos_sharpe=-100, min_oos_pf=0, locked_entry="ema_9_21",
        locked_filter="none", locked_exit="rsi_70", locked_htf_filter="htf_none")
    assert result["podium"]
    c = result["podium"][0]
    _, code = lab.build_discovered_strategy_code(c["entry_id"], c["filter_id"], c["exit_id"],
        filter2_id=c["filter2_id"], mode=mode, htf_tf=c["htf_tf"], htf_filter_id=c["htf_filter_id"])
    ns = {}
    exec(compile(code, "<test>", "exec"), ns)
    selection = df.iloc[:960].reset_index(drop=True)
    ctx = ScriptContext(selection, "TEST", "auto", "1h", resolve_inputs(ns["INPUTS"], {}))
    from dataclasses import replace
    selected_cfg = replace(cfg, allow_short=mode != "long_only", atr_sl_mult=c["atr_sl_mult"],
        atr_tp_mult=c["atr_tp_mult"], trailing_stop_pct=c["trailing_stop_pct"])
    expected = run_backtest(selection, ns["generate_signals"](ctx), selected_cfg)["metrics"]
    assert expected == c["metrics"]


def test_unknown_discovered_components_fail_closed():
    with pytest.raises(ValueError):
        lab.build_discovered_strategy_code("unknown", "none", "rsi_70")
    with pytest.raises(ValueError):
        lab.run_auto_discovery(bars(300), "TEST", "1h", BacktestConfig(), locked_filter="unknown")


def test_export_preserves_risk_and_does_not_overwrite_other_risk_profiles(tmp_path):
    import importlib.util
    from app.script_loader import LoadedScript
    risk = {"atr_sl_mult": 2.0, "atr_tp_mult": 4.0, "trailing_stop_pct": None}
    first, code = lab.build_discovered_strategy_code("ema_9_21", "none", "rsi_70", mode="short_only", risk=risk)
    second, _ = lab.build_discovered_strategy_code("ema_9_21", "none", "rsi_70", mode="short_only",
                                                   risk={**risk, "atr_sl_mult": 2.5})
    assert first != second
    path = tmp_path / (first + ".py")
    path.write_text(code, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("exported_strategy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    metadata = LoadedScript(path, "strategy", module).to_metadata()
    assert metadata["backtest_defaults"] == risk
    assert metadata["backtest_mode"] == "short_only"


def test_loader_executes_recorded_source_even_if_mtime_and_size_match(tmp_path):
    import os
    from app.script_loader import ScriptRegistry
    path = tmp_path / "same_stamp.py"
    path.write_text('ID = "old"\n', encoding="utf-8")
    stamp = path.stat().st_mtime_ns
    registry = ScriptRegistry()
    first = registry._load_file(path, "strategy")
    assert first.id == "old"
    registry._strategies["old"] = first
    path.write_text('ID = "new"\n', encoding="utf-8")
    os.utime(path, ns=(stamp, stamp))
    assert registry.get_strategy("old") is None
    assert registry.get_strategy("new").id == "new"
    loaded = registry._load_file(path, "strategy")
    assert loaded.id == "new"
    import hashlib
    assert loaded.loaded_digest == hashlib.sha256(path.read_bytes()).hexdigest()


def test_best_scores_do_not_mix_engine_or_script_versions(tmp_path):
    from app.db import init_db, save_backtest_run, get_best_runs_by_strategy
    database = tmp_path / "runs.db"
    init_db(database)
    def save(score, provenance):
        provenance["environment"] = {"python": "test"}
        provenance["script_tree"] = {"strategy.py": "same"}
        save_backtest_run("strategy", "TEST", "1h", {"_v2": provenance, "window": 5},
                          {"algo_score": score}, db_path=database)
    save(99, {"components": {"engine": "old"}, "script": "same"})
    save(98, {"components": {"engine": "new"}, "script": "old"})
    save(97, {"engine": "legacy"})
    save(42, {"components": {"engine": "new"}, "script": "same"})
    result = get_best_runs_by_strategy(database, components={"engine": "new"}, scripts={"strategy": "same"}, environment={"python": "test"}, script_tree={"strategy.py": "same"})
    assert result["strategy"]["best_score"] == 42
    assert result["strategy"]["best_params"] == {"window": 5}
    assert get_best_runs_by_strategy(database) == {}


def test_legacy_replay_is_idempotent_per_engine_and_script(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from app import db, experiments, main
    database = tmp_path / "runs.db"
    db.init_db(database)
    with db.get_db(database) as conn:
        conn.execute("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("TEST", "yahoo", "1h", 1700000000, 100, 101, 99, 100, 1))
    original = db.save_backtest_run("strategy", "TEST", "1h", {}, {}, db_path=database)
    script_path = tmp_path / "strategy.py"
    script_path.write_text("version one", encoding="utf-8")
    script = SimpleNamespace(id="strategy", path=script_path, inputs=[])
    monkeypatch.setattr(main.registry, "get_strategy", lambda _: script)
    monkeypatch.setattr(experiments, "get_db", lambda: db.get_db(database))
    monkeypatch.setattr(experiments, "DATA_DIR", tmp_path)
    monkeypatch.setattr(experiments, "list_backtest_runs", lambda limit: db.list_backtest_runs(limit, database))
    version = {"engine": "one"}
    monkeypatch.setattr(experiments, "current_components", lambda: version.copy())
    monkeypatch.setattr(experiments, "runtime_environment", lambda: {"python": "test"})
    monkeypatch.setattr(experiments, "script_tree", lambda: {"tree": "same"})
    def replay(request, original, changes):
        provenance = {"components": version.copy(), "environment": {"python": "test"}, "script_tree": {"tree": "same"}, "script": hashlib.sha256(script_path.read_bytes()).hexdigest()}
        run = db.save_backtest_run(request.strategy_id, request.symbol, request.timeframe,
            {"_v2": provenance, "_original": original}, {}, db_path=database)
        return {"run_id": run}
    monkeypatch.setattr(main, "run_backtest_endpoint", replay)
    experiments.stop.clear()
    for expected in (1, 0):
        experiments.migrate()
        assert experiments.state["total"] == expected
    version["engine"] = "two"
    experiments.migrate()
    assert experiments.state["total"] == 1
    script_path.write_text("version two", encoding="utf-8")
    experiments.migrate()
    assert experiments.state["total"] == 1
    assert len(db.list_backtest_runs(-1, database)) == 4
    assert db.list_backtest_runs(-1, database)[-1]["id"] == original
    import json
    report = json.loads((tmp_path / "snapshots" / "migration.json").read_text(encoding="utf-8"))
    assert report["status"] == "done" and report["done"] == 1


def test_legacy_replay_resumes_after_cancellation(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from app import db, experiments, main
    database = tmp_path / "runs.db"
    db.init_db(database)
    with db.get_db(database) as conn:
        conn.execute("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("TEST", "yahoo", "1h", 1700000000, 100, 101, 99, 100, 1))
    for _ in range(2):
        db.save_backtest_run("strategy", "TEST", "1h", {}, {}, db_path=database)
    path = tmp_path / "strategy.py"
    path.write_text("same strategy", encoding="utf-8")
    script = SimpleNamespace(id="strategy", path=path, inputs=[])
    monkeypatch.setattr(main.registry, "get_strategy", lambda _: script)
    monkeypatch.setattr(experiments, "DATA_DIR", tmp_path)
    monkeypatch.setattr(experiments, "get_db", lambda: db.get_db(database))
    monkeypatch.setattr(experiments, "list_backtest_runs", lambda limit: db.list_backtest_runs(limit, database))
    monkeypatch.setattr(experiments, "current_components", lambda: {"engine": "same"})
    monkeypatch.setattr(experiments, "runtime_environment", lambda: {"python": "test"})
    monkeypatch.setattr(experiments, "script_tree", lambda: {"tree": "same"})
    def replay(request, original, changes):
        provenance = {"components": {"engine": "same"}, "environment": {"python": "test"}, "script_tree": {"tree": "same"},
                      "script": hashlib.sha256(path.read_bytes()).hexdigest()}
        run = db.save_backtest_run(request.strategy_id, request.symbol, request.timeframe,
            {"_v2": provenance, "_original": original}, {}, db_path=database)
        if len(db.list_backtest_runs(-1, database)) == 3:
            experiments.stop.set()
        return {"run_id": run}
    monkeypatch.setattr(main, "run_backtest_endpoint", replay)
    experiments.stop.clear()
    experiments.migrate()
    assert experiments.state["status"] == "cancelled" and experiments.state["done"] == 1
    experiments.stop.clear()
    experiments.migrate()
    assert experiments.state["status"] == "done" and experiments.state["done"] == 1
    assert len(db.list_backtest_runs(-1, database)) == 4


def test_concurrent_migration_records_use_one_row(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app import db
    database = tmp_path / "runs.db"
    db.init_db(database)
    def insert(_):
        return db.save_backtest_run("strategy", "TEST", "1h", {"_migration_key": "same"}, {}, database)
    with ThreadPoolExecutor(max_workers=4) as pool:
        identifiers = list(pool.map(insert, range(4)))
    assert len(set(identifiers)) == 1
    assert len(db.list_backtest_runs(-1, database)) == 1


def test_experiment_pages_preserve_older_archives_without_duplicates(tmp_path):
    from app import db
    database = tmp_path / "runs.db"
    db.init_db(database)
    ids = [db.save_backtest_run("strategy", "TEST", "1h", {}, {}, database) for _ in range(7)]
    first = db.list_backtest_runs(3, database)
    second = db.list_backtest_runs(3, database, before_id=first[-1]["id"])
    third = db.list_backtest_runs(3, database, before_id=second[-1]["id"])
    assert [r["id"] for r in first + second + third] == list(reversed(ids))


def test_saved_experiment_replays_snapshots_and_detects_corruption(monkeypatch, tmp_path):
    import importlib.util
    from types import SimpleNamespace
    from app import experiments, main
    from app.script_loader import LoadedScript
    from app.script_sdk import ScriptContext
    monkeypatch.setattr(experiments, "DATA_DIR", tmp_path)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    monkeypatch.setattr(experiments, "SCRIPTS_DIR", scripts)
    path = scripts / "strategy.py"
    path.write_text('ID = "snapshot_test"\nINPUTS = []\n'
                    'def generate_signals(ctx):\n'
                    '    return {"long_entry": ctx.security("4h", lambda d: d["close"]) > 99}\n', encoding="utf-8")
    spec = importlib.util.spec_from_file_location("snapshot_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    script = LoadedScript(path, "strategy", module)
    base = bars(100)
    higher = lab._resample_df_to_htf(base, "4h")
    ctx = ScriptContext(base, "TEST", "yahoo", "1h", {}, mtf_cache={"4h": higher})
    request = main.BacktestRunRequest(strategy_id="snapshot_test", symbol="TEST", provider="yahoo", timeframe="1h")
    calculated = lab.run_backtest_with_split(base, script.module.generate_signals(ctx), BacktestConfig(
        initial_capital=request.initial_capital, fee_pct=request.fee_pct, slippage_pct=request.slippage_pct,
        fill_on=request.fill_on, allow_short=request.allow_short), train_pct=request.train_pct)
    meta = experiments.snapshot(script, base, ctx, request, "yahoo")
    meta.update(split=calculated["split"], filter_from_cache=False)
    run = {"id": 1, "strategy_id": script.id, "symbol": "TEST", "timeframe": "1h",
           "params": {"_v2": meta}, "metrics": calculated["metrics"]}
    registry = SimpleNamespace(get_strategy=lambda _: script)
    result = experiments.verify_run(run, registry)
    assert result["status"] == "match" and not result["differences"]
    with (tmp_path / "snapshots" / (meta["data"]["4h"] + ".gz")).open("wb") as target:
        target.write(b"corrupt")
    with pytest.raises(ValueError, match="illisible|corrompu"):
        experiments.verify_run(run, registry)


def test_saved_experiment_rejects_missing_or_changed_environment():
    from app import experiments
    from types import SimpleNamespace
    with pytest.raises(ValueError, match="incomplets"):
        experiments.verify_run({"params": {"_v2": {}}}, SimpleNamespace())
    with pytest.raises(ValueError, match="dépendances"):
        experiments.verify_run({"params": {"_v2": {"snapshot_format": 2,
            "components": experiments.current_components(), "environment": {}}}}, SimpleNamespace())


def test_verify_api_reports_missing_experience_and_incomplete_snapshot(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main, "_run_worker", lambda fn, payload, timeout: fn(payload))
    monkeypatch.setattr(main, "get_backtest_run", lambda _: None)
    client = TestClient(main.app)
    assert client.post("/api/lab/runs/123/verify").status_code == 404
    monkeypatch.setattr(main, "get_backtest_run", lambda _: {"params": {"_v2": {}}})
    result = client.post("/api/lab/runs/123/verify")
    assert result.status_code == 409
    assert "incomplets" in result.json()["detail"]


def test_backup_restore_preserves_experiment_and_replays(monkeypatch, tmp_path):
    import importlib.util
    from types import SimpleNamespace
    from app import db, experiments, main
    from app.backup import create_backup, restore_backup
    from app.script_loader import LoadedScript
    from app.script_sdk import ScriptContext
    root = tmp_path / "source"
    data = root / "data"
    scripts = root / "scripts" / "strategies"
    data.mkdir(parents=True)
    scripts.mkdir(parents=True)
    db.init_db(data / "tradingview.db")
    path = scripts / "strategy.py"
    path.write_text('ID = "backup_test"\nINPUTS = []\n'
                    'def generate_signals(ctx):\n    return {"long_entry": ctx.close > 99}\n', encoding="utf-8")
    def load_script(file):
        spec = importlib.util.spec_from_file_location("backup_strategy", file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return LoadedScript(file, "strategy", module)
    script = load_script(path)
    monkeypatch.setattr(experiments, "DATA_DIR", data)
    monkeypatch.setattr(experiments, "SCRIPTS_DIR", root / "scripts")
    frame = bars(100)
    ctx = ScriptContext(frame, "TEST", "yahoo", "1h", {})
    request = main.BacktestRunRequest(strategy_id=script.id, symbol="TEST", provider="yahoo", timeframe="1h")
    bt = lab.run_backtest_with_split(frame, script.module.generate_signals(ctx), BacktestConfig(), train_pct=70)
    meta = experiments.snapshot(script, frame, ctx, request, "yahoo")
    meta.update(split=bt["split"], filter_from_cache=False)
    run_id = db.save_backtest_run(script.id, "TEST", "1h", {"_v2": meta}, bt["metrics"], data / "tradingview.db")
    archive = tmp_path / "backup.zip"
    create_backup(root, archive)
    restored = tmp_path / "restored"
    restore_backup(archive, restored)
    result = db.get_backtest_run(run_id, restored / "data" / "tradingview.db")
    monkeypatch.setattr(experiments, "DATA_DIR", restored / "data")
    monkeypatch.setattr(experiments, "SCRIPTS_DIR", restored / "scripts")
    restored_script = load_script(restored / "scripts" / "strategies" / "strategy.py")
    verified = experiments.verify_run(result, SimpleNamespace(get_strategy=lambda _: restored_script))
    assert verified["status"] == "match"
    with pytest.raises(FileExistsError):
        restore_backup(archive, restored)


def test_backup_restore_rejects_dangerous_paths(tmp_path):
    import json, zipfile
    from app.backup import restore_backup
    archive = tmp_path / "bad.zip"
    manifest = {"format": 1, "files": {"data/../../escape": "bad", "data/tradingview.db": "bad"}}
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("data/tradingview.db", b"database")
        z.writestr("data/../../escape", b"bad")
    with pytest.raises(ValueError, match="Chemin dangereux"):
        restore_backup(archive, tmp_path / "target")
    assert not (tmp_path / "escape").exists()


def test_legacy_invalid_inputs_are_reported_and_do_not_block_other_values():
    from app.experiments import resolve_legacy_inputs
    from app.script_sdk import Input
    schema = [Input("period", "Période", "int", 20, min=2, max=50),
              Input("threshold", "Seuil", "float", 1.5, min=0, max=5),
              Input("mode", "Mode", "select", "a", options=["a", "b"]),
              Input("missing", "Absent", "int", 10)]
    values, missing, replaced = resolve_legacy_inputs(schema,
        {"period": "invalid", "threshold": float("nan"), "mode": "unknown"})
    assert values == {"period": 20, "threshold": 1.5, "mode": "a", "missing": 10}
    assert missing == ["missing"]
    assert set(replaced) == {"period", "threshold", "mode"}


def test_optimizer_receives_risk_configuration(monkeypatch):
    from app import main
    from types import SimpleNamespace
    monkeypatch.setattr(main.registry, "get_strategy", lambda _: SimpleNamespace())
    monkeypatch.setattr(main, "load_candles", lambda *a, **k: bars(30).to_dict("records"))
    captured = {}
    def fake_search(**kwargs):
        captured.update(kwargs)
        return {"results": []}
    monkeypatch.setattr(main, "run_grid_search", fake_search)
    request = main.OptimizeRequest(strategy_id="test", symbol="TEST", provider="yahoo",
        trailing_stop_pct=7, atr_sl_mult=2, atr_tp_mult=4, risk_per_trade_pct=1)
    main.lab_optimize_endpoint(request)
    cfg = captured["cfg"]
    assert (cfg.trailing_stop_pct, cfg.atr_sl_mult, cfg.atr_tp_mult, cfg.risk_per_trade_pct) == (7, 2, 4, 1)


def test_real_wizard_selection_ignores_changed_final_period(monkeypatch, tmp_path):
    from app import db
    from test_engine import _make_synthetic_df
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    df = _make_synthetic_df(1200)
    later = df.copy()
    later.loc[960:, ["open", "high", "low", "close"]] *= 3
    opts = dict(min_trades=1, min_oos_sharpe=-100, min_oos_pf=0,
                locked_entry="ema_9_21", locked_filter="none", locked_exit="rsi_70",
                locked_htf_filter="htf_none")
    first = lab.run_auto_wizard({"1h": df}, "TEST", "1h", BacktestConfig(), **opts)
    second = lab.run_auto_wizard({"1h": later}, "TEST", "1h", BacktestConfig(), **opts)
    assert first["podium"] and first["podium"] == second["podium"]
    assert "réutilisée" in second["final_test"]["status"]


@pytest.mark.parametrize("mode", ["long_only", "short_only", "both"])
def test_wizard_htf_export_matches_selected_candidate(mode, monkeypatch, tmp_path):
    from app import db
    from app.script_sdk import ScriptContext, resolve_inputs
    from test_engine import _make_synthetic_df
    from dataclasses import replace
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    df = _make_synthetic_df(1600)
    htf = lab._resample_df_to_htf(df, "4h")
    cfg = BacktestConfig(fee_pct=.12, slippage_pct=.04, position_size_value=50)
    result = lab.run_auto_wizard({"1h": df, "4h": htf}, "TEST", "1h", cfg, mode=mode,
        htf_tf="4h", locked_htf_filter="htf_ema50", min_trades=1, min_oos_sharpe=-100,
        min_oos_pf=0, locked_entry="ema_9_21", locked_filter="none", locked_exit="rsi_70")
    assert result["podium"]
    c = result["podium"][0]
    assert c["htf_filter_id"] == "htf_ema50"
    _, code = lab.build_discovered_strategy_code(c["entry_id"], c["filter_id"], c["exit_id"],
        filter2_id=c["filter2_id"], mode=mode, htf_tf=c["htf_tf"], htf_filter_id=c["htf_filter_id"])
    ns = {}
    exec(compile(code, "<test>", "exec"), ns)
    selection = df.iloc[:1280].reset_index(drop=True)
    from app.market_data import candle_close_times
    htf_selected = htf[candle_close_times(htf.time, "4h") <= df.time.iloc[1280]].reset_index(drop=True)
    ctx = ScriptContext(selection, "TEST", "auto", "1h", resolve_inputs(ns["INPUTS"], {}), mtf_cache={"4h": htf_selected})
    selected_cfg = replace(cfg, allow_short=mode != "long_only", atr_sl_mult=c["atr_sl_mult"],
        atr_tp_mult=c["atr_tp_mult"], trailing_stop_pct=c["trailing_stop_pct"])
    assert run_backtest(selection, ns["generate_signals"](ctx), selected_cfg)["metrics"] == c["metrics"]


def test_wizard_htf_final_data_cannot_change_selection(monkeypatch, tmp_path):
    from app import db
    from test_engine import _make_synthetic_df
    from app.market_data import candle_close_times
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    base = _make_synthetic_df(1600)
    htf = lab._resample_df_to_htf(base, "4h")
    cutoff_time = int(base.time.iloc[1280])
    revised = htf.copy()
    revised.loc[candle_close_times(revised.time, "4h") > cutoff_time,
                ["open", "high", "low", "close"]] *= 3
    opts = dict(htf_tf="4h", locked_htf_filter="htf_ema50", min_trades=1,
                min_oos_sharpe=-100, min_oos_pf=0, locked_entry="ema_9_21",
                locked_filter="none", locked_exit="rsi_70")
    first = lab.run_auto_wizard({"1h": base, "4h": htf}, "TEST", "1h", BacktestConfig(), **opts)
    second = lab.run_auto_wizard({"1h": base, "4h": revised}, "TEST", "1h", BacktestConfig(), **opts)
    assert first["podium"] and first["podium"] == second["podium"]


@pytest.mark.parametrize("filter_id", ["htf_ema50", "htf_ema200", "htf_ema20_50", "htf_supertrend",
    "htf_adx20", "htf_artemis", "htf_alf", "htf_pkama", "htf_kama_cloud", "htf_dyn_channel", "htf_channel_step"])
def test_exported_htf_filter_uses_discovery_masks(filter_id):
    from app.script_sdk import ScriptContext, resolve_inputs
    from test_engine import _make_synthetic_df
    frame = _make_synthetic_df(1600)
    htf = lab._resample_df_to_htf(frame, "4h")
    _, code = lab.build_discovered_strategy_code("ema_9_21", "none", "rsi_70",
        mode="both", filter2_id="adx20", htf_tf="4h", htf_filter_id=filter_id)
    ns = {}
    exec(compile(code, "<test>", "exec"), ns)
    ctx = ScriptContext(frame, "TEST", "auto", "1h", resolve_inputs(ns["INPUTS"], {}), mtf_cache={"4h": htf})
    actual = ns["generate_signals"](ctx)
    base = lab._candidate_signals(ns["_base_signals"], "adx20", "both")(ctx)
    masks = lab.compute_htf_trend_masks(frame, "1h", "4h", htf)
    for key, mask in (("long_entry", masks[filter_id][0]), ("short_entry", masks[filter_id][1])):
        pd.testing.assert_series_equal(actual[key], base[key].fillna(False).astype(bool) & mask)


def test_wizard_cross_asset_uses_champion_signal_and_risk(monkeypatch, tmp_path):
    from app import db
    from app.script_sdk import ScriptContext, resolve_inputs
    from dataclasses import replace
    from test_engine import _make_synthetic_df
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    frame = _make_synthetic_df(1200)
    cross = _make_synthetic_df(1200)
    cross[["open", "high", "low", "close"]] *= 2
    cfg = BacktestConfig(fee_pct=.12, slippage_pct=.04, position_size_value=50)
    result = lab.run_auto_wizard({"1h": frame}, "TEST", "1h", cfg, mode="both",
        cross_asset_dfs={"CROSS": cross}, min_trades=1, min_oos_sharpe=-100, min_oos_pf=0,
        locked_entry="ema_9_21", locked_filter="none", locked_exit="rsi_70", locked_htf_filter="htf_none")
    c = result["podium"][0]
    _, code = lab.build_discovered_strategy_code(c["entry_id"], c["filter_id"], c["exit_id"],
        filter2_id=c["filter2_id"], mode="both", htf_tf=c["htf_tf"], htf_filter_id=c["htf_filter_id"])
    ns = {}
    exec(compile(code, "<test>", "exec"), ns)
    selected = cross.iloc[:960].reset_index(drop=True)
    ctx = ScriptContext(selected, "CROSS", "auto", "1h", resolve_inputs(ns["INPUTS"], {}))
    risk = replace(cfg, allow_short=True, atr_sl_mult=c["atr_sl_mult"], atr_tp_mult=c["atr_tp_mult"],
                   trailing_stop_pct=c["trailing_stop_pct"])
    expected = run_backtest(selected, ns["generate_signals"](ctx), risk)["metrics"]
    assert c["cross_assets"]["CROSS"]["profit_pct"] == expected["net_profit_pct"]
    assert c["cross_assets"]["CROSS"]["trades"] == expected["total_trades"]


@pytest.mark.parametrize("locked,label", [("none", "Sortie pure"), ("atr_2_4", "SL 2×ATR / TP 4×ATR"),
    ("atr_2.5_6", "SL 2.5×ATR / TP 6×ATR"), ("trail_10", "Trailing 10%"), ("trail_15", "Trailing 15%")])
def test_wizard_respects_locked_risk(locked, label, monkeypatch, tmp_path):
    from app import db
    from test_engine import _make_synthetic_df
    connect = db.get_db
    monkeypatch.setattr(db, "get_db", lambda: connect(tmp_path / "wizard.db"))
    result = lab.run_auto_wizard({"1h": _make_synthetic_df(1200)}, "TEST", "1h", BacktestConfig(),
        min_trades=1, min_oos_sharpe=-100, min_oos_pf=0, locked_entry="ema_9_21",
        locked_filter="none", locked_exit="rsi_70", locked_htf_filter="htf_none", locked_risk=locked)
    assert result["podium"]
    assert all(c["risk_label"] == label for c in result["podium"])
