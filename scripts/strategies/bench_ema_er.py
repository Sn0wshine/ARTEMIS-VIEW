"""Gen 2 Benchmark : EMA Crossover filtré par Kaufman Efficiency Ratio (anti-range)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_ema_er"
NAME = "[Gen2] EMA + Efficiency Ratio"
DESCRIPTION = "Long sur EMA fast > slow uniquement si Efficiency Ratio > seuil."

INPUTS = [
    Input("fast", "Fast EMA", "int", 20, min=2, max=200),
    Input("slow", "Slow EMA", "int", 50, min=5, max=500),
    Input("er_len", "ER Length", "int", 20, min=5, max=100),
    Input("er_min", "ER Min Threshold", "float", 0.30, min=0.05, max=0.80, step=0.05),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    fast_ema = ta.ema(ctx.close, int(ctx.inputs["fast"]))
    slow_ema = ta.ema(ctx.close, int(ctx.inputs["slow"]))
    er = ta.efficiency_ratio(ctx.close, int(ctx.inputs["er_len"]))

    long_entry = (fast_ema > slow_ema) & (er > float(ctx.inputs["er_min"]))
    long_exit = ta.crossunder(fast_ema, slow_ema)
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
