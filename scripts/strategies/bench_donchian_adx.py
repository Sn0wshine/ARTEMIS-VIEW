"""Gen 2 Benchmark : Donchian Breakout filtré par ADX (anti-faux breakout)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_donchian_adx"
NAME = "[Gen2] Donchian + ADX"
DESCRIPTION = "Breakout Donchian(20/10) filtré par ADX > seuil."

INPUTS = [
    Input("entry_len", "Entry High Length", "int", 20, min=5, max=200),
    Input("exit_len", "Exit Low Length", "int", 10, min=3, max=100),
    Input("adx_min", "ADX Min Threshold", "float", 20.0, min=5.0, max=50.0, step=1.0),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    upper = ta.highest(ctx.high, int(ctx.inputs["entry_len"])).shift(1)
    lower = ta.lowest(ctx.low, int(ctx.inputs["exit_len"])).shift(1)
    adx_val = ta.adx(ctx.high, ctx.low, ctx.close, 14)

    long_entry = (ctx.close > upper) & (adx_val > float(ctx.inputs["adx_min"]))
    long_exit = ctx.close < lower
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
