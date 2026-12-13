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
