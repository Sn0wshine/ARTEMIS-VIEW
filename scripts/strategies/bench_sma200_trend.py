"""Benchmark 1 : Filtre de tendance SMA 200 (Long only)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_sma200_trend"
NAME = "[Bench] SMA Trend Filter"
DESCRIPTION = "Long quand close > SMA(length), cash dès que close < SMA(length)."

INPUTS = [
    Input("length", "SMA Length", "int", 200, min=20, max=400),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    length = int(ctx.inputs["length"])
    sma = ta.sma(ctx.close, length)
    long_entry = ta.crossover(ctx.close, sma)
    long_exit = ta.crossunder(ctx.close, sma)
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
