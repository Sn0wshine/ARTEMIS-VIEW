"""
Artemis Sine Wave (MTF) — extracted from Artemis Momentum Lite 2027
Ehlers High-Pass + 2-Pole SuperSmoother normalized Sine Wave oscillator (-100 to +100),
with optional zero-lookahead HTF1 & HTF2 Sine Wave overlays.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.script_sdk import Input, ScriptContext

ID = "artemis_sinewave"
NAME = "Artemis Sine Wave (MTF)"
DESCRIPTION = "Oscillateur Sine Wave (Ehlers SuperSmoother -100/+100) extrait d'Artemis Momentum, avec courbes HTF1/HTF2 optionnelles."
OVERLAY = False

INPUTS = [
    Input("period", "Sine Wave Period", "int", 5, min=2, max=50, group="Sine Wave"),
    Input("show_htf1", "Show HTF1 Sine Wave", "bool", True, group="Multi-TF"),
    Input("show_htf2", "Show HTF2 Sine Wave", "bool", False, group="Multi-TF"),
]


def _resolve_tfs(base_tf: str) -> tuple[str, str]:
    tf = str(base_tf).strip()
    mapping: dict[str, tuple[str, str]] = {
        "1m": ("5m", "15m"),
        "3m": ("15m", "1h"),
        "5m": ("15m", "1h"),
        "15m": ("1h", "4h"),
        "30m": ("1h", "4h"),
        "1h": ("4h", "1d"),
        "4h": ("1d", "1w"),
        "1d": ("1w", "1M"),
        "1w": ("1M", "1M"),
        "1M": ("1M", "1M"),
    }
    return mapping.get(tf, ("4h", "1d"))


def compute_sinewave(close: pd.Series, period: int = 5) -> pd.Series:
    """Exact Ehlers High-Pass + SuperSmoother normalized Sine Wave (-100..+100)."""
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if n < 3:
        return pd.Series(out, index=close.index, dtype="float64")

    pi = math.pi
    p = max(2, int(period))
    ang_hp = (2.0 * pi) / float(p)
    cos_a = math.cos(ang_hp)
    alpha1 = (1.0 - math.sin(ang_hp)) / cos_a if abs(cos_a) > 1e-9 else 0.0

    hp = np.zeros(n, dtype="float64")
    for i in range(1, n):
        if np.isnan(arr[i]) or np.isnan(arr[i - 1]):
            hp[i] = hp[i - 1]
        else:
            hp[i] = 0.5 * (1.0 + alpha1) * (arr[i] - arr[i - 1]) + alpha1 * hp[i - 1]

    ang_ss = math.sqrt(2.0) * pi / float(p)
    a1 = math.exp(-ang_ss)
    b1 = 2.0 * a1 * math.cos(ang_ss)
    c2 = b1
    c3 = -(a1 * a1)
    c1 = 1.0 - c2 - c3

    filt = np.zeros(n, dtype="float64")
    for i in range(n):
        p_prev = hp[i - 1] if i >= 1 else 0.0
        f1 = filt[i - 1] if i >= 1 else 0.0
        f2 = filt[i - 2] if i >= 2 else 0.0
        filt[i] = c1 * (hp[i] + p_prev) * 0.5 + c2 * f1 + c3 * f2

        wave = (filt[i] + f1 + f2) / 3.0
        pwr = (filt[i] * filt[i] + f1 * f1 + f2 * f2) / 3.0
        out[i] = 100.0 * (wave / math.sqrt(pwr)) if pwr > 0.0 else 0.0

    return pd.Series(out, index=close.index, dtype="float64")


def calculate(ctx: ScriptContext) -> None:
    period = max(2, int(ctx.inputs.get("period", 5)))
    show_htf1 = bool(ctx.inputs.get("show_htf1", True))
    show_htf2 = bool(ctx.inputs.get("show_htf2", False))
    htf1, htf2 = _resolve_tfs(ctx.timeframe)

    sw = compute_sinewave(ctx.close, period)
    rising = (sw >= sw.shift(1)).fillna(True)
    sw_colors = pd.Series(
        np.where(rising, "#26a69a", "#ef5350"),
        index=ctx.df.index,
    )

    ctx.hline(80.0, "Overbought (+80)", color="rgba(239,83,80,0.45)", linestyle="dashed")
    ctx.hline(0.0, "Zero", color="rgba(149,152,161,0.45)", linestyle="dashed")
    ctx.hline(-80.0, "Oversold (-80)", color="rgba(38,166,154,0.45)", linestyle="dashed")

    ctx.plot(sw, f"Sine Wave ({period})", color="#26a69a", linewidth=2, colors=sw_colors)

    if show_htf1:
        sw_h1 = ctx.security(htf1, lambda d: compute_sinewave(d["close"], period))
        ctx.plot(sw_h1, f"Sine Wave HTF1 ({htf1})", color="rgba(41,98,255,0.7)", linewidth=1.5)

    if show_htf2:
        sw_h2 = ctx.security(htf2, lambda d: compute_sinewave(d["close"], period))
        ctx.plot(sw_h2, f"Sine Wave HTF2 ({htf2})", color="rgba(156,39,176,0.65)", linewidth=1.5)

    if len(ctx.df) > 0:
        last_v = float(sw.iloc[-1]) if pd.notna(sw.iloc[-1]) else 0.0
        zone = "SURACHAT" if last_v >= 80 else "SURVENTE" if last_v <= -80 else ("HAUSSIER" if bool(rising.iloc[-1]) else "BAISSIER")
        ctx.status_tag(True, f"SINE WAVE: {last_v:+.0f} ({zone})", "#26a69a" if last_v < -80 or bool(rising.iloc[-1]) else "#ef5350")
