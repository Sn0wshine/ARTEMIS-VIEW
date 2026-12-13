"""Gen 2 Benchmark : EMA Crossover filtré par Choppiness Index (anti-range)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_ema_chop"
NAME = "[Gen2] EMA + Choppiness Filter"
DESCRIPTION = "Long sur EMA fast > slow uniquement si CHOP < seuil (marché directionnel)."

INPUTS = [
    Input("fast", "Fast EMA", "int", 20, min=2, max=200),
    Input("slow", "Slow EMA", "int", 50, min=5, max=500),
    Input("chop_len", "CHOP Length", "int", 14, min=5, max=50),
    Input("chop_max", "CHOP Max (trend)", "float", 52.0, min=30.0, max=70.0, step=1.0),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    fast_ema = ta.ema(ctx.close, int(ctx.inputs["fast"]))
    slow_ema = ta.ema(ctx.close, int(ctx.inputs["slow"]))
    chop = ta.choppiness(ctx.high, ctx.low, ctx.close, int(ctx.inputs["chop_len"]))

    long_entry = (fast_ema > slow_ema) & (chop < float(ctx.inputs["chop_max"]))
    long_exit = ta.crossunder(fast_ema, slow_ema)
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
