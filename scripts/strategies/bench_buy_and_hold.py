"""Benchmark 0 : Buy & Hold (référence passive)."""

from __future__ import annotations

import pandas as pd

from app.script_sdk import ScriptContext

ID = "bench_buy_and_hold"
NAME = "[Bench] Buy & Hold"
DESCRIPTION = "Entre Long dès la première bougie et conserve jusqu'à la fin (référence passive)."
INPUTS = []


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    n = len(ctx.df)
    long_entry = pd.Series(False, index=ctx.df.index)
    if n > 0:
        long_entry.iloc[0] = True
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": empty,
        "long_exit": empty,
        "short_exit": empty,
    }
