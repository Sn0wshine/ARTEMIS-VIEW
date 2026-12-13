"""
Apollon - Smart Trend Follow - Low Accuracy v0.75 (Snowshine)
Faithful, zero-lookahead Python port of the Pine Script v5 strategy (without the old ticker/passcode lock).
Combines:
  - Adaptive WaveTrend (wt1 + ER-adaptive KAMA-style wt2 + HTF_WT1)
  - Chande Momentum VIDYA vs HTF_VIDYA trend filter
  - Optional Lower-BB Scalp entries (add_scalps)
All core parameters are exposed in INPUTS for Labo Grid-Search optimization.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "apollon_smart_trend"
NAME = "Apollon Smart Trend Follow v0.75"
DESCRIPTION = "Trend-follow multi-timeframe (WaveTrend adaptatif ER + VIDYA vs HTF VIDYA + option Scalps BB)."
PROFILE = "swing"

INPUTS = [
    Input("n1", "WaveTrend Channel Len (n1)", "int", 11, min=3, max=40, group="WaveTrend"),
    Input("n2", "WaveTrend Avg Len (n2)", "int", 27, min=5, max=60, group="WaveTrend"),
    Input("ma_len", "WT2 Adaptive ER Len", "int", 10, min=3, max=40, group="WaveTrend"),
    Input("pow_input", "WT2 Adaptive Power", "float", 3.0, min=1.0, max=6.0, step=0.5, group="WaveTrend"),
    Input("ob_level1", "WT Overbought Exit", "float", 60.0, min=20.0, max=90.0, step=5.0, group="WaveTrend"),
    Input("vidya_len", "VIDYA CMO Length", "int", 21, min=5, max=60, group="VIDYA"),
    Input("vidya_alpha", "VIDYA Alpha", "float", 10.0, min=1.0, max=25.0, step=1.0, group="VIDYA"),
    Input("add_scalps", "Add BB Scalps (High Risk)", "bool", False, group="Scalp"),
]


def _resolve_apollon_htf(base_tf: str) -> str:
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


def _compute_wt1(close: pd.Series, n1: int, n2: int) -> pd.Series:
    esa = ta.ema(close, n1)
    d = ta.ema((close - esa).abs(), n1)
    ci = (close - esa) / (0.015 * d.replace(0.0, np.nan))
    return ta.ema(ci, n2)


def _compute_wt2(wt1: pd.Series, ma_len: int, pow_input: float) -> pd.Series:
    """Efficiency-ratio adaptive EMA of wt1 (exact port of Pine WT2())."""
    chg_n = (wt1 - wt1.shift(ma_len)).abs()
    sum_chg = wt1.diff().abs().rolling(window=ma_len, min_periods=ma_len).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0)
    per = np.power(er.to_numpy(dtype="float64"), pow_input)
    w_arr = wt1.to_numpy(dtype="float64")
    n = len(w_arr)
    out = np.full(n, np.nan, dtype="float64")
    prev = np.nan
    for i in range(n):
        wi = w_arr[i]
        if np.isnan(wi):
            continue
        p = per[i]
        if np.isnan(p):
            p = 0.0
        base = wi if np.isnan(prev) else prev
        val = p * wi + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=wt1.index, dtype="float64")


def _compute_vidya(open_s: pd.Series, length: int, alpha_param: float) -> pd.Series:
    """Chande Momentum VIDYA on open (exact port of Pine VIDYA())."""
    alpha = float(alpha_param) / float(length + 2)
    momm = open_s.diff()
    m1 = momm.clip(lower=0.0).fillna(0.0)
    m2 = (-momm).clip(lower=0.0).fillna(0.0)
    sm1 = m1.rolling(window=length, min_periods=length).sum()
    sm2 = m2.rolling(window=length, min_periods=length).sum()
    denom = (sm1 + sm2).replace(0.0, np.nan)
    cmo = (100.0 * (sm1 - sm2) / denom).fillna(0.0)
    k = (cmo.abs() / 100.0).to_numpy(dtype="float64")
    src = open_s.to_numpy(dtype="float64")
    n = len(src)
    out = np.zeros(n, dtype="float64")
    prev = float(src[0]) if n > 0 and not np.isnan(src[0]) else 0.0
    for i in range(n):
        s = src[i]
        if np.isnan(s):
            out[i] = prev
            continue
        ak = alpha * k[i]
        val = ak * s + (1.0 - ak) * prev
        out[i] = val
        prev = val
    return pd.Series(out, index=open_s.index, dtype="float64")


def _compute_lower_bb(df: pd.DataFrame) -> pd.Series:
    hl2 = (df["high"] + df["low"]) * 0.5
    dev = 2.25 * ta.stdev(hl2, 15)
    return ta.sma(df["close"], 20) - dev


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    n1 = int(ctx.inputs.get("n1", 11))
    n2 = int(ctx.inputs.get("n2", 27))
    ma_len = int(ctx.inputs.get("ma_len", 10))
    pow_input = float(ctx.inputs.get("pow_input", 3.0))
    ob_level1 = float(ctx.inputs.get("ob_level1", 60.0))
    vidya_len = int(ctx.inputs.get("vidya_len", 21))
    vidya_alpha = float(ctx.inputs.get("vidya_alpha", 10.0))
    add_scalps = bool(ctx.inputs.get("add_scalps", False))

    htf1 = _resolve_apollon_htf(ctx.timeframe)

    # Current TF WaveTrend & VIDYA
    wt1 = _compute_wt1(ctx.close, n1, n2)
    wt2 = _compute_wt2(wt1, ma_len, pow_input)
    vidya = _compute_vidya(ctx.open, vidya_len, vidya_alpha)
    lower_bb = _compute_lower_bb(ctx.df)

    # Grouped HTF1 security call (zero lookahead)
    def _htf_bundle(d: pd.DataFrame):
        return (
            _compute_wt1(d["close"], n1, n2),
            _compute_vidya(d["open"], vidya_len, vidya_alpha),
            _compute_lower_bb(d),
        )

    htf_wt1, htf_vidya, htf_lower = ctx.security(htf1, _htf_bundle)

    wt_cross_up = ta.crossover(wt1, wt2)
    wt_cross_dn = ta.crossunder(wt1, wt2)

    buy_final = (wt_cross_up & (vidya > htf_vidya)).fillna(False)
    exit_final = (
        wt_cross_dn
        | (ta.crossunder(wt1, htf_wt1) & (wt1 > ob_level1))
        | ((vidya < htf_vidya) & (ctx.high >= vidya))
    ).fillna(False)

    if add_scalps:
        buy_scalp = (
            (ctx.low.shift(1) < lower_bb)
            & (ctx.close > lower_bb)
            & wt_cross_up
            & (lower_bb > htf_lower)
        ).fillna(False)
        long_entry = buy_final | buy_scalp
        long_exit = exit_final | (ctx.high >= vidya).fillna(False)
    else:
        long_entry = buy_final
        long_exit = exit_final

    empty = pd.Series(False, index=ctx.df.index, dtype=bool)
    return {
        "long_entry": long_entry.astype(bool),
        "short_entry": empty,
        "long_exit": long_exit.astype(bool),
        "short_exit": empty,
    }
