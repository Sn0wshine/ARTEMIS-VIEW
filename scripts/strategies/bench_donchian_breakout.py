"""Benchmark 2 : Donchian Breakout (Turtle Trading simplifié)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bench_donchian_breakout"
NAME = "[Bench] Donchian Breakout"
DESCRIPTION = "Long sur cassure du plus haut N barres, sortie sur cassure du plus bas M barres."

INPUTS = [
    Input("entry_len", "Entry High Length", "int", 20, min=5, max=200),
    Input("exit_len", "Exit Low Length", "int", 10, min=3, max=100),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    e_len = int(ctx.inputs["entry_len"])
    x_len = int(ctx.inputs["exit_len"])
    upper = ta.highest(ctx.high, e_len).shift(1)
    lower = ta.lowest(ctx.low, x_len).shift(1)
    long_entry = ctx.close > upper
    long_exit = ctx.close < lower
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": long_exit,
        "short_exit": empty,
    }
