"""Benchmark 3 : Retour à la moyenne Bandes de Bollinger (Long only)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_bollinger_meanrev"
NAME = "[Bench] Bollinger Mean Reversion"
DESCRIPTION = "Long sous la bande basse BB, sortie au retour sur la moyenne centrale."

INPUTS = [
    Input("length", "BB Length", "int", 20, min=5, max=100),
    Input("mult", "StdDev Mult", "float", 2.0, min=1.0, max=4.0, step=0.1),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    basis, _upper, lower = ta.bbands(ctx.close, int(ctx.inputs["length"]), float(ctx.inputs["mult"]))
    long_entry = ctx.close < lower
    long_exit = ctx.close >= basis
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
