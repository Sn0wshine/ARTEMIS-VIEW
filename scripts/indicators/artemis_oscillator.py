"""
Artemis Momentum Oscillator (Pure) — extracted from Artemis Momentum Lite 2027
Standalone, lightweight version of the core Artemis Momentum oscillator (VAM / CRSI / SineWave)
with its adaptive Up/Down Trail squeeze envelope, without the heavy pattern/divergence clutter.
"""

from __future__ import annotations

import importlib.util

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.config import INDICATORS_DIR
from app.script_sdk import Input, ScriptContext

ID = "artemis_oscillator"
NAME = "Artemis Momentum Oscillator (Pure)"
DESCRIPTION = "Oscillateur pur extrait d'Artemis Momentum (VAM / CRSI + enveloppe Trail Squeeze) sans surcharge visuelle."
OVERLAY = False

INPUTS = [
    Input("mode", "Oscillator Mode", "select", "VAM", options=["VAM", "CRSI", "SineWave"], group="Oscillator"),
    Input("len", "Length", "int", 10, min=2, max=100, group="Oscillator"),
    Input(
        "optVol",
        "Volatility Method (VAM)",
        "select",
        "STD | Standard Deviation",
        options=[
            "STD | Standard Deviation",
            "ATR | Average True Range",
            "NTR | Normalized True Range",
            "MTR | Max True Range",
            "AVG | Average (STD+ATR)",
        ],
        group="Oscillator",
    ),
    Input("lenVol", "Volatility Length", "int", 15, min=2, max=100, group="Oscillator"),
    Input("show_trails", "Show Trail Squeeze Bands", "bool", True, group="Visuals"),
    Input("lengthSAR", "Trail Length", "int", 40, min=5, max=200, group="Visuals"),
]


def _load_artemis_helpers():
    path = INDICATORS_DIR / "artemis_momentum.py"
    spec = importlib.util.spec_from_file_location("_art_mom_helpers", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def calculate(ctx: ScriptContext) -> None:
    mode = str(ctx.inputs.get("mode", "VAM"))
    length = max(2, int(ctx.inputs.get("len", 10)))
    opt_vol = str(ctx.inputs.get("optVol", "STD | Standard Deviation"))
    len_vol = max(2, int(ctx.inputs.get("lenVol", 15)))
    show_trails = bool(ctx.inputs.get("show_trails", True))
    length_sar = max(5, int(ctx.inputs.get("lengthSAR", 40)))

    art = _load_artemis_helpers()
    if mode == "CRSI":
        osc = art.function_crsi(ctx.close, length).clip(lower=-100.0, upper=100.0)
    elif mode == "SineWave":
        osc = art.sinewave(ctx.close)
    else:
        osc = art.final_mom_vam(ctx.df, length, opt_vol, len_vol)

    rising = (osc >= osc.shift(1)).fillna(True)
    osc_colors = pd.Series(
        np.where(
            osc >= 60.0,
            "#ef5350",
            np.where(osc <= -60.0, "#26a69a", np.where(rising, "#599ce7", "#9598a1")),
        ),
        index=ctx.df.index,
    )

    ctx.hline(60.0, "Extreme +60", color="rgba(239,83,80,0.45)", linestyle="dashed")
    ctx.hline(0.0, "Zero", color="rgba(149,152,161,0.45)", linestyle="dashed")
    ctx.hline(-60.0, "Extreme -60", color="rgba(38,166,154,0.45)", linestyle="dashed")

    ctx.plot(osc, f"Artemis Osc ({mode})", color="#599ce7", linewidth=2, colors=osc_colors)

    if show_trails:
        v_val = ta.stdev(osc, length_sar)
        sc = 2.0 / float(length_sar + 2)
        fv = osc.to_numpy(dtype="float64")
        vv = v_val.to_numpy(dtype="float64")
        n = len(fv)
        up_t = np.full(n, np.nan, dtype="float64")
        dn_t = np.full(n, np.nan, dtype="float64")
        for i in range(n):
            f, v = fv[i], vv[i]
            if np.isnan(f) or np.isnan(v):
                continue
            pu = up_t[i - 1] if (i > 0 and not np.isnan(up_t[i - 1])) else f
            pdn = dn_t[i - 1] if (i > 0 and not np.isnan(dn_t[i - 1])) else f
            up_t[i] = max(pu, f) - sc * v
            dn_t[i] = min(pdn, f) + sc * v
        up_s = pd.Series(up_t, index=ctx.df.index)
        dn_s = pd.Series(dn_t, index=ctx.df.index)
        ctx.plot(up_s, "Trail Upper", color="rgba(149,152,161,0.45)", linewidth=1)
        ctx.plot(dn_s, "Trail Lower", color="rgba(149,152,161,0.45)", linewidth=1)
        ctx.fill(up_s, dn_s, color="rgba(149,152,161,0.10)", title="Trail Envelope")

    if len(ctx.df) > 0:
        last_v = float(osc.iloc[-1]) if pd.notna(osc.iloc[-1]) else 0.0
        ctx.status_tag(
            True,
            f"ARTEMIS OSC ({mode}): {last_v:+.1f}",
            "#26a69a" if last_v >= 0 else "#ef5350",
        )
