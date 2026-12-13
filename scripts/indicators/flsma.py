"""
Fisher Least Squares Moving Average (FLSMA)
Faithful Python port of the Pine Script v4 overlay indicator.
Combines an Inverse Fisher Transform (tanh) of rolling normalized residuals with
least-squares standard-deviation scaling for smooth adaptive trend tracking.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "flsma"
NAME = "Fisher Least Squares MA (FLSMA)"
DESCRIPTION = "Moyenne mobile adaptative Fisher Least Squares (tanh des résidus × écart-type) avec option Multi-Timeframe."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 100, min=5, max=500, group="FLSMA"),
    Input("color_by_slope", "Color by Slope", "bool", False, group="Visuals"),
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


def compute_flsma(close: pd.Series, length: int = 100) -> pd.Series:
    """Exact port of Pine FLSMA (O(N) via running sums of residuals)."""
    L = max(2, int(length))
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if n < L:
        return pd.Series(out, index=close.index, dtype="float64")

    sma_src = ta.sma(close, L).to_numpy(dtype="float64")
    std_src = ta.stdev(close, L).to_numpy(dtype="float64")
    # Exact (n - sma(n, L)) / stdev(n, L) for consecutive bar indices
    n_coeff = math.sqrt(3.0 * (L - 1.0) / (L + 1.0))

    diff_buf = np.zeros(n, dtype="float64")
    abs_buf = np.zeros(n, dtype="float64")
    sum_diff = 0.0
    sum_abs = 0.0
    b_prev = np.nan

    for i in range(n):
        s = arr[i]
        if np.isnan(s):
            continue
        prev_for_abs = 0.0 if np.isnan(b_prev) else b_prev
        prev_for_diff = s if np.isnan(b_prev) else b_prev

        d_val = s - prev_for_diff
        a_val = abs(s - prev_for_abs)
        diff_buf[i] = d_val
        abs_buf[i] = a_val
        sum_diff += d_val
        sum_abs += a_val

        if i >= L:
            sum_diff -= diff_buf[i - L]
            sum_abs -= abs_buf[i - L]

        if i >= L - 1 and not np.isnan(sma_src[i]) and not np.isnan(std_src[i]):
            e = sum_abs / L
            z = (sum_diff / L) / e if e > 1e-12 else 0.0
            z = max(-10.0, min(10.0, z))
            r = math.tanh(z)
            a = n_coeff * r
            b = sma_src[i] + a * std_src[i]
            out[i] = b
            b_prev = b

    return pd.Series(out, index=close.index, dtype="float64")


def calculate(ctx: ScriptContext) -> None:
    length = max(5, int(ctx.inputs.get("length", 100)))
    color_by_slope = bool(ctx.inputs.get("color_by_slope", False))
    use_curr = bool(ctx.inputs.get("use_current_res", True))
    res_custom = str(ctx.inputs.get("res_custom", "1d"))

    if use_curr:
        flsma = compute_flsma(ctx.close, length)
        tf_label = ctx.timeframe
    else:
        flsma = ctx.security(res_custom, lambda d: compute_flsma(d["close"], length))
        tf_label = res_custom

    rising = (flsma > flsma.shift(1)).fillna(False)
    if color_by_slope:
        colors = pd.Series(np.where(rising, "#26a69a", "#ff1100"), index=ctx.df.index)
        ctx.plot(flsma, f"FLSMA ({length})", color="#ff1100", linewidth=2, colors=colors)
    else:
        ctx.plot(flsma, f"FLSMA ({length})", color="#ff1100", linewidth=2)

    if len(ctx.df) > 1:
        is_up = bool(rising.iloc[-1])
        ctx.status_tag(
            True,
            f"FLSMA {tf_label} ({length}): {'HAUSSIER' if is_up else 'BAISSIER'}",
            "#26a69a" if is_up else "#ff1100",
        )
