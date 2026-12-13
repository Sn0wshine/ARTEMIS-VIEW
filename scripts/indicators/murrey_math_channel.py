"""
[RS-MTF] Murrey's Math Lines Channel Colors (MMLC)
Faithful, zero-lookahead Python port of the Pine Script overlay indicator.
Plots the 9 Murrey Math octave levels (0/8 to 8/8) with optional Multi-Timeframe resolution
and shaded extreme upper (7/8-8/8) and lower (0/8-1/8) zones.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "murrey_math_channel"
NAME = "MTF Murrey's Math Lines Channel"
DESCRIPTION = "Canaux d'octaves Murrey Math (0/8 à 8/8) avec support Multi-Timeframe zéro-lookahead et zones extrêmes remplies."
OVERLAY = True

INPUTS = [
    Input("use_current_res", "Use Current Chart Resolution", "bool", True, group="Timeframe"),
    Input(
        "res_custom",
        "Custom MTF Timeframe",
        "select",
        "1d",
        options=["15m", "1h", "4h", "1d", "1w", "1M"],
        group="Timeframe",
    ),
    Input("length", "Lookback Length", "int", 100, min=10, max=500, group="Murrey"),
    Input("fmultiplier", "Octave Fraction", "float", 0.125, min=0.025, max=0.5, step=0.025, group="Murrey"),
]


def _calc_murrey_base(d: pd.DataFrame, length: int, fmult: float) -> tuple[pd.Series, pd.Series]:
    hhi = ta.highest(d["high"], length)
    llo = ta.lowest(d["low"], length)
    frac = (hhi - llo) * fmult
    mid = llo + frac * 4.0
    return mid, frac


def compute_murrey_levels(ctx: ScriptContext) -> dict[str, Any]:
    """Compute all 9 Murrey Math octave levels (reusable by indicators & strategies)."""
    use_curr = bool(ctx.inputs.get("use_current_res", True))
    res_custom = str(ctx.inputs.get("res_custom", "1d"))
    length = max(10, int(ctx.inputs.get("length", 100)))
    fmult = float(ctx.inputs.get("fmultiplier", 0.125))

    if use_curr:
        mid, frac = _calc_murrey_base(ctx.df, length, fmult)
        tf_label = ctx.timeframe
    else:
        mid, frac = ctx.security(res_custom, lambda d: _calc_murrey_base(d, length, fmult))
        tf_label = res_custom

    return {
        "tf": tf_label,
        "mid": mid,           # 4/8
        "frac": frac,
        "l8": mid + frac * 4, # 8/8 (Ultimate Resistance)
        "l7": mid + frac * 3, # 7/8 (Weak, Stall & Reverse)
        "l6": mid + frac * 2, # 6/8 (Pivot Reverse)
        "l5": mid + frac * 1, # 5/8 (Top of Trading Range)
        "l4": mid,            # 4/8 (Major S/R Pivot)
        "l3": mid - frac * 1, # 3/8 (Bottom of Trading Range)
        "l2": mid - frac * 2, # 2/8 (Pivot Reverse)
        "l1": mid - frac * 3, # 1/8 (Weak, Stall & Reverse)
        "l0": mid - frac * 4, # 0/8 (Ultimate Support)
    }


def calculate(ctx: ScriptContext) -> None:
    lvl = compute_murrey_levels(ctx)

    # Exact Pine colors
    ctx.plot(lvl["l4"], "4/8 Midline", color="#808080", linewidth=2)
    ctx.plot(lvl["l5"], "5/8 Upper", color="#ADFF2F", linewidth=1)
    ctx.plot(lvl["l6"], "6/8 Pivot", color="#32CD32", linewidth=1)
    ctx.plot(lvl["l7"], "7/8 Extreme", color="#3CB371", linewidth=1)
    ctx.plot(lvl["l8"], "8/8 Top", color="#008000", linewidth=1)

    ctx.plot(lvl["l3"], "3/8 Lower", color="#CD5C5C", linewidth=1)
    ctx.plot(lvl["l2"], "2/8 Pivot", color="#FA8072", linewidth=1)
    ctx.plot(lvl["l1"], "1/8 Extreme", color="#FFA07A", linewidth=1)
    ctx.plot(lvl["l0"], "0/8 Bottom", color="#FF0000", linewidth=1)

    # Shaded extreme zones (7/8-8/8 lime, 0/8-1/8 orange)
    ctx.fill(lvl["l8"], lvl["l7"], color="rgba(0,255,0,0.15)", title="Murrey Top Zone (7/8-8/8)")
    ctx.fill(lvl["l1"], lvl["l0"], color="rgba(255,165,0,0.15)", title="Murrey Bottom Zone (0/8-1/8)")

    # Status tag showing current octave zone
    if len(ctx.df) > 0:
        c = float(ctx.close.iloc[-1])
        l7 = lvl["l7"].iloc[-1]
        l1 = lvl["l1"].iloc[-1]
        l4 = lvl["l4"].iloc[-1]
        if pd.notna(l7) and c >= float(l7):
            ctx.status_tag(True, f"MURREY {lvl['tf']} 7/8-8/8 (ZONE HAUTE)", "#26a69a")
        elif pd.notna(l1) and c <= float(l1):
            ctx.status_tag(True, f"MURREY {lvl['tf']} 0/8-1/8 (ZONE BASSE)", "#ff9800")
        elif pd.notna(l4):
            side = "AU-DESSUS 4/8" if c >= float(l4) else "SOUS 4/8"
            ctx.status_tag(True, f"MURREY {lvl['tf']} ({side})", "#9598a1")
