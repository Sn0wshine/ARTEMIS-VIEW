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


def test_fee_once():
    df = bars()
    r = run_backtest(df, {"long_entry":df.index==18},BacktestConfig(slippage_pct=0))
    assert r["metrics"]["net_profit"] == r["trades"][0]["pnl"]


@pytest.mark.parametrize("side,opening,high,low", [(1, 120, 122, 85), (-1, 80, 115, 78)])
def test_take_profit_gap_precedes_later_intrabar_stop(side, opening, high, low):
    df = bars(4)
    df.loc[2, ["open", "high", "low", "close"]] = [opening, high, low, opening]
    signals = {"long_entry" if side == 1 else "short_entry": df.index == 0}
    cfg = BacktestConfig(fee_pct=0, slippage_pct=0, stop_loss_pct=10, take_profit_pct=10)
    result = run_backtest(df, signals, cfg)
    assert result["trades"][0]["exit_reason"] == "TP"
    assert result["trades"][0]["exit_price"] == opening


def test_bootstrap():
    r = run_monte_carlo([{"pnl_pct":p} for p in (10,-5,4,-3)])
    assert r["p5_return_pct"] < r["p95_return_pct"]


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
        report = lab.run_auto_wizard({"1h":df},"TEST","1h",BacktestConfig())
        assert ("réutilisée" in report["final_test"]["status"]) == bool(i)


def test_worker_survives_unknown_script():
    from app.main import IndicatorRunRequest, run_indicator_endpoint
    from fastapi import HTTPException
    for _ in range(2):
        with pytest.raises(HTTPException) as error:
            run_indicator_endpoint(IndicatorRunRequest(script_id="missing",symbol="TEST"))
        assert error.value.status_code == 404


def test_walk_forward():
    from types import SimpleNamespace
    from app.script_sdk import Input
    def signals(ctx):
        return {"long_entry":ctx.close>ctx.inputs["level"]}
    script = SimpleNamespace(inputs=[Input("level","Level","int",99)], module=SimpleNamespace(generate_signals=signals))
    r=lab.run_walk_forward(script,bars(500),"TEST","auto","1h",{},BacktestConfig())
    assert len(r["folds"]) == 5
    assert all("inputs" in f for f in r["folds"])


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
