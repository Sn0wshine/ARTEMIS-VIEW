"""
Artemis - Smart Trend v0.43 (Study) (Snowshine)
Faithful, vectorized, zero-lookahead Python port of the Pine Script v4 overlay indicator.
Decouples the visual KAMA Cloud + Pmak 4-state trend engine, ER-Variance Target Bands (HTF2),
LSMA Envelope (HTF1) + BB Bounce signals, and Retracement/Trend markers from the strategy.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "artemis_smart_trend"
NAME = "Artemis Smart Trend v0.43 (Study)"
DESCRIPTION = "Indicateur overlay Smart Trend : Nuage KAMA 50/100 + Pmak 4 états, bandes ER HTF2, enveloppe LSMA HTF1 et signaux retracement/rebond."
OVERLAY = True

INPUTS = [
    Input("kama1_len", "KAMA Fast Length", "int", 50, min=10, max=150, group="KAMA Cloud"),
    Input("kama2_len", "KAMA Slow Length", "int", 100, min=20, max=300, group="KAMA Cloud"),
    Input("pow_input", "KAMA ER Power", "float", 3.0, min=1.0, max=6.0, step=0.5, group="KAMA Cloud"),
    Input("pmak_len", "Pmak SMA Length", "int", 100, min=10, max=300, group="KAMA Cloud"),
    Input("show_bands", "Show Bands & Envelope", "bool", False, group="Visuals"),
    Input("show_signal", "Show TP2/TP3 Visuals", "bool", False, group="Visuals"),
    Input("bands_len", "Bands ER Length", "int", 15, min=5, max=60, group="Bands"),
    Input("bands_mult", "Bands Mult 1", "float", 1.5, min=0.5, max=4.0, step=0.25, group="Bands"),
    Input("bands_mult2", "Bands Mult 2", "float", 2.0, min=1.0, max=5.0, step=0.25, group="Bands"),
    Input("bands_power", "Bands ER Power", "float", 5.0, min=1.0, max=8.0, step=0.5, group="Bands"),
    Input("env_len", "LSMA Envelope Length", "int", 10, min=2, max=60, group="Envelope"),
    Input("env_percent", "Envelope Percent %", "float", 1.9, min=0.2, max=10.0, step=0.1, group="Envelope"),
    Input("bb_mult", "Envelope BB StdDev", "float", 2.0, min=0.5, max=5.0, step=0.25, group="Envelope"),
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
    return mapping.get(tf, ("1d", "1w"))


def _compute_kama(src: pd.Series, length: int, power: float) -> pd.Series:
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
    dev = np.sqrt((ma_sq - basis * basis).clip(lower=0.0))

    upper = basis + dev * mult
    lower = basis - dev * mult
    basis_sma3 = ta.sma(basis, 3)
    upper2 = basis_sma3 + (dev * 1.1) * mult2
    lower2 = basis_sma3 - (dev * 1.1) * mult2
    return upper, lower, upper2, lower2


def compute_artemis_smart_trend_core(ctx: ScriptContext) -> dict[str, Any]:
    """Reusable core for Smart Trend v0.43 (indicator & future strategies/HTF filters)."""
    kama1_len = int(ctx.inputs.get("kama1_len", 50))
    kama2_len = int(ctx.inputs.get("kama2_len", 100))
    pow_input = float(ctx.inputs.get("pow_input", 3.0))
    pmak_len = int(ctx.inputs.get("pmak_len", 100))
    bands_len = int(ctx.inputs.get("bands_len", 15))
    bands_mult = float(ctx.inputs.get("bands_mult", 1.5))
    bands_mult2 = float(ctx.inputs.get("bands_mult2", 2.0))
    bands_power = float(ctx.inputs.get("bands_power", 5.0))
    env_len = max(2, int(ctx.inputs.get("env_len", 10)))
    env_percent = float(ctx.inputs.get("env_percent", 1.9))
    bb_mult = float(ctx.inputs.get("bb_mult", 2.0))

    htf1, htf2 = _resolve_tfs(ctx.timeframe)
    src = (ctx.high + ctx.low) * 0.5

    kama1 = _compute_kama(src, kama1_len, pow_input)
    kama2 = _compute_kama(src, kama2_len, pow_input)
    pmak = ta.sma(kama1, pmak_len)

    green_cloud = kama1 > kama2
    red_cloud = kama1 < kama2
    trend_up = ta.crossover(kama1, kama2)
    trend_down = ta.crossunder(kama1, kama2)

    # Grouped HTF1 security call (SMA20 + LSMA envelope)
    def _htf1_bundle(d: pd.DataFrame):
        return (ta.sma(d["close"], 20), ta.linreg(d["close"], env_len, 0))

    sma20_htf1, lsma2_htf1 = ctx.security(htf1, _htf1_bundle)
    k = env_percent / 100.0
    upper3 = lsma2_htf1 * (1.0 + k)
    lower3 = lsma2_htf1 * (1.0 - k)

    # ER-Variance Bands + HTF2 Bands
    upper, lower, upper2, lower2 = _compute_er_bands(ctx.close, bands_len, bands_mult, bands_mult2, bands_power)
    htf_upper, htf_lower = ctx.security(
        htf2,
        lambda d: _compute_er_bands(d["close"], bands_len, bands_mult, bands_mult2, bands_power)[2:4],
    )

    # Current TF BB for Env_BB bounce signals
    dev2 = bb_mult * ta.stdev(ctx.close, env_len)
    basis_bb = ta.sma(ctx.close, env_len)
    upperbb = basis_bb + dev2
    lowerbb = basis_bb - dev2

    env_bb_bull = (
        (ctx.low.shift(1) < lower3.shift(1))
        & (ctx.low.shift(1) <= lowerbb.shift(1))
        & (ctx.low > lower3)
        & (ctx.low > lowerbb)
        & green_cloud
    ).fillna(False)

    env_bb_bear = (
        (ctx.high.shift(1) > upper3.shift(1))
        & (ctx.high.shift(1) >= upperbb.shift(1))
        & (ctx.high < upper3)
        & (ctx.high < upperbb)
        & red_cloud
    ).fillna(False)

    buy = (green_cloud & (ctx.low <= kama1)).fillna(False)
    exit_sig = (red_cloud & (ctx.high >= kama1)).fillna(False)
    not_buy = ~buy
    not_exit = ~exit_sig

    retrace_sig = (buy & not_buy.shift(1, fill_value=True) & not_buy.shift(3, fill_value=True)).fillna(False)
    exit_wait_sig = (
        trend_down
        & not_exit.shift(1, fill_value=True)
        & not_exit.shift(2, fill_value=True)
        & not_exit.shift(3, fill_value=True)
        & not_exit.shift(4, fill_value=True)
        & not_exit.shift(5, fill_value=True)
    ).fillna(False)

    interesting_bull = (
        (ctx.close < kama2) & (ctx.close <= lower) & green_cloud & (kama1 > kama1.shift(1))
    ).fillna(False)
    interesting_bear = (
        (ctx.close > kama2) & (ctx.close >= upper) & red_cloud & (kama1 < kama1.shift(1))
    ).fillna(False)

    last_not_above = ~(src > upper).fillna(False)
    tp1 = (ta.crossover(ctx.high, upper) & last_not_above.shift(1, fill_value=True)).fillna(False)
    not_tp1 = ~tp1
    tp2_final = (ta.crossover(ctx.high, upper2) & not_tp1.shift(1, fill_value=True)).fillna(False)
    tp3_final = (ta.crossover(ctx.high, htf_upper) & (htf_upper > upper2) & not_tp1.shift(1, fill_value=True)).fillna(False)

    return {
        "htf1": htf1,
        "htf2": htf2,
        "kama1": kama1,
        "kama2": kama2,
        "pmak": pmak,
        "green_cloud": green_cloud.fillna(False),
        "red_cloud": red_cloud.fillna(False),
        "trend_up": trend_up.fillna(False),
        "trend_down": trend_down.fillna(False),
        "sma20_htf1": sma20_htf1,
        "upper": upper,
        "lower": lower,
        "upper2": upper2,
        "lower2": lower2,
        "htf_upper": htf_upper,
        "htf_lower": htf_lower,
        "upper3": upper3,
        "lower3": lower3,
        "env_bb_bull": env_bb_bull,
        "env_bb_bear": env_bb_bear,
        "retrace_sig": retrace_sig,
        "exit_wait_sig": exit_wait_sig,
        "interesting_bull": interesting_bull,
        "interesting_bear": interesting_bear,
        "tp2_final": tp2_final,
        "tp3_final": tp3_final,
    }


def calculate(ctx: ScriptContext) -> None:
    res = compute_artemis_smart_trend_core(ctx)
    show_bands = bool(ctx.inputs.get("show_bands", False))
    show_signal = bool(ctx.inputs.get("show_signal", False))

    kama1 = res["kama1"]
    kama2 = res["kama2"]
    pmak = res["pmak"]
    green = res["green_cloud"]
    red = res["red_cloud"]

    # 4-State KAMA Line Colors (Full Bull / Mid Bull / Mid Bear / Full Bear)
    kama_colors = pd.Series(
        np.where(
            green & (kama1 > pmak),
            "#00B666",
            np.where(
                red & (kama1 < pmak),
                "#A2001C",
                np.where(green & (kama1 < pmak), "#A5BD1F", "#E4B702"),
            ),
        ),
        index=ctx.df.index,
    )
    pmak_colors = pd.Series(
        np.where(kama1 > pmak, "rgba(0,182,102,0.55)", "rgba(162,0,28,0.55)"),
        index=ctx.df.index,
    )

    # KAMA Cloud lines + subtle fill + Pmak + HTF1 SMA20
    ctx.plot(kama1, "KAMA-1 (Fast)", color="#00B666", linewidth=1.5, colors=kama_colors)
    ctx.plot(kama2, "KAMA-2 (Slow)", color="#A2001C", linewidth=1.5, colors=kama_colors)
    ctx.fill(kama1, kama2, color="rgba(0,182,102,0.14)", title="KAMA Cloud")
    ctx.plot(pmak, "Pmak (SMA KAMA1)", color="rgba(128,128,128,0.5)", linewidth=1.5, colors=pmak_colors)
    ctx.plot(res["sma20_htf1"], f"SMA20 ({res['htf1']})", color="rgba(156,39,176,0.25)", linewidth=2)

    # Optional Target Bands & LSMA Envelope
    if show_bands:
        ctx.plot(res["upper"], "ER Upper 1", color="rgba(18,166,83,0.45)", linewidth=1)
        ctx.plot(res["lower"], "ER Lower 1", color="rgba(175,0,88,0.45)", linewidth=1)
        ctx.plot(res["upper2"], "ER Upper 2", color="rgba(18,166,83,0.65)", linewidth=1)
        ctx.plot(res["lower2"], "ER Lower 2", color="rgba(175,0,88,0.65)", linewidth=1)
        ctx.plot(res["htf_upper"], f"HTF Upper ({res['htf2']})", color="#12A653", linewidth=1.5)
        ctx.plot(res["htf_lower"], f"HTF Lower ({res['htf2']})", color="#AF0058", linewidth=1.5)
        ctx.fill(res["upper3"], res["lower3"], color="rgba(100,0,147,0.10)", title=f"LSMA Envelope ({res['htf1']})")

    # Key Visual Markers
    ctx.marker(res["trend_up"], "Bull Trend", color="#12A69B", text_color="#ffffff", shape="labelup", title="Bull Trend")
    ctx.marker(res["trend_down"], "Bear Trend", color="#A62612", text_color="#ffffff", shape="labeldown", title="Bear Trend")
    ctx.marker(res["retrace_sig"], "▲", color="#12A69B", text_color="#ffffff", shape="labelup", show_last=100, title="Waiting for Retracement")
    ctx.marker(res["exit_wait_sig"], "▼", color="#A62612", text_color="#ffffff", shape="labeldown", show_last=100, title="Waiting for Exit")
    ctx.marker(res["interesting_bull"], "DIP", color="#12A69B", text_color="#ffffff", shape="labelup", title="Interesting Price Bull")
    ctx.marker(res["interesting_bear"], "TOP", color="#A62612", text_color="#ffffff", shape="labeldown", title="Interesting Price Bear")
    ctx.marker(res["env_bb_bull"], "ENV▲", color="#2962FF", text_color="#ffffff", shape="labelup", title="Envelope BB Bull")
    ctx.marker(res["env_bb_bear"], "ENV▼", color="#ef5350", text_color="#ffffff", shape="labeldown", title="Envelope BB Bear")

    if show_signal:
        ctx.marker(res["tp2_final"], "TP2", color="#A62612", text_color="#ffffff", shape="labeldown", title="TP2 Long")
        ctx.marker(res["tp3_final"], "TP3", color="#ef5350", text_color="#ffffff", shape="labeldown", title="TP3 HTF Long")

    # 4-State Status Tag
    if len(ctx.df) > 0:
        g = bool(green.iloc[-1])
        r = bool(red.iloc[-1])
        k1 = kama1.iloc[-1]
        pm = pmak.iloc[-1]
        above_pm = pd.notna(k1) and pd.notna(pm) and float(k1) > float(pm)
        if g and above_pm:
            ctx.status_tag(True, f"SMART TREND: FULL BULL ({res['htf1']}/{res['htf2']})", "#00B666")
        elif g:
            ctx.status_tag(True, f"SMART TREND: MID BULL ({res['htf1']}/{res['htf2']})", "#A5BD1F")
        elif r and not above_pm:
            ctx.status_tag(True, f"SMART TREND: FULL BEAR ({res['htf1']}/{res['htf2']})", "#A2001C")
        else:
            ctx.status_tag(True, f"SMART TREND: MID BEAR ({res['htf1']}/{res['htf2']})", "#E4B702")
