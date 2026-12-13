"""Benchmark 4 : Pullback RSI en tendance haussière (Long only)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_rsi_pullback"
NAME = "[Bench] RSI Pullback + SMA200"
DESCRIPTION = "Long quand close > SMA(trend) et RSI < oversold, sortie quand RSI > overbought."

INPUTS = [
    Input("trend_len", "Trend SMA Length", "int", 200, min=20, max=400),
    Input("rsi_len", "RSI Length", "int", 14, min=2, max=50),
    Input("oversold", "Oversold Threshold", "int", 35, min=5, max=50),
    Input("overbought", "Overbought Threshold", "int", 65, min=50, max=95),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    trend = ta.sma(ctx.close, int(ctx.inputs["trend_len"]))
    r = ta.rsi(ctx.close, int(ctx.inputs["rsi_len"]))
    long_entry = (ctx.close > trend) & (r < float(ctx.inputs["oversold"]))
    long_exit = r > float(ctx.inputs["overbought"])
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
