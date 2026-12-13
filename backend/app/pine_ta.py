"""Exact Pine Script v5 `ta.*` primitives implemented in NumPy / Pandas."""

from __future__ import annotations

import numpy as np
import pandas as pd


def nz(series: pd.Series | np.ndarray, replacement: float = 0.0) -> pd.Series:
    s = pd.Series(series, dtype="float64") if not isinstance(series, pd.Series) else series.astype("float64")
    return s.fillna(replacement)


def change(series: pd.Series, length: int = 1) -> pd.Series:
    return series.astype("float64") - series.astype("float64").shift(length)


def mom(series: pd.Series, length: int) -> pd.Series:
    return series.astype("float64") - series.astype("float64").shift(length)


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.astype("float64").rolling(window=length, min_periods=length).mean()


def ema(series: pd.Series, length: int) -> pd.Series:
    """Pine Script ta.ema: seeded with SMA of first `length` valid bars."""
    arr = series.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if length <= 0 or n < length:
        return pd.Series(out, index=series.index)

    alpha = 2.0 / (length + 1.0)
    # Find first window of `length` non-NaN values
    start = -1
    for i in range(length - 1, n):
        window = arr[i - length + 1 : i + 1]
        if not np.isnan(window).any():
            out[i] = float(np.mean(window))
            start = i + 1
            break

    if start == -1:
        return pd.Series(out, index=series.index)

    for i in range(start, n):
        if np.isnan(arr[i]):
            out[i] = out[i - 1]
        else:
            out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]

    return pd.Series(out, index=series.index)


def rma(series: pd.Series, length: int) -> pd.Series:
    """Pine Script ta.rma (Wilder's moving average): SMA seed, alpha = 1/length."""
    arr = series.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if length <= 0 or n < length:
        return pd.Series(out, index=series.index)

    alpha = 1.0 / float(length)
    start = -1
    for i in range(length - 1, n):
        window = arr[i - length + 1 : i + 1]
        if not np.isnan(window).any():
            out[i] = float(np.mean(window))
            start = i + 1
            break

    if start == -1:
        return pd.Series(out, index=series.index)

    for i in range(start, n):
        if np.isnan(arr[i]):
            out[i] = out[i - 1]
        else:
            out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]

    return pd.Series(out, index=series.index)


def stdev(series: pd.Series, length: int) -> pd.Series:
    """Pine Script ta.stdev uses POPULATION standard deviation (ddof=0)."""
    return series.astype("float64").rolling(window=length, min_periods=length).std(ddof=0)


def highest(series: pd.Series, length: int) -> pd.Series:
    return series.astype("float64").rolling(window=length, min_periods=length).max()


def lowest(series: pd.Series, length: int) -> pd.Series:
    return series.astype("float64").rolling(window=length, min_periods=length).min()


def tr(high: pd.Series, low: pd.Series, close: pd.Series, handle_na: bool = False) -> pd.Series:
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    res = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    if handle_na:
        res = res.fillna(high - low)
    return res.astype("float64")


def atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int) -> pd.Series:
    return rma(tr(high, low, close, handle_na=True), length)


def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    """Exact Pine Script ta.rsi."""
    chg = change(series, 1)
    up = rma(chg.clip(lower=0.0), length)
    down = rma((-chg).clip(lower=0.0), length)
    out = np.where(
        down == 0.0,
        100.0,
        np.where(up == 0.0, 0.0, 100.0 - (100.0 / (1.0 + up / down))),
    )
    res = pd.Series(out, index=series.index, dtype="float64")
    res[up.isna() | down.isna()] = np.nan
    return res


def stoch(close: pd.Series, high: pd.Series, low: pd.Series, length: int) -> pd.Series:
    ll = lowest(low, length)
    hh = highest(high, length)
    denom = hh - ll
    res = 100.0 * (close - ll) / denom.replace(0.0, np.nan)
    return res.astype("float64")


def linreg(series: pd.Series, length: int, offset: int = 0) -> pd.Series:
    """Exact Pine Script ta.linreg(source, length, offset)."""
    arr = series.to_numpy(dtype="float64")
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    if length <= 1:
        return series.astype("float64").copy()
    if n < length:
        return pd.Series(out, index=series.index)

    # Precompute linear weights for y = intercept + slope * (length - 1 - offset)
    x = np.arange(length, dtype="float64")
    x_mean = x.mean()
    x_diff = x - x_mean
    denom = float(np.sum(x_diff * x_diff))
    target_x = float(length - 1 - offset)
    weights = (1.0 / length) + ((target_x - x_mean) * x_diff / denom)

    # Vectorized sliding dot product
    windows = np.lib.stride_tricks.sliding_window_view(arr, length)
    vals = np.einsum("ij,j->i", windows, weights)
    out[length - 1 :] = vals
    return pd.Series(out, index=series.index)


def supertrend(
    high: pd.Series, low: pd.Series, close: pd.Series, factor: float, atr_period: int
) -> tuple[pd.Series, pd.Series]:
    """Exact Pine Script ta.supertrend(factor, atrPeriod) -> (supertrend, direction)."""
    hl2 = (high + low) * 0.5
    atr_val = atr(high, low, close, atr_period).to_numpy(dtype="float64")
    hl2_arr = hl2.to_numpy(dtype="float64")
    close_arr = close.to_numpy(dtype="float64")
    n = len(close_arr)

    upper_band = np.full(n, np.nan, dtype="float64")
    lower_band = np.full(n, np.nan, dtype="float64")
    direction = np.full(n, np.nan, dtype="float64")
    st = np.full(n, np.nan, dtype="float64")

    for i in range(n):
        if np.isnan(atr_val[i]):
            continue
        ub = hl2_arr[i] + factor * atr_val[i]
        lb = hl2_arr[i] - factor * atr_val[i]

        prev_ub = upper_band[i - 1] if i > 0 and not np.isnan(upper_band[i - 1]) else ub
        prev_lb = lower_band[i - 1] if i > 0 and not np.isnan(lower_band[i - 1]) else lb
        prev_c = close_arr[i - 1] if i > 0 else close_arr[i]

        lower_band[i] = lb if (lb > prev_lb or prev_c < prev_lb) else prev_lb
        upper_band[i] = ub if (ub < prev_ub or prev_c > prev_ub) else prev_ub

        prev_st = st[i - 1] if i > 0 else np.nan
        if i == 0 or np.isnan(atr_val[i - 1]):
            direction[i] = 1.0
        elif prev_st == prev_ub:
            direction[i] = -1.0 if close_arr[i] > upper_band[i] else 1.0
        else:
            direction[i] = 1.0 if close_arr[i] < lower_band[i] else -1.0

        st[i] = lower_band[i] if direction[i] == -1.0 else upper_band[i]

    return pd.Series(st, index=close.index), pd.Series(direction, index=close.index)


def crossover(a: pd.Series | float, b: pd.Series | float) -> pd.Series:
    sa = a if isinstance(a, pd.Series) else pd.Series(a, index=b.index, dtype="float64")
    sb = b if isinstance(b, pd.Series) else pd.Series(b, index=sa.index, dtype="float64")
    return (sa > sb) & (sa.shift(1) <= sb.shift(1))


def crossunder(a: pd.Series | float, b: pd.Series | float) -> pd.Series:
    sa = a if isinstance(a, pd.Series) else pd.Series(a, index=b.index, dtype="float64")
    sb = b if isinstance(b, pd.Series) else pd.Series(b, index=sa.index, dtype="float64")
    return (sa < sb) & (sa.shift(1) >= sb.shift(1))


def barssince(condition: pd.Series) -> pd.Series:
    """Exact Pine Script ta.barssince(condition)."""
    arr = condition.fillna(False).to_numpy(dtype=bool)
    n = len(arr)
    out = np.full(n, np.nan, dtype="float64")
    last_true = -1
    for i in range(n):
        if arr[i]:
            last_true = i
            out[i] = 0.0
        elif last_true != -1:
            out[i] = float(i - last_true)
    return pd.Series(out, index=condition.index)


def macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    fast_ema = ema(series, fast)
    slow_ema = ema(series, slow)
    macd_line = fast_ema - slow_ema
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def bbands(
    series: pd.Series, length: int = 20, mult: float = 2.0
) -> tuple[pd.Series, pd.Series, pd.Series]:
    basis = sma(series, length)
    dev = stdev(series, length) * mult
    return basis, basis + dev, basis - dev


def adx(
    high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14
) -> pd.Series:
    """Exact Pine Script Wilder ADX."""
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=high.index,
        dtype="float64",
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=low.index,
        dtype="float64",
    )

    tr_s = rma(tr(high, low, close, handle_na=True), length)
    plus_di = 100.0 * rma(plus_dm, length) / tr_s.replace(0.0, np.nan)
    minus_di = 100.0 * rma(minus_dm, length) / tr_s.replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    return rma(dx, length)


def choppiness(
    high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14
) -> pd.Series:
    """Choppiness Index (0 = pure trend, 100 = pure sideways chop)."""
    atr_sum = tr(high, low, close, handle_na=True).rolling(window=length, min_periods=length).sum()
    hl_range = highest(high, length) - lowest(low, length)
    ratio = atr_sum / hl_range.replace(0.0, np.nan)
    return 100.0 * np.log10(ratio.clip(lower=1e-12)) / np.log10(float(length))


def efficiency_ratio(series: pd.Series, length: int = 20) -> pd.Series:
    """Kaufman Efficiency Ratio (0 = pure noise/range, 1 = straight trend)."""
    direction = (series - series.shift(length)).abs()
    volatility = series.diff().abs().rolling(window=length, min_periods=length).sum()
    return direction / volatility.replace(0.0, np.nan)


def cci(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 20) -> pd.Series:
    """Commodity Channel Index (Pine Script ta.cci)."""
    tp = (high + low + close) / 3.0
    ma = sma(tp, length)
    mad = tp.rolling(window=length, min_periods=length).apply(
        lambda x: float(np.mean(np.abs(x - np.mean(x)))), raw=True
    )
    return (tp - ma) / (0.015 * mad.replace(0.0, np.nan))


def mfi(
    high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, length: int = 14
) -> pd.Series:
    """Money Flow Index (volume-weighted RSI)."""
    tp = (high + low + close) / 3.0
    raw_mf = tp * volume
    pos_mf = pd.Series(np.where(tp > tp.shift(1), raw_mf, 0.0), index=close.index, dtype="float64")
    neg_mf = pd.Series(np.where(tp < tp.shift(1), raw_mf, 0.0), index=close.index, dtype="float64")
    pos_sum = pos_mf.rolling(window=length, min_periods=length).sum()
    neg_sum = neg_mf.rolling(window=length, min_periods=length).sum()
    ratio = pos_sum / neg_sum.replace(0.0, np.nan)
    res = 100.0 - (100.0 / (1.0 + ratio))
    res[neg_sum == 0.0] = 100.0
    return res


def keltner(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    length: int = 20,
    mult: float = 2.0,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Keltner Channels (EMA basis ± mult * ATR)."""
    basis = ema(close, length)
    band = atr(high, low, close, length) * mult
    return basis, basis + band, basis - band


def willr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    """Williams %R (-100 to 0)."""
    hh = highest(high, length)
    ll = lowest(low, length)
    return -100.0 * (hh - close) / (hh - ll).replace(0.0, np.nan)


def roc(series: pd.Series, length: int = 12) -> pd.Series:
    """Rate of Change in %."""
    prev = series.shift(length)
    return 100.0 * (series - prev) / prev.replace(0.0, np.nan)


def linreg(series: pd.Series, length: int, offset: int = 0) -> pd.Series:
    """Exact Pine Script ta.linreg(source, length, offset) — vectorized linear regression."""
    arr = series.to_numpy(dtype="float64")
    n = len(arr)
    if length <= 1:
        return pd.Series(arr.copy(), index=series.index, dtype="float64")
    out = np.full(n, np.nan, dtype="float64")
    if n < length:
        return pd.Series(out, index=series.index, dtype="float64")

    x = np.arange(length, dtype="float64")
    x_mean = (length - 1) * 0.5
    dx = x - x_mean
    denom = float(np.sum(dx * dx))
    x_eval = (length - 1) - float(offset)
    weights = (1.0 / length) + ((x_eval - x_mean) / denom) * dx

    windows = np.lib.stride_tricks.sliding_window_view(arr, window_shape=length)
    out[length - 1 :] = windows @ weights
    return pd.Series(out, index=series.index, dtype="float64")
