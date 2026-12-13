"""
Trend - Powered KAMA (P-KAMA)
Faithful Python port of the Pine Script v4 overlay indicator with optional Self-Powered (1/er)
and Multi-Timeframe (zero-lookahead) support.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.script_sdk import Input, ScriptContext

ID = "powered_kama"
NAME = "Trend - Powered KAMA (P-KAMA)"
DESCRIPTION = "Moyenne adaptative Powered KAMA (er^factor ou Self-Powered er^(1/er)) colorée par pente, avec option Multi-Timeframe."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 50, min=2, max=300, group="P-KAMA"),
    Input("factor", "Power Factor", "float", 3.0, min=0.5, max=10.0, step=0.5, group="P-KAMA"),
    Input("self_powered", "Self Powered (1/ER)", "bool", False, group="P-KAMA"),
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


def compute_powered_kama(
    close: pd.Series, length: int = 50, factor: float = 3.0, self_powered: bool = False
) -> pd.Series:
    """Compute Powered KAMA (reusable by indicators, strategies & HTF filters)."""
    chg_n = (close - close.shift(length)).abs()
    sum_chg = close.diff().abs().rolling(window=length, min_periods=length).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0).to_numpy(dtype="float64")
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    prev = np.nan

    for i in range(n):
        v = arr[i]
        if np.isnan(v):
            continue
        e = er[i]
        if e <= 1e-6:
            p = 0.0
        else:
            pw = min(200.0, 1.0 / e) if self_powered else factor
            p = float(e ** pw)
        base = v if np.isnan(prev) else prev
        val = p * v + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=close.index, dtype="float64")


def calculate(ctx: ScriptContext) -> None:
    length = max(2, int(ctx.inputs.get("length", 50)))
    factor = float(ctx.inputs.get("factor", 3.0))
    sp = bool(ctx.inputs.get("self_powered", False))
    use_curr = bool(ctx.inputs.get("use_current_res", True))
    res_custom = str(ctx.inputs.get("res_custom", "1d"))

    if use_curr:
        pk = compute_powered_kama(ctx.close, length, factor, sp)
        tf_label = ctx.timeframe
    else:
        pk = ctx.security(res_custom, lambda d: compute_powered_kama(d["close"], length, factor, sp))
        tf_label = res_custom

    rising = (pk > pk.shift(1)) | ((pk == pk.shift(1)) & (pk.shift(1) > pk.shift(2)))
    colors = pd.Series(
        np.where(rising.fillna(False), "rgba(41,98,255,0.65)", "rgba(156,39,176,0.65)"),
        index=ctx.df.index,
    )

    ctx.plot(pk, f"P-KAMA ({length})", color="rgba(41,98,255,0.65)", linewidth=3.5, colors=colors)

    if len(ctx.df) > 1:
        is_up = bool(rising.iloc[-1])
        mode_lbl = "SP" if sp else f"x{factor:g}"
        ctx.status_tag(
            True,
            f"P-KAMA {tf_label} ({mode_lbl}): {'HAUSSIER' if is_up else 'BAISSIER'}",
            "#2962ff" if is_up else "#9c27b0",
        )
