"""
Template de stratégie simple : Croisement EMA Fast / Slow.
Copie ce fichier pour créer rapidement tes propres stratégies Python.
"""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "ema_crossover"
NAME = "EMA Crossover (Template)"
DESCRIPTION = "Stratégie d'exemple : Long sur croisement EMA rapide > lente, Short inverse."

INPUTS = [
    Input("fast", "Fast EMA", "int", 20, min=2, max=200),
    Input("slow", "Slow EMA", "int", 50, min=5, max=500),
]


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    fast_ema = ta.ema(ctx.close, int(ctx.inputs["fast"]))
    slow_ema = ta.ema(ctx.close, int(ctx.inputs["slow"]))

    long_entry = ta.crossover(fast_ema, slow_ema)
    short_entry = ta.crossunder(fast_ema, slow_ema)

    return {
        "long_entry": long_entry,
        "short_entry": short_entry,
        "long_exit": short_entry,
        "short_exit": long_entry,
    }
