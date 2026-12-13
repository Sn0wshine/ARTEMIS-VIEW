"""
Fisher Transform Strategy (John Ehlers)
Faithful Python port of the Pine Script strategy:
  - Long when Fisher > 0, Short/Exit when Fisher < 0 (with optional reverse toggle).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "fisher_transform_strategy"
NAME = "Fisher Transform Strategy"
DESCRIPTION = "Stratégie Fisher Transform (Ehlers) : Long si Fisher > 0, Sortie/Short si Fisher < 0 (option reverse)."
PROFILE = "swing"

INPUTS = [
    Input("length", "Length", "int", 10, min=2, max=200, group="Fisher"),
    Input("reverse", "Trade Reverse", "bool", False, group="Fisher"),
]


def _compute_fisher(high: pd.Series, low: pd.Series, length: int) -> pd.Series:
    hl2 = (high + low) * 0.5
    hi = ta.highest(hl2, length).to_numpy(dtype="float64")
    lo = ta.lowest(hl2, length).to_numpy(dtype="float64")
    src = hl2.to_numpy(dtype="float64")
    n = len(src)
    fish = np.zeros(n, dtype="float64")
    val_prev = 0.0
    fish_prev = 0.0

    for i in range(n):
        if np.isnan(hi[i]) or np.isnan(lo[i]) or np.isnan(src[i]):
            fish[i] = 0.0
            continue
        rng = hi[i] - lo[i]
        norm = ((src[i] - lo[i]) / rng - 0.5) if rng > 1e-12 else 0.0
        val1 = 0.66 * norm + 0.67 * val_prev
        if val1 > 0.99:
            val2 = 0.999
        elif val1 < -0.99:
            val2 = -0.999
        else:
            val2 = val1
        f = 0.5 * np.log((1.0 + val2) / max(1.0 - val2, 1e-6)) + 0.5 * fish_prev
        fish[i] = f
        val_prev = val1
        fish_prev = f

    return pd.Series(fish, index=high.index, dtype="float64")


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    length = max(2, int(ctx.inputs.get("length", 10)))
    reverse = bool(ctx.inputs.get("reverse", False))

    fish = _compute_fisher(ctx.high, ctx.low, length)
    bull = (fish > 0.0).fillna(False)
    bear = (fish < 0.0).fillna(False)

    if reverse:
        long_sig, short_sig = bear, bull
    else:
        long_sig, short_sig = bull, bear

    return {
        "long_entry": long_sig.astype(bool),
        "short_entry": short_sig.astype(bool),
        "long_exit": short_sig.astype(bool),
        "short_exit": long_sig.astype(bool),
    }
