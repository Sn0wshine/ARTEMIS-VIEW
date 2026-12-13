"""
Fisher Transform Indicator (John Ehlers)
Faithful Python port of the Pine Script oscillator indicator.
Plots Fisher (green), Trigger = Fisher[1] (red), and the 0 dashed midline,
with optional Multi-Timeframe support.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "fisher_transform"
NAME = "Fisher Transform"
DESCRIPTION = "Oscillateur Fisher Transform (Ehlers) : courbe Fisher (vert) + Trigger (rouge) autour de 0, avec option Multi-Timeframe."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 10, min=1, max=200, group="Fisher"),
    Input("use_current_res", "Use Current Chart Resolution", "bool", True, group="Timeframe"),
    Input(
        "res_custom",
        "Custom MTF Timeframe",
        "select",
        "1d",
        options=["15m", "1h", "4h", "1d", "1w", "1M"],
        group="Timeframe",
    ),
]


def compute_fisher(high: pd.Series, low: pd.Series, length: int = 10) -> tuple[pd.Series, pd.Series]:
    """Compute (nFish, Trigger=nFish[1]) — reusable by indicators & strategies."""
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

    f_ser = pd.Series(fish, index=high.index, dtype="float64")
    return f_ser, f_ser.shift(1).fillna(0.0)


def calculate(ctx: ScriptContext) -> None:
    length = max(1, int(ctx.inputs.get("length", 10)))
    use_curr = bool(ctx.inputs.get("use_current_res", True))
    res_custom = str(ctx.inputs.get("res_custom", "1d"))

    if use_curr:
        fish, trigger = compute_fisher(ctx.high, ctx.low, length)
        tf_label = ctx.timeframe
    else:
        fish, trigger = ctx.security(res_custom, lambda d: compute_fisher(d["high"], d["low"], length))
        tf_label = res_custom

    ctx.hline(0.0, "Zero", color="rgba(41,98,255,0.6)", linestyle="dashed")
    ctx.plot(fish, "Fisher", color="#26a69a", linewidth=2)
    ctx.plot(trigger, "Trigger", color="#ef5350", linewidth=1.5)

    if len(ctx.df) > 0:
        last_f = float(fish.iloc[-1])
        ctx.status_tag(
            True,
            f"FISHER {tf_label} ({length}): {last_f:+.2f}",
            "#26a69a" if last_f >= 0 else "#ef5350",
        )
