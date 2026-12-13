"""
Hades v1.0 (HighRisk) (Snowshine)
Faithful Python port of the Pine Script v4 strategy (aggressive sibling of Ploutos v1.0):
  - Prometheus (WMA3-smoothed MFI) vs Epimetheus (RSI 18) & SMA(Prometheus, 15)
  - Poseidon (Fisher Transform len=18) for overbought exit/short confirmation
  - Apollon Volume VWMA filter (298 vs 311)
  - Relaxed Buy1/Sell1 triggers (faster than Ploutos, no 2-bar slope lag)
All core parameters are exposed in INPUTS for Labo Grid-Search optimization.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "hades_v1"
NAME = "Hades v1.0 (HighRisk)"
DESCRIPTION = "Variante agressive de Ploutos : MFI lissé (Prometheus) + RSI(18) + Fisher (Poseidon) + filtre Volume VWMA (298/311)."
PROFILE = "swing"

INPUTS = [
    Input("mfi_len", "MFI Length (Persephone)", "int", 16, min=5, max=50, group="Oscillators"),
    Input("rsi_len", "RSI Length (Epimetheus)", "int", 18, min=5, max=50, group="Oscillators"),
    Input("ema_mfi_len", "SMA MFI Length", "int", 15, min=3, max=40, group="Oscillators"),
    Input("lower", "Oversold (Tartaros)", "float", 32.0, min=10.0, max=48.0, step=2.0, group="Oscillators"),
    Input("upper", "Overbought (Ouranos)", "float", 65.0, min=52.0, max=90.0, step=2.0, group="Oscillators"),
    Input("fisher_len", "Fisher Len (Poseidon)", "int", 18, min=5, max=50, group="Fisher"),
    Input("fisher_thresh", "Fisher Threshold", "float", 1.0, min=0.2, max=3.0, step=0.2, group="Fisher"),
    Input("vwma_fast", "Volume VWMA Fast", "int", 298, min=20, max=400, group="Volume Filter"),
    Input("vwma_slow", "Volume VWMA Slow", "int", 311, min=25, max=450, group="Volume Filter"),
]


def _wma(series: pd.Series, length: int) -> pd.Series:
    arr = series.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if length <= 1 or n < length:
        return pd.Series(arr.copy(), index=series.index, dtype="float64")
    w = np.arange(1, length + 1, dtype="float64")
    w = w / np.sum(w)
    windows = np.lib.stride_tricks.sliding_window_view(arr, window_shape=length)
    out[length - 1 :] = windows @ w
    return pd.Series(out, index=series.index, dtype="float64")


def _vwma(src: pd.Series, vol: pd.Series, length: int) -> pd.Series:
    num = ta.sma(src * vol, length)
    den = ta.sma(vol, length).replace(0.0, np.nan)
    return num / den


def _fisher_transform(hl2: pd.Series, length: int) -> pd.Series:
    hi = ta.highest(hl2, length).to_numpy(dtype="float64")
    lo = ta.lowest(hl2, length).to_numpy(dtype="float64")
    src = hl2.to_numpy(dtype="float64")
    n = len(src)
    fish = np.zeros(n, dtype="float64")
    val_prev = 0.0
    fish_prev = 0.0
    for i in range(n):
        if np.isnan(hi[i]) or np.isnan(lo[i]) or np.isnan(src[i]):
            fish[i] = 0.0
            continue
        rng = max(hi[i] - lo[i], 0.001)
        raw = 0.66 * ((src[i] - lo[i]) / rng - 0.5) + 0.67 * val_prev
        if raw > 0.99:
            raw = 0.999
        elif raw < -0.99:
            raw = -0.999
        f = 0.5 * np.log((1.0 + raw) / max(1.0 - raw, 0.001)) + 0.5 * fish_prev
        fish[i] = f
        val_prev = raw
        fish_prev = f
    return pd.Series(fish, index=hl2.index, dtype="float64")


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    mfi_len = int(ctx.inputs.get("mfi_len", 16))
    rsi_len = int(ctx.inputs.get("rsi_len", 18))
    ema_mfi_len = int(ctx.inputs.get("ema_mfi_len", 15))
    lower = float(ctx.inputs.get("lower", 32.0))
    upper = float(ctx.inputs.get("upper", 65.0))
    fisher_len = int(ctx.inputs.get("fisher_len", 18))
    fisher_thresh = float(ctx.inputs.get("fisher_thresh", 1.0))
    vwma_fast = int(ctx.inputs.get("vwma_fast", 298))
    vwma_slow = int(ctx.inputs.get("vwma_slow", 311))

    c = ctx.close
    v = ctx.volume
    hl2 = (ctx.high + ctx.low) * 0.5

    # Epimetheus (RSI)
    epimetheus = ta.rsi(c, rsi_len)

    # Prometheus (WMA3-smoothed MFI)
    chg = c.diff()
    pos_flow = pd.Series(np.where(chg > 0.0, v * c, 0.0), index=ctx.df.index, dtype="float64")
    neg_flow = pd.Series(np.where(chg < 0.0, v * c, 0.0), index=ctx.df.index, dtype="float64")
    upper_pro = pos_flow.rolling(window=mfi_len, min_periods=mfi_len).sum()
    lower_pro = neg_flow.rolling(window=mfi_len, min_periods=mfi_len).sum()
    pre_mfi = pd.Series(
        np.where(lower_pro == 0.0, 100.0, 100.0 - (100.0 / (1.0 + upper_pro / lower_pro.replace(0.0, np.nan)))),
        index=ctx.df.index,
        dtype="float64",
    )
    prometheus = _wma(pre_mfi, 3)
    ema_prometheus = ta.sma(prometheus, ema_mfi_len)

    # Poseidon (Fisher Transform)
    poseidon1 = _fisher_transform(hl2, fisher_len)
    sell_pecheur = poseidon1 > fisher_thresh

    # Apollon (Volume VWMA Filter)
    vwma1 = _vwma(v, v, vwma_fast)
    vwma2 = _vwma(v, v, vwma_slow)

    # Triggers (exact Pine precedence)
    buy1 = (prometheus >= ema_prometheus) | ((prometheus <= epimetheus) & (prometheus <= lower))
    sell1 = ((prometheus <= ema_prometheus) & (prometheus >= epimetheus)) | (
        (prometheus >= epimetheus) & (prometheus >= upper)
    )

    buy_final = (ta.crossover(prometheus, lower) & buy1).fillna(False)
    sell_final = (ta.crossunder(prometheus, upper) & sell1).fillna(False)

    long_entry = (buy_final & (vwma1 > vwma2)).fillna(False)
    short_entry = (sell_final & sell_pecheur).fillna(False)

    return {
        "long_entry": long_entry.astype(bool),
        "short_entry": short_entry.astype(bool),
        "long_exit": short_entry.astype(bool),
        "short_exit": long_entry.astype(bool),
    }
