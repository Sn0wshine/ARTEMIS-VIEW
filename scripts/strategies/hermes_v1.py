"""
Hermes v1.0.0 (Snowshine)
Faithful Python port of the Pine Script v5 strategy:
  - Smoothed MFI (len=33, WMA3, SMA43) + RSI(29)
  - Long-horizon Fisher Transform (len=60, threshold=0.99)
  - Price VWMA trend filter: vwma(close, 350) > vwma(close, 190)
All core parameters are exposed in INPUTS for Labo Grid-Search optimization.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "hermes_v1"
NAME = "Hermes v1.0.0"
DESCRIPTION = "Stratégie cycle lissée (MFI 33 / RSI 29 / Fisher 60) avec filtre VWMA prix (350 vs 190)."
PROFILE = "swing"

INPUTS = [
    Input("mfi_len", "MFI Length", "int", 33, min=5, max=80, group="Oscillators"),
    Input("rsi_len", "RSI Length", "int", 29, min=5, max=80, group="Oscillators"),
    Input("ema_mfi_len", "SMA MFI Length", "int", 43, min=5, max=100, group="Oscillators"),
    Input("lower", "Oversold Level", "float", 37.0, min=10.0, max=48.0, step=2.0, group="Oscillators"),
    Input("upper", "Overbought Level", "float", 63.0, min=52.0, max=90.0, step=2.0, group="Oscillators"),
    Input("fisher_len", "Fisher Length", "int", 60, min=10, max=120, group="Fisher"),
    Input("fisher_thresh", "Fisher Threshold", "float", 0.99, min=0.2, max=3.0, step=0.1, group="Fisher"),
    Input("vwma1_len", "Price VWMA 1", "int", 350, min=50, max=500, group="VWMA Filter"),
    Input("vwma2_len", "Price VWMA 2", "int", 190, min=20, max=400, group="VWMA Filter"),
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
    mfi_len = int(ctx.inputs.get("mfi_len", 33))
    rsi_len = int(ctx.inputs.get("rsi_len", 29))
    ema_mfi_len = int(ctx.inputs.get("ema_mfi_len", 43))
    lower = float(ctx.inputs.get("lower", 37.0))
    upper = float(ctx.inputs.get("upper", 63.0))
    fisher_len = int(ctx.inputs.get("fisher_len", 60))
    fisher_thresh = float(ctx.inputs.get("fisher_thresh", 0.99))
    vwma1_len = int(ctx.inputs.get("vwma1_len", 350))
    vwma2_len = int(ctx.inputs.get("vwma2_len", 190))

    c = ctx.close
    v = ctx.volume
    hl2 = (ctx.high + ctx.low) * 0.5

    rsi_s = ta.rsi(c, rsi_len)

    chg = c.diff()
    pos_flow = pd.Series(np.where(chg > 0.0, v * c, 0.0), index=ctx.df.index, dtype="float64")
    neg_flow = pd.Series(np.where(chg < 0.0, v * c, 0.0), index=ctx.df.index, dtype="float64")
    upper_s = pos_flow.rolling(window=mfi_len, min_periods=mfi_len).sum()
    lower_s = neg_flow.rolling(window=mfi_len, min_periods=mfi_len).sum()
    pre_mfi = pd.Series(
        np.where(lower_s == 0.0, 100.0, 100.0 - (100.0 / (1.0 + upper_s / lower_s.replace(0.0, np.nan)))),
        index=ctx.df.index,
        dtype="float64",
    )
    mfi = _wma(pre_mfi, 3)
    ema_mfi = ta.sma(mfi, ema_mfi_len)

    fish1 = _fisher_transform(hl2, fisher_len)
    sell_pecheur = fish1 > fisher_thresh

    vwma1 = _vwma(c, v, vwma1_len)
    vwma2 = _vwma(c, v, vwma2_len)

    buy_hades = (mfi >= ema_mfi) & (mfi > mfi.shift(2))
    sell_hades = (mfi <= ema_mfi) & (mfi >= rsi_s) & (mfi < mfi.shift(2))

    long_entry = (ta.crossover(mfi, lower) & buy_hades & (vwma1 > vwma2)).fillna(False)
    short_entry = (ta.crossunder(mfi, upper) & sell_hades & sell_pecheur).fillna(False)

    return {
        "long_entry": long_entry.astype(bool),
        "short_entry": short_entry.astype(bool),
        "long_exit": short_entry.astype(bool),
        "short_exit": long_entry.astype(bool),
    }
