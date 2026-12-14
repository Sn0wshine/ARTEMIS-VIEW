"""Unified Pine-like Python SDK for indicators and strategies."""

from __future__ import annotations

from contextvars import ContextVar

cutoff = ContextVar("cutoff", default=None)

from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np
import pandas as pd

from .market_data import (
    CANONICAL_TO_PINE_TF,
    TIMEFRAME_SECONDS,
    candle_close_times,
    market_data,
    normalize_timeframe,
)


@dataclass
class Input:
    key: str
    label: str
    type: str  # "int" | "float" | "bool" | "select" | "color"
    default: Any
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[str] | None = None
    group: str = "General"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_inputs(schema: list[Input], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    overrides = overrides or {}
    resolved: dict[str, Any] = {}
    for inp in schema:
        raw = overrides.get(inp.key, inp.default)
        if inp.type == "int":
            val = int(raw)
            if inp.min is not None:
                val = max(int(inp.min), val)
            if inp.max is not None:
                val = min(int(inp.max), val)
            resolved[inp.key] = val
        elif inp.type == "float":
            val = float(raw)
            if inp.min is not None:
                val = max(float(inp.min), val)
            if inp.max is not None:
                val = min(float(inp.max), val)
            resolved[inp.key] = val
        elif inp.type == "bool":
            if isinstance(raw, str):
                resolved[inp.key] = raw.lower() in ("true", "1", "yes")
            else:
                resolved[inp.key] = bool(raw)
        else:
            resolved[inp.key] = raw
    return resolved


def _series_to_points(
    times: np.ndarray,
    values: pd.Series,
    colors: pd.Series | None = None,
    show_last: int | None = None,
) -> list[dict[str, Any]]:
    arr = values.to_numpy(dtype="float64")
    col_arr = colors.to_numpy() if colors is not None else None
    n = len(times)
    start = max(0, n - show_last) if show_last is not None else 0
    pts: list[dict[str, Any]] = []
    for i in range(start, n):
        v = arr[i]
        if np.isnan(v) or np.isinf(v):
            continue
        pt: dict[str, Any] = {"time": int(times[i]), "value": round(float(v), 6)}
        if col_arr is not None:
            c = col_arr[i]
            if isinstance(c, str) and c:
                pt["color"] = c
        pts.append(pt)
    return pts


class ScriptContext:
    """Execution context passed to every indicator/strategy `calculate(ctx)`."""

    def __init__(
        self,
        df: pd.DataFrame,
        symbol: str,
        provider: str,
        timeframe: str,
        inputs: dict[str, Any],
        overlay: bool = False,
        mtf_cache: dict[str, pd.DataFrame] | None = None,
        offline: bool = False,
    ) -> None:
        self.df = df.reset_index(drop=True)
        self.symbol = symbol
        self.provider = provider
        self.timeframe = normalize_timeframe(timeframe)
        self.pine_timeframe = CANONICAL_TO_PINE_TF.get(self.timeframe, "D")
        self.inputs = inputs
        self.overlay = overlay
        self._mtf_cache: dict[str, pd.DataFrame] = mtf_cache if mtf_cache is not None else {}
        self.offline = offline

        self.plots: list[dict[str, Any]] = []
        self.hlines: list[dict[str, Any]] = []
        self.fills: list[dict[str, Any]] = []
        self.bgcolors: list[dict[str, Any]] = []
        self.markers: list[dict[str, Any]] = []
        self.status_tags: list[dict[str, Any]] = []
        self._plot_series_by_id: dict[str, pd.Series] = {}

    @property
    def time(self) -> pd.Series:
        return self.df["time"]

    @property
    def open(self) -> pd.Series:
        return self.df["open"]

    @property
    def high(self) -> pd.Series:
        return self.df["high"]

    @property
    def low(self) -> pd.Series:
        return self.df["low"]

    @property
    def close(self) -> pd.Series:
        return self.df["close"]

    @property
    def volume(self) -> pd.Series:
        return self.df["volume"]

    def _get_tf_df(self, target_tf: str) -> pd.DataFrame:
        norm_tf = normalize_timeframe(target_tf)
        if norm_tf == self.timeframe:
            return self.df
        if norm_tf in self._mtf_cache:
            cached = self._mtf_cache[norm_tf]
            if cutoff.get() is not None:
                return cached[candle_close_times(cached.time, norm_tf) <= cutoff.get()].reset_index(drop=True)
            return cached
        if self.offline:
            raise ValueError(f"Données {norm_tf} absentes des instantanés")
        try:
            tf_df = market_data.get_dataframe(
                self.symbol,
                norm_tf,
                provider=self.provider,
                limit=50000,
                refresh=False,
            )
            if tf_df.empty:
                tf_df = market_data.get_dataframe(
                    self.symbol,
                    norm_tf,
                    provider=self.provider,
                    limit=1500,
                    refresh=True,
                )
        except Exception:
            tf_df = pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])
        if cutoff.get() is not None:
            tf_df = tf_df[candle_close_times(tf_df.time, norm_tf) <= cutoff.get()].reset_index(drop=True)
        self._mtf_cache[norm_tf] = tf_df
        return tf_df

    def security(self, target_tf: str, fn: Callable[[pd.DataFrame], Any]) -> Any:
        """
        Anti-repainting / zero-lookahead multi-timeframe `request.security`.
        For HTF (> base_tf): aligns only CLOSED HTF bars (htf_close_time <= base_close_time).
        For LTF (< base_tf): aligns the latest closed LTF bar <= base_close_time.
        """
        norm_tf = normalize_timeframe(target_tf)
        if norm_tf == self.timeframe:
            return fn(self.df)

        sec_df = self._get_tf_df(norm_tf)
        if sec_df.empty:
            # Graceful fallback to base df if lower/higher TF unavailable (e.g. Yahoo 1m > 7d)
            return fn(self.df)

        raw_result = fn(sec_df)
        is_tuple = isinstance(raw_result, tuple)
        series_list: list[pd.Series] = list(raw_result) if is_tuple else [raw_result]

        # Compute close timestamps for zero-lookahead alignment
        base_close_ts = candle_close_times(self.df["time"], self.timeframe)
        sec_close_ts = candle_close_times(sec_df["time"], norm_tf)

        right = pd.DataFrame({"_close_ts": sec_close_ts})
        for idx, s in enumerate(series_list):
            right[f"_v{idx}"] = pd.Series(s).to_numpy(dtype="float64")
        right = right.sort_values("_close_ts").reset_index(drop=True)

        left = pd.DataFrame({"_close_ts": base_close_ts})
        merged = pd.merge_asof(left, right, on="_close_ts", direction="backward")

        aligned = [
            pd.Series(merged[f"_v{idx}"].to_numpy(dtype="float64"), index=self.df.index)
            for idx in range(len(series_list))
        ]
        return tuple(aligned) if is_tuple else aligned[0]

    def plot(
        self,
        series: pd.Series,
        title: str,
        color: str = "#2962FF",
        linewidth: float = 1.5,
        style: str = "line",  # "line" | "circles" | "histogram" | "stepline"
        colors: pd.Series | None = None,
        show_last: int | None = None,
        plot_id: str | None = None,
    ) -> str:
        pid = plot_id or f"plot_{len(self.plots)}"
        times = self.df["time"].to_numpy(dtype="int64")
        pts = _series_to_points(times, series, colors=colors, show_last=show_last)
        self.plots.append(
            {
                "id": pid,
                "title": title,
                "color": color,
                "linewidth": linewidth,
                "style": style,
                "data": pts,
            }
        )
        self._plot_series_by_id[pid] = series
        return pid

    def hline(
        self,
        value: float,
        title: str = "",
        color: str = "rgba(120, 123, 134, 0.35)",
        linestyle: str = "dashed",
    ) -> None:
        self.hlines.append(
            {
                "value": float(value),
                "title": title,
                "color": color,
                "linestyle": linestyle,
            }
        )

    def fill(
        self,
        upper: pd.Series | float,
        lower: pd.Series | float,
        color: str,
        condition: pd.Series | None = None,
        title: str = "Fill",
    ) -> None:
        times = self.df["time"].to_numpy(dtype="int64")
        n = len(times)
        u_arr = (
            upper.to_numpy(dtype="float64")
            if isinstance(upper, pd.Series)
            else np.full(n, float(upper), dtype="float64")
        )
        l_arr = (
            lower.to_numpy(dtype="float64")
            if isinstance(lower, pd.Series)
            else np.full(n, float(lower), dtype="float64")
        )
        cond_arr = condition.fillna(False).to_numpy(dtype=bool) if condition is not None else np.ones(n, dtype=bool)

        segments: list[dict[str, Any]] = []
        for i in range(n):
            if cond_arr[i] and not np.isnan(u_arr[i]) and not np.isnan(l_arr[i]):
                segments.append(
                    {
                        "time": int(times[i]),
                        "upper": round(float(u_arr[i]), 6),
                        "lower": round(float(l_arr[i]), 6),
                    }
                )
        self.fills.append({"title": title, "color": color, "data": segments})

    def bgcolor(self, colors: pd.Series, title: str = "Background") -> None:
        times = self.df["time"].to_numpy(dtype="int64")
        col_arr = colors.to_numpy()
        entries: list[dict[str, Any]] = []
        for i in range(len(times)):
            c = col_arr[i]
            if isinstance(c, str) and c:
                entries.append({"time": int(times[i]), "color": c})
        self.bgcolors.append({"title": title, "data": entries})

    def marker(
        self,
        condition: pd.Series,
        text: str,
        color: str = "#2962FF",
        text_color: str = "#FFFFFF",
        shape: str = "labelup",  # "labelup" | "labeldown" | "circle" | "dot"
        value: float | pd.Series | None = None,
        colors: pd.Series | None = None,
        show_last: int | None = None,
        title: str = "",
    ) -> None:
        times = self.df["time"].to_numpy(dtype="int64")
        cond_arr = condition.fillna(False).to_numpy(dtype=bool)
        val_arr = value.to_numpy(dtype="float64") if isinstance(value, pd.Series) else None
        col_arr = colors.to_numpy() if colors is not None else None
        n = len(times)
        start = max(0, n - show_last) if show_last is not None else 0
        for i in range(start, n):
            if not cond_arr[i]:
                continue
            y_val = float(val_arr[i]) if val_arr is not None else (float(value) if value is not None else None)
            if y_val is not None and np.isnan(y_val):
                continue
            tc = str(col_arr[i]) if (col_arr is not None and isinstance(col_arr[i], str) and col_arr[i]) else text_color
            self.markers.append(
                {
                    "time": int(times[i]),
                    "text": text,
                    "color": color,
                    "textColor": tc,
                    "shape": shape,
                    "value": round(y_val, 6) if y_val is not None else None,
                    "title": title,
                }
            )

    def status_tag(self, active: bool, text: str, color: str = "#9598A1") -> None:
        if active:
            self.status_tags.append({"text": text, "color": color})

    def export(self) -> dict[str, Any]:
        return {
            "overlay": self.overlay,
            "plots": self.plots,
            "hlines": self.hlines,
            "fills": self.fills,
            "bgcolors": self.bgcolors,
            "markers": self.markers,
            "statusTags": self.status_tags,
        }
