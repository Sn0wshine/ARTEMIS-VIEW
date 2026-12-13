"""
KAMA Trend Detection v0.11 (Snowshine)
Faithful, zero-lookahead Python port of the Pine Script v4 strategy.
Uses a self-freezing Efficiency Ratio KAMA on HTF1:
  per = er ** (coef / er)
When the market chops (low ER), the exponent explodes and the KAMA freezes flat,
filtering out range noise before crossing on genuine directional trends.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.script_sdk import Input, ScriptContext

ID = "kama_trend_detection"
NAME = "KAMA Trend Detection v0.11 (HTF1)"
DESCRIPTION = "Détection de tendance HTF1 via double KAMA auto-figeant en range (er^(0.95/er) vs er^(1.2/er))."
PROFILE = "investisseur"

INPUTS = [
    Input("kama1_len", "KAMA Fast Length", "int", 25, min=5, max=120, group="KAMA HTF1"),
    Input("kama2_len", "KAMA Slow Length", "int", 45, min=10, max=200, group="KAMA HTF1"),
    Input("k1_coef", "Fast ER Coef", "float", 0.95, min=0.2, max=3.0, step=0.05, group="KAMA HTF1"),
    Input("k2_coef", "Slow ER Coef", "float", 1.2, min=0.3, max=4.0, step=0.05, group="KAMA HTF1"),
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


def _compute_freezing_kama(src: pd.Series, length: int, coef: float) -> pd.Series:
    """Self-freezing KAMA: per = er ** (coef / er), flat in range, fast in trend."""
    chg_n = (src - src.shift(length)).abs()
    sum_chg = src.diff().abs().rolling(window=length, min_periods=length).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0).to_numpy(dtype="float64")
    arr = src.to_numpy(dtype="float64")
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
            exp_val = min(200.0, coef / e)
            p = float(e ** exp_val)
        base = v if np.isnan(prev) else prev
        val = p * v + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=src.index, dtype="float64")


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    k1_len = int(ctx.inputs.get("kama1_len", 25))
    k2_len = int(ctx.inputs.get("kama2_len", 45))
    k1_coef = float(ctx.inputs.get("k1_coef", 0.95))
    k2_coef = float(ctx.inputs.get("k2_coef", 1.2))

    htf1 = _resolve_htf1(ctx.timeframe)

    def _htf_kamas(d: pd.DataFrame):
        c = d["close"]
        return (
            _compute_freezing_kama(c, k1_len, k1_coef),
            _compute_freezing_kama(c, k2_len, k2_coef),
        )

    htf_k1, htf_k2 = ctx.security(htf1, _htf_kamas)
    green_cloud = (htf_k1 > htf_k2).fillna(False)
    red_cloud = (htf_k1 < htf_k2).fillna(False)

    return {
        "long_entry": green_cloud.astype(bool),
        "short_entry": red_cloud.astype(bool),
        "long_exit": red_cloud.astype(bool),
        "short_exit": green_cloud.astype(bool),
    }
