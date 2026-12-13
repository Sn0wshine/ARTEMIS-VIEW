"""
Keltner Multi Channels v0.1 (Snowshine)
Faithful, zero-lookahead Python port of the Pine Script v5 overlay indicator.
Computes HTF1 Keltner Context Envelopes (EMA or LinReg basis ± RMA(TR or Range) * mult / mult2)
and shades the Upper Context (mult..mult2) and Lower Context (-mult..-mult2) zones.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "keltner_multi_channels"
NAME = "Keltner Multi Channels v0.1 (HTF1)"
DESCRIPTION = "Enveloppes de contexte Keltner Multi-Timeframe (EMA/LinReg ± ATR/Range × mult1/mult2 sur HTF1) zéro-lookahead."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 10, min=1, max=200, group="Keltner"),
    Input("mult", "Multiplier 1 (Inner)", "float", 1.1, min=0.1, max=5.0, step=0.1, group="Keltner"),
    Input("mult2", "Multiplier 2 (Outer)", "float", 1.95, min=0.2, max=8.0, step=0.05, group="Keltner"),
    Input("exp", "Exponential (EMA vs LinReg)", "bool", True, group="Keltner"),
    Input(
        "bands_style",
        "Bands Style",
        "select",
        "true range",
        options=["true range", "range"],
        group="Keltner",
    ),
    Input("show_basis", "Show HTF1 Basis", "bool", False, group="Visuals"),
]


def _resolve_htf1(base_tf: str) -> str:
    tf = str(base_tf).strip()
    mapping = {
        "1m": "5m",
        "3m": "15m",
        "5m": "15m",
        "15m": "1h",
        "30m": "1h",
        "1h": "4h",
        "4h": "1d",
        "1d": "1w",
        "1w": "1M",
        "1M": "1M",
    }
    return mapping.get(tf, "1d")


def compute_keltner_multi_channels(ctx: ScriptContext) -> dict[str, Any]:
    """Compute HTF1 Keltner Context Envelopes (reusable by indicators & strategies)."""
    length = max(1, int(ctx.inputs.get("length", 10)))
    mult = float(ctx.inputs.get("mult", 1.1))
    mult2 = float(ctx.inputs.get("mult2", 1.95))
    use_exp = bool(ctx.inputs.get("exp", True))
    bands_style = str(ctx.inputs.get("bands_style", "true range"))

    htf1 = _resolve_htf1(ctx.timeframe)

    def _kc_bundle(d: pd.DataFrame):
        c = d["close"]
        h = d["high"]
        l = d["low"]
        ma = ta.ema(c, length) if use_exp else ta.linreg(c, length, 0)
        rng = ta.tr(h, l, c, handle_na=True) if bands_style == "true range" else (h - l)
        rangema = ta.rma(rng, length)
        return (
            ma,
            ma + rangema * mult,
            ma + rangema * mult2,
            ma - rangema * mult,
            ma - rangema * mult2,
        )

    htf_ma, up_min, up_max, dn_min, dn_max = ctx.security(htf1, _kc_bundle)
    return {
        "htf1": htf1,
        "basis": htf_ma,
        "up_min": up_min,
        "up_max": up_max,
        "dn_min": dn_min,
        "dn_max": dn_max,
    }


def calculate(ctx: ScriptContext) -> None:
    res = compute_keltner_multi_channels(ctx)
    show_basis = bool(ctx.inputs.get("show_basis", False))

    ctx.fill(res["up_max"], res["up_min"], color="rgba(149,149,149,0.25)", title=f"Upper Context ({res['htf1']})")
    ctx.fill(res["dn_min"], res["dn_max"], color="rgba(149,149,149,0.25)", title=f"Lower Context ({res['htf1']})")

    if show_basis:
        ctx.plot(res["basis"], f"Keltner Basis ({res['htf1']})", color="rgba(149,149,149,0.65)", linewidth=1.5)

    if len(ctx.df) > 0:
        c = float(ctx.close.iloc[-1])
        u1 = res["up_min"].iloc[-1]
        d1 = res["dn_min"].iloc[-1]
        if pd.notna(u1) and c >= float(u1):
            ctx.status_tag(True, f"KELTNER {res['htf1']}: ZONE HAUTE", "#26a69a")
        elif pd.notna(d1) and c <= float(d1):
            ctx.status_tag(True, f"KELTNER {res['htf1']}: ZONE BASSE", "#ef5350")
        else:
            ctx.status_tag(True, f"KELTNER {res['htf1']}: NEUTRE", "#9598a1")
