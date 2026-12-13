"""
Artemis - Smart Trend Follow - High Accuracy v0.40 (Snowshine)
Faithful, zero-lookahead Python port of the Pine Script v4 strategy:
  "Wait For Cross and retracement in the cloud to buy/Sell"
Combines:
  - Dual ER-Adaptive KAMA Cloud (Fast 50 / Slow 100, power=3 on hl2)
  - Retracement entry inside the Green Cloud (low <= KAMA1)
  - Exit on Red Cloud + retest of KAMA1 (high >= KAMA1)
  - Optional Multi-TF Adaptive ER-Variance Band Take-Profit (HTF2 upper2)
All core parameters are exposed in INPUTS for Labo Grid-Search optimization.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "artemis_kama_cloud"
NAME = "Artemis KAMA Cloud v0.40 (High Accuracy)"
DESCRIPTION = "Trend-follow sur nuage KAMA adaptatif (50/100) : entrée sur retracement dans le nuage vert, sortie sur retest du nuage rouge + option TP bande HTF2."
PROFILE = "swing"

INPUTS = [
    Input("kama1_len", "KAMA Fast Length", "int", 50, min=10, max=150, group="KAMA Cloud"),
    Input("kama2_len", "KAMA Slow Length", "int", 100, min=20, max=300, group="KAMA Cloud"),
    Input("pow_input", "KAMA ER Power", "float", 3.0, min=1.0, max=6.0, step=0.5, group="KAMA Cloud"),
    Input("bands_len", "Bands ER Length", "int", 15, min=5, max=60, group="Bands TP"),
    Input("bands_mult", "Bands Mult 1", "float", 1.5, min=0.5, max=4.0, step=0.25, group="Bands TP"),
    Input("bands_mult2", "Bands Mult 2", "float", 2.0, min=1.0, max=5.0, step=0.25, group="Bands TP"),
    Input("bands_power", "Bands ER Power", "float", 5.0, min=1.0, max=8.0, step=0.5, group="Bands TP"),
    Input("use_tp", "Use HTF2 Band TP Exit", "bool", False, group="Bands TP"),
]


def _resolve_htf2(base_tf: str) -> str:
    tf = str(base_tf).strip()
    mapping = {
        "1m": "15m",
        "3m": "1h",
        "5m": "1h",
        "15m": "4h",
        "30m": "4h",
        "1h": "1d",
        "4h": "1w",
        "1d": "1M",
        "1w": "1M",
        "1M": "1M",
    }
    return mapping.get(tf, "1w")


def _compute_kama(src: pd.Series, length: int, power: float) -> pd.Series:
    """Exact port of Pine Kama1_Fast / Kama2_Slow (ER^power adaptive EMA)."""
    chg_n = (src - src.shift(length)).abs()
    sum_chg = src.diff().abs().rolling(window=length, min_periods=length).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0)
    per = np.power(er.to_numpy(dtype="float64"), power)
    arr = src.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    prev = np.nan
    for i in range(n):
        v = arr[i]
        if np.isnan(v):
            continue
        p = per[i]
        if np.isnan(p):
            p = 0.0
        base = v if np.isnan(prev) else prev
        val = p * v + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=src.index, dtype="float64")


def _adaptive_ma_with_er(x: pd.Series, er_pow: np.ndarray) -> pd.Series:
    arr = x.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    prev = np.nan
    for i in range(n):
        v = arr[i]
        if np.isnan(v):
            continue
        p = er_pow[i]
        if np.isnan(p):
            p = 0.0
        base = v if np.isnan(prev) else prev
        val = p * v + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=x.index, dtype="float64")


def _compute_er_bands(
    close: pd.Series, length: int, mult: float, mult2: float, power: float
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    chg_n = (close - close.shift(length)).abs()
    sum_chg = close.diff().abs().rolling(window=length, min_periods=length).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0)
    er_pow = np.power(er.to_numpy(dtype="float64"), power)

    basis = _adaptive_ma_with_er(close, er_pow)
    ma_sq = _adaptive_ma_with_er(close * close, er_pow)
    var = (ma_sq - basis * basis).clip(lower=0.0)
    dev = np.sqrt(var)

    upper = basis + dev * mult
    lower = basis - dev * mult
    basis_sma3 = ta.sma(basis, 3)
    upper2 = basis_sma3 + (dev * 1.1) * mult2
    lower2 = basis_sma3 - (dev * 1.1) * mult2
    return upper, lower, upper2, lower2


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    kama1_len = int(ctx.inputs.get("kama1_len", 50))
    kama2_len = int(ctx.inputs.get("kama2_len", 100))
    pow_input = float(ctx.inputs.get("pow_input", 3.0))
    bands_len = int(ctx.inputs.get("bands_len", 15))
    bands_mult = float(ctx.inputs.get("bands_mult", 1.5))
    bands_mult2 = float(ctx.inputs.get("bands_mult2", 2.0))
    bands_power = float(ctx.inputs.get("bands_power", 5.0))
    use_tp = bool(ctx.inputs.get("use_tp", False))

    src = (ctx.high + ctx.low) * 0.5
    kama1 = _compute_kama(src, kama1_len, pow_input)
    kama2 = _compute_kama(src, kama2_len, pow_input)

    green_cloud = kama1 > kama2
    red_cloud = kama1 < kama2

    long_entry = (green_cloud & (ctx.low <= kama1)).fillna(False)
    long_exit = (red_cloud & (ctx.high >= kama1)).fillna(False)

    # Symmetric short signals (active only when allow_short=True in Labo)
    short_entry = (red_cloud & (ctx.high >= kama1)).fillna(False)
    short_exit = (green_cloud & (ctx.low <= kama1)).fillna(False)

    if use_tp:
        htf2 = _resolve_htf2(ctx.timeframe)
        _u1, _l1, upper2, _l2 = _compute_er_bands(ctx.close, bands_len, bands_mult, bands_mult2, bands_power)
        htf_upper = ctx.security(
            htf2,
            lambda d: _compute_er_bands(d["close"], bands_len, bands_mult, bands_mult2, bands_power)[2],
        )
        tp3_long = ta.crossover(ctx.high, htf_upper) & (htf_upper > upper2)
        long_exit = (long_exit | tp3_long).fillna(False)

    return {
        "long_entry": long_entry.astype(bool),
        "short_entry": short_entry.astype(bool),
        "long_exit": long_exit.astype(bool),
        "short_exit": short_exit.astype(bool),
    }
