"""Gen 2 Benchmark : EMA Crossover filtré par ADX (anti-range)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_ema_adx"
NAME = "[Gen2] EMA + ADX Filter"
DESCRIPTION = "Long sur croisement EMA(fast/slow) uniquement si ADX > seuil."

INPUTS = [
    Input("fast", "Fast EMA", "int", 20, min=2, max=200),
    Input("slow", "Slow EMA", "int", 50, min=5, max=500),
    Input("adx_len", "ADX Length", "int", 14, min=5, max=50),
    Input("adx_min", "ADX Min Threshold", "float", 22.0, min=5.0, max=50.0, step=1.0),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    fast_ema = ta.ema(ctx.close, int(ctx.inputs["fast"]))
    slow_ema = ta.ema(ctx.close, int(ctx.inputs["slow"]))
    adx_val = ta.adx(ctx.high, ctx.low, ctx.close, int(ctx.inputs["adx_len"]))

    long_entry = (fast_ema > slow_ema) & (adx_val > float(ctx.inputs["adx_min"]))
    long_exit = ta.crossunder(fast_ema, slow_ema)
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
