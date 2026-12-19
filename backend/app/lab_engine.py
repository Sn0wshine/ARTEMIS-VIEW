"""Lab engine: In-Sample / Out-of-Sample validation, Grid Search optimizer, and local Ollama AI adapter."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import itertools
from dataclasses import replace
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
import numpy as np

from .backtester import BacktestConfig, run_backtest
from .config import STRATEGIES_DIR
from .market_data import TIMEFRAME_SECONDS, normalize_timeframe
from . import pine_ta as ta
from .script_loader import LoadedScript
from .script_sdk import ScriptContext, resolve_inputs
from . import sandbox

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = "http://127.0.0.1:11434"

# Natural Multi-Timeframe pairs (Elder Triple Screen / 4x-16x ratio)
HTF_DEFAULT_MAP: dict[str, list[str]] = {
    "1m": ["1h"],
    "3m": ["1h"],
    "5m": ["1h"],
    "15m": ["4h", "1d"],
    "30m": ["4h", "1d"],
    "1h": ["1d", "4h"],
    "4h": ["1d", "1w"],
    "1d": ["1w", "1M"],
    "1w": ["1M"],
}

HTF_RESAMPLE_RULE: dict[str, str] = {
    "1h": "1h",
    "4h": "4h",
    "1d": "1D",
    "1w": "1W",
    "1M": "1MS",
}

HTF_FILTER_LABELS: dict[str, str] = {
    "htf_none": "Aucun filtre HTF",
    "htf_ema50": "HTF Close > EMA(50)",
    "htf_ema200": "HTF Close > EMA(200)",
    "htf_ema20_50": "HTF EMA(20) > EMA(50)",
    "htf_supertrend": "HTF Supertrend",
    "htf_adx20": "HTF ADX(14)>20",
    "htf_artemis": "HTF Artemis Sine",
    "htf_alf": "HTF ALF (Laguerre)",
    "htf_pkama": "HTF P-KAMA",
    "htf_kama_cloud": "HTF KAMA Cloud",
    "htf_dyn_channel": "HTF Artemis Channel",
    "htf_channel_step": "HTF Channel Escalier (Overlap<62%)",
}


def _fast_powered_kama(close: pd.Series, length: int = 50, factor: float = 3.0) -> pd.Series:
    chg_n = (close - close.shift(length)).abs()
    sum_chg = close.diff().abs().rolling(window=length, min_periods=length).sum()
    er = (chg_n / sum_chg.replace(0.0, np.nan)).fillna(0.0).to_numpy(dtype="float64")
    per = np.power(er, factor)
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    prev = np.nan
    for i in range(n):
        v = arr[i]
        if np.isnan(v):
            continue
        p = per[i] if not np.isnan(per[i]) else 0.0
        base = v if np.isnan(prev) else prev
        val = p * v + (1.0 - p) * base
        out[i] = val
        prev = val
    return pd.Series(out, index=close.index, dtype="float64")


def _fast_alf(close: pd.Series, length: int = 14, median_len: int = 5) -> pd.Series:
    arr = close.to_numpy(dtype="float64")
    n = len(arr)
    alf = np.full(n, np.nan, dtype="float64")
    if n == 0:
        return pd.Series(alf, index=close.index, dtype="float64")
    diff = np.zeros(n, dtype="float64")
    norm_buf = np.zeros(n, dtype="float64")
    alpha_prev = 2.0 / float(length + 1)
    l0_p = arr[0] if not np.isnan(arr[0]) else 0.0
    l1_p = l2_p = l3_p = alf_p = l0_p
    for i in range(n):
        s = arr[i]
        if np.isnan(s):
            alf[i] = alf_p
            continue
        d = abs(s - alf_p)
        diff[i] = d
        st = max(0, i - length + 1)
        wd = diff[st : i + 1]
        hh, ll = float(np.max(wd)), float(np.min(wd))
        if hh - ll != 0.0:
            norm_buf[i] = (d - ll) / (hh - ll)
            alpha = float(np.median(norm_buf[max(0, i - median_len + 1) : i + 1]))
        else:
            alpha = alpha_prev
        a2 = 1.0 - alpha
        l0 = alpha * s + a2 * l0_p
        l1 = l0_p + a2 * (l1_p - l0)
        l2 = l1_p + a2 * (l2_p - l1)
        l3 = l2_p + a2 * (l3_p - l2)
        val = (l0 + 2.0 * l1 + 2.0 * l2 + l3) / 6.0
        alf[i] = val
        alpha_prev, l0_p, l1_p, l2_p, l3_p, alf_p = alpha, l0, l1, l2, l3, val
    return pd.Series(alf, index=close.index, dtype="float64")


def _fast_fisher(high: pd.Series, low: pd.Series, length: int = 10) -> tuple[pd.Series, pd.Series]:
    hl2 = (high + low) * 0.5
    hi = ta.highest(hl2, length).to_numpy(dtype="float64")
    lo = ta.lowest(hl2, length).to_numpy(dtype="float64")
    src = hl2.to_numpy(dtype="float64")
    n = len(src)
    fish = np.zeros(n, dtype="float64")
    vp = fp = 0.0
    for i in range(n):
        if np.isnan(hi[i]) or np.isnan(lo[i]) or np.isnan(src[i]):
            continue
        rng = hi[i] - lo[i]
        norm = ((src[i] - lo[i]) / rng - 0.5) if rng > 1e-12 else 0.0
        v1 = 0.66 * norm + 0.67 * vp
        v2 = 0.999 if v1 > 0.99 else (-0.999 if v1 < -0.99 else v1)
        f = 0.5 * np.log((1.0 + v2) / max(1.0 - v2, 1e-6)) + 0.5 * fp
        fish[i] = f
        vp, fp = v1, f
    f_ser = pd.Series(fish, index=high.index, dtype="float64")
    return f_ser, f_ser.shift(1).fillna(0.0)


def resolve_htf_candidates(primary_tf: str, htf_tf: str | None = "auto") -> list[str]:
    """Return ordered list of Higher Timeframes strictly above `primary_tf`."""
    norm_base = normalize_timeframe(primary_tf)
    base_sec = TIMEFRAME_SECONDS.get(norm_base, 3600)
    if htf_tf in ("off", "none"):
        return []
    if htf_tf in (None, "", "auto"):
        return [tf for tf in HTF_DEFAULT_MAP.get(norm_base, []) if TIMEFRAME_SECONDS.get(tf, 0) > base_sec]
    norm_htf = normalize_timeframe(htf_tf)
    if TIMEFRAME_SECONDS.get(norm_htf, 0) > base_sec:
        return [norm_htf]
    return []


def _resample_df_to_htf(df: pd.DataFrame, htf_tf: str) -> pd.DataFrame:
    """In-memory OHLCV resampling from base DataFrame to a Higher Timeframe."""
    rule = HTF_RESAMPLE_RULE.get(normalize_timeframe(htf_tf))
    if not rule or df.empty:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])
    tmp = df.copy()
    tmp["_dt"] = pd.to_datetime(tmp["time"].astype("int64"), unit="s", utc=True)
    res = (
        tmp.set_index("_dt")
        .resample(rule, label="left", closed="left")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["open", "high", "low", "close"])
    )
    if res.empty:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])
    res["time"] = res.index.as_unit("s").astype("int64")
    return res.reset_index(drop=True)[["time", "open", "high", "low", "close", "volume"]]


def _align_htf_bool_zero_lookahead(
    base_df: pd.DataFrame,
    base_tf: str,
    htf_df: pd.DataFrame,
    htf_tf: str,
    htf_bool: pd.Series,
) -> pd.Series:
    """Align a boolean HTF series onto base_df using strictly CLOSED HTF bars (zero lookahead)."""
    if htf_df.empty or base_df.empty:
        return pd.Series(True, index=base_df.index, dtype=bool)
    from .market_data import candle_close_times
    left = pd.DataFrame({"_close_ts": candle_close_times(base_df["time"], base_tf)})
    right = pd.DataFrame(
        {
            "_close_ts": candle_close_times(htf_df["time"], htf_tf),
            "_val": pd.Series(htf_bool).fillna(False).astype("float64").to_numpy(),
        }
    ).sort_values("_close_ts").reset_index(drop=True)
    merged = pd.merge_asof(left, right, on="_close_ts", direction="backward")
    return pd.Series(merged["_val"].fillna(0.0).to_numpy() > 0.5, index=base_df.index, dtype=bool)


def compute_htf_trend_masks(
    df: pd.DataFrame,
    base_tf: str,
    htf_tf: str,
    htf_df: pd.DataFrame | None = None,
) -> dict[str, tuple[pd.Series, pd.Series]]:
    """
    Compute modular symmetric (bull_mask, bear_mask) HTF trend filters aligned zero-lookahead onto `df`.
    Easy to extend with custom trend indicators later.
    """
    all_true = pd.Series(True, index=df.index, dtype=bool)
    masks: dict[str, tuple[pd.Series, pd.Series]] = {"htf_none": (all_true, all_true)}

    src = htf_df if (htf_df is not None and len(htf_df) >= 25) else _resample_df_to_htf(df, htf_tf)
    if src.empty or len(src) < 15:
        return masks

    c = src["close"]
    h = src["high"]
    l = src["low"]

    ema20 = ta.ema(c, 20)
    ema50 = ta.ema(c, 50)
    ema200 = ta.ema(c, 200)
    _st_val, st_dir = ta.supertrend(h, l, c, 3.0, 10)
    adx14 = ta.adx(h, l, c, 14)

    # Artemis Sine-Wave Momentum on HTF (fallback to RSI/EMA slope if unavailable)
    try:
        from .config import INDICATORS_DIR

        art_path = INDICATORS_DIR / "artemis_momentum.py"
        if art_path.exists():
            temp_ctx = ScriptContext(pd.DataFrame({"time": src["time"], "open": src["open"],
                "high": h, "low": l, "close": c, "volume": src["volume"]}),
                "", "", "1d", {}, offline=True)
            sw = sandbox.execute(art_path, "indicator", "sinewave", temp_ctx,
                                 expected_digest=__import__("hashlib").sha256(art_path.read_bytes()).hexdigest())
            art_bull = sw > sw.shift(1)
            art_bear = sw < sw.shift(1)
        else:
            art_bull = ta.rsi(c, 14) > 50.0
            art_bear = ta.rsi(c, 14) < 50.0
    except Exception:
        art_bull = ta.rsi(c, 14) > 50.0
        art_bear = ta.rsi(c, 14) < 50.0

    # Custom Snowshine HTF Trend Detectors (ALF, Powered KAMA, Smart Trend KAMA Cloud, Dynamic Channel)
    alf_s = _fast_alf(c, 14, 5)
    pkama_s = _fast_powered_kama(c, 50, 3.0)
    hl2_htf = (h + l) * 0.5
    kama_fast = _fast_powered_kama(hl2_htf, 25, 3.0)
    kama_slow = _fast_powered_kama(hl2_htf, 50, 3.0)
    lrc10 = ta.linreg(c, 10, 0)
    sma20_htf = ta.sma(c, 20)
    atr20_htf = ta.atr(h, l, c, 20)
    u_min_h = lrc10 + atr20_htf * 0.65
    u_max_h = lrc10 + atr20_htf * 1.15
    l_min_h = lrc10 - atr20_htf * 0.65
    l_max_h = lrc10 - atr20_htf * 1.15
    th_h = (u_max_h - u_min_h).abs().replace(0.0, np.nan)
    bh_h = (l_min_h - l_max_h).abs().replace(0.0, np.nan)
    t_ov_h = (np.minimum(u_max_h, u_max_h.shift(1)) - np.maximum(u_min_h, u_min_h.shift(1))).clip(lower=0.0) / th_h
    b_ov_h = (np.minimum(l_min_h, l_min_h.shift(1)) - np.maximum(l_max_h, l_max_h.shift(1))).clip(lower=0.0) / bh_h
    ov_smooth_h = ta.sma(((t_ov_h.fillna(0.0) + b_ov_h.fillna(0.0)) * 0.5).clip(0.0, 1.0), 3)
    step_slope_h = ((u_max_h + l_max_h) * 0.5).diff()

    raw_pairs: dict[str, tuple[pd.Series, pd.Series]] = {
        "htf_ema50": (c > ema50, c < ema50),
        "htf_ema200": (c > ema200, c < ema200),
        "htf_ema20_50": (ema20 > ema50, ema20 < ema50),
        "htf_supertrend": (st_dir < 0, st_dir > 0),
        "htf_adx20": ((adx14 > 20.0) & (ema20 > ema50), (adx14 > 20.0) & (ema20 < ema50)),
        "htf_artemis": (art_bull, art_bear),
        "htf_alf": (alf_s > alf_s.shift(1), alf_s < alf_s.shift(1)),
        "htf_pkama": (pkama_s > pkama_s.shift(1), pkama_s < pkama_s.shift(1)),
        "htf_kama_cloud": (kama_fast > kama_slow, kama_fast < kama_slow),
        "htf_dyn_channel": ((lrc10 > lrc10.shift(5)) & (c > sma20_htf), (lrc10 < lrc10.shift(5)) & (c < sma20_htf)),
        "htf_channel_step": ((ov_smooth_h < 0.62) & (step_slope_h > 0), (ov_smooth_h < 0.62) & (step_slope_h < 0)),
    }

    for fid, (b_ser, s_ser) in raw_pairs.items():
        masks[fid] = (
            _align_htf_bool_zero_lookahead(df, base_tf, src, htf_tf, b_ser),
            _align_htf_bool_zero_lookahead(df, base_tf, src, htf_tf, s_ser),
        )
    return masks


def apply_htf_filter_to_signals(
    signals: dict[str, pd.Series],
    df: pd.DataFrame,
    base_tf: str,
    htf_tf: str | None,
    htf_filter_id: str | None,
    htf_df: pd.DataFrame | None = None,
) -> dict[str, pd.Series]:
    """Gate long_entry / short_entry with a zero-lookahead HTF trend filter (exits untouched)."""
    if not htf_filter_id or htf_filter_id in ("none", "htf_none", "off", "auto"):
        return signals
    cands = resolve_htf_candidates(base_tf, htf_tf or "auto")
    if not cands:
        return signals
    chosen_htf = cands[0]
    masks = compute_htf_trend_masks(df, base_tf, chosen_htf, htf_df=htf_df)
    bull_mask, bear_mask = masks.get(htf_filter_id, (None, None))
    if bull_mask is None:
        return signals
    return {
        "long_entry": signals["long_entry"].fillna(False).astype(bool) & bull_mask,
        "short_entry": signals["short_entry"].fillna(False).astype(bool) & bear_mask,
        "long_exit": signals["long_exit"],
        "short_exit": signals["short_exit"],
    }


def split_dataframe(df: pd.DataFrame, train_pct: int = 100) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Split a time-ordered OHLCV DataFrame into In-Sample (train) and Out-of-Sample (test)."""
    if train_pct >= 100 or len(df) < 40:
        return df, None
    pct = max(20, min(95, int(train_pct)))
    idx = int(len(df) * pct / 100.0)
    idx = max(20, min(len(df) - 10, idx))
    return df.iloc[:idx].reset_index(drop=True), df.iloc[idx:].reset_index(drop=True)


def run_backtest_with_split(
    df: pd.DataFrame,
    signals: dict[str, pd.Series],
    cfg: BacktestConfig,
    train_pct: int = 100,
) -> dict[str, Any]:
    """Run full backtest, plus optional In-Sample / Out-of-Sample split metrics."""
    full = run_backtest(df, signals, cfg)
    if train_pct >= 100 or len(df) < 40:
        return {**full, "split": None}

    pct = max(20, min(95, int(train_pct)))
    cut = max(20, min(len(df) - 10, int(len(df) * pct / 100.0)))

    df_is = df.iloc[:cut].reset_index(drop=True)
    df_oos = df.iloc[cut:].reset_index(drop=True)
    sig_is = {k: v.iloc[:cut].reset_index(drop=True) for k, v in signals.items()}
    sig_oos = {k: v.iloc[cut:].reset_index(drop=True) for k, v in signals.items()}

    bt_is = run_backtest(df_is, sig_is, cfg)
    bt_oos = run_backtest(df_oos, sig_oos, cfg)

    return {
        **full,
        "split": {
            "train_pct": pct,
            "is_bars": len(df_is),
            "oos_bars": len(df_oos),
            "split_time": int(df_oos["time"].iloc[0]),
            "in_sample": bt_is["metrics"],
            "out_of_sample": bt_oos["metrics"],
        },
    }


def _expand_range(spec: Any) -> list[Any]:
    """Convert {min, max, step} or list into a concrete list of values."""
    if isinstance(spec, list):
        return spec
    if isinstance(spec, dict) and "min" in spec and "max" in spec:
        lo = float(spec["min"])
        hi = float(spec["max"])
        step = max(float(spec.get("step", 1)), 1e-6)
        is_int = (
            float(lo).is_integer()
            and float(hi).is_integer()
            and float(step).is_integer()
        )
        vals = []
        cur = lo
        while cur <= hi + 1e-9 and len(vals) < 30:
            vals.append(int(round(cur)) if is_int else round(cur, 4))
            cur += step
        return vals or [lo]
    return [spec]


def run_grid_search(
    script: LoadedScript,
    df: pd.DataFrame,
    symbol: str,
    provider: str,
    timeframe: str,
    base_inputs: dict[str, Any],
    param_ranges: dict[str, Any],
    cfg: BacktestConfig,
    train_pct: int = 70,
    rank_by: str = "sharpe_ratio",
    max_combos: int = 60,
) -> dict[str, Any]:
    """Run grid search over strategy inputs with In-Sample / Out-of-Sample validation."""
    keys = list(param_ranges.keys())
    expanded = [_expand_range(param_ranges[k]) for k in keys]
    all_combos = list(itertools.product(*expanded))[:max_combos]

    # Shared MTF cache across all combos for speed
    mtf_cache: dict[str, pd.DataFrame] = {}
    results: list[dict[str, Any]] = []

    for combo in all_combos:
        overrides = dict(base_inputs)
        combo_dict: dict[str, Any] = {}
        for k, v in zip(keys, combo):
            overrides[k] = v
            combo_dict[k] = v

        resolved = resolve_inputs(script.inputs, overrides)
        ctx = ScriptContext(
            df=df,
            symbol=symbol,
            provider=provider,
            timeframe=timeframe,
            inputs=resolved,
            overlay=True,
            mtf_cache=mtf_cache,
        )
        signals = script.module.generate_signals(ctx)
        bt = run_backtest_with_split(df, signals, cfg, train_pct=train_pct)
        row: dict[str, Any] = {
            "params": combo_dict,
            "metrics": bt["metrics"],
            "in_sample": bt["split"]["in_sample"] if bt["split"] else bt["metrics"],
            "out_of_sample": bt["split"]["out_of_sample"] if bt["split"] else None,
        }
        results.append(row)

    sort_key = rank_by if rank_by in ("sharpe_ratio", "profit_factor", "net_profit_pct", "win_rate_pct") else "sharpe_ratio"
    results.sort(
        key=lambda r: float((r["in_sample"] or r["metrics"]).get(sort_key, -9999.0)),
        reverse=True,
    )

    return {
        "strategy_id": script.id,
        "symbol": symbol,
        "timeframe": timeframe,
        "train_pct": train_pct,
        "tested_combos": len(results),
        "rank_by": sort_key,
        "results": results,
    }


def get_ollama_status() -> dict[str, Any]:
    """Check whether a local Ollama instance is reachable and list available models."""
    try:
        req = urllib.request.Request(f"{OLLAMA_BASE_URL}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        return {"online": True, "url": OLLAMA_BASE_URL, "models": models}
    except Exception:
        return {"online": False, "url": OLLAMA_BASE_URL, "models": []}


STRATEGY_SYSTEM_PROMPT = """Tu es un ingénieur quantitatif expert en Python pour la plateforme locale ArtemisView.
Quand l'utilisateur te demande une nouvelle stratégie ou une amélioration, génère un fichier Python complet respectant STRICTEMENT cette API :

from __future__ import annotations
import pandas as pd
import numpy as np
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "ma_strategie"
NAME = "Nom lisible"
DESCRIPTION = "Courte description"

INPUTS = [
    Input("length", "Période", "int", 14, min=2, max=200),
]

def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    # primitives disponibles dans `ta`: sma, ema, rma, rsi, atr, tr, stdev, highest, lowest, stoch, linreg, supertrend, crossover, crossunder, barssince, macd, bbands, nz, change, mom
    # multi-timeframe sans lookahead: ctx.security("4h", lambda d: ta.rsi(d["close"], 14))
    long_entry = pd.Series(False, index=ctx.df.index)
    short_entry = pd.Series(False, index=ctx.df.index)
    long_exit = pd.Series(False, index=ctx.df.index)
    short_exit = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": long_entry,
        "short_entry": short_entry,
        "long_exit": long_exit,
        "short_exit": short_exit,
    }

Mets le code Python final dans un seul bloc ```python ... ```. Réponds en français, de manière concise et technique.
"""


def generate_ai_strategy(
    model: str,
    prompt: str,
    context_summary: str = "",
) -> dict[str, Any]:
    full_prompt = prompt.strip()
    if context_summary.strip():
        full_prompt = f"Contexte / Résultats récents :\n{context_summary.strip()}\n\nDemande :\n{full_prompt}"

    payload = json.dumps(
        {
            "model": model,
            "system": STRATEGY_SYSTEM_PROMPT,
            "prompt": full_prompt,
            "stream": False,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{OLLAMA_BASE_URL}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    reply = str(data.get("response", ""))
    code_match = re.search(r"```python\s*(.*?)```", reply, flags=re.DOTALL | re.IGNORECASE)
    extracted_code = code_match.group(1).strip() if code_match else None
    return {
        "model": model,
        "reply": reply,
        "code": extracted_code,
    }


def save_generated_strategy(filename: str, code: str) -> Path:
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", filename.replace(".py", "").strip()).lower()
    if not safe_name:
        safe_name = "ai_strategy"
    if safe_name.startswith("_"):
        safe_name = "ai" + safe_name
    target = STRATEGIES_DIR / f"{safe_name}.py"
    compile(code, str(target), "exec")
    target.write_text(code, encoding="utf-8")
    return target


def run_auto_discovery(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    cfg: BacktestConfig,
    train_pct: int = 70,
    min_trades: int = 50,
    min_oos_sharpe: float = 0.2,
    min_oos_pf: float = 1.1,
    max_dd_pct: float = 80.0,
    max_results: int = 25,
    mode: str = "long_only",  # "long_only" | "short_only" | "both"
    locked_entry: str | None = None,
    locked_filter: str | None = None,
    locked_exit: str | None = None,
    on_progress: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """
    Precompute modular entry triggers, regime filters, and exit triggers once,
    then evaluate all permutations with IS/OOS validation and user quality filters.
    """
    close = df["close"]
    high = df["high"]
    low = df["low"]
    empty = pd.Series(False, index=df.index)

    # Precompute base indicators once
    ema9 = ta.ema(close, 9)
    ema21 = ta.ema(close, 21)
    ema12 = ta.ema(close, 12)
    ema26 = ta.ema(close, 26)
    ema20 = ta.ema(close, 20)
    ema50 = ta.ema(close, 50)
    ema100 = ta.ema(close, 100)
    ema200 = ta.ema(close, 200)
    sma200 = ta.sma(close, 200)
    sma250 = ta.sma(close, 250)
    rsi2 = ta.rsi(close, 2)
    rsi14 = ta.rsi(close, 14)
    stoch14 = ta.stoch(close, high, low, 14)
    tenkan = (ta.highest(high, 9) + ta.lowest(low, 9)) * 0.5
    kijun = (ta.highest(high, 26) + ta.lowest(low, 26)) * 0.5
    vol_s = df["volume"]
    vol_sma20 = ta.sma(vol_s, 20)
    obv = (np.sign(close.diff().fillna(0.0)) * vol_s).cumsum()
    obv_hi20 = ta.highest(obv, 20).shift(1)
    atr_pct = ta.atr(high, low, close, 14) / close.replace(0.0, np.nan)
    bb_basis, _bb_up, bb_low = ta.bbands(close, 20, 2.0)
    _kc_b, kc_up, _kc_lo = ta.keltner(high, low, close, 20, 1.5)
    macd_l, macd_s, _ = ta.macd(close, 12, 26, 9)
    _st, st_dir = ta.supertrend(high, low, close, 3.0, 10)
    adx14 = ta.adx(high, low, close, 14)
    chop14 = ta.choppiness(high, low, close, 14)
    er20 = ta.efficiency_ratio(close, 20)
    cci20 = ta.cci(high, low, close, 20)
    mfi14 = ta.mfi(high, low, close, df["volume"], 14)
    wr14 = ta.willr(high, low, close, 14)
    roc12 = ta.roc(close, 12)
    don20_hi = ta.highest(high, 20).shift(1)
    don55_hi = ta.highest(high, 55).shift(1)
    don10_lo = ta.lowest(low, 10).shift(1)
    don20_lo = ta.lowest(low, 20).shift(1)

    entries: list[tuple[str, str, pd.Series]] = [
        ("ema_9_21", "EMA 9/21 Cross", ta.crossover(ema9, ema21)),
        ("ema_12_26", "EMA 12/26 Cross", ta.crossover(ema12, ema26)),
        ("ema_20_50", "EMA 20/50 Cross", ta.crossover(ema20, ema50)),
        ("ema_50_200", "Golden Cross EMA 50/200", ta.crossover(ema50, ema200)),
        ("don_20", "Donchian 20 Breakout", close > don20_hi),
        ("don_55", "Donchian 55 Breakout", close > don55_hi),
        ("kc_up", "Keltner Upper Break", close > kc_up),
        ("supertrend", "Supertrend(3,10) Bull", (st_dir < 0) & (st_dir.shift(1) > 0)),
        ("ichi_tk", "Ichimoku Tenkan/Kijun", ta.crossover(tenkan, kijun)),
        ("macd", "MACD(12,26,9) Cross", ta.crossover(macd_l, macd_s)),
        ("rsi_35", "RSI(14) < 35 Pullback", rsi14 < 35.0),
        ("rsi2_connors", "RSI(2) Connors < 10", rsi2 < 10.0),
        ("stoch_os", "Stochastic(14) < 25", ta.crossover(stoch14, 25.0)),
        ("bb_low", "BB(20,2) Lower Touch", close < bb_low),
        ("cci_os", "CCI(20) < -100", cci20 < -100.0),
        ("wr_os", "Williams %R < -80", wr14 < -80.0),
        ("roc_mom", "ROC(12) > +5%", roc12 > 5.0),
        ("vol_break", "Volume Spike Breakout", (close > don20_hi) & (vol_s > vol_sma20 * 1.5)),
        ("obv_break", "OBV Trend Breakout", obv > obv_hi20),
    ]

    # Optionally include Artemis Momentum bricks
    try:
        from .config import INDICATORS_DIR

        art_path = INDICATORS_DIR / "artemis_momentum.py"
        if art_path.exists():
            art_ctx = ScriptContext(df=df, symbol=symbol, provider="binance", timeframe=timeframe, inputs={})
            art_res = sandbox.execute(art_path, "indicator", "compute_artemis_core", art_ctx,
                expected_digest=__import__("hashlib").sha256(art_path.read_bytes()).hexdigest())
            entries.append(("art_bull", "Artemis BULL", art_res["bull_final"]))
            entries.append(("art_div", "Artemis BULL DIV", art_res["bull_div"]))
    except Exception:
        pass

    filters: list[tuple[str, str, pd.Series]] = [
        ("none", "Aucun filtre", pd.Series(True, index=df.index)),
        ("sma200", "Close > SMA(200)", close > sma200),
        ("ema100", "Close > EMA(100)", close > ema100),
        ("weekly_up", "Tendance Longue (>SMA250)", close > sma250),
        ("rsi50", "RSI(14) > 50", rsi14 > 50.0),
        ("mfi50", "MFI(14) > 50", mfi14 > 50.0),
        ("vol_confirm", "Volume > SMA(20)", vol_s > vol_sma20),
        ("low_vol", "Volatilité calme (<5%)", atr_pct < 0.05),
        ("adx20", "ADX(14) > 20", adx14 > 20.0),
        ("adx25", "ADX(14) > 25", adx14 > 25.0),
        ("chop52", "CHOP(14) < 52", chop14 < 52.0),
        ("er25", "ER(20) > 0.25", er20 > 0.25),
    ]

    exits: list[tuple[str, str, pd.Series, float | None]] = [
        ("ema_9_21_x", "EMA 9/21 Crossunder", ta.crossunder(ema9, ema21), None),
        ("ema_20_50_x", "EMA 20/50 Crossunder", ta.crossunder(ema20, ema50), None),
        ("ema_50_200_x", "Death Cross EMA 50/200", ta.crossunder(ema50, ema200), None),
        ("don_10_lo", "Donchian 10 Low", close < don10_lo, None),
        ("don_20_lo", "Donchian 20 Low", close < don20_lo, None),
        ("supertrend_x", "Supertrend Bear", st_dir > 0, None),
        ("ichi_tk_x", "Ichimoku TK Bear", ta.crossunder(tenkan, kijun), None),
        ("rsi_70", "RSI(14) > 70", rsi14 > 70.0, None),
        ("stoch_ob", "Stochastic(14) > 80", stoch14 > 80.0, None),
        ("cci_ob", "CCI(20) > 100", cci20 > 100.0, None),
        ("wr_ob", "Williams %R > -20", wr14 > -20.0, None),
        ("bb_mid", "BB(20) Basis", close >= bb_basis, None),
        ("trail_8", "Trailing Stop 8%", empty, 8.0),
        ("trail_12", "Trailing Stop 12%", empty, 12.0),
        ("trail_18", "Trailing Stop 18%", empty, 18.0),
    ]

    if locked_entry and locked_entry != "auto":
        entries = [e for e in entries if e[0] == locked_entry]
        if not entries:
            raise ValueError(f"Entrée inconnue ou indisponible : {locked_entry}")
    if locked_filter and locked_filter != "auto":
        filters = [f for f in filters if f[0] == locked_filter]
        if not filters:
            raise ValueError(f"Filtre inconnu : {locked_filter}")
    if locked_exit and locked_exit != "auto":
        exits = [x for x in exits if x[0] == locked_exit]
        if not exits:
            raise ValueError(f"Sortie inconnue : {locked_exit}")

    tasks: list[tuple[str, str, str, str, str, str, pd.Series, pd.Series, float | None, pd.Series]] = []
    for e_id, e_lbl, e_sig in entries:
        for f_id, f_lbl, f_sig in filters:
            combined_entry = e_sig & f_sig
            if int(combined_entry.sum()) < max(5, min_trades // 2):
                continue
            for x_id, x_lbl, x_sig, trail in exits:
                tasks.append((e_id, e_lbl, f_id, f_lbl, x_id, x_lbl, combined_entry, x_sig, trail, f_sig))

    total_est = max(1, len(tasks))
    tested = 0
    passed: list[dict[str, Any]] = []

    def _eval_one(task: tuple[str, str, str, str, str, str, pd.Series, pd.Series, float | None, pd.Series]) -> dict[str, Any] | None:
        if cancel_event and cancel_event.is_set():
            return None
        e_id, e_lbl, f_id, f_lbl, x_id, x_lbl, combined_entry, x_sig, trail, f_sig = task
        run_cfg = BacktestConfig(
            initial_capital=cfg.initial_capital,
            position_size_mode=cfg.position_size_mode,
            position_size_value=cfg.position_size_value,
            fee_pct=cfg.fee_pct,
            slippage_pct=cfg.slippage_pct,
            fill_on=cfg.fill_on,
            allow_short=mode in ("short_only", "both"),
            stop_loss_pct=cfg.stop_loss_pct,
            take_profit_pct=cfg.take_profit_pct,
            trailing_stop_pct=trail if trail is not None else cfg.trailing_stop_pct,
            atr_sl_mult=cfg.atr_sl_mult,
            atr_tp_mult=cfg.atr_tp_mult,
            risk_per_trade_pct=cfg.risk_per_trade_pct,
        )
        if mode == "short_only":
            sig_dict = {"long_entry": empty, "short_entry": combined_entry, "long_exit": empty, "short_exit": x_sig}
        elif mode == "both":
            sig_dict = {"long_entry": combined_entry, "short_entry": x_sig, "long_exit": x_sig, "short_exit": combined_entry}
        else:
            sig_dict = {"long_entry": combined_entry, "short_entry": empty, "long_exit": x_sig, "short_exit": empty}

        bt = run_backtest_with_split(df, sig_dict, run_cfg, train_pct=train_pct)
        m = bt["metrics"]
        oos = bt["split"]["out_of_sample"] if bt["split"] else m
        is_m = bt["split"]["in_sample"] if bt["split"] else m

        if m["total_trades"] < min_trades:
            return None
        if m["max_drawdown_pct"] > max_dd_pct:
            return None
        if is_m["sharpe_ratio"] < min_oos_sharpe or oos["sharpe_ratio"] < min_oos_sharpe:
            return None
        if is_m["profit_factor"] < min_oos_pf or oos["profit_factor"] < min_oos_pf:
            return None

        return {
            "entry_id": e_id,
            "entry_label": e_lbl,
            "filter_id": f_id,
            "filter_label": f_lbl,
            "exit_id": x_id,
            "exit_label": x_lbl,
            "trailing_stop_pct": trail,
            "metrics": m,
            "in_sample": is_m,
            "out_of_sample": oos,
        }

    workers = min(8, max(2, os.cpu_count() or 4))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_eval_one, t): t for t in tasks}
        for fut in as_completed(futures):
            tested += 1
            if on_progress and (tested % 20 == 0 or tested == total_est):
                t = futures[fut]
                on_progress(tested, total_est, f"{t[1]} + {t[3]} → {t[5]}")
            res = fut.result()
            if res is not None:
                passed.append(res)

    passed.sort(
        key=lambda r: (
            min(r["in_sample"]["sharpe_ratio"], r["out_of_sample"]["sharpe_ratio"]),
            r["metrics"].get("algo_score", 0),
        ),
        reverse=True,
    )

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "bars": len(df),
        "tested_combos": tested,
        "matched_count": len(passed),
        "results": passed[:max_results],
    }


def build_discovered_strategy_code(
    entry_id: str,
    filter_id: str,
    exit_id: str,
    profile: str | None = None,
    htf_tf: str | None = None,
    htf_filter_id: str | None = None,
    filter2_id: str | None = None,
    mode: str = "long_only",
    risk: dict[str, float | None] | None = None,
) -> tuple[str, str]:
    """Generate a clean standalone Python strategy file for a discovered permutation."""
    use_htf = bool(htf_tf and htf_filter_id and htf_filter_id not in ("none", "htf_none", "off", "auto"))
    htf_suffix = f"_{htf_tf}_{htf_filter_id}" if use_htf else ""
    if mode not in ("long_only", "short_only", "both"):
        raise ValueError(f"Mode inconnu : {mode}")
    if filter2_id not in (None, "none", "chop52", "adx20", "er25", "rsi50"):
        raise ValueError(f"Second filtre inconnu : {filter2_id}")
    extra_suffix = (f"_{filter2_id}" if filter2_id and filter2_id != "none" else "")
    extra_suffix += f"_{mode}" if mode != "long_only" else ""
    if risk:
        import hashlib
        extra_suffix += "_r" + hashlib.sha256(json.dumps(risk, sort_keys=True).encode()).hexdigest()[:10]
    strat_id = f"auto_{entry_id}_{filter_id}_{exit_id}{htf_suffix}{extra_suffix}"
    entry_map = {
        "ema_9_21": "ta.crossover(ta.ema(ctx.close, 9), ta.ema(ctx.close, 21))",
        "ema_12_26": "ta.crossover(ta.ema(ctx.close, 12), ta.ema(ctx.close, 26))",
        "ema_20_50": "ta.crossover(ta.ema(ctx.close, 20), ta.ema(ctx.close, 50))",
        "ema_50_200": "ta.crossover(ta.ema(ctx.close, 50), ta.ema(ctx.close, 200))",
        "don_20": "ctx.close > ta.highest(ctx.high, 20).shift(1)",
        "don_55": "ctx.close > ta.highest(ctx.high, 55).shift(1)",
        "kc_up": "ctx.close > ta.keltner(ctx.high, ctx.low, ctx.close, 20, 1.5)[1]",
        "supertrend": "(ta.supertrend(ctx.high, ctx.low, ctx.close, 3.0, 10)[1] < 0) & (ta.supertrend(ctx.high, ctx.low, ctx.close, 3.0, 10)[1].shift(1) > 0)",
        "ichi_tk": "ta.crossover((ta.highest(ctx.high, 9) + ta.lowest(ctx.low, 9)) * 0.5, (ta.highest(ctx.high, 26) + ta.lowest(ctx.low, 26)) * 0.5)",
        "macd": "ta.crossover(ta.macd(ctx.close, 12, 26, 9)[0], ta.macd(ctx.close, 12, 26, 9)[1])",
        "rsi_35": "ta.rsi(ctx.close, 14) < 35.0",
        "rsi2_connors": "ta.rsi(ctx.close, 2) < 10.0",
        "stoch_os": "ta.crossover(ta.stoch(ctx.close, ctx.high, ctx.low, 14), 25.0)",
        "bb_low": "ctx.close < ta.bbands(ctx.close, 20, 2.0)[2]",
        "cci_os": "ta.cci(ctx.high, ctx.low, ctx.close, 20) < -100.0",
        "wr_os": "ta.willr(ctx.high, ctx.low, ctx.close, 14) < -80.0",
        "roc_mom": "ta.roc(ctx.close, 12) > 5.0",
        "vol_break": "(ctx.close > ta.highest(ctx.high, 20).shift(1)) & (ctx.volume > ta.sma(ctx.volume, 20) * 1.5)",
        "obv_break": "((ctx.close.diff().fillna(0.0).apply(lambda v: 1.0 if v > 0 else (-1.0 if v < 0 else 0.0)) * ctx.volume).cumsum()) > ta.highest((ctx.close.diff().fillna(0.0).apply(lambda v: 1.0 if v > 0 else (-1.0 if v < 0 else 0.0)) * ctx.volume).cumsum(), 20).shift(1)",
        "art_bull": "_artemis_signal(ctx, 'bull_final')",
        "art_div": "_artemis_signal(ctx, 'bull_div')",
    }
    filter_map = {
        "none": "pd.Series(True, index=ctx.df.index)",
        "sma200": "ctx.close > ta.sma(ctx.close, 200)",
        "ema100": "ctx.close > ta.ema(ctx.close, 100)",
        "weekly_up": "ctx.close > ta.sma(ctx.close, 250)",
        "rsi50": "ta.rsi(ctx.close, 14) > 50.0",
        "mfi50": "ta.mfi(ctx.high, ctx.low, ctx.close, ctx.volume, 14) > 50.0",
        "vol_confirm": "ctx.volume > ta.sma(ctx.volume, 20)",
        "low_vol": "(ta.atr(ctx.high, ctx.low, ctx.close, 14) / ctx.close.replace(0.0, float('nan'))) < 0.05",
        "adx20": "ta.adx(ctx.high, ctx.low, ctx.close, 14) > 20.0",
        "adx25": "ta.adx(ctx.high, ctx.low, ctx.close, 14) > 25.0",
        "chop52": "ta.choppiness(ctx.high, ctx.low, ctx.close, 14) < 52.0",
        "er25": "ta.efficiency_ratio(ctx.close, 20) > 0.25",
    }
    exit_map = {
        "ema_9_21_x": "ta.crossunder(ta.ema(ctx.close, 9), ta.ema(ctx.close, 21))",
        "ema_20_50_x": "ta.crossunder(ta.ema(ctx.close, 20), ta.ema(ctx.close, 50))",
        "ema_50_200_x": "ta.crossunder(ta.ema(ctx.close, 50), ta.ema(ctx.close, 200))",
        "don_10_lo": "ctx.close < ta.lowest(ctx.low, 10).shift(1)",
        "don_20_lo": "ctx.close < ta.lowest(ctx.low, 20).shift(1)",
        "supertrend_x": "ta.supertrend(ctx.high, ctx.low, ctx.close, 3.0, 10)[1] > 0",
        "ichi_tk_x": "ta.crossunder((ta.highest(ctx.high, 9) + ta.lowest(ctx.low, 9)) * 0.5, (ta.highest(ctx.high, 26) + ta.lowest(ctx.low, 26)) * 0.5)",
        "rsi_70": "ta.rsi(ctx.close, 14) > 70.0",
        "stoch_ob": "ta.stoch(ctx.close, ctx.high, ctx.low, 14) > 80.0",
        "cci_ob": "ta.cci(ctx.high, ctx.low, ctx.close, 20) > 100.0",
        "wr_ob": "ta.willr(ctx.high, ctx.low, ctx.close, 14) > -20.0",
        "bb_mid": "ctx.close >= ta.bbands(ctx.close, 20, 2.0)[0]",
        "trail_8": "pd.Series(False, index=ctx.df.index)",
        "trail_12": "pd.Series(False, index=ctx.df.index)",
        "trail_18": "pd.Series(False, index=ctx.df.index)",
    }

    inputs_lines: list[str] = []
    if entry_id in ("ema_9_21", "ema_12_26", "ema_20_50"):
        f_def, s_def = (9, 21) if entry_id == "ema_9_21" else (12, 26) if entry_id == "ema_12_26" else (20, 50)
        inputs_lines.append(f'    Input("fast", "Fast EMA", "int", {f_def}, min=2, max=100),')
        inputs_lines.append(f'    Input("slow", "Slow EMA", "int", {s_def}, min=5, max=300),')
        entry_expr = 'ta.crossover(ta.ema(ctx.close, int(ctx.inputs["fast"])), ta.ema(ctx.close, int(ctx.inputs["slow"])))'
    elif entry_id == "kc_up":
        inputs_lines.append('    Input("kc_len", "Keltner Length", "int", 20, min=5, max=100),')
        inputs_lines.append('    Input("kc_mult", "Keltner Mult", "float", 1.5, min=0.5, max=4.0, step=0.25),')
        entry_expr = 'ctx.close > ta.keltner(ctx.high, ctx.low, ctx.close, int(ctx.inputs["kc_len"]), float(ctx.inputs["kc_mult"]))[1]'
    elif entry_id in ("don_20", "don_55"):
        d_def = 20 if entry_id == "don_20" else 55
        inputs_lines.append(f'    Input("don_len", "Donchian Length", "int", {d_def}, min=5, max=150),')
        entry_expr = 'ctx.close > ta.highest(ctx.high, int(ctx.inputs["don_len"])).shift(1)'
    elif entry_id == "supertrend":
        inputs_lines.append('    Input("st_factor", "Supertrend Factor", "float", 3.0, min=1.0, max=6.0, step=0.5),')
        inputs_lines.append('    Input("st_period", "Supertrend ATR", "int", 10, min=3, max=50),')
        entry_expr = '(ta.supertrend(ctx.high, ctx.low, ctx.close, float(ctx.inputs["st_factor"]), int(ctx.inputs["st_period"]))[1] < 0) & (ta.supertrend(ctx.high, ctx.low, ctx.close, float(ctx.inputs["st_factor"]), int(ctx.inputs["st_period"]))[1].shift(1) > 0)'
    elif entry_id == "rsi_35":
        inputs_lines.append('    Input("rsi_os", "RSI Oversold", "int", 35, min=10, max=50),')
        entry_expr = 'ta.rsi(ctx.close, 14) < float(ctx.inputs["rsi_os"])'
    elif entry_id == "bb_low":
        inputs_lines.append('    Input("bb_len", "BB Length", "int", 20, min=5, max=100),')
        inputs_lines.append('    Input("bb_mult", "BB Mult", "float", 2.0, min=1.0, max=4.0, step=0.25),')
        entry_expr = 'ctx.close < ta.bbands(ctx.close, int(ctx.inputs["bb_len"]), float(ctx.inputs["bb_mult"]))[2]'
    else:
        if entry_id not in entry_map:
            raise ValueError(f"Entrée inconnue : {entry_id}")
        entry_expr = entry_map[entry_id]

    if filter_id == "sma200":
        inputs_lines.append('    Input("trend_len", "Trend SMA Length", "int", 200, min=50, max=400),')
        filter_expr = 'ctx.close > ta.sma(ctx.close, int(ctx.inputs["trend_len"]))'
    elif filter_id == "ema100":
        inputs_lines.append('    Input("trend_len", "Trend EMA Length", "int", 100, min=30, max=300),')
        filter_expr = 'ctx.close > ta.ema(ctx.close, int(ctx.inputs["trend_len"]))'
    elif filter_id in ("adx20", "adx25"):
        adx_def = 20.0 if filter_id == "adx20" else 25.0
        inputs_lines.append(f'    Input("adx_min", "ADX Min", "float", {adx_def}, min=5.0, max=50.0, step=1.0),')
        filter_expr = 'ta.adx(ctx.high, ctx.low, ctx.close, 14) > float(ctx.inputs["adx_min"])'
    elif filter_id == "chop52":
        inputs_lines.append('    Input("chop_max", "CHOP Max", "float", 52.0, min=30.0, max=70.0, step=1.0),')
        filter_expr = 'ta.choppiness(ctx.high, ctx.low, ctx.close, 14) < float(ctx.inputs["chop_max"])'
    elif filter_id == "er25":
        inputs_lines.append('    Input("er_min", "ER Min", "float", 0.25, min=0.05, max=0.8, step=0.05),')
        filter_expr = 'ta.efficiency_ratio(ctx.close, 20) > float(ctx.inputs["er_min"])'
    else:
        if filter_id not in filter_map:
            raise ValueError(f"Filtre inconnu : {filter_id}")
        filter_expr = filter_map[filter_id]

    if exit_id in ("ema_9_21_x", "ema_20_50_x"):
        ef, es = (9, 21) if exit_id == "ema_9_21_x" else (20, 50)
        inputs_lines.append(f'    Input("exit_fast", "Exit Fast EMA", "int", {ef}, min=2, max=100),')
        inputs_lines.append(f'    Input("exit_slow", "Exit Slow EMA", "int", {es}, min=5, max=200),')
        exit_expr = 'ta.crossunder(ta.ema(ctx.close, int(ctx.inputs["exit_fast"])), ta.ema(ctx.close, int(ctx.inputs["exit_slow"])))'
    else:
        if exit_id not in exit_map:
            raise ValueError(f"Sortie inconnue : {exit_id}")
        exit_expr = exit_map[exit_id]
    inputs_block = "[\n" + "\n".join(inputs_lines) + "\n]" if inputs_lines else "[]"

    profile_line = f'PROFILE = "{profile}"\n' if profile else ""
    htf_name_tag = f" [HTF {htf_tf}:{htf_filter_id.replace('htf_', '')}]" if use_htf and htf_filter_id else ""
    htf_desc_tag = f", HTF={htf_tf}({htf_filter_id})" if use_htf else ""

    if use_htf and htf_filter_id not in HTF_FILTER_LABELS:
        raise ValueError(f"Filtre HTF inconnu : {htf_filter_id}")
    htf_code_block = f'    entry = ({entry_expr}) & ({filter_expr})'

    code = f'''"""Stratégie générée par l'Explorateur Auto du Labo ({strat_id})."""

from __future__ import annotations

import pandas as pd

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext
from app.lab_engine import _candidate_signals, _artemis_signal

ID = "{strat_id}"
NAME = "[Auto] {entry_id} + {filter_id} -> {exit_id}{htf_name_tag}"
DESCRIPTION = "Découverte automatique par permutation (Entry={entry_id}, Filter={filter_id}, Exit={exit_id}{htf_desc_tag})."
{profile_line}INPUTS = {inputs_block}
BACKTEST_DEFAULTS = {dict(risk or {})!r}
BACKTEST_MODE = {mode!r}


def _base_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
{htf_code_block}
    exit_sig = {exit_expr}
    empty = pd.Series(False, index=ctx.df.index)
    return {{
        "long_entry": entry,
        "short_entry": empty,
        "long_exit": exit_sig,
        "short_exit": empty,
    }}


generate_signals = _candidate_signals(_base_signals, {filter2_id!r}, {mode!r}, {htf_tf!r}, {htf_filter_id!r})
'''
    return strat_id, code


def run_walk_forward(
    script: LoadedScript,
    df: pd.DataFrame,
    symbol: str,
    provider: str,
    timeframe: str,
    inputs: dict[str, Any],
    cfg: BacktestConfig,
    folds: int = 5,
    train_ratio: float = 0.7,
) -> dict[str, Any]:
    """Rolling Walk-Forward validation across `folds` sequential windows."""
    n = len(df)
    if n < 120:
        return {"folds": [], "avg_oos_sharpe": 0.0, "avg_oos_profit_pct": 0.0}

    resolved = resolve_inputs(script.inputs, inputs)
    # Select a small neighbourhood of the first tunable numeric input per fold.
    variants = [resolved]
    for field in script.inputs:
        if field.type in ("int", "float"):
            step = field.step or (1 if field.type == "int" else .1)
            for direction in (-1, 1):
                variants.append(resolve_inputs(script.inputs, {**resolved, field.key: resolved[field.key]+direction*step}))
            break

    window_size = max(60, int(n / (1 + (folds - 1) * (1 - train_ratio))))
    results: list[dict[str, Any]] = []
    for f in range(folds):
        start = f * (n - window_size) // max(1, folds - 1) if folds > 1 else 0
        end = min(n, start + window_size)
        cut = start + int((end - start) * train_ratio)
        if cut - start < 20 or end - cut < 15:
            continue

        df_is = df.iloc[start:cut].reset_index(drop=True)
        df_oos = df.iloc[cut:end].reset_index(drop=True)
        from .script_sdk import cutoff
        from .market_data import candle_close_times
        def evaluate(frame, params, offset=0):
            token = cutoff.set(int(candle_close_times(frame.time, timeframe).iloc[-1]))
            try:
                ctx = ScriptContext(df=frame, symbol=symbol, provider=provider, timeframe=timeframe, inputs=params)
                signals = script.module.generate_signals(ctx)
                sliced = {k:v.iloc[offset:].reset_index(drop=True) for k,v in signals.items()}
                return run_backtest(frame.iloc[offset:].reset_index(drop=True), sliced, cfg)["metrics"]
            finally:
                cutoff.reset(token)
        m_is, chosen = max(((evaluate(df_is, v), v) for v in variants), key=lambda x:x[0]["sharpe_ratio"])
        m_oos = evaluate(df.iloc[start:end].reset_index(drop=True), chosen, cut-start)
        results.append(
            {
                "fold": f + 1, "inputs": chosen,
                "is_start": _fmt_date(int(df_is["time"].iloc[0])),
                "oos_start": _fmt_date(int(df_oos["time"].iloc[0])),
                "oos_end": _fmt_date(int(df_oos["time"].iloc[-1])),
                "is_profit_pct": m_is["net_profit_pct"],
                "is_sharpe": m_is["sharpe_ratio"],
                "oos_profit_pct": m_oos["net_profit_pct"],
                "oos_sharpe": m_oos["sharpe_ratio"],
                "oos_pf": m_oos["profit_factor"],
                "oos_max_dd": m_oos["max_drawdown_pct"],
                "oos_trades": m_oos["total_trades"],
            }
        )

    avg_sharpe = sum(r["oos_sharpe"] for r in results) / len(results) if results else 0.0
    avg_prof = sum(r["oos_profit_pct"] for r in results) / len(results) if results else 0.0
    return {
        "folds": results,
        "avg_oos_sharpe": round(avg_sharpe, 2),
        "avg_oos_profit_pct": round(avg_prof, 2),
    }


def run_monte_carlo(
    trades: list[dict[str, Any]],
    initial_capital: float = 10000.0,
    simulations: int = 500,
) -> dict[str, Any]:
    """Bootstrap account returns with replacement `simulations` times to estimate tail drawdown & return."""
    if not trades:
        return {"simulations": 0, "median_return_pct": 0.0, "p95_max_dd_pct": 0.0, "prob_profit_pct": 0.0}

    rng = np.random.default_rng(42)
    rets = np.array([float(t.get("account_return_pct", t["pnl_pct"])) / 100.0 for t in trades], dtype="float64")
    final_rets = np.empty(simulations, dtype="float64")
    max_dds = np.empty(simulations, dtype="float64")

    for s in range(simulations):
        perm = rng.choice(rets, size=len(rets), replace=True)
        eq = initial_capital * np.cumprod(1.0 + perm)
        peak = np.maximum.accumulate(np.insert(eq, 0, initial_capital))[1:]
        dd = np.max((peak - eq) / np.where(peak > 0, peak, 1.0)) * 100.0
        final_rets[s] = (eq[-1] / initial_capital - 1.0) * 100.0
        max_dds[s] = dd

    return {
        "simulations": simulations,
        "trades_count": len(trades),
        "median_return_pct": round(float(np.median(final_rets)), 2),
        "p5_return_pct": round(float(np.percentile(final_rets, 5)), 2),
        "p95_return_pct": round(float(np.percentile(final_rets, 95)), 2),
        "median_max_dd_pct": round(float(np.median(max_dds)), 2),
        "p95_max_dd_pct": round(float(np.percentile(max_dds, 95)), 2),
        "prob_profit_pct": round(float(np.mean(final_rets > 0) * 100.0), 1),
    }


def _fmt_date(ts: int) -> str:
    return pd.Timestamp(int(ts), unit="s", tz="UTC").strftime("%Y-%m-%d")


def create_strategy_variant(script: LoadedScript, variant_name: str, overrides: dict[str, Any]) -> Path:
    """Save a new strategy .py file with optimized default INPUTS."""
    code = script.path.read_text(encoding="utf-8")
    safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", variant_name.strip()).lower()
    if not safe_id:
        safe_id = f"{script.id}_opt"
    code = re.sub(r'^ID\s*=\s*["\'].*?["\']', f'ID = "{safe_id}"', code, flags=re.MULTILINE)
    code = re.sub(r'^NAME\s*=\s*["\'].*?["\']', f'NAME = "{variant_name}"', code, flags=re.MULTILINE)
    for k, v in overrides.items():
        val_repr = repr(v)
        # Replace default value in Input("key", "label", "type", DEFAULT, ...)
        pattern = rf'(Input\(\s*["\']{re.escape(k)}["\']\s*,\s*["\'][^"\']*["\']\s*,\s*["\'][^"\']*["\']\s*,\s*)([^,\)]+)'
        code = re.sub(pattern, rf'\g<1>{val_repr}', code)
    return save_generated_strategy(safe_id, code)


def _compute_robustness_score(
    is_m: dict[str, Any],
    oos_m: dict[str, Any],
    mtf_scores: dict[str, Any],
    mc: dict[str, Any] | None = None,
) -> int:
    """Compute composite robustness score out of 100."""
    # 1. OOS Sharpe (max 35)
    oos_s = max(0.0, float(oos_m.get("sharpe_ratio", 0.0)))
    s_part = min(35.0, oos_s * 22.0)

    # 2. IS <-> OOS consistency (max 20)
    is_s = max(0.1, float(is_m.get("sharpe_ratio", 0.1)))
    ratio = min(1.2, max(0.0, oos_s / is_s))
    c_part = min(20.0, ratio * 18.0)

    # 3. Multi-TF positive count (max 25)
    valid_tfs = [v for v in mtf_scores.values() if v is not None]
    pos_tfs = sum(1 for v in valid_tfs if float(v.get("profit_pct", 0.0)) > 0.0)
    m_part = (pos_tfs / max(1, len(valid_tfs))) * 25.0

    # 4. Drawdown control (max 20)
    dd = float((mc or {}).get("p95_max_dd_pct", oos_m.get("max_drawdown_pct", 100.0)))
    d_part = max(0.0, 20.0 * (1.0 - min(100.0, dd) / 100.0))

    return int(round(min(100.0, s_part + c_part + m_part + d_part)))


def run_auto_wizard(df_by_tf, symbol, primary_tf, cfg, train_pct=75, final_pct=20,
                    cross_asset_dfs=None, **options):
    from .script_sdk import cutoff
    from .market_data import candle_close_times
    from .db import get_db
    import time
    import json
    full = df_by_tf[primary_tf]
    full = full[candle_close_times(full.time, primary_tf) <= time.time()].reset_index(drop=True)
    if not 1 <= final_pct <= 80:
        raise ValueError("La période finale doit représenter entre 1 et 80 % des données")
    split = len(full) * (100 - final_pct) // 100
    if split < 40 or len(full) - split < 10 or not 1 <= train_pct < 100:
        raise ValueError("Historique insuffisant pour les trois périodes")
    start = int(full.time.iloc[split])
    end = int(candle_close_times(full.time, primary_tf).iloc[-1])
    def before(frame, tf):
        return frame[candle_close_times(frame.time, tf) <= start].reset_index(drop=True)
    token = cutoff.set(start)
    try:
        result = _select_wizard({tf: before(df, tf) for tf, df in df_by_tf.items()},
            symbol, primary_tf, cfg, train_pct=train_pct,
            cross_asset_dfs={sym: before(df, primary_tf) for sym, df in (cross_asset_dfs or {}).items()},
            **options)
    finally:
        cutoff.reset(token)
    if options.get("cancel_event") and options["cancel_event"].is_set():
        result["podium"] = []
    if not result["podium"]:
        return result
    champion = result["podium"][0]
    generate, inputs, config = champion.pop("_evaluation")
    for row in result["podium"]:
        row.pop("_evaluation", None)
    result["monte_carlo"] = champion["mc"]
    token = cutoff.set(end)
    try:
        signals = generate(ScriptContext(df=full, symbol=symbol, provider="auto", timeframe=primary_tf,
                                         inputs=inputs, mtf_cache=dict(df_by_tf)))
    finally:
        cutoff.reset(token)
    test = run_backtest(full.iloc[split:].reset_index(drop=True),
        {k:v.iloc[split:].reset_index(drop=True) for k,v in signals.items()}, config)
    with get_db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS evaluations(symbol TEXT, start INTEGER, end INTEGER, report TEXT)")
        db.execute("BEGIN IMMEDIATE")
        seen = db.execute("SELECT 1 FROM evaluations WHERE symbol=? AND start<? AND end>?", (symbol,end,start)).fetchone()
        status = "Simulation exploratoire — période réutilisée" if seen else "Indépendance invérifiable — historique antérieur incomplet"
        result["final_test"] = dict(start=_fmt_date(start), end=_fmt_date(end-1), status=status, metrics=test["metrics"])
        db.execute("INSERT INTO evaluations VALUES(?,?,?,?)",(symbol,start,end,json.dumps(result,default=str)))
    return result


def _artemis_signal(ctx, name):
    # Called by generated strategies only after they have started inside AppContainer.
    import importlib.util
    from .config import INDICATORS_DIR
    path = INDICATORS_DIR / "artemis_momentum.py"
    spec = importlib.util.spec_from_file_location("_artemis_signal_isolated", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.compute_artemis_core(ctx)[name]


def _candidate_signals(generate, filter_id, mode, htf_tf=None, htf_filter_id=None):
    def compute(ctx):
        signals = generate(ctx)
        filters = {
            "chop52": lambda: ta.choppiness(ctx.high, ctx.low, ctx.close, 14) < 52,
            "adx20": lambda: ta.adx(ctx.high, ctx.low, ctx.close, 14) > 20,
            "er25": lambda: ta.efficiency_ratio(ctx.close, 20) > .25,
            "rsi50": lambda: ta.rsi(ctx.close, 14) > 50,
        }
        if filter_id in filters:
            signals["long_entry"] &= filters[filter_id]()
        if mode == "short_only":
            signals["long_entry"], signals["short_entry"] = signals["short_entry"], signals["long_entry"]
            signals["long_exit"], signals["short_exit"] = signals["short_exit"], signals["long_exit"]
        elif mode == "both":
            signals["short_entry"] = signals["long_exit"].copy()
            signals["short_exit"] = signals["long_entry"].copy()
        if htf_tf and htf_filter_id not in (None, "none", "htf_none", "off", "auto"):
            htf_data = ctx._get_tf_df(htf_tf)
            signals = apply_htf_filter_to_signals(signals, ctx.df, ctx.timeframe,
                                                   htf_tf, htf_filter_id, htf_data)
        return signals
    return compute


def _select_wizard(
    df_by_tf: dict[str, pd.DataFrame],
    symbol: str,
    primary_tf: str,
    cfg: BacktestConfig,
    train_pct: int = 70,
    min_trades: int = 50,
    min_oos_sharpe: float = 0.2,
    min_oos_pf: float = 1.1,
    max_dd_pct: float = 80.0,
    mode: str = "long_only",
    locked_entry: str | None = None,
    locked_filter: str | None = None,
    locked_exit: str | None = None,
    locked_risk: str | None = None,
    htf_tf: str | None = "auto",
    locked_htf_filter: str | None = None,
    cross_asset_dfs: dict[str, pd.DataFrame] | None = None,
    on_progress: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """
    One-click automated strategy discovery pipeline:
      1) Run full permutation discovery on primary_tf
      2) Pick diversified Top 3 (anti-clone: distinct entry_ids when possible)
      3) Validate Top 3 on 1d / 4h / 1h (+ optional cross-asset check)
      4) Run Monte Carlo (500 sims) on #1 and score all champions /100
    """
    primary_df = df_by_tf.get(primary_tf)
    if primary_df is None or len(primary_df) < 40:
        return {"symbol": symbol, "primary_tf": primary_tf, "tested_combos": 0, "matched_count": 0, "podium": [], "monte_carlo": None}

    disc = run_auto_discovery(
        df=primary_df,
        symbol=symbol,
        timeframe=primary_tf,
        cfg=cfg,
        train_pct=train_pct,
        min_trades=min_trades,
        min_oos_sharpe=min_oos_sharpe,
        min_oos_pf=min_oos_pf,
        max_dd_pct=max_dd_pct,
        max_results=25,
        mode=mode,
        locked_entry=locked_entry,
        locked_filter=locked_filter,
        locked_exit=locked_exit,
        on_progress=on_progress,
        cancel_event=cancel_event,
    )

    # Passe 2 : Évolution Génétique (mutations 2e filtre + profils de risque ATR/Trailing sur le Top 6)
    all_risk_profiles: list[tuple[str, str, float | None, float | None, float | None]] = [
        ("none", "Sortie pure", None, None, None),
        ("atr_2_4", "SL 2×ATR / TP 4×ATR", 2.0, 4.0, None),
        ("atr_2.5_6", "SL 2.5×ATR / TP 6×ATR", 2.5, 6.0, None),
        ("trail_10", "Trailing 10%", None, None, 10.0),
        ("trail_15", "Trailing 15%", None, None, 15.0),
    ]
    if locked_risk and locked_risk != "auto":
        risk_profiles = [(lbl, sl, tp, tr) for rid, lbl, sl, tp, tr in all_risk_profiles if rid == locked_risk]
        if not risk_profiles:
            raise ValueError(f"Profil de risque inconnu : {locked_risk}")
    else:
        risk_profiles = [(lbl, sl, tp, tr) for _rid, lbl, sl, tp, tr in all_risk_profiles]
    if not risk_profiles:
        risk_profiles = [("Sortie pure", None, None, None)]
    required_risk_label = risk_profiles[0][0] if locked_risk and locked_risk != "auto" else None
    second_filters = [
        ("none", "Aucun 2e filtre", pd.Series(True, index=primary_df.index)),
        ("chop52", "CHOP(14)<52", ta.choppiness(primary_df["high"], primary_df["low"], primary_df["close"], 14) < 52.0),
        ("adx20", "ADX(14)>20", ta.adx(primary_df["high"], primary_df["low"], primary_df["close"], 14) > 20.0),
        ("er25", "ER(20)>0.25", ta.efficiency_ratio(primary_df["close"], 20) > 0.25),
        ("rsi50", "RSI(14)>50", ta.rsi(primary_df["close"], 14) > 50.0),
    ]

    # Precompute Multi-Timeframe (HTF) trend filter options for Pass 2 evolution
    htf_tfs = resolve_htf_candidates(primary_tf, htf_tf or "auto")
    htf_options: list[tuple[str | None, str, str, pd.Series, pd.Series]] = []
    all_true_htf = pd.Series(True, index=primary_df.index, dtype=bool)

    if not locked_htf_filter or locked_htf_filter in ("auto", "htf_none", "none"):
        htf_options.append((None, "htf_none", "Aucun filtre HTF", all_true_htf, all_true_htf))

    if htf_tf not in ("off", "none") and locked_htf_filter not in ("htf_none", "none"):
        for cand_htf in htf_tfs:
            htf_src = df_by_tf.get(cand_htf)
            masks = compute_htf_trend_masks(primary_df, primary_tf, cand_htf, htf_df=htf_src)
            for fid, (b_mask, s_mask) in masks.items():
                if fid == "htf_none":
                    continue
                if locked_htf_filter and locked_htf_filter != "auto" and fid != locked_htf_filter:
                    continue
                htf_options.append((cand_htf, fid, f"{cand_htf} · {HTF_FILTER_LABELS.get(fid, fid)}", b_mask, s_mask))

    if not htf_options:
        htf_options.append((None, "htf_none", "Aucun filtre HTF", all_true_htf, all_true_htf))

    evolved_pool: list[dict[str, Any]] = []
    rng = np.random.default_rng(42)

    for seed_idx, cand in enumerate(disc["results"][:6]):
        if cancel_event and cancel_event.is_set():
            break
        if on_progress:
            on_progress(disc["tested_combos"], disc["tested_combos"], f"Passe 2 — Évolution génétique & Multi-TF candidat #{seed_idx + 1}/6...")

        _, code = build_discovered_strategy_code(cand["entry_id"], cand["filter_id"], cand["exit_id"])
        generated_meta = sandbox.execute_source(code, "strategy", "metadata")
        gen_fn = lambda ctx, source=code: sandbox.execute_source(source, "strategy", "generate_signals", ctx)
        from .script_sdk import Input
        base_inputs = resolve_inputs([Input(**item) for item in generated_meta.get("inputs", [])], {})
        ctx0 = ScriptContext(df=primary_df, symbol=symbol, provider="auto", timeframe=primary_tf, inputs=base_inputs)
        base_sigs = _candidate_signals(gen_fn, "none", mode)(ctx0)

        best_variant = {
            **cand,
            "filter2_id": "none",
            "filter2_label": "Aucun 2e filtre",
            "htf_tf": None,
            "htf_filter_id": "htf_none",
            "htf_filter_label": "Aucun filtre HTF",
            "risk_label": "Sortie pure",
            "atr_sl_mult": cfg.atr_sl_mult,
            "atr_tp_mult": cfg.atr_tp_mult,
            "trailing_stop_pct": cand.get("trailing_stop_pct") if cand.get("trailing_stop_pct") is not None else cfg.trailing_stop_pct,
            "evolved_rank": min(cand["in_sample"]["sharpe_ratio"], cand["out_of_sample"]["sharpe_ratio"]) + cand["metrics"].get("algo_score", 0) / 100.0,
        }

        # 3 generations of mutations over (second_filter, risk_profile, htf_filter)
        tested_triples: set[tuple[str, str, str | None, str]] = set()
        for _gen in range(3):
            for _mut in range(6):
                f2_id, f2_lbl, f2_ser = second_filters[int(rng.integers(0, len(second_filters)))]
                r_lbl, r_sl, r_tp, r_tr = risk_profiles[int(rng.integers(0, len(risk_profiles)))]
                h_tf, h_fid, h_lbl, h_bull, h_bear = htf_options[int(rng.integers(0, len(htf_options)))]
                if f2_id == cand["filter_id"] or (f2_id, r_lbl, h_tf, h_fid) in tested_triples:
                    continue
                tested_triples.add((f2_id, r_lbl, h_tf, h_fid))

                mut_sigs = {
                    "long_entry": base_sigs["long_entry"] & f2_ser & h_bull,
                    "short_entry": base_sigs["short_entry"] & (f2_ser if mode == "short_only" else all_true_htf) & h_bear,
                    "long_exit": base_sigs["long_exit"],
                    "short_exit": base_sigs["short_exit"],
                }
                mut_cfg = replace(cfg,
                    allow_short=mode in ("short_only", "both"),
                    atr_sl_mult=r_sl,
                    atr_tp_mult=r_tp,
                    trailing_stop_pct=r_tr if r_tr is not None else (cand.get("trailing_stop_pct") if cand.get("trailing_stop_pct") is not None else cfg.trailing_stop_pct),
                )
                bt_m = run_backtest_with_split(primary_df, mut_sigs, mut_cfg, train_pct=train_pct)
                mm = bt_m["metrics"]
                is_m = bt_m["split"]["in_sample"] if bt_m["split"] else mm
                oos_m = bt_m["split"]["out_of_sample"] if bt_m["split"] else mm
                if mm["total_trades"] < min_trades or mm["max_drawdown_pct"] > max_dd_pct:
                    continue
                if is_m["sharpe_ratio"] < min_oos_sharpe or oos_m["sharpe_ratio"] < min_oos_sharpe:
                    continue
                rank = min(is_m["sharpe_ratio"], oos_m["sharpe_ratio"]) + mm.get("algo_score", 0) / 100.0
                previous_matches = (
                    (not required_risk_label or best_variant["risk_label"] == required_risk_label)
                    and (not locked_htf_filter or locked_htf_filter in ("auto", "htf_none", "none")
                         or best_variant["htf_filter_id"] == locked_htf_filter)
                )
                if rank > best_variant["evolved_rank"] or not previous_matches:
                    best_variant = {
                        **cand,
                        "filter2_id": f2_id,
                        "filter2_label": f2_lbl,
                        "htf_tf": h_tf,
                        "htf_filter_id": h_fid,
                        "htf_filter_label": h_lbl,
                        "risk_label": r_lbl,
                        "atr_sl_mult": r_sl,
                        "atr_tp_mult": r_tp,
                        "trailing_stop_pct": r_tr if r_tr is not None else (cand.get("trailing_stop_pct") if cand.get("trailing_stop_pct") is not None else cfg.trailing_stop_pct),
                        "metrics": mm,
                        "in_sample": is_m,
                        "out_of_sample": oos_m,
                        "evolved_rank": rank,
                    }

        if locked_htf_filter not in (None, "auto", "htf_none", "none") and best_variant["htf_filter_id"] != locked_htf_filter:
            continue
        if required_risk_label and best_variant["risk_label"] != required_risk_label:
            continue
        evolved_pool.append(best_variant)

    evolved_pool.sort(key=lambda r: r["evolved_rank"], reverse=True)

    # Anti-clone selection: prefer 3 distinct entry triggers
    selected: list[dict[str, Any]] = []
    seen_entries: set[str] = set()
    for cand in evolved_pool:
        if cand["entry_id"] not in seen_entries:
            selected.append(cand)
            seen_entries.add(cand["entry_id"])
            if len(selected) == 3:
                break
    if len(selected) < 3:
        for cand in evolved_pool:
            if cand not in selected:
                selected.append(cand)
                if len(selected) == 3:
                    break

    podium: list[dict[str, Any]] = []
    top_trades: list[dict[str, Any]] = []

    for idx, cand in enumerate(selected):
        if cancel_event and cancel_event.is_set():
            break
        if on_progress:
            on_progress(disc["tested_combos"], disc["tested_combos"], f"Validation MTF / Monte Carlo champion #{idx + 1}...")

        mtf_scores: dict[str, Any] = {}
        _, code = build_discovered_strategy_code(
            cand["entry_id"],
            cand["filter_id"],
            cand["exit_id"],
            htf_tf=cand.get("htf_tf"),
            htf_filter_id=cand.get("htf_filter_id"),
            filter2_id=cand.get("filter2_id"),
            mode=mode,
        )
        generated_meta = sandbox.execute_source(code, "strategy", "metadata")
        gen_fn = lambda ctx, source=code: sandbox.execute_source(source, "strategy", "generate_signals", ctx)
        from .script_sdk import Input
        wiz_inputs = resolve_inputs([Input(**item) for item in generated_meta.get("inputs", [])], {})

        top_trades = []
        tf_cfg = replace(cfg,
                         allow_short=mode in ("short_only", "both"),
                         atr_sl_mult=cand.get("atr_sl_mult"),
                         atr_tp_mult=cand.get("atr_tp_mult"),
                         trailing_stop_pct=cand.get("trailing_stop_pct"))
        for tf in dict.fromkeys((primary_tf, "1d", "4h", "1h")):
            tf_df = df_by_tf.get(tf)
            if tf_df is None or len(tf_df) < 40:
                mtf_scores[tf] = None
                continue
            tf_ctx = ScriptContext(df=tf_df, symbol=symbol, provider="auto", timeframe=tf, inputs=wiz_inputs, mtf_cache=dict(df_by_tf))
            bt_tf = run_backtest(tf_df, gen_fn(tf_ctx), tf_cfg)
            mtf_scores[tf] = {
                "bars": len(tf_df),
                "profit_pct": bt_tf["metrics"]["net_profit_pct"],
                "sharpe": bt_tf["metrics"]["sharpe_ratio"],
                "pf": bt_tf["metrics"]["profit_factor"],
                "max_dd": bt_tf["metrics"]["max_drawdown_pct"],
                "trades": bt_tf["metrics"]["total_trades"],
            }
            if tf == primary_tf:
                top_trades = bt_tf["trades"]

        cross_scores: dict[str, Any] = {}
        if cross_asset_dfs:
            for c_sym, c_df in cross_asset_dfs.items():
                if len(c_df) < 40:
                    continue
                c_ctx = ScriptContext(df=c_df, symbol=c_sym, provider="auto", timeframe=primary_tf, inputs=wiz_inputs)
                c_bt = run_backtest(c_df, gen_fn(c_ctx), tf_cfg)
                cross_scores[c_sym] = {
                    "profit_pct": c_bt["metrics"]["net_profit_pct"],
                    "sharpe": c_bt["metrics"]["sharpe_ratio"],
                    "pf": c_bt["metrics"]["profit_factor"],
                    "trades": c_bt["metrics"]["total_trades"],
                }

        cand_mc = run_monte_carlo(top_trades, initial_capital=cfg.initial_capital, simulations=500) if top_trades else None
        score = _compute_robustness_score(cand["in_sample"], cand["out_of_sample"], mtf_scores, cand_mc)
        podium.append({**cand, "_evaluation": (gen_fn,wiz_inputs,tf_cfg), "mc": cand_mc, "mtf": mtf_scores, "cross_assets": cross_scores, "robustness_score": score})

    podium.sort(key=lambda r: r["robustness_score"], reverse=True)

    return {
        "symbol": symbol,
        "primary_tf": primary_tf,
        "mode": mode,
        "bars": len(primary_df),
        "tested_combos": disc["tested_combos"],
        "matched_count": disc["matched_count"],
        "podium": podium,
        "monte_carlo": podium[0]["mc"] if podium else None,
    }


_wizard_jobs: dict[str, dict[str, Any]] = {}
_wizard_cancels: dict[str, threading.Event] = {}
_wizard_lock = threading.Lock()


def start_wizard_job(
    df_by_tf: dict[str, pd.DataFrame],
    symbol: str,
    primary_tf: str,
    cfg: BacktestConfig,
    train_pct: int = 75,
    final_pct: int = 20,
    min_trades: int = 50,
    min_oos_sharpe: float = 0.2,
    min_oos_pf: float = 1.1,
    max_dd_pct: float = 80.0,
    mode: str = "long_only",
    locked_entry: str | None = None,
    locked_filter: str | None = None,
    locked_exit: str | None = None,
    locked_risk: str | None = None,
    htf_tf: str | None = "auto",
    locked_htf_filter: str | None = None,
    cross_asset_dfs: dict[str, pd.DataFrame] | None = None,
) -> dict[str, Any]:
    job_id = str(uuid.uuid4())[:8]
    cancel_evt = threading.Event()
    job = {
        "job_id": job_id,
        "status": "running",
        "done": 0,
        "total": 1404,
        "pct": 0,
        "message": "Initialisation du pipeline...",
        "result": None,
        "error": None,
    }
    with _wizard_lock:
        _wizard_jobs[job_id] = job
        _wizard_cancels[job_id] = cancel_evt

    def _prog(done: int, total: int, msg: str) -> None:
        with _wizard_lock:
            job["done"] = done
            job["total"] = total
            job["pct"] = int(round(100.0 * done / max(1, total)))
            job["message"] = msg

    def _run() -> None:
        try:
            res = run_auto_wizard(
                df_by_tf=df_by_tf,
                symbol=symbol,
                primary_tf=primary_tf,
                cfg=cfg,
                train_pct=train_pct, final_pct=final_pct,
                min_trades=min_trades,
                min_oos_sharpe=min_oos_sharpe,
                min_oos_pf=min_oos_pf,
                max_dd_pct=max_dd_pct,
                mode=mode,
                locked_entry=locked_entry,
                locked_filter=locked_filter,
                locked_exit=locked_exit,
                locked_risk=locked_risk,
                htf_tf=htf_tf,
                locked_htf_filter=locked_htf_filter,
                cross_asset_dfs=cross_asset_dfs,
                on_progress=_prog,
                cancel_event=cancel_evt,
            )
            with _wizard_lock:
                job["status"] = "cancelled" if cancel_evt.is_set() else "done"
                job["pct"] = 100
                job["message"] = "Annulé" if cancel_evt.is_set() else "Terminé"
                job["result"] = res
        except Exception as exc:
            with _wizard_lock:
                job["status"] = "error"
                job["error"] = str(exc)
                job["message"] = f"Erreur : {exc}"

    threading.Thread(target=_run, daemon=True).start()
    return dict(job)


def get_wizard_job(job_id: str) -> dict[str, Any] | None:
    with _wizard_lock:
        j = _wizard_jobs.get(job_id)
        return dict(j) if j else None


def cancel_wizard_job(job_id: str) -> bool:
    with _wizard_lock:
        ev = _wizard_cancels.get(job_id)
        if ev:
            ev.set()
            return True
    return False


def _detect_early_divergences(
    low: pd.Series,
    high: pd.Series,
    osc: pd.Series,
    lookback: int = 28,
    min_sep: int = 5,
    os_max: float | None = None,
    ob_min: float | None = None,
) -> tuple[pd.Series, pd.Series]:
    """
    Early (non-lagging) classic divergence detector — no 5-bar right-wing confirmation wait:
      - Bullish: current bar makes a lower low than a prior swing low (min_sep..lookback bars ago),
        while oscillator makes a HIGHER low (osc > osc_prev_low) and ticks up (osc >= osc[1]).
      - Bearish: current bar makes a higher high than a prior swing high,
        while oscillator makes a LOWER high (osc < osc_prev_high) and ticks down (osc <= osc[1]).
    """
    lo = low.to_numpy(dtype="float64")
    hi = high.to_numpy(dtype="float64")
    os_arr = osc.to_numpy(dtype="float64")
    n = len(lo)
    bull = np.zeros(n, dtype=bool)
    bear = np.zeros(n, dtype=bool)

    for i in range(lookback + 2, n):
        if np.isnan(os_arr[i]) or np.isnan(os_arr[i - 1]):
            continue
        # Window of prior bars excluding the immediate `min_sep` bars
        w_start = max(0, i - lookback)
        w_end = i - min_sep
        if w_end <= w_start:
            continue

        # Bullish early classic div: lower low in price, higher value in oscillator, ticking up
        if os_arr[i] > os_arr[i - 1] and (os_max is None or os_arr[i - 1] <= os_max):
            prev_lo_idx = w_start + int(np.argmin(lo[w_start:w_end]))
            if not np.isnan(os_arr[prev_lo_idx]):
                if min(lo[i], lo[i - 1]) < lo[prev_lo_idx] and min(os_arr[i], os_arr[i - 1]) > os_arr[prev_lo_idx]:
                    if not bull[i - 1] and not bull[i - 2]:
                        bull[i] = True

        # Bearish early classic div: higher high in price, lower value in oscillator, ticking down
        if os_arr[i] < os_arr[i - 1] and (ob_min is None or os_arr[i - 1] >= ob_min):
            prev_hi_idx = w_start + int(np.argmax(hi[w_start:w_end]))
            if not np.isnan(os_arr[prev_hi_idx]):
                if max(hi[i], hi[i - 1]) > hi[prev_hi_idx] and max(os_arr[i], os_arr[i - 1]) < os_arr[prev_hi_idx]:
                    if not bear[i - 1] and not bear[i - 2]:
                        bear[i] = True

    return (
        pd.Series(bull, index=low.index, dtype=bool),
        pd.Series(bear, index=high.index, dtype=bool),
    )


def run_signal_edge_profiler(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    provider: str = "binance",
    htf_tf: str = "auto",
    htf_filter_id: str = "htf_alf",
    htf_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """
    Measure pure forward-return edge (+3b/+5b/+10b/+20b, winrate, t-stat) of 30+ elementary signals
    across all 4 archetypes and both polarities, conditioned by HTF Bull vs HTF Bear.
    Also benchmarks ALL HTF trend detectors side-by-side to identify which filter best separates
    bull vs bear regimes on this exact asset & timeframe.
    """
    n = len(df)
    if n < 80:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "bars": n,
            "htf_tf": None,
            "htf_filter_id": htf_filter_id,
            "htf_benchmark": [],
            "signals": [],
        }

    c = df["close"].astype("float64")
    h = df["high"].astype("float64")
    l = df["low"].astype("float64")
    v = df["volume"].astype("float64")
    c_arr = c.to_numpy(dtype="float64")

    # 1. Resolve HTF & benchmark ALL HTF trend detectors on bull/bear forward-return spread (+10b)
    cands = resolve_htf_candidates(timeframe, htf_tf or "auto")
    chosen_htf = cands[0] if cands else None
    all_masks: dict[str, tuple[pd.Series, pd.Series]] = {}
    if chosen_htf:
        all_masks = compute_htf_trend_masks(df, timeframe, chosen_htf, htf_df=htf_df)

    fwd10_all = np.full(n, np.nan, dtype="float64")
    if n > 10:
        fwd10_all[:-10] = (c_arr[10:] / np.where(c_arr[:-10] > 0, c_arr[:-10], np.nan) - 1.0) * 100.0

    htf_bench: list[dict[str, Any]] = []
    for fid, (b_ser, s_ser) in all_masks.items():
        if fid == "htf_none":
            continue
        b_mask = b_ser.to_numpy(dtype=bool) & ~np.isnan(fwd10_all)
        s_mask = s_ser.to_numpy(dtype=bool) & ~np.isnan(fwd10_all)
        b_vals = fwd10_all[b_mask]
        s_vals = fwd10_all[s_mask]
        b_mean = float(np.mean(b_vals)) if len(b_vals) >= 10 else 0.0
        s_mean = float(np.mean(s_vals)) if len(s_vals) >= 10 else 0.0
        spread = b_mean - s_mean
        b_pct = round(100.0 * float(np.sum(b_mask)) / max(1, n - 10), 1)
        htf_bench.append(
            {
                "id": fid,
                "label": HTF_FILTER_LABELS.get(fid, fid),
                "bull_ret_10": round(b_mean, 2),
                "bear_ret_10": round(s_mean, 2),
                "spread_10": round(spread, 2),
                "bull_bars_pct": b_pct,
                "bull_n": int(len(b_vals)),
                "bear_n": int(len(s_vals)),
            }
        )
    htf_bench.sort(key=lambda r: r["spread_10"], reverse=True)

    # Active HTF mask for conditioning signals
    eff_filter = htf_filter_id if htf_filter_id in all_masks else (htf_bench[0]["id"] if htf_bench else "htf_none")
    hb_ser, hs_ser = all_masks.get(eff_filter, (pd.Series(True, index=df.index), pd.Series(False, index=df.index)))
    hb_arr = hb_ser.fillna(False).to_numpy(dtype=bool)
    hs_arr = hs_ser.fillna(False).to_numpy(dtype=bool)

    # 2. Compute elementary indicators (classic + Snowshine custom indicators)
    rsi14 = ta.rsi(c, 14)
    rsi2 = ta.rsi(c, 2)
    bb_mid, bb_up, bb_lo = ta.bbands(c, 20, 2.0)
    _kc_b, kc_up, _kc_lo = ta.keltner(h, l, c, 20, 1.5)
    don_hi20 = ta.highest(h, 20).shift(1)
    obv = (np.sign(c.diff().fillna(0.0)) * v).cumsum()
    obv_hi20 = ta.highest(obv, 20).shift(1)
    vol_sma20 = ta.sma(v, 20)
    fish, fish_trig = _fast_fisher(h, l, 10)
    alf_ltf = _fast_alf(c, 14, 5)
    pkama_ltf = _fast_powered_kama(c, 50, 3.0)

    # Murrey Math 100-bar octave zones
    m_hi = ta.highest(h, 100)
    m_lo = ta.lowest(l, 100)
    m_frac = (m_hi - m_lo) * 0.125
    murrey_1_8 = m_lo + m_frac * 1.0
    murrey_7_8 = m_lo + m_frac * 7.0

    # Early Classic Divergences on RSI(14) (non-lagging)
    early_rsi_bull_div, early_rsi_bear_div = _detect_early_divergences(l, h, rsi14, lookback=28, min_sep=5, os_max=40.0, ob_min=60.0)

    # Artemis Momentum core (SineWave, VAM, Extreme zones, TP, EXIT, Div)
    art_res: dict[str, Any] = {}
    try:
        from .config import INDICATORS_DIR

        art_path = INDICATORS_DIR / "artemis_momentum.py"
        if art_path.exists():
            ctx_art = ScriptContext(df=df, symbol=symbol, provider=provider, timeframe=timeframe, inputs={}, overlay=False)
            art_res = sandbox.execute(art_path, "indicator", "compute_artemis_core", ctx_art,
                expected_digest=__import__("hashlib").sha256(art_path.read_bytes()).hexdigest())
    except Exception:
        art_res = {}

    sw = art_res.get("sine_val")
    vam = art_res.get("func_val")
    if vam is not None:
        early_art_bull_div, early_art_bear_div = _detect_early_divergences(l, h, vam, lookback=28, min_sep=5, os_max=-25.0, ob_min=25.0)
    else:
        early_art_bull_div = pd.Series(False, index=df.index)
        early_art_bear_div = pd.Series(False, index=df.index)

    # Dynamic Channel Geometric Box-Overlap & Staircase Patterns (HTF-aligned zero lookahead)
    dc_box_break_bull = pd.Series(False, index=df.index, dtype=bool)
    dc_box_break_bear = pd.Series(False, index=df.index, dtype=bool)
    dc_stair_pullback_bull = pd.Series(False, index=df.index, dtype=bool)
    dc_range_bounce_bull = pd.Series(False, index=df.index, dtype=bool)
    dc_exhaust_bull = pd.Series(False, index=df.index, dtype=bool)
    if chosen_htf:
        src_dc = htf_df if (htf_df is not None and len(htf_df) >= 25) else _resample_df_to_htf(df, chosen_htf)
        if not src_dc.empty and len(src_dc) >= 20:
            dc_c, dc_h, dc_l = src_dc["close"], src_dc["high"], src_dc["low"]
            dc_lrc = ta.linreg(dc_c, 10, 0)
            dc_atr = ta.atr(dc_h, dc_l, dc_c, 20)
            dc_umin, dc_umax = dc_lrc + dc_atr * 0.65, dc_lrc + dc_atr * 1.15
            dc_lmin, dc_lmax = dc_lrc - dc_atr * 0.65, dc_lrc - dc_atr * 1.15
            th_d = (dc_umax - dc_umin).abs().replace(0.0, np.nan)
            bh_d = (dc_lmin - dc_lmax).abs().replace(0.0, np.nan)
            t_ov_d = (np.minimum(dc_umax, dc_umax.shift(1)) - np.maximum(dc_umin, dc_umin.shift(1))).clip(lower=0.0) / th_d
            b_ov_d = (np.minimum(dc_lmin, dc_lmin.shift(1)) - np.maximum(dc_lmax, dc_lmax.shift(1))).clip(lower=0.0) / bh_d
            ov_d = ((t_ov_d.fillna(0.0) + b_ov_d.fillna(0.0)) * 0.5).clip(0.0, 1.0)
            ov_sm = ta.sma(ov_d, 3).fillna(ov_d)
            mid_d = (dc_umax + dc_lmax) * 0.5
            slope_d = mid_d.diff()

            glued_d = ov_sm >= 0.72
            step_d = ov_sm < 0.62
            step_bull_d = step_d & (slope_d > 0)
            step_bear_d = step_d & (slope_d < 0)

            # Align HTF bands & regimes zero-lookahead onto base df
            al_glued = _align_htf_bool_zero_lookahead(df, timeframe, src_dc, chosen_htf, glued_d)
            al_step_bull = _align_htf_bool_zero_lookahead(df, timeframe, src_dc, chosen_htf, step_bull_d)
            al_step_bear = _align_htf_bool_zero_lookahead(df, timeframe, src_dc, chosen_htf, step_bear_d)
            al_was_glued = _align_htf_bool_zero_lookahead(df, timeframe, src_dc, chosen_htf, glued_d.shift(1, fill_value=False))
            al_was_bear_stair = _align_htf_bool_zero_lookahead(df, timeframe, src_dc, chosen_htf, step_bear_d.shift(1, fill_value=False) & step_bear_d.shift(2, fill_value=False))

            # Align numeric bands for price touches
            base_sec_d = TIMEFRAME_SECONDS.get(normalize_timeframe(timeframe), 3600)
            htf_sec_d = TIMEFRAME_SECONDS.get(normalize_timeframe(chosen_htf), 86400)
            left_d = pd.DataFrame({"_close_ts": df["time"].astype("int64") + base_sec_d})
            right_d = pd.DataFrame({
                "_close_ts": src_dc["time"].astype("int64") + htf_sec_d,
                "lmin": dc_lmin.to_numpy(dtype="float64"),
                "lmax": dc_lmax.to_numpy(dtype="float64"),
                "umin": dc_umin.to_numpy(dtype="float64"),
                "mid": mid_d.to_numpy(dtype="float64"),
            }).sort_values("_close_ts").reset_index(drop=True)
            m_d = pd.merge_asof(left_d, right_d, on="_close_ts", direction="backward")
            s_lmin = pd.Series(m_d["lmin"].to_numpy(dtype="float64"), index=df.index)
            s_lmax = pd.Series(m_d["lmax"].to_numpy(dtype="float64"), index=df.index)
            s_umin = pd.Series(m_d["umin"].to_numpy(dtype="float64"), index=df.index)
            s_mid = pd.Series(m_d["mid"].to_numpy(dtype="float64"), index=df.index)

            # 1. Glued-Box -> First Discontinuous Staircase Breakout (Bull / Bear)
            raw_bb_u = al_was_glued & al_step_bull & (c > s_umin)
            raw_bb_d = al_was_glued & al_step_bear & (c < s_lmin)
            dc_box_break_bull = (raw_bb_u & ~raw_bb_u.shift(1, fill_value=False).astype(bool)).fillna(False)
            dc_box_break_bear = (raw_bb_d & ~raw_bb_d.shift(1, fill_value=False).astype(bool)).fillna(False)

            # 2. Staircase Bull Pullback (touch lower HTF zone during rising staircase)
            raw_sp = al_step_bull & (l <= s_lmin) & (c > s_lmax)
            dc_stair_pullback_bull = (raw_sp & ~raw_sp.shift(1, fill_value=False).astype(bool)).fillna(False)

            # 3. Glued-Box Range Bounce (touch lower HTF zone ONLY when boxes are glued flat)
            raw_rb = al_glued & (l <= s_lmin) & (c > s_lmax)
            dc_range_bounce_bull = (raw_rb & ~raw_rb.shift(1, fill_value=False).astype(bool)).fillna(False)

            # 4. Bear Staircase Exhaustion (boxes re-glue after bear staircase + price reclaims mid)
            raw_ex = al_was_bear_stair & al_glued & (c > s_mid)
            dc_exhaust_bull = (raw_ex & ~raw_ex.shift(1, fill_value=False).astype(bool)).fillna(False)

    # 3. Signal Catalog: (id, label, archetype, side, wizard_entry_id, series)
    catalog: list[tuple[str, str, str, str, str | None, pd.Series]] = [
        # --- DYNAMIC CHANNEL GEOMETRIC PATTERNS (BOX OVERLAP / STAIRCASE) ---
        ("dc_box_break_bull", "Channel : Boîtes Collées → 1ère Marche Escalier ↑", "Breakout", "LONG", None, dc_box_break_bull),
        ("dc_box_break_bear", "Channel : Boîtes Collées → 1ère Marche Escalier ↓", "Short", "SHORT", None, dc_box_break_bear),
        ("dc_stair_pullback_bull", "Channel : Pullback Borne Basse en Escalier ↑", "Pullback", "LONG", None, dc_stair_pullback_bull),
        ("dc_range_bounce_bull", "Channel : Rebond Borne Basse en Range Collé", "Pullback", "LONG", None, dc_range_bounce_bull),
        ("dc_exhaust_bull", "Channel : Épuisement d'Escalier Bear → Recollage ↑", "Divergence", "LONG", None, dc_exhaust_bull),
        # --- PULLBACK / SURVENTE (LONG) ---
        ("rsi_cross_25", "RSI(14) repasse > 25 (Rebond survendu)", "Pullback", "LONG", "rsi_35", ta.crossover(rsi14, 25.0)),
        ("rsi_cross_30", "RSI(14) repasse > 30 (Sortie survente)", "Pullback", "LONG", "rsi_35", ta.crossover(rsi14, 30.0)),
        ("rsi2_connors", "RSI(2) Connors < 10 (Pullback rapide)", "Pullback", "LONG", "rsi2_connors", (rsi2 < 10.0) & (rsi2.shift(1) >= 10.0)),
        ("fisher_os_up", "Fisher < -1 & croise Trigger ↑", "Pullback", "LONG", None, (fish < -1.0) & ta.crossover(fish, fish_trig)),
        ("murrey_bot", "Murrey 0/8–1/8 Zone Basse (Rebond)", "Pullback", "LONG", None, (c <= murrey_1_8) & (c.shift(1) > murrey_1_8.shift(1))),
        ("bb_lower_reclaim", "Rebond Bande Bollinger Basse (Reclaim)", "Pullback", "LONG", "bb_low", (l.shift(1) < bb_lo.shift(1)) & (c > bb_lo)),
        # --- BREAKOUT / MOMENTUM THRUST (LONG) ---
        ("rsi_thrust_70", "RSI(14) > 70 (Momentum Thrust ↑)", "Breakout", "LONG", None, ta.crossover(rsi14, 70.0)),
        ("rsi_parabolic_80", "RSI(14) > 80 (Accélération Parabolique ↑)", "Breakout", "LONG", None, ta.crossover(rsi14, 80.0)),
        ("don_20_break", "Donchian 20 Breakout Haut", "Breakout", "LONG", "don_20", (c > don_hi20) & (c.shift(1) <= don_hi20.shift(1))),
        ("kc_up_break", "Keltner Upper Breakout", "Breakout", "LONG", "kc_up", (c > kc_up) & (c.shift(1) <= kc_up.shift(1))),
        ("fisher_zero_up", "Fisher passe > 0 (Flip Haussier)", "Breakout", "LONG", None, ta.crossover(fish, 0.0)),
        ("obv_break", "OBV 20 Breakout (Flux acheteur)", "Breakout", "LONG", "obv_break", (obv > obv_hi20) & (obv.shift(1) <= obv_hi20.shift(1))),
        ("vol_break", "Volume Spike (>1.5×) + Breakout 20", "Breakout", "LONG", "vol_break", (c > don_hi20) & (v > vol_sma20 * 1.5)),
        ("alf_flip_bull", "ALF (Laguerre) Flip Haussier ↑", "Breakout", "LONG", None, (alf_ltf > alf_ltf.shift(1)) & (alf_ltf.shift(1) <= alf_ltf.shift(2))),
        ("pkama_flip_bull", "P-KAMA Flip Haussier ↑", "Breakout", "LONG", None, (pkama_ltf > pkama_ltf.shift(1)) & (pkama_ltf.shift(1) <= pkama_ltf.shift(2))),
        # --- DIVERGENCES PRÉCOCES & PATTERNS ---
        ("early_rsi_bull_div", "Divergence Classique Précoce BULL (RSI)", "Divergence", "LONG", None, early_rsi_bull_div),
        ("early_rsi_bear_div", "Divergence Classique Précoce BEAR (RSI)", "Short", "SHORT", None, early_rsi_bear_div),
        # --- SHORT / TOP / MEAN-REVERSION BEAR ---
        ("rsi_cross_dn_75", "RSI(14) recasse < 75 (Top surachat)", "Short", "SHORT", None, ta.crossunder(rsi14, 75.0)),
        ("fisher_ob_dn", "Fisher > +1 & croise Trigger ↓", "Short", "SHORT", None, (fish > 1.0) & ta.crossunder(fish, fish_trig)),
        ("murrey_top", "Murrey 7/8–8/8 Zone Haute (Rejet)", "Short", "SHORT", None, (c >= murrey_7_8) & (c.shift(1) < murrey_7_8.shift(1))),
        ("alf_flip_bear", "ALF (Laguerre) Flip Baissier ↓", "Short", "SHORT", None, (alf_ltf < alf_ltf.shift(1)) & (alf_ltf.shift(1) >= alf_ltf.shift(2))),
    ]

    if sw is not None:
        catalog.extend(
            [
                ("sine_os_up", "Artemis SineWave < -80 qui remonte ↑", "Pullback", "LONG", None, (sw.shift(1) <= -80.0) & (sw > sw.shift(1))),
                ("sine_ob_dn", "Artemis SineWave > +80 qui retourne ↓", "Short", "SHORT", None, (sw.shift(1) >= 80.0) & (sw < sw.shift(1))),
            ]
        )
    if art_res:
        catalog.extend(
            [
                ("early_art_bull_div", "Divergence Classique Précoce BULL (Artemis)", "Divergence", "LONG", None, early_art_bull_div),
                ("early_art_bear_div", "Divergence Classique Précoce BEAR (Artemis)", "Short", "SHORT", None, early_art_bear_div),
                ("art_extreme_dwn", "Artemis Survente Extrême (Zone Basse)", "Pullback", "LONG", None, art_res["extreme_mom_dwn"] & ~art_res["extreme_mom_dwn"].shift(1, fill_value=False).astype(bool)),
                ("art_extreme_up_thrust", "Artemis Surachat Extrême (Polarité Thrust ↑)", "Breakout", "LONG", None, art_res["extreme_mom_up"] & ~art_res["extreme_mom_up"].shift(1, fill_value=False).astype(bool)),
                ("art_tp_bull", "Artemis Pattern TP Bull", "Divergence", "LONG", None, art_res["tp_to_bull_final"]),
                ("art_exit_bull", "Artemis Pattern EXIT Bull (Retournement)", "Divergence", "LONG", None, art_res["exit_to_bull_final"]),
                ("art_exit_bear_thrust", "Artemis EXIT Bear (Polarité Thrust Parabolique ↑)", "Breakout", "LONG", None, art_res["exit_to_bear_final"]),
                ("art_bull_div", "Artemis Bull Div (Original)", "Divergence", "LONG", None, art_res["bull_div"]),
                ("art_bear_div", "Artemis Bear Div (Short)", "Short", "SHORT", None, art_res["bear_div"]),
                ("art_tp_bear", "Artemis Pattern TP Bear (Short)", "Short", "SHORT", None, art_res["tp_to_bear_final"]),
            ]
        )

    rows_out: list[dict[str, Any]] = []
    for sid, label, arch, side, wiz_id, ser in catalog:
        mask = ser.fillna(False).to_numpy(dtype=bool)
        idx = np.where(mask)[0]
        if len(idx) < 3:
            continue
        sign = 1.0 if side == "LONG" else -1.0

        def _fwd_stats(indices: np.ndarray, horizon: int) -> tuple[float, float, float, int]:
            v_idx = indices[indices + horizon < n]
            if len(v_idx) == 0:
                return 0.0, 0.0, 0.0, 0
            rets = sign * (c_arr[v_idx + horizon] / np.where(c_arr[v_idx] > 0, c_arr[v_idx], np.nan) - 1.0) * 100.0
            rets = rets[~np.isnan(rets)]
            if len(rets) == 0:
                return 0.0, 0.0, 0.0, 0
            mean_r = float(np.mean(rets))
            win_r = float(np.mean(rets > 0.0) * 100.0)
            std_r = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
            t_st = float(mean_r / (std_r / np.sqrt(len(rets)))) if std_r > 1e-9 else 0.0
            return mean_r, win_r, t_st, int(len(rets))

        r3, _, _, _ = _fwd_stats(idx, 3)
        r5, _, _, _ = _fwd_stats(idx, 5)
        r10, w10, t10, n10 = _fwd_stats(idx, 10)
        r20, _, _, _ = _fwd_stats(idx, 20)

        idx_bull = idx[hb_arr[idx]]
        idx_bear = idx[hs_arr[idx]]
        bull_r10, bull_w10, bull_t10, bull_n = _fwd_stats(idx_bull, 10)
        bear_r10, bear_w10, bear_t10, bear_n = _fwd_stats(idx_bear, 10)

        # Best regime detection
        if bull_n >= 5 and (bear_n < 5 or bull_r10 > bear_r10 + 0.35):
            best_regime = "HTF Bull"
            best_t = max(t10, bull_t10)
            best_ret = max(r10, bull_r10)
        elif bear_n >= 5 and (bull_n < 5 or bear_r10 > bull_r10 + 0.35):
            best_regime = "HTF Bear"
            best_t = max(t10, bear_t10)
            best_ret = max(r10, bear_r10)
        else:
            best_regime = "Tous régimes"
            best_t = t10
            best_ret = r10

        # Edge Score /100 (t-stat up to 45 + winrate up to 25 + return up to 20 + sample size up to 10)
        t_part = max(0.0, min(45.0, best_t * 14.0))
        w_part = max(0.0, min(25.0, (max(w10, bull_w10 if best_regime == "HTF Bull" else bear_w10) - 40.0) * 0.85))
        r_part = max(0.0, min(20.0, best_ret * 3.5))
        n_part = min(10.0, (n10 / 30.0) * 10.0)
        edge_score = int(round(min(100.0, t_part + w_part + r_part + n_part)))

        rows_out.append(
            {
                "id": sid,
                "label": label,
                "archetype": arch,
                "side": side,
                "wizard_entry_id": wiz_id,
                "n_total": int(len(idx)),
                "ret_3": round(r3, 2),
                "ret_5": round(r5, 2),
                "ret_10": round(r10, 2),
                "ret_20": round(r20, 2),
                "win_10": round(w10, 1),
                "t_stat_10": round(t10, 2),
                "bull_ret_10": round(bull_r10, 2),
                "bull_win_10": round(bull_w10, 1),
                "bull_t_10": round(bull_t10, 2),
                "bull_n": bull_n,
                "bear_ret_10": round(bear_r10, 2),
                "bear_win_10": round(bear_w10, 1),
                "bear_t_10": round(bear_t10, 2),
                "bear_n": bear_n,
                "best_regime": best_regime,
                "edge_score": edge_score,
            }
        )

    rows_out.sort(key=lambda r: (r["edge_score"], r["t_stat_10"]), reverse=True)
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "bars": n,
        "htf_tf": chosen_htf,
        "htf_filter_id": eff_filter,
        "htf_filter_label": HTF_FILTER_LABELS.get(eff_filter, eff_filter),
        "htf_benchmark": htf_bench,
        "signals": rows_out,
    }
