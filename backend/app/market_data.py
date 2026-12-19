import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import pandas as pd

from .db import load_candles, update_watchlist_quote, upsert_candles

logger = logging.getLogger(__name__)

# Map canonical timeframe strings (and Pine Script timeframe codes) to seconds
TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "2m": 120,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "45m": 2700,
    "1h": 3600,
    "2h": 7200,
    "3h": 10800,
    "4h": 14400,
    "6h": 21600,
    "8h": 28800,
    "12h": 43200,
    "1d": 86400,
    "2d": 172800,
    "3d": 259200,
    "1w": 604800,
    "2w": 1209600,
    "1M": 2592000,
    "3M": 7776000,
    "6M": 15552000,
    "12M": 31104000,
}


def candle_close_times(times: pd.Series, timeframe: str) -> pd.Series:
    """Return UTC close timestamps, using calendar months for monthly candles."""
    tf = normalize_timeframe(timeframe)
    timestamps = pd.Series(times, copy=False).astype("int64")
    if tf.endswith("M"):
        months = int(tf[:-1])
        dates = pd.to_datetime(timestamps, unit="s", utc=True)
        return (dates + pd.DateOffset(months=months)).dt.as_unit("ns").astype("int64") // 1_000_000_000
    return timestamps + TIMEFRAME_SECONDS[tf]

# Pine Script timeframe string -> canonical timeframe
PINE_TF_TO_CANONICAL: dict[str, str] = {
    "1": "1m",
    "2": "2m",
    "3": "3m",
    "5": "5m",
    "10": "10m",
    "15": "15m",
    "30": "30m",
    "45": "45m",
    "60": "1h",
    "120": "2h",
    "180": "3h",
    "240": "4h",
    "360": "6h",
    "480": "8h",
    "720": "12h",
    "D": "1d",
    "1D": "1d",
    "2D": "2d",
    "3D": "3d",
    "W": "1w",
    "1W": "1w",
    "2W": "2w",
    "M": "1M",
    "1M": "1M",
    "3M": "3M",
    "6M": "6M",
    "12M": "12M",
}

CANONICAL_TO_PINE_TF: dict[str, str] = {
    "1m": "1",
    "2m": "2",
    "3m": "3",
    "5m": "5",
    "10m": "10",
    "15m": "15",
    "30m": "30",
    "45m": "45",
    "1h": "60",
    "2h": "120",
    "3h": "180",
    "4h": "240",
    "6h": "360",
    "8h": "480",
    "12h": "720",
    "1d": "D",
    "2d": "2D",
    "3d": "3D",
    "1w": "W",
    "2w": "2W",
    "1M": "M",
    "3M": "3M",
    "6M": "6M",
    "12M": "12M",
}

# Pandas resample frequency for derived timeframes
PANDAS_RESAMPLE_RULE: dict[str, str] = {
    "2m": "2min",
    "3m": "3min",
    "5m": "5min",
    "10m": "10min",
    "15m": "15min",
    "30m": "30min",
    "45m": "45min",
    "1h": "1h",
    "2h": "2h",
    "3h": "3h",
    "4h": "4h",
    "6h": "6h",
    "8h": "8h",
    "12h": "12h",
    "1d": "1D",
    "2d": "2D",
    "3d": "3D",
    "1w": "1W-MON",
    "2w": "2W-MON",
    "1M": "1MS",
    "3M": "3MS",
    "6M": "6MS",
    "12M": "12MS",
}

BINANCE_NATIVE_TFS = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"}
YAHOO_NATIVE_TFS = {
    "1m": ("7d", "1m"),
    "2m": ("60d", "2m"),
    "5m": ("60d", "5m"),
    "15m": ("60d", "15m"),
    "30m": ("60d", "30m"),
    "1h": ("730d", "1h"),
    "1d": ("max", "1d"),
    "1w": ("max", "1wk"),
    "1M": ("max", "1mo"),
}

# Base timeframe to fetch before resampling when a TF is not natively supported
RESAMPLE_SOURCE_BINANCE = {
    "2m": "1m",
    "10m": "5m",
    "45m": "15m",
    "3h": "1h",
    "2d": "1d",
    "2w": "1w",
    "3M": "1M",
    "6M": "1M",
    "12M": "1M",
}

RESAMPLE_SOURCE_YAHOO = {
    "3m": "1m",
    "10m": "5m",
    "45m": "15m",
    "2h": "1h",
    "3h": "1h",
    "4h": "1h",
    "6h": "1h",
    "8h": "1h",
    "12h": "1h",
    "2d": "1d",
    "3d": "1d",
    "2w": "1w",
    "3M": "1M",
    "6M": "1M",
    "12M": "1M",
}


def normalize_timeframe(tf: str) -> str:
    if tf in TIMEFRAME_SECONDS:
        return tf
    if tf in PINE_TF_TO_CANONICAL:
        return PINE_TF_TO_CANONICAL[tf]
    low = tf.lower()
    if low in TIMEFRAME_SECONDS:
        return low
    raise ValueError(f"Unsupported timeframe: {tf}")


def infer_provider(symbol: str) -> str:
    if "/" in symbol:
        return "binance"
    upper = symbol.upper()
    if upper.endswith("USDT") and len(upper) > 4:
        return "binance"
    return "yahoo"


def candles_to_df(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])
    df = pd.DataFrame(rows)
    df["time"] = df["time"].astype("int64")
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype("float64")
    df = df.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    return df


def closed_candles_to_df(
    rows: list[dict[str, Any]], timeframe: str, now: int | None = None
) -> pd.DataFrame:
    """Normalize provider candles and exclude bars whose UTC close is in the future."""
    df = candles_to_df(rows)
    if df.empty:
        return df
    now_sec = int(time.time()) if now is None else int(now)
    close_times = candle_close_times(df["time"], timeframe)
    return df.loc[close_times <= now_sec].reset_index(drop=True)


def resample_ohlcv(df: pd.DataFrame, target_tf: str) -> pd.DataFrame:
    if df.empty:
        return df
    rule = PANDAS_RESAMPLE_RULE.get(target_tf)
    if not rule:
        return df
    tmp = df.copy()
    tmp["dt"] = pd.to_datetime(tmp["time"], unit="s", utc=True)
    tmp = tmp.set_index("dt")
    res = (
        tmp.resample(rule, label="left", closed="left")
        .agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            }
        )
        .dropna(subset=["open", "high", "low", "close"])
    )
    res["time"] = res.index.as_unit("s").astype("int64")
    return res[["time", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


class MarketDataService:
    def __init__(self) -> None:
        self._binance = None
        self._binance_markets_cache: list[dict[str, str]] | None = None
        self._binance_markets_loaded_at: float = 0.0

    def _binance_client(self):
        if self._binance is None:
            import ccxt
            self._binance = ccxt.binance({"enableRateLimit": True})
        return self._binance

    def _fetch_binance_raw(self, symbol: str, timeframe: str, limit: int = 1000) -> list[dict[str, Any]]:
        ccxt_sym = symbol
        if "/" not in ccxt_sym and ccxt_sym.upper().endswith("USDT"):
            ccxt_sym = f"{ccxt_sym[:-4].upper()}/USDT"

        # Paginate up to `limit` candles backwards if needed (Binance max 1000 per call)
        batch_limit = min(limit, 1000)
        all_ohlcv: list[list[float]] = []

        if limit <= 1000:
            all_ohlcv = self._binance_client().fetch_ohlcv(ccxt_sym, timeframe=timeframe, limit=batch_limit)
        else:
            tf_ms = TIMEFRAME_SECONDS.get(timeframe, 3600) * 1000
            since = int(time.time() * 1000) - limit * tf_ms
            while len(all_ohlcv) < limit:
                batch = self._binance_client().fetch_ohlcv(ccxt_sym, timeframe=timeframe, since=since, limit=1000)
                if not batch:
                    break
                all_ohlcv.extend(batch)
                last_ts = int(batch[-1][0])
                if len(batch) < 1000 or last_ts <= since:
                    break
                since = last_ts + tf_ms
                if len(all_ohlcv) >= limit:
                    break

        rows: list[dict[str, Any]] = []
        seen: set[int] = set()
        for bar in all_ohlcv:
            ts = int(bar[0] // 1000)
            if ts in seen:
                continue
            seen.add(ts)
            rows.append(
                {
                    "time": ts,
                    "open": float(bar[1]),
                    "high": float(bar[2]),
                    "low": float(bar[3]),
                    "close": float(bar[4]),
                    "volume": float(bar[5] or 0.0),
                }
            )
        rows.sort(key=lambda r: r["time"])
        return rows[-limit:]

    def _fetch_yahoo_raw(self, symbol: str, timeframe: str) -> list[dict[str, Any]]:
        import yfinance as yf
        period, interval = YAHOO_NATIVE_TFS[timeframe]
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period=period, interval=interval, auto_adjust=False)
        if hist is None or hist.empty:
            return []

        rows: list[dict[str, Any]] = []
        for idx, row in hist.iterrows():
            if pd.isna(row["Open"]) or pd.isna(row["Close"]):
                continue
            ts = int(pd.Timestamp(idx).tz_convert("UTC").timestamp()) if getattr(idx, "tzinfo", None) else int(
                pd.Timestamp(idx, tz="UTC").timestamp()
            )
            rows.append(
                {
                    "time": ts,
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "volume": float(row["Volume"]) if not pd.isna(row.get("Volume", 0.0)) else 0.0,
                }
            )
        rows.sort(key=lambda r: r["time"])
        return rows

    def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        provider: str | None = None,
        limit: int = 1000,
        refresh: bool = True,
    ) -> list[dict[str, Any]]:
        tf = normalize_timeframe(timeframe)
        prov = provider or infer_provider(symbol)

        cached = load_candles(symbol, prov, tf, limit=limit)
        now_sec = int(time.time())
        tf_sec = TIMEFRAME_SECONDS.get(tf, 3600)

        # Skip network fetch if cache is fresh enough and refresh wasn't forced
        is_fresh = bool(cached) and (now_sec - cached[-1]["time"]) < max(tf_sec // 2, 30)
        if not refresh and cached:
            return cached[-limit:]
        if is_fresh and len(cached) >= min(limit, 200):
            return cached[-limit:]

        try:
            fetched: list[dict[str, Any]] = []
            if prov == "binance":
                if tf in BINANCE_NATIVE_TFS:
                    fetched = self._fetch_binance_raw(symbol, tf, limit=limit)
                else:
                    src_tf = RESAMPLE_SOURCE_BINANCE.get(tf, "1h")
                    ratio = max(1, TIMEFRAME_SECONDS[tf] // TIMEFRAME_SECONDS[src_tf])
                    raw = self._fetch_binance_raw(symbol, src_tf, limit=min(limit * ratio, 3000))
                    if raw:
                        upsert_candles(symbol, prov, src_tf, raw)
                        full_raw = load_candles(symbol, prov, src_tf, limit=5000)
                        resampled = resample_ohlcv(candles_to_df(full_raw), tf)
                        fetched = resampled.to_dict("records")
            else:
                if tf in YAHOO_NATIVE_TFS:
                    fetched = self._fetch_yahoo_raw(symbol, tf)
                else:
                    src_tf = RESAMPLE_SOURCE_YAHOO.get(tf, "1d")
                    raw = self._fetch_yahoo_raw(symbol, src_tf)
                    if raw:
                        upsert_candles(symbol, prov, src_tf, raw)
                        full_raw = load_candles(symbol, prov, src_tf, limit=5000)
                        resampled = resample_ohlcv(candles_to_df(full_raw), tf)
                        fetched = resampled.to_dict("records")

            if fetched:
                upsert_candles(symbol, prov, tf, fetched)
                # Update watchlist quote if daily or latest candle available
                if len(fetched) >= 2:
                    last_c = fetched[-1]["close"]
                    prev_c = fetched[-2]["close"]
                    chg = ((last_c - prev_c) / prev_c * 100.0) if prev_c else 0.0
                    update_watchlist_quote(symbol, last_c, round(chg, 2))
                return load_candles(symbol, prov, tf, limit=limit)
        except Exception as exc:
            logger.warning("Failed fetching %s (%s, %s): %s", symbol, prov, tf, exc)
            if cached:
                return cached[-limit:]
            raise

        return cached[-limit:]

    def get_dataframe(
        self,
        symbol: str,
        timeframe: str = "1h",
        provider: str | None = None,
        limit: int = 1000,
        refresh: bool = False,
    ) -> pd.DataFrame:
        rows = self.get_candles(symbol, timeframe, provider=provider, limit=limit, refresh=refresh)
        return candles_to_df(rows)

    def refresh_quote(self, symbol: str, provider: str) -> dict[str, Any] | None:
        try:
            rows = self.get_candles(symbol, "1d", provider=provider, limit=10, refresh=True)
            if len(rows) >= 2:
                last_p = rows[-1]["close"]
                prev_p = rows[-2]["close"]
                chg = ((last_p - prev_p) / prev_p * 100.0) if prev_p else 0.0
                update_watchlist_quote(symbol, last_p, round(chg, 2))
                return {"symbol": symbol, "last_price": last_p, "change_pct": round(chg, 2)}
            elif len(rows) == 1:
                last_p = rows[0]["close"]
                update_watchlist_quote(symbol, last_p, 0.0)
                return {"symbol": symbol, "last_price": last_p, "change_pct": 0.0}
        except Exception as exc:
            logger.warning("Quote refresh failed for %s: %s", symbol, exc)
        return None

    def search_symbols(self, query: str) -> list[dict[str, str]]:
        q = query.strip().upper()
        if not q:
            return []
        results: list[dict[str, str]] = []

        # 1. Binance markets (cached for 1h)
        try:
            if not self._binance_markets_cache or (time.time() - self._binance_markets_loaded_at) > 3600:
                markets = self._binance_client().load_markets()
                self._binance_markets_cache = [
                    {
                        "symbol": sym,
                        "display_name": sym.replace("/", ""),
                        "provider": "binance",
                        "asset_class": "crypto",
                    }
                    for sym, info in markets.items()
                    if info.get("spot") and info.get("active") and info.get("quote") in ("USDT", "BTC", "ETH", "EUR")
                ]
                self._binance_markets_loaded_at = time.time()

            for m in self._binance_markets_cache:
                if q in m["symbol"].upper() or q in m["display_name"].upper():
                    results.append(m)
                    if len(results) >= 12:
                        break
        except Exception as exc:
            logger.debug("Binance search failed: %s", exc)

        # 2. Direct Yahoo Finance ticker option (always let user add any Yahoo ticker like AAPL, CW8.PA, SCWX.DE)
        if "/" not in q:
            results.append(
                {
                    "symbol": q,
                    "display_name": q,
                    "provider": "yahoo",
                    "asset_class": "stock",
                }
            )
        return results[:15]

    async def stream_binance_kline(self, symbol: str, timeframe: str) -> AsyncIterator[dict[str, Any]]:
        """Yield live OHLCV bar updates from Binance public WebSocket."""
        tf = normalize_timeframe(timeframe)
        if tf not in BINANCE_NATIVE_TFS:
            return
        stream_sym = symbol.replace("/", "").lower()
        url = f"wss://stream.binance.com:9443/ws/{stream_sym}@kline_{tf}"
        while True:
            try:
                import websockets
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                    async for raw_msg in ws:
                        data = json.loads(raw_msg)
                        k = data.get("k")
                        if not k:
                            continue
                        candle = {
                            "time": int(k["t"] // 1000),
                            "open": float(k["o"]),
                            "high": float(k["h"]),
                            "low": float(k["l"]),
                            "close": float(k["c"]),
                            "volume": float(k["v"]),
                            "is_closed": bool(k["x"]),
                        }
                        yield candle
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Binance WS reconnect for %s: %s", symbol, exc)
                await asyncio.sleep(3)


market_data = MarketDataService()
