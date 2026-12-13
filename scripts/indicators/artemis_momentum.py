"""
Artemis - Momentum Lite 2027 (Exact Python port of `Code Artemis momentum optimised.txt`).
Multi-timeframe oscillator with zero-lookahead `ctx.security()`, trail lines, squeeze fill,
OS/OB background highlights, and BULL / BEAR / TP / EXIT / DIV signals.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "artemis_momentum"
NAME = "Artemis Momentum Lite 2027"
DESCRIPTION = "Portage fidèle de l'indicateur Pine Script v5 Artemis Momentum (MTF anti-repainting, MAMA, Trail Lines, Squeeze, TP/EXIT/DIV/BULL/BEAR)."
OVERLAY = False

INPUTS = [
    Input("FunctionFilter", "Function (0=CRSI, 1=VAM, 2=Sinewave)", "int", 1, min=0, max=2, group="Core"),
    Input("len", "Sensitivity (len)", "int", 10, min=2, max=100, group="Core"),
    Input("Color_HTF", "Show COLORS HTF sinewave ?", "bool", False, group="Display"),
    Input("ShowOS_OB", "Highlight Oversold/Overbought ?", "bool", True, group="Display"),
    Input("Show_advanced_MODE", "Advanced mode ?", "bool", True, group="Display"),
    Input("Show_Debug_Colors", "Show Debug Colors (TP 1-9) ?", "bool", False, group="Display"),
    Input(
        "optVol",
        "Volatility",
        "select",
        "STD | Standard Deviation",
        options=["STD | Standard Deviation", "ATR | Average True Range"],
        group="Volatility Settings",
    ),
    Input("lenVol", "Volatility Length", "int", 15, min=1, max=100, group="Volatility Settings"),
    Input("lengthSAR", "Trail Line Sensibility", "int", 40, min=2, max=200, group="Trail Lines"),
    Input(
        "method",
        "Method Trail Lines",
        "select",
        "2.Balanced",
        options=["1.Aggresive", "2.Balanced", "3.conservative"],
        group="Trail Lines",
    ),
]

PI = 3.14159265358979
DOMCYCLE = 20
LOWER_BAND = 4
SINE_ANGLE = (360.0 * PI / 180.0) / 5.0
SINE_ALPHA1 = (1.0 - math.sin(SINE_ANGLE)) / math.cos(SINE_ANGLE)
FILT_ANGLE = math.sqrt(2.0) * PI / LOWER_BAND
FILT_A1 = math.exp(-FILT_ANGLE)
FILT_C2 = 2.0 * FILT_A1 * math.cos(FILT_ANGLE)
FILT_C3 = -FILT_A1 * FILT_A1
FILT_C1 = 1.0 - FILT_C2 - FILT_C3


def resolve_artemis_timeframes(pine_tf: str) -> tuple[str, str, str]:
    """Exact port of LTF1, HTF1, HTF2 logic from Artemis Pine Script."""
    if pine_tf in ("1", "2", "3", "5"):
        ltf1 = "1"
    elif pine_tf in ("10", "15"):
        ltf1 = "3"
    elif pine_tf == "30":
        ltf1 = "5"
    elif pine_tf == "45":
        ltf1 = "10"
    elif pine_tf in ("60", "120"):
        ltf1 = "15"
    elif pine_tf == "180":
        ltf1 = "30"
    elif pine_tf in ("240", "360"):
        ltf1 = "60"
    elif pine_tf == "480":
        ltf1 = "120"
    elif pine_tf in ("720", "D", "2D", "3D"):
        ltf1 = "240"
    else:
        ltf1 = "D"

    # HTF1 & HTF2
    if pine_tf.isdigit():
        mult = int(pine_tf)
        if mult >= 480:
            htf1, htf2 = "2D", "2W"
        elif mult >= 240:
            htf1, htf2 = "D", "W"
        elif mult >= 120:
            htf1, htf2 = "480", "2W"
        elif mult >= 60:
            htf1, htf2 = "240", "W"
        elif mult >= 30:
            htf1, htf2 = "120", "2D"
        elif mult >= 15:
            htf1, htf2 = "60", "240"
        elif mult >= 5:
            htf1, htf2 = "30", "480"
        elif mult == 3:
            htf1, htf2 = "15", "240"
        elif mult == 2:
            htf1, htf2 = "10", "120"
        else:
            htf1, htf2 = "5", "60"
    elif pine_tf in ("D", "2D", "3D"):
        htf1, htf2 = "W", "M"
    elif pine_tf in ("W", "2W"):
        htf1, htf2 = "M", "3M"
    elif pine_tf in ("M", "3M", "6M"):
        htf1, htf2 = "3M", "12M"
    else:
        htf1, htf2 = "6M", "12M"

    return ltf1, htf1, htf2


def function_crsi(src: pd.Series, length: int) -> pd.Series:
    chg = ta.change(src, 1)
    pos = chg.clip(lower=0.0)
    neg = (-chg).clip(lower=0.0)

    up = ta.rma(pos, length)
    down = ta.rma(neg, length)
    rsi = np.where(down == 0.0, 100.0, np.where(up == 0.0, 0.0, 20.0 - 900.0 / (1.0 + up / down)))
    rsi_s = pd.Series(rsi, index=src.index, dtype="float64")
    rsi_s[up.isna() | down.isna()] = np.nan

    up1 = ta.rma(pos, 4)
    down1 = ta.rma(neg, 4)
    rsi1 = np.where(down1 == 0.0, 100.0, np.where(up1 == 0.0, 0.0, 20.0 - 900.0 / (1.0 + up1 / down1)))
    rsi1_s = pd.Series(rsi1, index=src.index, dtype="float64")
    rsi1_s[up1.isna() | down1.isna()] = np.nan

    return ta.linreg(ta.ema(rsi1_s - rsi_s, 14), 3, 0)


def final_mom_vam(df: pd.DataFrame, length: int, opt_vol: str, len_vol: int) -> pd.Series:
    src = df["close"]
    lr = ta.linreg(src, length, 0)
    m = lr - lr.shift(length)
    if opt_vol == "STD | Standard Deviation":
        vol = ta.stdev(lr, len_vol)
    else:
        tr_s = ta.tr(df["high"], df["low"], df["close"], handle_na=False)
        vol = ta.mom(ta.linreg(ta.sma(tr_s, length), len_vol, 0), 15)
    pre_mom = (m / vol.replace(0.0, np.nan)) * 30.0
    return pre_mom.clip(lower=-100.0, upper=100.0)


def sinewave(close: pd.Series) -> pd.Series:
    x = close.to_numpy(dtype="float64")
    n = len(x)
    hp = np.zeros(n, dtype="float64")
    filt = np.zeros(n, dtype="float64")
    out = np.full(n, np.nan, dtype="float64")

    for i in range(n):
        x_prev = x[i - 1] if i > 0 and not np.isnan(x[i - 1]) else x[i]
        hp_prev = hp[i - 1] if i > 0 else 0.0
        hp[i] = 0.5 * (1.0 + SINE_ALPHA1) * (x[i] - x_prev) + SINE_ALPHA1 * hp_prev

        f1 = filt[i - 1] if i > 0 else 0.0
        f2 = filt[i - 2] if i > 1 else 0.0
        filt[i] = FILT_C1 * (hp[i] + hp_prev) * 0.5 + FILT_C2 * f1 + FILT_C3 * f2

        wave = (filt[i] + f1 + f2) / 3.0
        pwr = (filt[i] * filt[i] + f1 * f1 + f2 * f2) / 3.0
        if pwr > 0.0:
            out[i] = 100.0 * (wave / math.sqrt(pwr))
        else:
            out[i] = 0.0

    return pd.Series(out, index=close.index, dtype="float64")


def function_choice(df: pd.DataFrame, func_filter: int, length: int, opt_vol: str, len_vol: int) -> pd.Series:
    if func_filter == 0:
        return function_crsi(df["close"], length).clip(lower=-100.0, upper=100.0)
    if func_filter == 1:
        return final_mom_vam(df, length, opt_vol, len_vol)
    return sinewave(df["close"])


def mama(crsi: pd.Series) -> pd.Series:
    arr = crsi.to_numpy(dtype="float64")
    n = len(arr)
    fl = 0.25
    sl = 0.0025
    pi = 3.1415926

    sp = np.zeros(n, dtype="float64")
    dt = np.zeros(n, dtype="float64")
    q1 = np.zeros(n, dtype="float64")
    i1 = np.zeros(n, dtype="float64")
    i2 = np.zeros(n, dtype="float64")
    q2 = np.zeros(n, dtype="float64")
    re = np.zeros(n, dtype="float64")
    im = np.zeros(n, dtype="float64")
    p = np.zeros(n, dtype="float64")
    p1 = np.zeros(n, dtype="float64")
    p3 = np.zeros(n, dtype="float64")
    phase = np.zeros(n, dtype="float64")
    m_val = np.zeros(n, dtype="float64")

    def _get(a: np.ndarray, idx: int) -> float:
        if idx < 0:
            return 0.0
        v = a[idx]
        return 0.0 if np.isnan(v) else float(v)

    for idx in range(n):
        c0 = _get(arr, idx)
        c1 = _get(arr, idx - 1)
        c2 = _get(arr, idx - 2)
        c3 = _get(arr, idx - 3)
        sp[idx] = (4.0 * c0 + 3.0 * c1 + 2.0 * c2 + c3) / 10.0

        p_mult = 0.075 * _get(p, idx - 1) + 0.54
        dt[idx] = (
            0.0962 * sp[idx]
            + 0.5769 * _get(sp, idx - 2)
            - 0.5769 * _get(sp, idx - 4)
            - 0.0962 * _get(sp, idx - 6)
        ) * p_mult
        q1[idx] = (
            0.0962 * dt[idx]
            + 0.5769 * _get(dt, idx - 2)
            - 0.5769 * _get(dt, idx - 4)
            - 0.0962 * _get(dt, idx - 6)
        ) * p_mult
        i1[idx] = _get(dt, idx - 3)
        jI = (
            0.0962 * i1[idx]
            + 0.5769 * _get(i1, idx - 2)
            - 0.5769 * _get(i1, idx - 4)
            - 0.0962 * _get(i1, idx - 6)
        ) * p_mult
        jq = (
            0.0962 * q1[idx]
            + 0.5769 * _get(q1, idx - 2)
            - 0.5769 * _get(q1, idx - 4)
            - 0.0962 * _get(q1, idx - 6)
        ) * p_mult

        i2_ = i1[idx] - jq
        q2_ = q1[idx] + jI
        i2[idx] = 0.2 * i2_ + 0.8 * _get(i2, idx - 1)
        q2[idx] = 0.2 * q2_ + 0.8 * _get(q2, idx - 1)

        re_ = i2[idx] * _get(i2, idx - 1) + q2[idx] * _get(q2, idx - 1)
        im_ = i2[idx] * _get(q2, idx - 1) - q2[idx] * _get(i2, idx - 1)
        re[idx] = 0.2 * re_ + 0.8 * _get(re, idx - 1)
        im[idx] = 0.2 * im_ + 0.8 * _get(im, idx - 1)

        if im[idx] != 0.0 and re[idx] != 0.0:
            ang = math.atan(im[idx] / re[idx])
            p1[idx] = (2.0 * pi / ang) if ang != 0.0 else _get(p, idx - 1)
        else:
            p1[idx] = _get(p, idx - 1)

        p1_prev = _get(p1, idx - 1)
        p2 = min(1.5 * p1_prev, max(0.67 * p1_prev, p1[idx]))
        p3[idx] = max(6.0, min(50.0, p2))
        p[idx] = 0.2 * p3[idx] + 0.8 * _get(p3, idx - 1)

        if i1[idx] != 0.0:
            phase[idx] = (180.0 / pi) * math.atan(q1[idx] / i1[idx])
        else:
            phase[idx] = 0.0

        dphase = max(1.0, _get(phase, idx - 1) - phase[idx])
        alpha = max(sl, min(fl, fl / dphase))
        m_val[idx] = alpha * c0 + (1.0 - alpha) * _get(m_val, idx - 1)

    return pd.Series(m_val, index=crsi.index, dtype="float64")


def compute_artemis_core(ctx: ScriptContext) -> dict[str, Any]:
    """Compute all Artemis series and boolean signals (reusable by indicator & strategy)."""
    df = ctx.df
    inp = ctx.inputs
    func_filter = int(inp.get("FunctionFilter", 1))
    length = int(inp.get("len", 10))
    opt_vol = str(inp.get("optVol", "STD | Standard Deviation"))
    len_vol = int(inp.get("lenVol", 15))
    length_sar = int(inp.get("lengthSAR", 40))
    method = str(inp.get("method", "2.Balanced"))

    ltf1, htf1, htf2 = resolve_artemis_timeframes(ctx.pine_timeframe)

    # Multi-timeframe security calls (strictly zero lookahead)
    w_rsi = ctx.security("W", lambda d: ta.rsi(d["close"], 14))

    def _htf1_fn(d: pd.DataFrame):
        _stoch = ta.stoch(d["close"], d["high"], d["low"], 20)
        _crsi = function_crsi(d["close"], length)
        _sine = sinewave(d["close"])
        _st1, _ = ta.supertrend(d["high"], d["low"], d["close"], 2.0, 10)
        _bb_basis = ta.sma(d["close"], 20)
        _bb_dev = ta.stdev(d["close"], 20)
        return (_stoch, _crsi, _sine, _st1, _bb_basis, _bb_dev)

    htf_stoch, htf_crsi, htf_sinewave, supertrend_htf, basis_bb_htf, dev_bb_htf = ctx.security(htf1, _htf1_fn)
    upper_bb_htf = basis_bb_htf + dev_bb_htf * 2.5
    lower_bb_htf = basis_bb_htf - dev_bb_htf * 2.5

    htf2_sinewave = ctx.security(htf2, lambda d: sinewave(d["close"]))
    ltf_crsi = ctx.security(ltf1, lambda d: function_choice(d, func_filter, length, opt_vol, len_vol))

    # Base calculations
    close = df["close"]
    open_ = df["open"]
    high = df["high"]
    low = df["low"]

    crsi_val = function_crsi(close, length)
    vam_val = final_mom_vam(df, length, opt_vol, len_vol)
    sine_val = sinewave(close)
    if func_filter == 0:
        func_val = crsi_val.clip(lower=-100.0, upper=100.0)
    elif func_filter == 1:
        func_val = vam_val
    else:
        func_val = sine_val

    rsi14 = ta.rsi(close, 14)
    rsi14_sma5 = ta.sma(rsi14, 5)
    lr10 = ta.linreg(close, 10, 0)

    # Trail lines
    high_sar = ta.highest(func_val, 3)
    low_sar = ta.lowest(func_val, 3)
    if method == "2.Balanced":
        v_val = ta.stdev(func_val, length_sar)
    elif method == "3.conservative":
        v_val = ta.ema(high_sar - low_sar, 5)
    else:
        v_val = (ta.stdev(func_val, length_sar) + mama(func_val)) * 0.5

    sc = 2.0 / (length_sar + 2.0)
    fv_arr = func_val.to_numpy(dtype="float64")
    vv_arr = v_val.to_numpy(dtype="float64")
    n = len(fv_arr)
    up_trail = np.full(n, np.nan, dtype="float64")
    down_trail = np.full(n, np.nan, dtype="float64")

    for i in range(n):
        f = fv_arr[i]
        v = vv_arr[i]
        if np.isnan(f) or np.isnan(v):
            continue
        prev_up = up_trail[i - 1] if (i > 0 and not np.isnan(up_trail[i - 1])) else f
        prev_dn = down_trail[i - 1] if (i > 0 and not np.isnan(down_trail[i - 1])) else f
        up_trail[i] = max(prev_up, f) - sc * v
        down_trail[i] = min(prev_dn, f) + sc * v

    up_trail_s = pd.Series(up_trail, index=df.index)
    down_trail_s = pd.Series(down_trail, index=df.index)

    pre_squeeze = up_trail_s - down_trail_s
    mom_lines_squeeze = (pre_squeeze < DOMCYCLE * 2.1) & (pre_squeeze < pre_squeeze.shift(1))

    # Extreme logic
    extreme_mom_up = (vam_val >= 60.0) & (crsi_val >= 40.0) & (crsi_val < 100.0)
    extreme_mom_dwn = (vam_val <= -60.0) & (crsi_val <= -40.0) & (crsi_val > -100.0)
    htf_extreme_mom_up = (crsi_val >= 100.0) | (rsi14 >= 70.0)
    htf_extreme_mom_dwn = (crsi_val <= -100.0) | (rsi14 <= 30.0)
    both_xtrem_up = extreme_mom_up & htf_extreme_mom_up
    both_xtrem_down = extreme_mom_dwn & htf_extreme_mom_dwn

    # Divergences
    bull_div_base = (
        htf_extreme_mom_dwn
        & (func_val < -20.0)
        & (rsi14_sma5 < rsi14_sma5.shift(1))
        & (rsi14 < 30.0)
        & ((open_ - low) > (close - open_))
        & ((high.shift(1) - close.shift(1)) > (open_.shift(1) - close.shift(1)))
    )
    bear_div_base = (
        htf_extreme_mom_up
        & (func_val > 20.0)
        & (rsi14_sma5 > rsi14_sma5.shift(1))
        & (rsi14 > 70.0)
        & ((high - close) > (close - open_))
        & ((open_.shift(1) - low.shift(1)) > (open_.shift(1) - close.shift(1)))
    )
    bull_div = bull_div_base & (~bull_div_base.shift(1, fill_value=False).astype(bool)) & (~bull_div_base.shift(2, fill_value=False).astype(bool))
    bear_div = bear_div_base & (~bear_div_base.shift(1, fill_value=False).astype(bool)) & (~bear_div_base.shift(2, fill_value=False).astype(bool))

    # Exits
    exit_to_bull1 = (
        (rsi14.shift(1) <= 25.0)
        & (close > close.shift(1))
        & (htf_sinewave < -90.0)
        & ((open_.shift(1) - low.shift(1)) > (close.shift(1) - open_.shift(1)))
        & (crsi_val > crsi_val.shift(1))
        & (ta.lowest(low, 2) <= ta.lowest(low, 100))
        & (vam_val > vam_val.shift(1))
    )
    exit_to_bear1 = (
        (rsi14.shift(1) >= 75.0)
        & (close < close.shift(1))
        & (htf_sinewave > 90.0)
        & ((high.shift(1) - close.shift(1)) > (close.shift(1) - open_.shift(1)))
        & (crsi_val < crsi_val.shift(1))
        & (ta.highest(high, 2) >= ta.highest(high, 100))
        & (vam_val < vam_val.shift(1))
    )
    exit_to_bull_final = exit_to_bull1 & (~exit_to_bull1.shift(1, fill_value=False).astype(bool)) & (~exit_to_bull1.shift(2, fill_value=False).astype(bool))
    exit_to_bear_final = exit_to_bear1 & (~exit_to_bear1.shift(1, fill_value=False).astype(bool)) & (~exit_to_bear1.shift(2, fill_value=False).astype(bool))
    no_exit_pattern = ~(exit_to_bull_final | exit_to_bear_final)

    # TP Logic (1..9)
    sine_falling = sine_val < sine_val.shift(1)
    sine_rising = sine_val > sine_val.shift(1)
    func_rising = func_val > func_val.shift(1)
    func_falling = func_val < func_val.shift(1)

    tp_bull = [
        ta.crossunder(func_val, htf_crsi) & extreme_mom_dwn & sine_falling,
        (htf_sinewave < htf2_sinewave)
        & (htf2_sinewave > htf2_sinewave.shift(24))
        & (htf_sinewave < htf_sinewave.shift(7))
        & ta.crossunder(htf_sinewave, htf2_sinewave)
        & extreme_mom_dwn,
        extreme_mom_dwn & (htf_stoch < 20.0) & (htf_stoch > htf_stoch.shift(1)),
        extreme_mom_dwn & (close.shift(1) < lower_bb_htf.shift(1)) & (close > lower_bb_htf) & sine_falling,
        both_xtrem_down & sine_falling & (func_val < -140.0),
        both_xtrem_down & (rsi14 < 25.0) & (rsi14.shift(1) > 25.0),
        extreme_mom_dwn & (rsi14.shift(1) < 30.0) & (rsi14 > 30.0) & sine_falling,
        extreme_mom_dwn.shift(1).fillna(False) & func_rising & (low.shift(1) < supertrend_htf) & (close > supertrend_htf),
        func_rising & (sine_val < -80.0) & (htf_sinewave < -80.0),
    ]
    tp_bear = [
        ta.crossover(func_val, htf_crsi) & extreme_mom_up & sine_rising,
        (htf_sinewave > htf2_sinewave)
        & (htf2_sinewave < htf2_sinewave.shift(24))
        & (htf_sinewave > htf_sinewave.shift(7))
        & ta.crossover(htf_sinewave, htf2_sinewave)
        & extreme_mom_up,
        extreme_mom_up & (htf_stoch > 80.0) & (htf_stoch < htf_stoch.shift(1)),
        extreme_mom_up & (close.shift(1) > upper_bb_htf.shift(1)) & (close < upper_bb_htf) & sine_rising,
        both_xtrem_up & sine_rising & (func_val > 140.0),
        both_xtrem_up & (rsi14 > 75.0) & (rsi14.shift(1) < 75.0),
        extreme_mom_up & (rsi14.shift(1) > 70.0) & (rsi14 < 70.0) & sine_rising,
        extreme_mom_up.shift(1).fillna(False) & func_falling & (high.shift(1) > supertrend_htf) & (close < supertrend_htf),
        func_falling & (sine_val > 80.0) & (htf_sinewave > 80.0),
    ]

    all_tp_bull = tp_bull[0].copy()
    for s in tp_bull[1:]:
        all_tp_bull = all_tp_bull | s
    all_tp_bear = tp_bear[0].copy()
    for s in tp_bear[1:]:
        all_tp_bear = all_tp_bear | s

    no_tp = ~(all_tp_bull | all_tp_bear)
    tp_to_bull_final = all_tp_bull & no_exit_pattern & no_tp.shift(1, fill_value=True).astype(bool)
    tp_to_bear_final = all_tp_bear & no_exit_pattern & no_tp.shift(1, fill_value=True).astype(bool)

    # Trendy patterns lvl 2
    trendy_bull_lvl2 = (sine_val < -80.0) & (htf_sinewave < -80.0) & ta.crossover(func_val, 0.0)
    trendy_bear_lvl2 = (sine_val > 80.0) & (htf_sinewave > 80.0) & ta.crossunder(func_val, 0.0)

    # BULL / BEAR
    bull1 = (
        (close > close.shift(1))
        & (close > open_.shift(1))
        & (ta.barssince(func_val.shift(1) >= up_trail_s.shift(1)) >= 30.0)
        & (func_val >= up_trail_s)
        & (lr10 > lr10.shift(1))
        & (rsi14.shift(1) < 50.0)
        & (rsi14 > 50.0)
    )
    bear1 = (
        (close < close.shift(1))
        & (close < open_.shift(1))
        & (ta.barssince(func_val.shift(1) <= down_trail_s.shift(1)) >= 30.0)
        & (func_val <= down_trail_s)
        & (lr10 < lr10.shift(1))
        & (rsi14.shift(1) > 50.0)
        & (rsi14 < 50.0)
    )
    no_bull_bear_near = ~(bull1.shift(1, fill_value=False).astype(bool) | bear1.shift(1, fill_value=False).astype(bool))
    bull_final = bull1 & no_bull_bear_near
    bear_final = bear1 & no_bull_bear_near

    return {
        "func_val": func_val,
        "crsi_val": crsi_val,
        "vam_val": vam_val,
        "sine_val": sine_val,
        "htf_sinewave": htf_sinewave,
        "htf_crsi": htf_crsi,
        "ltf_crsi": ltf_crsi,
        "w_rsi": w_rsi,
        "upper_bb_htf": upper_bb_htf,
        "lower_bb_htf": lower_bb_htf,
        "up_trail": up_trail_s,
        "down_trail": down_trail_s,
        "mom_lines_squeeze": mom_lines_squeeze,
        "extreme_mom_up": extreme_mom_up,
        "extreme_mom_dwn": extreme_mom_dwn,
        "htf_extreme_mom_up": htf_extreme_mom_up,
        "htf_extreme_mom_dwn": htf_extreme_mom_dwn,
        "bull_div": bull_div,
        "bear_div": bear_div,
        "exit_to_bull_final": exit_to_bull_final,
        "exit_to_bear_final": exit_to_bear_final,
        "tp_bull": tp_bull,
        "tp_bear": tp_bear,
        "tp_to_bull_final": tp_to_bull_final,
        "tp_to_bear_final": tp_to_bear_final,
        "trendy_bull_lvl2": trendy_bull_lvl2,
        "trendy_bear_lvl2": trendy_bear_lvl2,
        "bull_final": bull_final,
        "bear_final": bear_final,
        "func_rising": func_rising,
        "func_falling": func_falling,
        "sine_rising": sine_rising,
        "sine_falling": sine_falling,
    }


def calculate(ctx: ScriptContext) -> None:
    res = compute_artemis_core(ctx)
    inp = ctx.inputs
    df = ctx.df

    func_filter = int(inp.get("FunctionFilter", 1))
    color_htf = bool(inp.get("Color_HTF", False))
    show_os_ob = bool(inp.get("ShowOS_OB", True))
    show_debug = bool(inp.get("Show_Debug_Colors", False))

    func_val = res["func_val"]
    htf_sinewave = res["htf_sinewave"]
    up_trail = res["up_trail"]
    down_trail = res["down_trail"]

    # Reference lines
    ctx.hline(0.0, "Zero", "rgba(150, 150, 150, 0.25)", "solid")
    ctx.hline(20.0, "+20", "rgba(150, 150, 150, 0.14)", "dashed")
    ctx.hline(80.0, "+80", "rgba(197, 36, 36, 0.22)", "dashed")
    ctx.hline(-80.0, "-80", "rgba(50, 194, 109, 0.22)", "dashed")

    # Main Momentum Function + zero fill (exact Pine Lite 2026 styling)
    ctx.plot(func_val, "Momentum Function", color="rgba(163, 167, 170, 0.63)", linewidth=1.2)
    ctx.fill(func_val, 0.0, color="rgba(165, 162, 175, 0.07)", title="Zero Fill")

    # HTF Sinewave with optional color
    htf_colors = pd.Series(
        np.where(
            color_htf & (htf_sinewave >= 75.0),
            "rgba(197, 36, 36, 0.70)",
            np.where(
                color_htf & (htf_sinewave <= -75.0),
                "rgba(50, 194, 109, 0.70)",
                "rgba(111, 113, 116, 0.85)",
            ),
        ),
        index=df.index,
    )
    ctx.plot(htf_sinewave, "HTF Sinewave", color="rgba(111, 113, 116, 0.85)", linewidth=1.0, colors=htf_colors)

    # Trail lines (circles, masked when price already broke trail)
    up_visible = up_trail.where(func_val <= up_trail)
    down_visible = down_trail.where(func_val >= down_trail)
    ctx.plot(up_visible, "Up Trail Line", color="rgba(192, 192, 192, 0.15)", linewidth=1.0, style="circles")
    ctx.plot(down_visible, "Down Trail Line", color="rgba(192, 192, 192, 0.15)", linewidth=1.0, style="circles")
    ctx.plot(up_visible, "Up Trail Highlight", color="rgba(192, 192, 192, 0.25)", linewidth=1.5, style="circles", show_last=15)
    ctx.plot(down_visible, "Down Trail Highlight", color="rgba(192, 192, 192, 0.25)", linewidth=1.5, style="circles", show_last=15)

    # Squeeze fill
    ctx.fill(up_trail, down_trail, color="rgba(100, 89, 36, 0.23)", condition=res["mom_lines_squeeze"], title="Squeeze")

    # Background OS/OB highlights (exact Pine Lite 2026 alpha: 8% mild, 24% extreme HTF)
    if show_os_ob:
        bg = pd.Series("", index=df.index, dtype="object")
        c1 = res["extreme_mom_up"] & ~((df["close"] <= res["upper_bb_htf"]) & (df["high"] >= res["upper_bb_htf"]))
        c2 = res["extreme_mom_dwn"] & ~((df["close"] >= res["lower_bb_htf"]) & (df["low"] <= res["lower_bb_htf"]))
        c3 = res["htf_extreme_mom_up"] & (res["ltf_crsi"] > res["ltf_crsi"].shift(1)) & (res["crsi_val"] > 20.0)
        c4 = res["htf_extreme_mom_dwn"] & (res["ltf_crsi"] < res["ltf_crsi"].shift(1)) & (res["crsi_val"] < -20.0)
        bg = np.where(
            c1,
            "rgba(229, 170, 186, 0.08)",
            np.where(
                c2,
                "rgba(126, 175, 238, 0.08)",
                np.where(
                    c3,
                    "rgba(199, 154, 150, 0.24)",
                    np.where(c4, "rgba(138, 166, 219, 0.24)", ""),
                ),
            ),
        )
        ctx.bgcolor(pd.Series(bg, index=df.index), title="OS/OB Background")

    # Markers: exact Pine Lite 2026 / v0.95 beta positions & authentic muted transparencies
    ctx.marker(res["bull_div"], "DIV", color="transparent", text_color="rgba(32, 90, 173, 0.35)", shape="labelup", value=-50.0, title="BULL DIV")
    ctx.marker(res["bear_div"], "DIV", color="transparent", text_color="rgba(147, 26, 26, 0.35)", shape="labeldown", value=50.0, title="BEAR DIV")

    ctx.marker(res["exit_to_bull_final"], "EXIT", color="rgba(192, 192, 192, 0.21)", text_color="rgba(7, 15, 39, 0.72)", shape="labelup", value=-95.0, title="EXIT BULL")
    ctx.marker(res["exit_to_bear_final"], "EXIT", color="rgba(192, 192, 192, 0.21)", text_color="rgba(39, 7, 7, 0.72)", shape="labeldown", value=95.0, title="EXIT BEAR")

    tp_debug_palette = ["#77E94B", "#2F56DC", "#DD7F00", "#1FD9DC", "#FF3B30", "#9051F3", "#E49BEA", "#36A026", "#764506"]
    tp_colors = None
    if show_debug:
        col_arr = np.full(len(df), "rgba(20, 32, 88, 0.35)", dtype="object")
        for idx_tp in range(8, -1, -1):
            mask = (res["tp_bull"][idx_tp] | res["tp_bear"][idx_tp]).fillna(False).to_numpy(dtype=bool)
            col_arr[mask] = tp_debug_palette[idx_tp]
        tp_colors = pd.Series(col_arr, index=df.index)

    ctx.marker(
        res["tp_to_bull_final"],
        "TP",
        color="rgba(192, 192, 192, 0.15)",
        text_color="rgba(20, 32, 88, 0.35)",
        shape="labelup",
        value=-75.0,
        colors=tp_colors,
        title="BULL TP",
    )
    ctx.marker(
        res["tp_to_bear_final"],
        "TP",
        color="rgba(192, 192, 192, 0.15)",
        text_color="rgba(20, 32, 88, 0.35)",
        shape="labeldown",
        value=75.0,
        colors=tp_colors,
        title="BEAR TP",
    )

    if func_filter != 2:
        ctx.marker(res["trendy_bull_lvl2"], "•", color="transparent", text_color="rgba(147, 182, 223, 0.80)", shape="dot", value=-100.0, title="Trendy Bull Dot")
        ctx.marker(res["trendy_bear_lvl2"], "•", color="transparent", text_color="rgba(213, 165, 173, 0.80)", shape="dot", value=100.0, title="Trendy Bear Dot")

    ctx.marker(res["bull_final"], "BULL", color="rgba(247, 247, 247, 0.25)", text_color="rgba(32, 106, 173, 0.25)", shape="labelup", value=-50.0, title="BULL")
    ctx.marker(res["bear_final"], "BEAR", color="rgba(247, 247, 247, 0.25)", text_color="rgba(154, 20, 20, 0.25)", shape="labeldown", value=50.0, title="BEAR")

    # Status tags (shown cleanly in pane header on last bar)
    mode_labels = {0: ("MOMENTUM FUNCTION", "#B388FF"), 1: ("ALTERNATIVE MOMENTUM", "#66CD85"), 2: ("SINEWAVE FUNCTION", "#5C9CFF")}
    lbl, col = mode_labels.get(func_filter, ("MOMENTUM", "#9598A1"))
    ctx.status_tag(True, lbl, col)

    if len(df) > 0:
        last_w_rsi = res["w_rsi"].iloc[-1]
        if not np.isnan(last_w_rsi):
            ctx.status_tag(bool(last_w_rsi < 30.0), "OS RSI WEEKLY !", "#5F87EA")
            ctx.status_tag(bool(last_w_rsi > 70.0), "OB RSI WEEKLY !", "#D37171")

        last_htf_crsi = res["htf_crsi"].iloc[-1]
        last_fv = func_val.iloc[-1]
        last_fr = bool(res["func_rising"].iloc[-1])
        last_ff = bool(res["func_falling"].iloc[-1])
        if not np.isnan(last_htf_crsi) and not np.isnan(last_fv):
            ctx.status_tag(bool(last_htf_crsi < -75.0 and last_fv < -75.0 and last_fr), "MOMENTUM CYCLE BULL OK", "#618DE4")
            ctx.status_tag(bool(last_htf_crsi > 75.0 and last_fv > 75.0 and last_ff), "MOMENTUM CYCLE BEAR OK", "#D68888")

        last_sine = res["sine_val"].iloc[-1]
        last_htf_sine = htf_sinewave.iloc[-1]
        if not np.isnan(last_sine) and not np.isnan(last_htf_sine):
            ctx.status_tag(bool(last_sine < -80.0 and last_htf_sine < -80.0 and bool(res["sine_rising"].iloc[-1])), "SINEWAVE CYCLE BULL OK", "#618DE4")
            ctx.status_tag(bool(last_sine > 80.0 and last_htf_sine > 80.0 and bool(res["sine_falling"].iloc[-1])), "SINEWAVE CYCLE BEAR OK", "#D57A7A")
