"""Stratégie générée par l'Explorateur Auto du Labo (auto_kc_up_sma200_ema_9_21_x)."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "auto_kc_up_sma200_ema_9_21_x"
NAME = "[Auto] kc_up + sma200 -> ema_9_21_x"
DESCRIPTION = "Découverte automatique par permutation (Entry=kc_up, Filter=sma200, Exit=ema_9_21_x)."
INPUTS = [
    Input("kc_len", "Keltner Length", "int", 20, min=5, max=100),
    Input("kc_mult", "Keltner Mult", "float", 1.5, min=0.5, max=4.0, step=0.25),
    Input("trend_len", "Trend SMA Length", "int", 200, min=50, max=400),
    Input("exit_fast", "Exit Fast EMA", "int", 9, min=2, max=100),
    Input("exit_slow", "Exit Slow EMA", "int", 21, min=5, max=200),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    entry = (ctx.close > ta.keltner(ctx.high, ctx.low, ctx.close, int(ctx.inputs["kc_len"]), float(ctx.inputs["kc_mult"]))[1]) & (ctx.close > ta.sma(ctx.close, int(ctx.inputs["trend_len"])))
    exit_sig = ta.crossunder(ta.ema(ctx.close, int(ctx.inputs["exit_fast"])), ta.ema(ctx.close, int(ctx.inputs["exit_slow"])))
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": entry,
        "short_entry": empty,
        "long_exit": exit_sig,
        "short_exit": empty,
    }
