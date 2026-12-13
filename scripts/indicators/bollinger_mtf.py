"""
Bollinger MTF 3-TF v0.1 (Snowshine)
Faithful, zero-lookahead Python port of the Pine Script v4 overlay indicator.
Plots 3 nested Higher-Timeframe Bollinger Bands (HTF1, HTF2, HTF3) with configurable
ON/OFF toggles, Sigma multipliers, and shaded envelopes.
"""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bollinger_mtf"
NAME = "Bollinger MTF (3-TF)"
DESCRIPTION = "3 Bandes de Bollinger Multi-Timeframe imbriquées (HTF1 / HTF2 / HTF3) zéro-lookahead avec zones remplies."
OVERLAY = True

INPUTS = [
    Input("length", "BB Length", "int", 20, min=5, max=200, group="Bollinger"),
    Input("onoffA", "BB1 (HTF1) ON/OFF", "bool", True, group="HTF1"),
    Input("sigmaA", "BB1 Sigma", "float", 2.0, min=0.1, max=5.0, step=0.1, group="HTF1"),
    Input("onoffB", "BB2 (HTF2) ON/OFF", "bool", True, group="HTF2"),
    Input("sigmaB", "BB2 Sigma", "float", 2.0, min=0.1, max=5.0, step=0.1, group="HTF2"),
    Input("onoffC", "BB3 (HTF3) ON/OFF", "bool", True, group="HTF3"),
    Input("sigmaC", "BB3 Sigma", "float", 2.0, min=0.1, max=5.0, step=0.1, group="HTF3"),
]


def _resolve_bb_tfs(base_tf: str) -> tuple[str, str, str]:
    tf = str(base_tf).strip()
    mapping: dict[str, tuple[str, str, str]] = {
        "1m": ("5m", "15m", "1h"),
        "3m": ("15m", "1h", "4h"),
        "5m": ("1h", "4h", "1d"),
        "15m": ("1h", "4h", "1d"),
        "30m": ("4h", "1d", "1w"),
        "1h": ("4h", "1d", "1w"),
        "4h": ("1d", "1w", "1M"),
        "1d": ("1w", "1M", "1M"),
        "1w": ("1M", "1M", "1M"),
        "1M": ("1M", "1M", "1M"),
    }
    return mapping.get(tf, ("4h", "1d", "1w"))


def calculate(ctx: ScriptContext) -> None:
    length = max(5, int(ctx.inputs.get("length", 20)))
    on_a = bool(ctx.inputs.get("onoffA", True))
    sig_a = float(ctx.inputs.get("sigmaA", 2.0))
    on_b = bool(ctx.inputs.get("onoffB", True))
    sig_b = float(ctx.inputs.get("sigmaB", 2.0))
    on_c = bool(ctx.inputs.get("onoffC", True))
    sig_c = float(ctx.inputs.get("sigmaC", 2.0))

    htf1, htf2, htf3 = _resolve_bb_tfs(ctx.timeframe)

    def _bb_fn(d: pd.DataFrame):
        return (ta.sma(d["close"], length), ta.stdev(d["close"], length))

    if on_a:
        basis_a, dev_a = ctx.security(htf1, _bb_fn)
        u1, l1 = basis_a + dev_a * sig_a, basis_a - dev_a * sig_a
        ctx.plot(basis_a, f"BB1 Basis ({htf1})", color="rgba(192,192,192,0.25)", linewidth=1)
        ctx.plot(u1, f"BB1 Upper ({htf1})", color="rgba(41,98,255,0.25)", linewidth=1)
        ctx.plot(l1, f"BB1 Lower ({htf1})", color="rgba(41,98,255,0.25)", linewidth=1)
        ctx.fill(u1, l1, color="rgba(63,125,161,0.10)", title=f"BB1 Fill ({htf1})")

    if on_b:
        basis_b, dev_b = ctx.security(htf2, _bb_fn)
        u2, l2 = basis_b + dev_b * sig_b, basis_b - dev_b * sig_b
        ctx.plot(basis_b, f"BB2 Basis ({htf2})", color="rgba(128,128,128,0.30)", linewidth=1)
        ctx.plot(u2, f"BB2 Upper ({htf2})", color="rgba(70,130,180,0.30)", linewidth=1)
        ctx.plot(l2, f"BB2 Lower ({htf2})", color="rgba(70,130,180,0.30)", linewidth=1)
        ctx.fill(u2, l2, color="rgba(70,130,180,0.08)", title=f"BB2 Fill ({htf2})")

    if on_c:
        basis_c, dev_c = ctx.security(htf3, _bb_fn)
        u3, l3 = basis_c + dev_c * sig_c, basis_c - dev_c * sig_c
        ctx.plot(basis_c, f"BB3 Basis ({htf3})", color="rgba(120,123,134,0.45)", linewidth=1.5)
        ctx.plot(u3, f"BB3 Upper ({htf3})", color="rgba(120,123,134,0.30)", linewidth=1)
        ctx.plot(l3, f"BB3 Lower ({htf3})", color="rgba(120,123,134,0.30)", linewidth=1)

    ctx.status_tag(True, f"BB MTF ({htf1} / {htf2} / {htf3})", "#4682B4")
