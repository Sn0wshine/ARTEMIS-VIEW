"""Gen 2 Benchmark : Supertrend filtré par Choppiness Index (anti-range)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_supertrend_chop"
NAME = "[Gen2] Supertrend + CHOP"
DESCRIPTION = "Long quand Supertrend haussier et Choppiness < seuil."

INPUTS = [
    Input("factor", "Factor", "float", 3.0, min=1.0, max=6.0, step=0.2),
    Input("atr_period", "ATR Period", "int", 10, min=3, max=50),
    Input("chop_max", "CHOP Max (trend)", "float", 55.0, min=30.0, max=70.0, step=1.0),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    _st, direction = ta.supertrend(
        ctx.high, ctx.low, ctx.close, float(ctx.inputs["factor"]), int(ctx.inputs["atr_period"])
    )
    chop = ta.choppiness(ctx.high, ctx.low, ctx.close, 14)

    long_entry = (direction < 0) & (chop < float(ctx.inputs["chop_max"]))
    long_exit = direction > 0
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
