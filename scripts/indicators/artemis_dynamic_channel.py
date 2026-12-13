"""
Artemis - Dynamic Channel v0.95 Light (Snowshine)
Faithful, vectorized, zero-lookahead Python port of the Pine Script v6 overlay indicator.
Frames price dynamically using adaptive Linear Regression + adaptive ATR channels on HTF1 & HTF2,
with HTF2 Extreme Bollinger Bands, Candlestick & Box reversal patterns, and optional Weekly SMA50 / Opens.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "artemis_dynamic_channel"
NAME = "Artemis Dynamic Channel v0.95"
DESCRIPTION = "Canal dynamique adaptatif multi-timeframe (LinReg + ATR HTF1/HTF2, BB extrêmes HTF2, patterns chandelier & box)."
OVERLAY = True

INPUTS = [
    Input("nlookback", "Number of Lookback", "int", 10, min=1, max=100, group="Channel"),
    Input("scale", "Scale of ATR", "float", 1.0, min=0.1, max=5.0, step=0.1, group="Channel"),
    Input("show_CTF", "Show CTF Channel Lines", "bool", False, group="Overlays"),
    Input("show_BB", "Show Bollinger Band", "bool", False, group="Overlays"),
    Input("show_MM50_W", "Show SMA 50 Weekly", "bool", False, group="Overlays"),
    Input("show_SUPERTREND", "Show Supertrend (HTF1)", "bool", False, group="Overlays"),
    Input("show_OPEN_D", "Show OPEN Daily", "bool", False, group="Opens"),
    Input("show_OPEN_W", "Show OPEN Weekly", "bool", False, group="Opens"),
]


def resolve_channel_timeframes(base_tf: str) -> tuple[str, str]:
    """Map chart timeframe to (HTF1, HTF2) matching the Pine Script table."""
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


def _compute_adaptive_bands(
    d: pd.DataFrame,
    nlookback: int,
    scale: float,
    htf2_linreg_base: pd.Series | None = None,
    htf2_atr20: pd.Series | None = None,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]:
    """
    Vectorized port of nlookback_ROOT_TOP/BOT -> nlookback_TOP/BOT -> nATR_TOP/BOT -> get_bands_tuple().
    Precomputes linreg(1/2/20) & atr(2/7/20) once instead of recursive Pine calls.
    """
    c = d["close"].astype("float64")
    h = d["high"].astype("float64")
    l = d["low"].astype("float64")

    lr1 = c
    lr2 = ta.linreg(c, 2, 0)
    lr20 = ta.linreg(c, 20, 0)
    atr2 = ta.atr(h, l, c, 2)
    atr7 = ta.atr(h, l, c, 7)
    atr20 = ta.atr(h, l, c, 20)

    # Reference HTF2 values (when evaluated inside HTF itself, local lr20 & atr20 are used)
    ref_lr = htf2_linreg_base if htf2_linreg_base is not None else lr20
    ref_atr = htf2_atr20 if htf2_atr20 is not None else atr20

    # Root lookback selection (1 vs 20)
    root_top_is_1 = c >= (ref_lr + scale * ref_atr * 0.75)
    root_bot_is_1 = c <= (ref_lr - scale * ref_atr * 0.75)

    lr_root_top = pd.Series(np.where(root_top_is_1, lr1, lr20), index=d.index)
    lr_root_bot = pd.Series(np.where(root_bot_is_1, lr1, lr20), index=d.index)

    # nlookback_TOP -> 2, 1, 1, or 20
    top_cond1 = c > (lr_root_top + scale * atr20 * 1.95)
    top_cond2 = c < (lr_root_top - scale * atr20 * 1.95)
    top_cond3 = c < (lr_root_top - scale * ref_atr * 0.75)
    lr_top = pd.Series(
        np.where(top_cond1, lr2, np.where(top_cond2 | top_cond3, lr1, lr20)),
        index=d.index,
    )

    # nlookback_BOT -> 1, 2, 2, or 20
    bot_cond1 = c > (lr_root_bot + scale * atr20 * 1.95)
    bot_cond2 = c < (lr_root_bot - scale * atr20 * 1.95)
    bot_cond3 = c > (lr_root_bot + scale * ref_atr * 0.75)
    lr_bot = pd.Series(
        np.where(bot_cond1, lr1, np.where(bot_cond2 | bot_cond3, lr2, lr20)),
        index=d.index,
    )

    # nATR_TOP -> atr(7), atr(2), atr(2), or atr(20)
    natr_top = pd.Series(
        np.where(
            c > (lr_top + scale * atr20 * 1.95),
            atr7,
            np.where(
                (c < (lr_top - scale * atr20 * 1.95)) | (c <= (lr_top - scale * ref_atr * 0.75)),
                atr2,
                atr20,
            ),
        ),
        index=d.index,
    )

    # nATR_BOT -> atr(2), atr(2), atr(7), or atr(20)
    natr_bot = pd.Series(
        np.where(
            (c > (lr_bot + scale * atr20 * 1.95)) | (c < (lr_bot - scale * atr20 * 1.95)),
            atr2,
            np.where(c >= (lr_bot + scale * ref_atr * 0.75), atr7, atr20),
        ),
        index=d.index,
    )

    lrc = ta.linreg(c, nlookback, 0)
    factor = 0.65
    u_min = lrc + scale * natr_top * factor
    l_min = lrc - scale * natr_bot * factor
    u_max = lrc + scale * natr_top * (factor + 0.5)
    l_max = lrc - scale * natr_bot * (factor + 0.5)
    return u_min, l_min, u_max, l_max, lrc


def compute_artemis_channel_core(ctx: ScriptContext) -> dict[str, Any]:
    """Compute all Artemis Dynamic Channel series & signals (reusable by indicator and strategies)."""
    nlookback = max(1, int(ctx.inputs.get("nlookback", 10)))
    scale = float(ctx.inputs.get("scale", 1.0))

    htf1, htf2 = resolve_channel_timeframes(ctx.timeframe)

    # 1. HTF1 Bands (1 grouped security call)
    ctf_u, ctf_l, _ctf_um, _ctf_lm, _ctf_lrc = ctx.security(
        htf1, lambda d: _compute_adaptive_bands(d, nlookback, scale)
    )
    avg_ctf_bands = (ctf_u + ctf_l) * 0.5

    # 2. HTF2 Bands + LRC + SMA(20) + BB(20, 2) + Box Overlap (Step vs Glued Range) in ONE grouped security call
    def _htf2_bundle(d: pd.DataFrame):
        u_min, l_min, u_max, l_max, lrc_s = _compute_adaptive_bands(d, nlookback, scale)
        sma20 = ta.sma(d["close"], 20)
        dev20 = 2.0 * ta.stdev(d["close"], 20)
        # Geometric Box Overlap Ratio between consecutive HTF2 steps (0 = discontinuous staircase, 1 = flat glued range)
        top_h = (u_max - u_min).abs().replace(0.0, np.nan)
        bot_h = (l_min - l_max).abs().replace(0.0, np.nan)
        top_ov = (np.minimum(u_max, u_max.shift(1)) - np.maximum(u_min, u_min.shift(1))).clip(lower=0.0) / top_h
        bot_ov = (np.minimum(l_min, l_min.shift(1)) - np.maximum(l_max, l_max.shift(1))).clip(lower=0.0) / bot_h
        box_ov = ((top_ov.fillna(0.0) + bot_ov.fillna(0.0)) * 0.5).clip(0.0, 1.0)
        box_ov_smooth = ta.sma(box_ov, 3).fillna(box_ov)
        step_dir = np.sign(((u_max + l_max) * 0.5).diff().fillna(0.0))
        return (u_min, l_min, u_max, l_max, lrc_s, sma20, sma20 + dev20, sma20 - dev20, box_ov_smooth, step_dir)

    (
        htf2_u_min,
        htf2_l_min,
        htf2_u_max,
        htf2_l_max,
        htf2_lrc,
        sma_htf2,
        htf2_bb_top,
        htf2_bb_bot,
        htf2_box_overlap,
        htf2_step_dir,
    ) = ctx.security(htf2, _htf2_bundle)
    avg_htf2_bands = (htf2_u_max + htf2_l_max) * 0.5

    # 3. Current TF Bollinger Bands (20, 2)
    basis_bb = ta.sma(ctx.close, 20)
    dev_bb = 2.0 * ta.stdev(ctx.close, 20)
    upper_bb = basis_bb + dev_bb
    lower_bb = basis_bb - dev_bb

    # 4. Daily EMAs for ROD Bull pattern coloring (1 grouped security call)
    def _daily_emas(d: pd.DataFrame):
        c1 = d["close"].shift(1)
        return (c1, ta.ema(c1, 7), ta.ema(c1, 25), ta.ema(c1, 100))

    d_close1, d_ema7, d_ema25, d_ema100 = ctx.security("1d", _daily_emas)

    # 5. Candlestick & Box Reversal Patterns inside HTF2 Channel
    o = ctx.open
    h = ctx.high
    l = ctx.low
    c = ctx.close

    body_hi = np.maximum(c, o)
    body_lo = np.minimum(c, o)
    body = body_hi - body_lo
    body_avg = ta.ema(body, 10)
    small_body = body < body_avg
    long_body = body > body_avg
    up_shadow = h - body_hi
    dn_shadow = body_lo - l
    white_body = o < c
    black_body = o > c
    bar_range = h - l
    body_mid = body * 0.5 + body_lo

    shadow_eq = (up_shadow == dn_shadow) | (
        ((up_shadow - dn_shadow).abs() / dn_shadow.replace(0.0, np.nan) * 100.0 < 100.0)
        & ((dn_shadow - up_shadow).abs() / up_shadow.replace(0.0, np.nan) * 100.0 < 100.0)
    )
    doji = (bar_range > 0.0) & (body <= bar_range * 0.05) & shadow_eq

    engulf_bull = (
        white_body
        & long_body
        & black_body.shift(1, fill_value=False).astype(bool)
        & small_body.shift(1, fill_value=False).astype(bool)
        & (c >= o.shift(1))
        & (o <= c.shift(1))
        & ((c > o.shift(1)) | (o < c.shift(1)))
    )
    p1_bull = engulf_bull & (c >= htf2_l_max) & (o <= htf2_l_min)
    p2_bull = engulf_bull & (c.shift(1) >= htf2_l_max.shift(1)) & (o.shift(1) <= htf2_l_min.shift(1))
    p3_bull = (
        black_body.shift(2, fill_value=False).astype(bool)
        & white_body
        & (body_hi.shift(1) < body_mid.shift(2))
        & (body_hi > body_hi.shift(1))
        & doji.shift(1, fill_value=False).astype(bool)
        & (body > body.shift(1) * 3.0)
        & (l >= htf2_l_max)
        & (o <= htf2_l_min)
    )
    pattern_bull = (p1_bull | p2_bull | p3_bull).fillna(False)

    engulf_bear = (
        black_body
        & long_body
        & white_body.shift(1, fill_value=False).astype(bool)
        & small_body.shift(1, fill_value=False).astype(bool)
        & (c <= o.shift(1))
        & (o >= c.shift(1))
        & ((c < o.shift(1)) | (o > c.shift(1)))
    )
    p1_bear = engulf_bear & (c <= htf2_u_max) & (o >= htf2_u_min)
    p2_bear = engulf_bear & (c.shift(1) <= htf2_u_max.shift(1)) & (o.shift(1) >= htf2_u_min.shift(1))
    p3_bear = (
        white_body.shift(2, fill_value=False).astype(bool)
        & black_body
        & (body_lo <= body_mid.shift(2))
        & (body_lo < body_lo.shift(1))
        & doji.shift(1, fill_value=False).astype(bool)
        & (body > body.shift(1) * 3.0)
        & (h <= htf2_u_max)
        & (o >= htf2_u_min)
    )
    pattern_bear = (p1_bear | p2_bear | p3_bear).fillna(False)

    # Box / Square Bounce Patterns
    raw_box_sup = (
        (l >= htf2_l_max) & (h <= htf2_l_min) & (c > htf2_l_max) & (c.shift(1) < lower_bb) & (c > lower_bb)
    ).fillna(False)
    raw_box_res = (
        (h <= htf2_u_max) & (l >= htf2_u_min) & (c < htf2_u_max) & (c.shift(1) > upper_bb) & (c < upper_bb)
    ).fillna(False)
    not_sup_prev = ~raw_box_sup.shift(1, fill_value=False).astype(bool)
    not_res_prev = ~raw_box_res.shift(1, fill_value=False).astype(bool)

    square_bull = (
        (l > htf2_l_max)
        & (h <= htf2_l_min)
        & (c > htf2_l_max)
        & (c.shift(1) < lower_bb)
        & (c > lower_bb)
        & not_sup_prev
        & not_sup_prev.shift(1, fill_value=True).astype(bool)
    ).fillna(False)

    square_bear = (
        (h <= htf2_u_max)
        & (l >= htf2_u_min)
        & (c < htf2_u_max)
        & (c.shift(1) > upper_bb)
        & (c < upper_bb)
        & not_res_prev
        & not_res_prev.shift(1, fill_value=True).astype(bool)
    ).fillna(False)

    # Trend & Box Overlap Regime state
    htf2_bull_trend = (avg_htf2_bands > avg_htf2_bands.shift(10)) & (htf2_lrc >= htf2_lrc.shift(25))
    htf2_bear_trend = (avg_htf2_bands < avg_htf2_bands.shift(10)) & (htf2_lrc < htf2_lrc.shift(25))
    is_staircase = (htf2_box_overlap < 0.62).fillna(False)
    is_glued_range = (htf2_box_overlap >= 0.72).fillna(False)
    staircase_bull = is_staircase & (htf2_step_dir > 0)
    staircase_bear = is_staircase & (htf2_step_dir < 0)

    return {
        "htf1": htf1,
        "htf2": htf2,
        "ctf_u": ctf_u,
        "ctf_l": ctf_l,
        "avg_ctf_bands": avg_ctf_bands,
        "htf2_u_min": htf2_u_min,
        "htf2_l_min": htf2_l_min,
        "htf2_u_max": htf2_u_max,
        "htf2_l_max": htf2_l_max,
        "avg_htf2_bands": avg_htf2_bands,
        "htf2_lrc": htf2_lrc,
        "sma_htf2": sma_htf2,
        "htf2_bb_top": htf2_bb_top,
        "htf2_bb_bot": htf2_bb_bot,
        "basis_bb": basis_bb,
        "upper_bb": upper_bb,
        "lower_bb": lower_bb,
        "d_close1": d_close1,
        "d_ema7": d_ema7,
        "d_ema25": d_ema25,
        "d_ema100": d_ema100,
        "pattern_bull": pattern_bull,
        "pattern_bear": pattern_bear,
        "square_bull": square_bull,
        "square_bear": square_bear,
        "htf2_bull_trend": htf2_bull_trend.fillna(False),
        "htf2_bear_trend": htf2_bear_trend.fillna(False),
        "box_overlap": htf2_box_overlap,
        "is_staircase": is_staircase,
        "is_glued_range": is_glued_range,
        "staircase_bull": staircase_bull.fillna(False),
        "staircase_bear": staircase_bear.fillna(False),
    }


def calculate(ctx: ScriptContext) -> None:
    res = compute_artemis_channel_core(ctx)
    show_ctf = bool(ctx.inputs.get("show_CTF", False))
    show_bb = bool(ctx.inputs.get("show_BB", False))
    show_mm50_w = bool(ctx.inputs.get("show_MM50_W", False))
    show_supertrend = bool(ctx.inputs.get("show_SUPERTREND", False))
    show_open_d = bool(ctx.inputs.get("show_OPEN_D", False))
    show_open_w = bool(ctx.inputs.get("show_OPEN_W", False))

    # 1. HTF1 (CTF) Channel Lines (hidden by default — only HTF2 big gray boxes shown)
    if show_ctf:
        ctx.plot(res["ctf_u"], "CTF Top", color="rgba(128,128,128,0.40)", linewidth=1)
        ctx.plot(res["ctf_l"], "CTF Bot", color="rgba(128,128,128,0.40)", linewidth=1)

    # 2. HTF2 Channel Envelopes (filled stepped gray top & bottom zones)
    ctx.fill(res["htf2_u_max"], res["htf2_u_min"], color="rgba(140,145,155,0.22)", title="HTF2 Top Zone")
    ctx.fill(res["htf2_l_min"], res["htf2_l_max"], color="rgba(140,145,155,0.22)", title="HTF2 Bot Zone")

    # 3. HTF2 Average Channel (last 25 bars, colored by slope)
    avg_htf2 = res["avg_htf2_bands"]
    avg_colors = pd.Series(
        np.where(
            avg_htf2 < avg_htf2.shift(10),
            "rgba(239,83,80,0.45)",
            np.where(avg_htf2 > avg_htf2.shift(10), "rgba(41,98,255,0.45)", "rgba(128,128,128,0.45)"),
        ),
        index=ctx.df.index,
    )
    ctx.plot(avg_htf2, "Avg Channel HTF2", color="rgba(128,128,128,0.45)", linewidth=2, colors=avg_colors, show_last=25)

    # 4. SMA 20 HTF2 (crisp stepped gray anchor)
    ctx.plot(res["sma_htf2"], f"SMA 20 ({res['htf2']})", color="rgba(112,112,112,0.72)", linewidth=1.8)

    # 5. Extreme Bollinger Bands HTF2 (last 25 bars)
    ctx.plot(res["htf2_bb_top"], f"Extreme BB Top ({res['htf2']})", color="rgba(86,102,146,0.55)", linewidth=3, show_last=25)
    ctx.plot(res["htf2_bb_bot"], f"Extreme BB Bot ({res['htf2']})", color="rgba(86,102,146,0.55)", linewidth=3, show_last=25)

    # 6. Optional Current TF Bollinger Bands
    if show_bb:
        ctx.plot(res["basis_bb"], "BB Basis (20)", color="#2c82c9", linewidth=2)
        ctx.plot(res["upper_bb"], "BB Upper", color="rgba(44,130,201,0.7)", linewidth=1)
        ctx.plot(res["lower_bb"], "BB Lower", color="rgba(44,130,201,0.7)", linewidth=1)

    # 7. Optional Weekly SMA 50
    if show_mm50_w:
        sma50_w = ctx.security("1w", lambda d: ta.sma(d["close"], 50))
        ctx.plot(sma50_w, "SMA 50 Weekly", color="rgba(96,18,240,0.65)", linewidth=2)

    # 7b. Optional HTF1 Supertrend (3, 20)
    if show_supertrend:
        st2, dir2 = ctx.security(res["htf1"], lambda d: ta.supertrend(d["high"], d["low"], d["close"], 3.0, 20))
        st_colors = pd.Series(
            np.where(ctx.close > st2, "rgba(30,156,114,0.95)", "rgba(182,28,118,0.95)"),
            index=ctx.df.index,
        )
        ctx.plot(st2, f"Supertrend ({res['htf1']})", color="rgba(30,156,114,0.95)", linewidth=1.8, colors=st_colors)
        body_mid = (ctx.open + ctx.close) * 0.5
        ctx.fill(body_mid, st2, color="rgba(12,134,97,0.08)", condition=(dir2 < 0), title="Supertrend Bull Fill")
        ctx.fill(body_mid, st2, color="rgba(153,27,122,0.08)", condition=(dir2 >= 0), title="Supertrend Bear Fill")

    # 8. Optional Previous Daily / Weekly Opens
    if show_open_d:
        d_open = ctx.security("1d", lambda d: d["open"])
        ctx.plot(d_open, "Daily Open", color="rgba(44,45,49,0.65)", linewidth=1, style="circles", show_last=20)
    if show_open_w:
        w_open = ctx.security("1w", lambda d: d["open"])
        ctx.plot(w_open, "Weekly Open", color="rgba(40,98,255,0.85)", linewidth=1, style="circles", show_last=45)

    # 9. Reversal Pattern Markers (tiny triangles & translucent squares matching TradingView)
    bull_aligned = res["pattern_bull"] & (res["htf2_lrc"] >= res["htf2_lrc"].shift(25)) & (ctx.open < res["avg_ctf_bands"])
    bull_rod = (
        res["pattern_bull"]
        & ~bull_aligned
        & (res["htf2_lrc"] >= res["htf2_lrc"].shift(25))
        & (res["d_close1"] > res["d_ema7"])
        & (res["d_close1"] > res["d_ema25"])
        & (res["d_close1"] > res["d_ema100"])
    )
    bull_neutral = res["pattern_bull"] & ~bull_aligned & ~bull_rod

    ctx.marker(bull_aligned, "▲", color="rgba(89,156,231,0.65)", text_color="rgba(89,156,231,0.65)", shape="labelup", title="Channel Bull (Trend)")
    ctx.marker(bull_rod, "▲", color="rgba(121,67,236,0.75)", text_color="rgba(121,67,236,0.75)", shape="labelup", title="Channel Bull (ROD)")
    ctx.marker(bull_neutral, "▲", color="rgba(178,181,190,0.75)", text_color="rgba(178,181,190,0.75)", shape="labelup", title="Channel Bull (Counter)")

    bear_aligned = res["pattern_bear"] & (res["htf2_lrc"] < res["htf2_lrc"].shift(25)) & (ctx.open > res["avg_ctf_bands"])
    bear_neutral = res["pattern_bear"] & ~bear_aligned

    ctx.marker(bear_aligned, "▼", color="rgba(238,91,75,0.70)", text_color="rgba(238,91,75,0.70)", shape="labeldown", title="Channel Bear (Trend)")
    ctx.marker(bear_neutral, "▼", color="rgba(178,181,190,0.75)", text_color="rgba(178,181,190,0.75)", shape="labeldown", title="Channel Bear (Counter)")

    ctx.marker(res["square_bull"], "■", color="rgba(89,151,221,0.45)", text_color="rgba(89,151,221,0.45)", shape="labelup", title="Square Bull")
    ctx.marker(res["square_bear"], "■", color="rgba(240,110,96,0.45)", text_color="rgba(240,110,96,0.45)", shape="labeldown", title="Square Bear")

    # 10. Status Tag (with live Box Overlap Staircase vs Glued Range detection!)
    if len(ctx.df) > 0:
        ov_pct = int(round(float(res["box_overlap"].iloc[-1]) * 100.0)) if pd.notna(res["box_overlap"].iloc[-1]) else 50
        if bool(res["staircase_bull"].iloc[-1]):
            ctx.status_tag(True, f"ESCALIER BULL ({res['htf2']} · Ovl {ov_pct}%)", "#26a69a")
        elif bool(res["staircase_bear"].iloc[-1]):
            ctx.status_tag(True, f"ESCALIER BEAR ({res['htf2']} · Ovl {ov_pct}%)", "#ef5350")
        elif bool(res["is_glued_range"].iloc[-1]):
            ctx.status_tag(True, f"RANGE BOÎTES COLLÉES ({res['htf2']} · Ovl {ov_pct}%)", "#ff9800")
        else:
            ctx.status_tag(True, f"TRANSITION ({res['htf2']} · Ovl {ov_pct}%)", "#9598a1")
