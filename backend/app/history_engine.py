"""Deep historical data engine: multi-exchange crypto stitching, CSV import, and synthetic indices."""

from __future__ import annotations

import csv
import io
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import ccxt
import numpy as np
import pandas as pd

from .config import DATA_DIR
from .db import add_watchlist_item, get_history_stats, load_candles, update_watchlist_quote, upsert_candles
from .market_data import BINANCE_NATIVE_TFS, TIMEFRAME_SECONDS, candles_to_df, normalize_timeframe

logger = logging.getLogger(__name__)

SYNTHETIC_CONFIG_PATH = DATA_DIR / "synthetic_indices.json"

DEFAULT_SYNTHETIC_INDICES: list[dict[str, Any]] = [
    {
        "symbol": "INDEX:CRYPTO_MAJOR",
        "display_name": "CRYPTO MAJOR (Index)",
        "base": 100.0,
        "components": [
            {"symbol": "BTC/USDT", "provider": "binance", "weight": 0.55},
            {"symbol": "ETH/USDT", "provider": "binance", "weight": 0.30},
            {"symbol": "SOL/USDT", "provider": "binance", "weight": 0.15},
        ],
    },
    {
        "symbol": "INDEX:ALT_BASKET",
        "display_name": "ALT BASKET (Index)",
        "base": 100.0,
        "components": [
            {"symbol": "ETH/USDT", "provider": "binance", "weight": 0.30},
            {"symbol": "SOL/USDT", "provider": "binance", "weight": 0.25},
            {"symbol": "ATOM/USDT", "provider": "binance", "weight": 0.20},
            {"symbol": "NEXO/USDT", "provider": "binance", "weight": 0.15},
            {"symbol": "OSMO/USDT", "provider": "binance", "weight": 0.10},
        ],
    },
]

# In-memory registry of background backfill jobs
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


def load_synthetic_config() -> list[dict[str, Any]]:
    if not SYNTHETIC_CONFIG_PATH.exists():
        SYNTHETIC_CONFIG_PATH.write_text(
            json.dumps(DEFAULT_SYNTHETIC_INDICES, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return DEFAULT_SYNTHETIC_INDICES
    try:
        return json.loads(SYNTHETIC_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_SYNTHETIC_INDICES


def ensure_synthetic_in_watchlist() -> None:
    configs = load_synthetic_config()
    for idx, cfg in enumerate(configs):
        add_watchlist_item(
            {
                "symbol": cfg["symbol"],
                "display_name": cfg.get("display_name", cfg["symbol"]),
                "provider": "synthetic",
                "asset_class": "index",
                "section": "INDICES",
                "flag": "green",
                "sort_order": 5 + idx,
            }
        )


def rebuild_synthetic_index(
    cfg: dict[str, Any],
    timeframe: str = "1d",
    limit: int = 5000,
) -> dict[str, Any]:
    """Build a normalized OHLCV composite index from cached component candles."""
    tf = normalize_timeframe(timeframe)
    components = cfg.get("components", [])
    base_val = float(cfg.get("base", 100.0))

    series_map: list[tuple[float, pd.DataFrame]] = []
    for comp in components:
        rows = load_candles(comp["symbol"], comp.get("provider", "binance"), tf, limit=limit)
        if not rows:
            continue
        df = candles_to_df(rows).set_index("time")
        series_map.append((float(comp.get("weight", 1.0)), df))

    if not series_map:
        return {"symbol": cfg["symbol"], "timeframe": tf, "bars": 0}

    # Normalize each component to 1.0 at its first available close, then combine on union of timestamps
    all_times = sorted(set().union(*[df.index.tolist() for _, df in series_map]))
    idx = pd.Index(all_times, name="time")

    total_w = np.zeros(len(idx), dtype="float64")
    agg_o = np.zeros(len(idx), dtype="float64")
    agg_h = np.zeros(len(idx), dtype="float64")
    agg_l = np.zeros(len(idx), dtype="float64")
    agg_c = np.zeros(len(idx), dtype="float64")
    agg_v = np.zeros(len(idx), dtype="float64")

    for w, df in series_map:
        first_c = float(df["close"].iloc[0])
        if first_c <= 0:
            continue
        reindexed = df.reindex(idx).ffill()
        valid = reindexed["close"].notna().to_numpy(dtype=bool)
        if not valid.any():
            continue

        o = (reindexed["open"] / first_c).fillna(0.0).to_numpy(dtype="float64")
        h = (reindexed["high"] / first_c).fillna(0.0).to_numpy(dtype="float64")
        l = (reindexed["low"] / first_c).fillna(0.0).to_numpy(dtype="float64")
        c = (reindexed["close"] / first_c).fillna(0.0).to_numpy(dtype="float64")
        v = reindexed["volume"].fillna(0.0).to_numpy(dtype="float64")

        agg_o[valid] += w * o[valid]
        agg_h[valid] += w * h[valid]
        agg_l[valid] += w * l[valid]
        agg_c[valid] += w * c[valid]
        agg_v[valid] += v[valid]
        total_w[valid] += w

    out_rows: list[dict[str, Any]] = []
    for i, ts in enumerate(all_times):
        if total_w[i] <= 0:
            continue
        scale = base_val / total_w[i]
        o_v = float(agg_o[i] * scale)
        h_v = float(agg_h[i] * scale)
        l_v = float(agg_l[i] * scale)
        c_v = float(agg_c[i] * scale)
        h_v = max(h_v, o_v, c_v)
        l_v = min(l_v, o_v, c_v)
        out_rows.append(
            {
                "time": int(ts),
                "open": round(o_v, 4),
                "high": round(h_v, 4),
                "low": round(l_v, 4),
                "close": round(c_v, 4),
                "volume": round(float(agg_v[i]), 2),
            }
        )

    if out_rows:
        upsert_candles(cfg["symbol"], "synthetic", tf, out_rows)
        if len(out_rows) >= 2:
            last_c = out_rows[-1]["close"]
            prev_c = out_rows[-2]["close"]
            chg = ((last_c - prev_c) / prev_c * 100.0) if prev_c else 0.0
            update_watchlist_quote(cfg["symbol"], last_c, round(chg, 2))

    return {"symbol": cfg["symbol"], "timeframe": tf, "bars": len(out_rows)}


def rebuild_all_synthetic_indices(timeframes: tuple[str, ...] = ("1d", "4h", "1h")) -> list[dict[str, Any]]:
    ensure_synthetic_in_watchlist()
    results = []
    for cfg in load_synthetic_config():
        for tf in timeframes:
            results.append(rebuild_synthetic_index(cfg, timeframe=tf))
    return results


def _fmt_date(ts: int | None) -> str:
    if ts is None:
        return "—"
    return pd.Timestamp(int(ts), unit="s", tz="UTC").strftime("%Y-%m-%d")


def _fetch_exchange_backwards(
    exchange_id: str,
    symbol: str,
    timeframe: str,
    max_bars: int = 12000,
    stop_after_ts: int | None = None,
    on_progress: Any = None,
) -> list[dict[str, Any]]:
    """Fetch candles backwards on a ccxt exchange up to max_bars."""
    cls = getattr(ccxt, exchange_id, None)
    if cls is None:
        return []
    ex = cls({"enableRateLimit": True})
    try:
        ex.load_markets()
    except Exception:
        return []

    # Prefer /USD pair when backfilling older history on USD-native exchanges (Bitstamp, Coinbase, Kraken)
    if exchange_id in ("bitstamp", "coinbase", "kraken") and symbol.endswith("/USDT"):
        usd_alt = symbol[:-1]  # BTC/USDT -> BTC/USD
        if usd_alt in ex.markets:
            symbol = usd_alt
    elif symbol not in ex.markets:
        if symbol.endswith("/USDT"):
            alt = symbol[:-1]
            if alt in ex.markets:
                symbol = alt
            else:
                return []
        else:
            return []

    if timeframe not in getattr(ex, "timeframes", {}):
        return []

    tf_ms = TIMEFRAME_SECONDS.get(timeframe, 3600) * 1000
    chunk = 1000 if exchange_id == "binance" else 720 if exchange_id == "kraken" else 300
    end_ms = (stop_after_ts * 1000) if stop_after_ts else int(time.time() * 1000)
    collected: dict[int, dict[str, Any]] = {}
    empty_hits = 0

    while len(collected) < max_bars and empty_hits < 3:
        since_ms = max(1262304000000, end_ms - chunk * tf_ms)  # floor: 2010-01-01
        try:
            batch = ex.fetch_ohlcv(symbol, timeframe=timeframe, since=since_ms, limit=chunk)
        except Exception as exc:
            logger.debug("%s fetch_ohlcv failed for %s (%s): %s", exchange_id, symbol, timeframe, exc)
            break
        if not batch:
            empty_hits += 1
            end_ms = since_ms
            continue

        added = 0
        for bar in batch:
            ts = int(bar[0] // 1000)
            if stop_after_ts and ts >= stop_after_ts:
                continue
            if ts not in collected:
                collected[ts] = {
                    "time": ts,
                    "open": float(bar[1]),
                    "high": float(bar[2]),
                    "low": float(bar[3]),
                    "close": float(bar[4]),
                    "volume": float(bar[5] or 0.0),
                }
                added += 1

        if on_progress:
            oldest = min(collected.keys()) if collected else None
            on_progress(exchange_id, len(collected), oldest)

        first_ts_ms = int(batch[0][0])
        if first_ts_ms <= 1262304000000 or first_ts_ms >= end_ms:
            break
        if added == 0:
            # Step further back in case exchange returned a sparse/already-seen window
            if stop_after_ts and first_ts_ms >= stop_after_ts * 1000:
                end_ms = since_ms
                empty_hits += 1
                continue
            break
        end_ms = first_ts_ms

    rows = sorted(collected.values(), key=lambda r: r["time"])
    return rows


def start_backfill_job(
    symbol: str,
    provider: str,
    timeframe: str,
    max_bars: int = 12000,
    align_ratio: bool = True,
) -> dict[str, Any]:
    job_id = str(uuid.uuid4())[:8]
    tf = normalize_timeframe(timeframe)
    job = {
        "job_id": job_id,
        "symbol": symbol,
        "provider": provider,
        "timeframe": tf,
        "status": "running",
        "current_source": provider,
        "fetched_bars": 0,
        "oldest_ts": None,
        "message": "Démarrage du téléchargement...",
        "error": None,
    }
    with _jobs_lock:
        _jobs[job_id] = job

    def _run() -> None:
        try:
            def _prog(src: str, count: int, oldest: int | None) -> None:
                with _jobs_lock:
                    job["current_source"] = src
                    job["fetched_bars"] = count
                    job["oldest_ts"] = oldest
                    dt_str = _fmt_date(oldest)
                    job["message"] = f"{src}: {count} bougies (jusqu'au {dt_str})"

            if provider == "binance" and tf in BINANCE_NATIVE_TFS:
                # 1. Primary exchange: Binance (full history backwards)
                primary_rows = _fetch_exchange_backwards(
                    "binance", symbol, tf, max_bars=max_bars, on_progress=_prog
                )
                if primary_rows:
                    upsert_candles(symbol, "binance", tf, primary_rows)

                stats = get_history_stats(symbol, "binance", tf)
                oldest_primary = stats["oldest"]
                first_primary_open = None
                if oldest_primary is not None:
                    first_bar = load_candles(symbol, "binance", tf, limit=1, before=oldest_primary + 1)
                    if first_bar:
                        first_primary_open = first_bar[0]["open"]

                # 2. Priority + Backfill stitching from older exchanges (Bitstamp 2011+ -> Coinbase 2015+ -> Kraken)
                total_stitched = len(primary_rows)
                for sec_ex in ("bitstamp", "coinbase", "kraken"):
                    if oldest_primary is None:
                        break
                    sec_rows = _fetch_exchange_backwards(
                        sec_ex,
                        symbol,
                        tf,
                        max_bars=max(2000, max_bars - total_stitched),
                        stop_after_ts=oldest_primary,
                        on_progress=_prog,
                    )
                    if not sec_rows:
                        continue
                    # Optional ratio adjustment at junction to eliminate USDT/USD seam jump
                    if align_ratio and first_primary_open and sec_rows[-1]["close"] > 0:
                        ratio = first_primary_open / sec_rows[-1]["close"]
                        if 0.90 <= ratio <= 1.10 and abs(ratio - 1.0) > 0.0005:
                            for r in sec_rows:
                                r["open"] = round(r["open"] * ratio, 6)
                                r["high"] = round(r["high"] * ratio, 6)
                                r["low"] = round(r["low"] * ratio, 6)
                                r["close"] = round(r["close"] * ratio, 6)
                    upsert_candles(symbol, "binance", tf, sec_rows)
                    oldest_primary = sec_rows[0]["time"]
                    first_primary_open = sec_rows[0]["open"]
                    total_stitched += len(sec_rows)

                final_stats = get_history_stats(symbol, "binance", tf)
                with _jobs_lock:
                    job["status"] = "done"
                    job["fetched_bars"] = final_stats["count"]
                    job["oldest_ts"] = final_stats["oldest"]
                    dt_str = _fmt_date(final_stats["oldest"])
                    job["message"] = f"Terminé : {final_stats['count']} bougies en cache (depuis {dt_str})"
            else:
                from .market_data import market_data

                rows = market_data.get_candles(symbol, tf, provider=provider, limit=25000, refresh=True)
                if symbol == "^GSPC" and tf in ("1d", "1w", "1M"):
                    try:
                        import urllib.request

                        url = "https://raw.githubusercontent.com/datasets/s-and-p-500/master/data/data.csv"
                        with urllib.request.urlopen(url, timeout=15) as resp:
                            csv_bytes = resp.read().decode("utf-8")
                        stats_spx = get_history_stats(symbol, provider, tf)
                        oldest_spx = stats_spx["oldest"] or 0
                        shiller_rows: list[dict[str, Any]] = []
                        reader = csv.DictReader(io.StringIO(csv_bytes))
                        for r in reader:
                            dt_str = r.get("Date") or r.get("date")
                            sp500_str = r.get("SP500") or r.get("sp500")
                            if not dt_str or not sp500_str:
                                continue
                            ts = int(pd.to_datetime(dt_str, utc=True).timestamp())
                            if oldest_spx and ts >= oldest_spx:
                                continue
                            p = float(sp500_str)
                            shiller_rows.append(
                                {"time": ts, "open": p, "high": p, "low": p, "close": p, "volume": 0.0}
                            )
                        if shiller_rows:
                            upsert_candles(symbol, provider, tf, shiller_rows)
                    except Exception as sh_exc:
                        logger.warning("Shiller SPX backfill skipped: %s", sh_exc)

                final_stats = get_history_stats(symbol, provider, tf)
                dt_str = _fmt_date(final_stats["oldest"])
                with _jobs_lock:
                    job["status"] = "done"
                    job["fetched_bars"] = final_stats["count"]
                    job["oldest_ts"] = final_stats["oldest"]
                    job["message"] = f"Terminé : {final_stats['count']} bougies en cache (depuis {dt_str})"
        except Exception as exc:
            logger.exception("Backfill failed for %s", symbol)
            with _jobs_lock:
                job["status"] = "error"
                job["error"] = str(exc)
                job["message"] = f"Erreur : {exc}"

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return dict(job)


def get_backfill_job(job_id: str) -> dict[str, Any] | None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def import_csv_candles(
    csv_text: str,
    symbol: str,
    provider: str,
    timeframe: str,
) -> dict[str, Any]:
    """Import OHLCV CSV text (columns: time/date/timestamp, open, high, low, close, volume)."""
    tf = normalize_timeframe(timeframe)
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows: list[dict[str, Any]] = []

    for raw in reader:
        norm = {k.strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items() if k}
        t_val = norm.get("time") or norm.get("timestamp") or norm.get("date") or norm.get("datetime")
        if not t_val:
            continue
        try:
            # Numeric epoch (seconds or ms)
            num_t = float(t_val)
            ts = int(num_t // 1000) if num_t > 1e12 else int(num_t)
        except ValueError:
            dt = pd.to_datetime(t_val, utc=True)
            ts = int(dt.timestamp())

        try:
            rows.append(
                {
                    "time": ts,
                    "open": float(norm["open"]),
                    "high": float(norm["high"]),
                    "low": float(norm["low"]),
                    "close": float(norm["close"]),
                    "volume": float(norm.get("volume") or 0.0),
                }
            )
        except (KeyError, ValueError):
            continue

    inserted = upsert_candles(symbol, provider, tf, rows)
    return {"symbol": symbol, "provider": provider, "timeframe": tf, "imported": inserted}
