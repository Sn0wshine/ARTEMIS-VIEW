"""
Adaptive Laguerre Filter (ALF) — John Ehlers / Everget
Faithful Python port of the Pine Script overlay indicator.
Uses a rolling-median normalized error alpha driving a 4-pole Laguerre filter for
ultra-smooth, low-lag trend tracking, with optional Multi-Timeframe support.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.script_sdk import Input, ScriptContext

ID = "adaptive_laguerre_filter"
NAME = "Adaptive Laguerre Filter (ALF)"
DESCRIPTION = "Filtre de Laguerre adaptatif 4 pôles (Ehlers) à très faible lag, coloré par pente avec option Multi-Timeframe."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 14, min=2, max=200, group="ALF"),
    Input("median_length", "Median Length", "int", 5, min=1, max=50, group="ALF"),
    Input("highlight_movements", "Highlight Movements", "bool", True, group="Visuals"),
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


def compute_alf(close: pd.Series, length: int = 14, median_length: int = 5) -> pd.Series:
    """Compute Adaptive Laguerre Filter (reusable by indicators, strategies & HTF filters)."""
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    alf = np.full(n, np.nan, dtype="float64")
    if n == 0:
        return pd.Series(alf, index=close.index, dtype="float64")

    diff = np.zeros(n, dtype="float64")
    norm_buf = np.zeros(n, dtype="float64")

    alpha_prev = 2.0 / float(length + 1)
    l0_prev = arr[0] if not np.isnan(arr[0]) else 0.0
    l1_prev = l0_prev
    l2_prev = l0_prev
    l3_prev = l0_prev
    alf_prev = l0_prev

    for i in range(n):
        s = arr[i]
        if np.isnan(s):
            alf[i] = alf_prev
            continue

        d = abs(s - alf_prev)
        diff[i] = d

        start = max(0, i - length + 1)
        window_d = diff[start : i + 1]
        hh = float(np.max(window_d))
        ll = float(np.min(window_d))

        if hh - ll != 0.0:
            norm_buf[i] = (d - ll) / (hh - ll)
            m_start = max(0, i - median_length + 1)
            alpha = float(np.median(norm_buf[m_start : i + 1]))
        else:
            alpha = alpha_prev

        alpha2 = 1.0 - alpha
        l0 = alpha * s + alpha2 * l0_prev
        l1 = l0_prev + alpha2 * (l1_prev - l0)
        l2 = l1_prev + alpha2 * (l2_prev - l1)
        l3 = l2_prev + alpha2 * (l3_prev - l2)
        val = (l0 + 2.0 * l1 + 2.0 * l2 + l3) / 6.0

        alf[i] = val
        alpha_prev = alpha
        l0_prev, l1_prev, l2_prev, l3_prev = l0, l1, l2, l3
        alf_prev = val

    return pd.Series(alf, index=close.index, dtype="float64")


def calculate(ctx: ScriptContext) -> None:
    length = max(2, int(ctx.inputs.get("length", 14)))
    median_len = max(1, int(ctx.inputs.get("median_length", 5)))
    highlight = bool(ctx.inputs.get("highlight_movements", True))
    use_curr = bool(ctx.inputs.get("use_current_res", True))
    res_custom = str(ctx.inputs.get("res_custom", "1d"))

    if use_curr:
        alf = compute_alf(ctx.close, length, median_len)
        tf_label = ctx.timeframe
    else:
        alf = ctx.security(res_custom, lambda d: compute_alf(d["close"], length, median_len))
        tf_label = res_custom

    rising = (alf > alf.shift(1)).fillna(False)
    if highlight:
        colors = pd.Series(
            np.where(rising, "#26a69a", "#ef5350"),
            index=ctx.df.index,
        )
        ctx.plot(alf, f"ALF ({length})", color="#26a69a", linewidth=2, colors=colors)
    else:
        ctx.plot(alf, f"ALF ({length})", color="#6d1e7f", linewidth=2)

    if len(ctx.df) > 1:
        is_up = bool(rising.iloc[-1])
        ctx.status_tag(
            True,
            f"ALF {tf_label} ({length}): {'HAUSSIER' if is_up else 'BAISSIER'}",
            "#26a69a" if is_up else "#ef5350",
        )
