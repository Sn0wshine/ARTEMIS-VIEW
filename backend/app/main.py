"""FastAPI backend for the local TradingView-like application."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from watchfiles import awatch

from fastapi.middleware.gzip import GZipMiddleware
from .backtester import BacktestConfig, run_backtest
from .config import SCRIPTS_DIR, SUPPORTED_TIMEFRAMES
from .db import (
    add_watchlist_item,
    clear_drawings,
    delete_backtest_run,
    delete_drawing,
    delete_watchlist_item,
    get_best_runs_by_strategy,
    get_backtest_run,
    get_history_stats,
    get_watchlist,
    init_db,
    list_backtest_runs,
    list_drawings,
    load_candles,
    save_backtest_run,
    save_drawing,
    update_watchlist_flag,
    upsert_candles,
)
from .lab_engine import (
    apply_htf_filter_to_signals,
    build_discovered_strategy_code,
    cancel_wizard_job,
    create_strategy_variant,
    generate_ai_strategy,
    get_ollama_status,
    get_wizard_job,
    resolve_htf_candidates,
    run_auto_discovery,
    run_auto_wizard,
    run_backtest_with_split,
    run_grid_search,
    run_monte_carlo,
    run_signal_edge_profiler,
    run_walk_forward,
    save_generated_strategy,
    start_wizard_job,
)
from .history_engine import (
    ensure_synthetic_in_watchlist,
    get_backfill_job,
    import_csv_candles,
    load_synthetic_config,
    rebuild_all_synthetic_indices,
    start_backfill_job,
)
from .market_data import candles_to_df, closed_candles_to_df, infer_provider, market_data, normalize_timeframe
from .script_loader import registry
from .script_sdk import ScriptContext, resolve_inputs

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Active WebSocket listeners for script hot-reload notifications
_hot_reload_clients: set[WebSocket] = set()


async def _watch_scripts_loop() -> None:
    try:
        async for changes in awatch(SCRIPTS_DIR):
            py_changes = [str(p) for _, p in changes if str(p).endswith(".py")]
            if not py_changes:
                continue
            logger.info("Scripts modified on disk, reloading: %s", py_changes)
            registry.reload_all()
            dead: list[WebSocket] = []
            for ws in list(_hot_reload_clients):
                try:
                    await ws.send_json({"event": "scripts_reloaded", "files": py_changes})
                except Exception:
                    dead.append(ws)
            for ws in dead:
                _hot_reload_clients.discard(ws)
    except asyncio.CancelledError:
        return


async def _background_collector_loop() -> None:
    """Periodically fetch recent 15m, 1h, and 1d candles for the watchlist (every 15 minutes)."""
    await asyncio.sleep(20)
    while True:
        try:
            items = get_watchlist()
            for item in items:
                if item["provider"] == "synthetic":
                    continue
                for tf in ("15m", "1h", "4h", "1d", "1w"):
                    try:
                        await asyncio.to_thread(
                            market_data.get_candles,
                            item["symbol"],
                            tf,
                            item["provider"],
                            300,
                            True,
                        )
                    except Exception:
                        pass
            await asyncio.to_thread(rebuild_all_synthetic_indices, ("1w", "1d", "4h", "1h"))
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.debug("Collector cycle error: %s", exc)
        await asyncio.sleep(900)


from . import experiments

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    registry.reload_all()
    watcher_task = asyncio.create_task(_watch_scripts_loop())
    collector_task = asyncio.create_task(_background_collector_loop())
    try:
        yield
    finally:
        watcher_task.cancel()
        collector_task.cancel()


app = FastAPI(title="Local TradingView API", version="2.0.0", lifespan=lifespan)

app.add_middleware(GZipMiddleware, minimum_size=4096, compresslevel=2)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic Models ---
class WatchlistAddRequest(BaseModel):
    symbol: str
    display_name: str | None = None
    provider: str | None = None
    asset_class: str = "stock"
    section: str = "WATCHLIST"
    flag: str | None = None


class WatchlistFlagRequest(BaseModel):
    flag: str | None = None


class DrawingPayload(BaseModel):
    id: str
    symbol: str
    timeframe: str = "1h"
    tool: str
    points: list[dict[str, Any]]
    style: dict[str, Any] = {}


class BackfillRequest(BaseModel):
    symbol: str
    provider: str | None = None
    timeframe: str = "1d"
    max_bars: int = 12000
    align_ratio: bool = True


class CsvImportRequest(BaseModel):
    symbol: str
    provider: str = "yahoo"
    timeframe: str = "1d"
    csv_text: str


class ScriptSourcePayload(BaseModel):
    code: str


class IndicatorRunRequest(BaseModel):
    before: int | None = None
    latest: dict[str, float] | None = None
    script_id: str
    symbol: str
    provider: str | None = None
    timeframe: str = "1h"
    limit: int = 1000
    inputs: dict[str, Any] = {}


class BacktestRunRequest(BaseModel):
    strategy_id: str
    symbol: str
    provider: str | None = None
    timeframe: str = "1h"
    limit: int = 0  # 0 = all available bars in SQLite
    inputs: dict[str, Any] = {}
    initial_capital: float = 10000.0
    position_size_mode: str = "percent"
    position_size_value: float = 100.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    allow_short: bool = True
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None
    atr_sl_mult: float | None = None
    atr_tp_mult: float | None = None
    risk_per_trade_pct: float | None = None
    htf_tf: str | None = None
    htf_filter: str | None = None
    train_pct: int = 70
    save_run: bool = True
    forward_start: int | None = None
    script_digest: str | None = None
    forward_run_id: int | None = None


class OptimizeRequest(BaseModel):
    strategy_id: str
    symbol: str
    provider: str | None = None
    timeframe: str = "1d"
    limit: int = 0  # 0 = all available bars in SQLite
    base_inputs: dict[str, Any] = {}
    param_ranges: dict[str, Any] = {}
    initial_capital: float = 10000.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    allow_short: bool = True
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None
    atr_sl_mult: float | None = None
    atr_tp_mult: float | None = None
    risk_per_trade_pct: float | None = None
    train_pct: int = 70
    rank_by: str = "sharpe_ratio"
    max_combos: int = 60


class AiGenerateRequest(BaseModel):
    model: str
    prompt: str
    context_summary: str = ""


class AiSaveStrategyRequest(BaseModel):
    filename: str
    code: str


class DiscoverRequest(BaseModel):
    final_pct: int = 20
    symbol: str
    provider: str | None = None
    timeframe: str = "1d"
    initial_capital: float = 10000.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    train_pct: int = 70
    min_trades: int = 50
    min_oos_sharpe: float = 0.2
    min_oos_pf: float = 1.1
    max_dd_pct: float = 80.0
    mode: str = "long_only"
    check_cross_assets: bool = True
    locked_entry: str | None = None
    locked_filter: str | None = None
    locked_exit: str | None = None
    locked_risk: str | None = None
    htf_tf: str | None = "auto"
    locked_htf_filter: str | None = None


class DiscoverExportRequest(BaseModel):
    entry_id: str
    filter_id: str
    exit_id: str
    profile: str | None = None
    htf_tf: str | None = None
    htf_filter_id: str | None = None
    filter2_id: str | None = None
    mode: str = "long_only"
    risk: dict[str, float | None] | None = None


class MultiTfRequest(BaseModel):
    strategy_id: str
    symbol: str
    provider: str | None = None
    inputs: dict[str, Any] = {}
    initial_capital: float = 10000.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    allow_short: bool = True


class MultiAssetRequest(BaseModel):
    strategy_id: str
    timeframe: str = "1d"
    inputs: dict[str, Any] = {}
    initial_capital: float = 10000.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    allow_short: bool = True


class WalkForwardRequest(BaseModel):
    strategy_id: str
    symbol: str
    provider: str | None = None
    timeframe: str = "1d"
    inputs: dict[str, Any] = {}
    initial_capital: float = 10000.0
    fee_pct: float = 0.1
    slippage_pct: float = 0.05
    fill_on: str = "close"
    allow_short: bool = True
    folds: int = 5


class MonteCarloRequest(BaseModel):
    trades: list[dict[str, Any]]
    initial_capital: float = 10000.0
    simulations: int = 500


class CreateVariantRequest(BaseModel):
    strategy_id: str
    variant_name: str
    overrides: dict[str, Any]


class ScannerRequest(BaseModel):
    mode: str = "artemis"  # "artemis" | strategy_id
    timeframe: str = "1d"
    lookback_bars: int = 3


class EdgeProfilerRequest(BaseModel):
    symbol: str
    provider: str | None = None
    timeframe: str = "1d"
    htf_tf: str = "auto"
    htf_filter_id: str = "htf_alf"


# --- Health & Meta ---
@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version, "timeframes": SUPPORTED_TIMEFRAMES}


# --- Market Data ---
@app.get("/api/candles")
def get_candles_endpoint(
    symbol: str,
    timeframe: str = "1h",
    provider: str | None = None,
    limit: int = Query(1000, ge=10, le=25000),
    before: int | None = None,
    refresh: bool = True,
):
    try:
        prov = provider or infer_provider(symbol)
        tf = normalize_timeframe(timeframe)
        if before is not None:
            rows = load_candles(symbol, prov, tf, limit=limit, before=before)
            return {"symbol": symbol, "provider": prov, "timeframe": tf, "candles": rows}
        if prov == "synthetic":
            rows = load_candles(symbol, "synthetic", tf, limit=limit)
            if not rows:
                rebuild_all_synthetic_indices((tf,))
                rows = load_candles(symbol, "synthetic", tf, limit=limit)
            return {"symbol": symbol, "provider": "synthetic", "timeframe": tf, "candles": rows}
        rows = market_data.get_candles(symbol, timeframe=tf, provider=prov, limit=limit, refresh=refresh)
        return {"symbol": symbol, "provider": prov, "timeframe": tf, "candles": rows}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Deep History, Stitching, CSV Import & Synthetic Indices ---
@app.get("/api/history/stats")
def history_stats_endpoint(symbol: str, provider: str | None = None, timeframe: str = "1h"):
    prov = provider or infer_provider(symbol)
    tf = normalize_timeframe(timeframe)
    return get_history_stats(symbol, prov, tf)


@app.post("/api/history/backfill")
def start_backfill_endpoint(payload: BackfillRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    return start_backfill_job(
        symbol=payload.symbol,
        provider=prov,
        timeframe=payload.timeframe,
        max_bars=payload.max_bars,
        align_ratio=payload.align_ratio,
    )


@app.get("/api/history/backfill/{job_id}")
def backfill_status_endpoint(job_id: str):
    job = get_backfill_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.post("/api/history/import-csv")
def import_csv_endpoint(payload: CsvImportRequest):
    try:
        return import_csv_candles(
            csv_text=payload.csv_text,
            symbol=payload.symbol.strip(),
            provider=payload.provider.strip(),
            timeframe=payload.timeframe,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/indices")
def list_indices_endpoint():
    return {"indices": load_synthetic_config()}


@app.post("/api/indices/rebuild")
def rebuild_indices_endpoint():
    res = rebuild_all_synthetic_indices(("1w", "1d", "4h", "1h"))
    return {"rebuilt": res, "items": get_watchlist()}


@app.get("/api/symbols/search")
def search_symbols_endpoint(q: str = Query(..., min_length=1)):
    return {"results": market_data.search_symbols(q)}


# --- Watchlist ---
@app.get("/api/watchlist")
def list_watchlist_endpoint():
    return {"items": get_watchlist()}


@app.post("/api/watchlist")
def add_watchlist_endpoint(payload: WatchlistAddRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    item = add_watchlist_item(
        {
            "symbol": payload.symbol.strip(),
            "display_name": (payload.display_name or payload.symbol).strip(),
            "provider": prov,
            "asset_class": payload.asset_class,
            "section": payload.section.strip() or "WATCHLIST",
            "flag": payload.flag,
        }
    )
    return {"item": item}


@app.patch("/api/watchlist/{symbol:path}/flag")
def update_flag_endpoint(symbol: str, payload: WatchlistFlagRequest):
    update_watchlist_flag(symbol, payload.flag)
    return {"ok": True}


@app.delete("/api/watchlist/{symbol:path}")
def delete_watchlist_endpoint(symbol: str):
    delete_watchlist_item(symbol)
    return {"ok": True}


@app.post("/api/watchlist/refresh")
def refresh_watchlist_endpoint():
    items = get_watchlist()
    updated = []
    for item in items:
        res = market_data.refresh_quote(item["symbol"], item["provider"])
        if res:
            updated.append(res)
    return {"updated": len(updated), "items": get_watchlist()}


# --- Drawings ---
@app.get("/api/drawings")
def get_drawings_endpoint(symbol: str):
    return {"drawings": list_drawings(symbol)}


@app.post("/api/drawings")
def save_drawing_endpoint(payload: DrawingPayload):
    saved = save_drawing(payload.model_dump())
    return {"drawing": saved}


@app.delete("/api/drawings/{drawing_id}")
def delete_drawing_endpoint(drawing_id: str):
    delete_drawing(drawing_id)
    return {"ok": True}


@app.delete("/api/drawings")
def clear_drawings_endpoint(symbol: str):
    clear_drawings(symbol)
    return {"ok": True}


# --- Scripts (Indicators & Strategies) ---
@app.get("/api/scripts/indicators")
def list_indicators_endpoint():
    return {"indicators": registry.list_indicators()}


@app.get("/api/scripts/strategies")
def list_strategies_endpoint():
    loaded = [registry.get_strategy(s["id"]) for s in registry.list_strategies()]
    loaded = [script for script in loaded if script is not None]
    scripts = {script.id: script.loaded_digest for script in loaded}
    best_map = get_best_runs_by_strategy(components=experiments.current_components(), scripts=scripts,
                                         environment=experiments.runtime_environment(), script_tree=experiments.script_tree())
    strategies = []
    for script in loaded:
        s = script.to_metadata()
        b = best_map.get(s["id"])
        strategies.append(
            {
                **s,
                "best_score": b["best_score"] if b else None,
                "best_params": b["best_params"] if b else None,
                "best_context": b["best_context"] if b else None,
            }
        )
    return {"strategies": strategies}


@app.post("/api/scripts/reload")
def reload_scripts_endpoint():
    registry.reload_all()
    return {
        "indicators": registry.list_indicators(),
        "strategies": registry.list_strategies(),
    }


@app.get("/api/scripts/{kind}/{script_id}/source")
def get_script_source_endpoint(kind: str, script_id: str):
    script = (
        registry.get_indicator(script_id)
        if kind == "indicator"
        else registry.get_strategy(script_id)
    )
    if not script:
        raise HTTPException(status_code=404, detail=f"Script '{script_id}' not found")
    return {
        "id": script.id,
        "name": script.name,
        "kind": kind,
        "file": script.path.name,
        "code": script.path.read_text(encoding="utf-8"),
    }


@app.put("/api/scripts/{kind}/{script_id}/source")
def save_script_source_endpoint(kind: str, script_id: str, payload: ScriptSourcePayload):
    script = (
        registry.get_indicator(script_id)
        if kind == "indicator"
        else registry.get_strategy(script_id)
    )
    if not script:
        raise HTTPException(status_code=404, detail=f"Script '{script_id}' not found")
    try:
        compile(payload.code, str(script.path), "exec")
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"Erreur de syntaxe ligne {exc.lineno}: {exc.msg}") from exc

    script.path.write_text(payload.code, encoding="utf-8")
    registry.reload_all()
    return {"ok": True, "id": script_id}


from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import time as clock

_workers = ProcessPoolExecutor(max_workers=2)


def _dispatch(fn, payload):
    # FastAPI exceptions cannot be unpickled in the parent process.
    try:
        return 200, fn(payload)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    except Exception as exc:
        return 500, str(exc)


def _run_worker(fn, payload, timeout):
    status, data = _workers.submit(_dispatch, fn, payload).result(timeout=timeout)
    if status != 200:
        raise HTTPException(status, data)
    return data


@lru_cache(maxsize=12)
def _history(symbol, provider, timeframe, limit, before, bucket):
    return load_candles(symbol, provider, timeframe, limit=limit, before=before)


@app.post("/api/indicators/run")
def run_indicator_endpoint(payload: IndicatorRunRequest):
    return _run_worker(_indicator, payload, 60)


def _indicator(payload):
    if not registry.get_indicator(payload.script_id):
        registry.reload_all()
    script = registry.get_indicator(payload.script_id)
    if not script:
        raise HTTPException(status_code=404, detail=f"Indicator '{payload.script_id}' not found")
    if script.path.stat().st_mtime != script.mtime:
        registry.reload_all()
        script = registry.get_indicator(payload.script_id)
    prov = payload.provider or infer_provider(payload.symbol)
    eff_limit = 1_000_000 if (payload.limit is None or payload.limit <= 0) else payload.limit
    candles = list(_history(payload.symbol, prov, normalize_timeframe(payload.timeframe), eff_limit, payload.before, int(clock.time()/3)))
    if not candles and not payload.before:
        candles = market_data.get_candles(
            payload.symbol, timeframe=payload.timeframe, provider=prov, limit=min(eff_limit, 5000), refresh=True
        )
    if payload.latest:
        import math
        try:
            bar = {key: float(payload.latest[key]) for key in ("time", "open", "high", "low", "close", "volume")}
            if not all(math.isfinite(value) for value in bar.values()) or bar["time"] != int(bar["time"]):
                raise ValueError("valeurs non finies ou date invalide")
            bar["time"] = int(bar["time"])
            if (bar["low"] <= 0 or bar["volume"] < 0 or bar["high"] < max(bar["open"], bar["close"])
                    or bar["low"] > min(bar["open"], bar["close"])):
                raise ValueError("bougie OHLC invalide")
            if payload.before is not None and bar["time"] >= payload.before:
                raise ValueError("bougie située après la limite demandée")
        except (KeyError, ValueError, OverflowError) as exc:
            raise HTTPException(422, f"Bougie invalide : {exc}") from exc
        candles = [c for c in candles if c["time"] < bar["time"]] + [bar]
    df = candles_to_df(candles)
    resolved = resolve_inputs(script.inputs, payload.inputs)
    ctx = ScriptContext(
        df=df,
        symbol=payload.symbol,
        provider=prov,
        timeframe=payload.timeframe,
        inputs=resolved,
        overlay=script.overlay,
    )
    from .script_sdk import cutoff
    from .market_data import candle_close_times
    limit = None
    if payload.before is not None and not df.empty:
        limit = min(int(candle_close_times(df.time, payload.timeframe).iloc[-1]), int(clock.time()))
    token = cutoff.set(limit)
    try:
        script.module.calculate(ctx)
    except Exception as exc:
        logger.exception("Error running indicator %s", payload.script_id)
        raise HTTPException(status_code=500, detail=f"Indicator error: {exc}") from exc
    finally:
        cutoff.reset(token)

    return {
        "script_id": script.id,
        "name": script.name,
        "inputs": resolved,
        "result": ctx.export(),
    }


@app.post("/api/backtest/run")
def backtest_route(payload: BacktestRunRequest):
    return _run_worker(_backtest_worker, payload, 300)


def _backtest_worker(payload):
    registry.reload_all()
    return run_backtest_endpoint(payload)


def run_backtest_endpoint(payload: BacktestRunRequest, original=None, changes=None):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail=f"Strategy '{payload.strategy_id}' not found")
    if payload.forward_start is not None:
        _validate_forward_run(payload, script)
    expected_components = experiments.current_components() if payload.save_run else None
    expected_environment = experiments.runtime_environment() if payload.save_run else None
    expected_script = script.loaded_digest if payload.save_run else None
    expected_tree = experiments.script_tree() if payload.save_run else None
    prov = payload.provider or infer_provider(payload.symbol)
    eff_limit = 1_000_000 if (payload.limit is None or payload.limit <= 0) else payload.limit
    candles = load_candles(payload.symbol, prov, normalize_timeframe(payload.timeframe), limit=eff_limit)
    if not candles:
        candles = market_data.get_candles(
            payload.symbol, timeframe=payload.timeframe, provider=prov, limit=min(eff_limit, 5000), refresh=True
        )
    df = closed_candles_to_df(candles, payload.timeframe)
    if payload.forward_start is not None:
        from .market_data import candle_close_times
        df = df[candle_close_times(df.time, payload.timeframe) <= clock.time()].reset_index(drop=True)
        if df.empty or df.time.iloc[-1] < payload.forward_start:
            return {"waiting": True}
    resolved = resolve_inputs(script.inputs, payload.inputs)
    ctx = ScriptContext(
        df=df,
        symbol=payload.symbol,
        provider=prov,
        timeframe=payload.timeframe,
        inputs=resolved,
        overlay=True,
    )
    try:
        signals = script.module.generate_signals(ctx)
        if payload.htf_filter and payload.htf_filter not in ("none", "htf_none", "off", "auto"):
            htf_cands = resolve_htf_candidates(payload.timeframe, payload.htf_tf or "auto")
            htf_df = None
            if htf_cands:
                htf_rows = load_candles(payload.symbol, prov, htf_cands[0], limit=1_000_000)
                if htf_rows:
                    htf_df = candles_to_df(htf_rows)
            signals = apply_htf_filter_to_signals(
                signals,
                df=df,
                base_tf=payload.timeframe,
                htf_tf=payload.htf_tf or "auto",
                htf_filter_id=payload.htf_filter,
                htf_df=htf_df,
            )
        cfg = BacktestConfig(
            initial_capital=payload.initial_capital,
            position_size_mode=payload.position_size_mode,
            position_size_value=payload.position_size_value,
            fee_pct=payload.fee_pct,
            slippage_pct=payload.slippage_pct,
            fill_on=payload.fill_on,
            allow_short=payload.allow_short,
            stop_loss_pct=payload.stop_loss_pct,
            take_profit_pct=payload.take_profit_pct,
            trailing_stop_pct=payload.trailing_stop_pct,
            atr_sl_mult=payload.atr_sl_mult,
            atr_tp_mult=payload.atr_tp_mult,
            risk_per_trade_pct=payload.risk_per_trade_pct,
        )
        if payload.forward_start is not None:
            idx = int(df.time.searchsorted(payload.forward_start))
            from .backtester import run_backtest
            tracked = run_backtest(df.iloc[idx:].reset_index(drop=True),
                {k:v.iloc[idx:].reset_index(drop=True) for k,v in signals.items()}, cfg, liquidate=False)
            _validate_forward_run(payload, script)
            return tracked
        bt = run_backtest_with_split(df, signals, cfg, train_pct=payload.train_pct)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Error running backtest %s", payload.strategy_id)
        raise HTTPException(status_code=500, detail=f"Backtest error: {exc}") from exc

    run_id = None
    if payload.save_run:
        try:
            meta = experiments.snapshot(script, df, ctx, payload, prov, locals().get("htf_df"),
                                        expected_script=expected_script, expected_components=expected_components,
                                        expected_environment=expected_environment, expected_tree=expected_tree)
            meta["filter_from_cache"] = locals().get("htf_df") is not None
            meta.update(changes=changes, split=bt.get("split"))
            migration = {"_migration_key": experiments.migration_key(original, meta)} if original is not None else {}
            run_id = save_backtest_run(
                strategy_id=script.id,
                symbol=payload.symbol,
                timeframe=payload.timeframe,
                params={**resolved, "_v2": meta, "_original": original, **migration, "train_pct": payload.train_pct, "fill_on": payload.fill_on},
                metrics=bt["metrics"],
            )
        except Exception as exc:
            raise HTTPException(500, "Archivage impossible : " + str(exc)) from exc

    return {
        "run_id": run_id,
        "strategy_id": script.id,
        "name": script.name,
        "symbol": payload.symbol,
        "timeframe": payload.timeframe,
        "inputs": resolved,
        **bt,
    }


def _validate_forward_run(payload: BacktestRunRequest, script):
    """Keep a prospective simulation bound to the saved execution context."""
    import hashlib
    if payload.save_run or payload.forward_start is None or payload.forward_start <= 0 or not payload.forward_run_id:
        raise HTTPException(409, "Le suivi exige une expérience de référence enregistrée")
    run = get_backtest_run(payload.forward_run_id)
    meta = run.get("params", {}).get("_v2") if run else None
    if not isinstance(meta, dict) or meta.get("snapshot_format") != 2 or not isinstance(meta.get("request"), dict):
        raise HTTPException(409, "Les versions de l'expérience de référence sont incomplètes")
    try:
        components = experiments.current_components()
        same = (components == experiments.LOADED_COMPONENTS == meta.get("components")
                and experiments.runtime_environment() == meta.get("environment")
                and experiments.script_tree() == meta.get("script_tree")
                and script.loaded_digest == meta.get("script") == payload.script_digest
                and hashlib.sha256(script.path.read_bytes()).hexdigest() == script.loaded_digest)
        saved = BacktestRunRequest(**meta["request"])
    except (OSError, ValueError, TypeError) as exc:
        raise HTTPException(409, f"Vérification des versions impossible : {exc}") from exc
    fields = (*BacktestConfig.__dataclass_fields__, "strategy_id", "symbol", "timeframe", "inputs", "htf_tf", "htf_filter")
    same = same and all(getattr(payload, name) == getattr(saved, name) for name in fields)
    same = same and (payload.provider or infer_provider(payload.symbol)) == meta.get("provider")
    same = same and (run["strategy_id"], run["symbol"], run["timeframe"]) == (saved.strategy_id, saved.symbol, saved.timeframe)
    if not same:
        raise HTTPException(409, "La configuration ou une dépendance a changé depuis l'expérience. Lance un nouveau backtest avant le suivi.")


# --- Labo (Saved Runs Comparator, Optimizer, Local Ollama AI) ---
@app.get("/api/lab/runs")
def lab_list_runs_endpoint(limit: int = Query(100, ge=1, le=500), before_id: int | None = Query(None, ge=1)):
    return {"runs": list_backtest_runs(limit=limit, before_id=before_id)}


@app.post("/api/lab/runs/{run_id}/verify")
def verify_lab_run(run_id: int):
    return _run_worker(_verify_lab_run_worker, run_id, 300)


def _verify_lab_run_worker(run_id: int):
    run = get_backtest_run(run_id)
    if run is None:
        raise HTTPException(404, "Expérience introuvable")
    try:
        return experiments.verify_run(run, registry)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.delete("/api/lab/runs/{run_id}")
def lab_delete_run_endpoint(run_id: int):
    delete_backtest_run(run_id)
    return {"ok": True}


@app.post("/api/lab/optimize")
def lab_optimize_endpoint(payload: OptimizeRequest):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail=f"Strategy '{payload.strategy_id}' not found")
    prov = payload.provider or infer_provider(payload.symbol)
    eff_limit = 1_000_000 if (payload.limit is None or payload.limit <= 0) else payload.limit
    candles = load_candles(payload.symbol, prov, normalize_timeframe(payload.timeframe), limit=eff_limit)
    if not candles:
        candles = market_data.get_candles(
            payload.symbol, timeframe=payload.timeframe, provider=prov, limit=min(eff_limit, 5000), refresh=True
        )
    df = closed_candles_to_df(candles, payload.timeframe)
    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=payload.allow_short,
        stop_loss_pct=payload.stop_loss_pct,
        take_profit_pct=payload.take_profit_pct,
        trailing_stop_pct=payload.trailing_stop_pct,
        atr_sl_mult=payload.atr_sl_mult,
        atr_tp_mult=payload.atr_tp_mult,
        risk_per_trade_pct=payload.risk_per_trade_pct,
    )
    try:
        return run_grid_search(
            script=script,
            df=df,
            symbol=payload.symbol,
            provider=prov,
            timeframe=payload.timeframe,
            base_inputs=payload.base_inputs,
            param_ranges=payload.param_ranges,
            cfg=cfg,
            train_pct=payload.train_pct,
            rank_by=payload.rank_by,
            max_combos=payload.max_combos,
        )
    except Exception as exc:
        logger.exception("Optimizer error for %s", payload.strategy_id)
        raise HTTPException(status_code=500, detail=f"Optimizer error: {exc}") from exc


@app.get("/api/lab/ai/status")
def lab_ai_status_endpoint():
    return get_ollama_status()


@app.post("/api/lab/ai/generate")
def lab_ai_generate_endpoint(payload: AiGenerateRequest):
    try:
        return generate_ai_strategy(
            model=payload.model,
            prompt=payload.prompt,
            context_summary=payload.context_summary,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erreur Ollama : {exc}") from exc


@app.post("/api/lab/ai/save-strategy")
def lab_ai_save_strategy_endpoint(payload: AiSaveStrategyRequest):
    try:
        path = save_generated_strategy(payload.filename, payload.code)
        registry.reload_all()
        return {"ok": True, "file": path.name, "strategies": registry.list_strategies()}
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"Erreur de syntaxe ligne {exc.lineno}: {exc.msg}") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/lab/discover")
def lab_discover_endpoint(payload: DiscoverRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    tf = normalize_timeframe(payload.timeframe)
    candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
    if not candles:
        candles = market_data.get_candles(payload.symbol, timeframe=tf, provider=prov, limit=5000, refresh=True)
    df = closed_candles_to_df(candles, tf)
    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=False,
    )
    return run_auto_discovery(
        df=df,
        symbol=payload.symbol,
        timeframe=tf,
        cfg=cfg,
        train_pct=payload.train_pct,
        min_trades=payload.min_trades,
        min_oos_sharpe=payload.min_oos_sharpe,
        min_oos_pf=payload.min_oos_pf,
        max_dd_pct=payload.max_dd_pct,
    )


@app.post("/api/lab/wizard/start")
def lab_wizard_start_endpoint(payload: DiscoverRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    primary_tf = normalize_timeframe(payload.timeframe)
    df_by_tf: dict[str, Any] = {}
    htf_extra = set(resolve_htf_candidates(primary_tf, payload.htf_tf or "auto"))
    for tf in set((primary_tf, "1d", "4h", "1h")) | htf_extra:
        candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
        if not candles:
            try:
                candles = market_data.get_candles(payload.symbol, timeframe=tf, provider=prov, limit=1500, refresh=True)
            except Exception:
                candles = []
        if candles:
            df_by_tf[tf] = closed_candles_to_df(candles, tf)

    cross_dfs: dict[str, Any] | None = None
    if payload.check_cross_assets:
        cross_dfs = {}
        for c_sym, c_prov in (("BTC/USDT", "binance"), ("ETH/USDT", "binance"), ("^GSPC", "yahoo")):
            if c_sym == payload.symbol:
                continue
            rows = load_candles(c_sym, c_prov, primary_tf, limit=1_000_000)
            if rows:
                cross_dfs[c_sym] = closed_candles_to_df(rows, primary_tf)

    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=payload.mode in ("short_only", "both"),
    )
    return start_wizard_job(
        df_by_tf=df_by_tf,
        symbol=payload.symbol,
        primary_tf=primary_tf,
        cfg=cfg,
        train_pct=payload.train_pct, final_pct=payload.final_pct,
        min_trades=payload.min_trades,
        min_oos_sharpe=payload.min_oos_sharpe,
        min_oos_pf=payload.min_oos_pf,
        max_dd_pct=payload.max_dd_pct,
        mode=payload.mode,
        risk=payload.risk,
        locked_entry=payload.locked_entry,
        locked_filter=payload.locked_filter,
        locked_exit=payload.locked_exit,
        locked_risk=payload.locked_risk,
        htf_tf=payload.htf_tf,
        locked_htf_filter=payload.locked_htf_filter,
        cross_asset_dfs=cross_dfs,
    )


@app.get("/api/lab/wizard/{job_id}")
def lab_wizard_status_endpoint(job_id: str):
    job = get_wizard_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Wizard job not found")
    return job


@app.post("/api/lab/wizard/{job_id}/cancel")
def lab_wizard_cancel_endpoint(job_id: str):
    return {"ok": cancel_wizard_job(job_id)}


@app.post("/api/lab/wizard")
def lab_wizard_endpoint(payload: DiscoverRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    primary_tf = normalize_timeframe(payload.timeframe)
    df_by_tf: dict[str, Any] = {}
    htf_extra = set(resolve_htf_candidates(primary_tf, payload.htf_tf or "auto"))
    for tf in set((primary_tf, "1d", "4h", "1h")) | htf_extra:
        candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
        if not candles:
            try:
                candles = market_data.get_candles(payload.symbol, timeframe=tf, provider=prov, limit=1500, refresh=True)
            except Exception:
                candles = []
        if candles:
            df_by_tf[tf] = closed_candles_to_df(candles, tf)

    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=False,
    )
    return run_auto_wizard(
        df_by_tf=df_by_tf,
        symbol=payload.symbol,
        primary_tf=primary_tf,
        cfg=cfg,
        train_pct=payload.train_pct, final_pct=payload.final_pct,
        min_trades=payload.min_trades,
        min_oos_sharpe=payload.min_oos_sharpe,
        min_oos_pf=payload.min_oos_pf,
        max_dd_pct=payload.max_dd_pct,
    )


@app.post("/api/lab/discover/export")
def lab_discover_export_endpoint(payload: DiscoverExportRequest):
    strat_id, code = build_discovered_strategy_code(
        payload.entry_id,
        payload.filter_id,
        payload.exit_id,
        profile=payload.profile,
        htf_tf=payload.htf_tf,
        htf_filter_id=payload.htf_filter_id,
        filter2_id=payload.filter2_id,
        mode=payload.mode,
    )
    path = save_generated_strategy(strat_id, code)
    registry.reload_all()
    return {"ok": True, "file": path.name, "strategy_id": strat_id, "strategies": registry.list_strategies()}


@app.post("/api/lab/multi-tf")
def lab_multi_tf_endpoint(payload: MultiTfRequest):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail="Strategy not found")
    prov = payload.provider or infer_provider(payload.symbol)
    resolved = resolve_inputs(script.inputs, payload.inputs)
    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=payload.allow_short,
    )
    out = []
    for tf in ("1d", "4h", "1h"):
        candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
        if not candles:
            candles = market_data.get_candles(payload.symbol, timeframe=tf, provider=prov, limit=1500, refresh=True)
        df = closed_candles_to_df(candles, tf)
        if len(df) < 30:
            out.append({"timeframe": tf, "bars": len(df), "metrics": None})
            continue
        ctx = ScriptContext(df=df, symbol=payload.symbol, provider=prov, timeframe=tf, inputs=resolved)
        bt = run_backtest_with_split(df, script.module.generate_signals(ctx), cfg, train_pct=100)
        out.append({"timeframe": tf, "bars": len(df), "metrics": bt["metrics"]})
    return {"symbol": payload.symbol, "strategy_id": payload.strategy_id, "results": out}


@app.post("/api/lab/multi-asset")
def lab_multi_asset_endpoint(payload: MultiAssetRequest):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail="Strategy not found")
    tf = normalize_timeframe(payload.timeframe)
    resolved = resolve_inputs(script.inputs, payload.inputs)
    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=payload.allow_short,
    )
    out = []
    for item in get_watchlist():
        sym, prov = item["symbol"], item["provider"]
        candles = load_candles(sym, prov, tf, limit=1_000_000)
        if not candles:
            try:
                candles = market_data.get_candles(sym, timeframe=tf, provider=prov, limit=1500, refresh=True)
            except Exception:
                candles = []
        df = closed_candles_to_df(candles, tf)
        if len(df) < 30:
            continue
        try:
            ctx = ScriptContext(df=df, symbol=sym, provider=prov, timeframe=tf, inputs=resolved)
            bt = run_backtest_with_split(df, script.module.generate_signals(ctx), cfg, train_pct=100)
            out.append({"symbol": sym, "display_name": item["display_name"], "bars": len(df), "metrics": bt["metrics"]})
        except Exception:
            continue
    out.sort(key=lambda r: r["metrics"]["sharpe_ratio"], reverse=True)
    return {"strategy_id": payload.strategy_id, "timeframe": tf, "results": out}


@app.post("/api/lab/walk-forward")
def lab_walk_forward_endpoint(payload: WalkForwardRequest):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail="Strategy not found")
    prov = payload.provider or infer_provider(payload.symbol)
    tf = normalize_timeframe(payload.timeframe)
    candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
    df = closed_candles_to_df(candles, tf)
    cfg = BacktestConfig(
        initial_capital=payload.initial_capital,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        fill_on=payload.fill_on,
        allow_short=payload.allow_short,
    )
    return run_walk_forward(script, df, payload.symbol, prov, tf, payload.inputs, cfg, folds=payload.folds)


@app.post("/api/lab/monte-carlo")
def lab_monte_carlo_endpoint(payload: MonteCarloRequest):
    return run_monte_carlo(payload.trades, initial_capital=payload.initial_capital, simulations=payload.simulations)


@app.post("/api/lab/create-variant")
def lab_create_variant_endpoint(payload: CreateVariantRequest):
    script = registry.get_strategy(payload.strategy_id)
    if not script:
        raise HTTPException(status_code=404, detail="Strategy not found")
    path = create_strategy_variant(script, payload.variant_name, payload.overrides)
    registry.reload_all()
    return {"ok": True, "file": path.name, "strategies": registry.list_strategies()}


@app.post("/api/lab/edge-profiler")
def lab_edge_profiler_endpoint(payload: EdgeProfilerRequest):
    prov = payload.provider or infer_provider(payload.symbol)
    tf = normalize_timeframe(payload.timeframe)
    candles = load_candles(payload.symbol, prov, tf, limit=1_000_000)
    if not candles:
        candles = market_data.get_candles(payload.symbol, timeframe=tf, provider=prov, limit=1500, refresh=True)
    df = closed_candles_to_df(candles, tf)

    htf_cands = resolve_htf_candidates(tf, payload.htf_tf or "auto")
    htf_df = None
    if htf_cands:
        htf_rows = load_candles(payload.symbol, prov, htf_cands[0], limit=1_000_000)
        if htf_rows:
            htf_df = closed_candles_to_df(htf_rows, htf_cands[0])

    return run_signal_edge_profiler(
        df=df,
        symbol=payload.symbol,
        timeframe=tf,
        provider=prov,
        htf_tf=payload.htf_tf or "auto",
        htf_filter_id=payload.htf_filter_id or "htf_alf",
        htf_df=htf_df,
    )


@app.post("/api/lab/scanner")
def lab_scanner_endpoint(payload: ScannerRequest):
    tf = normalize_timeframe(payload.timeframe)
    lookback = max(1, min(10, int(payload.lookback_bars)))
    hits: list[dict[str, Any]] = []

    artemis_mod = None
    strat_script = None
    if payload.mode == "artemis":
        ind = registry.get_indicator("artemis_momentum")
        if ind:
            artemis_mod = ind.module
    else:
        strat_script = registry.get_strategy(payload.mode)

    for item in get_watchlist():
        sym, prov = item["symbol"], item["provider"]
        candles = load_candles(sym, prov, tf, limit=600)
        if not candles:
            try:
                candles = market_data.get_candles(sym, timeframe=tf, provider=prov, limit=300, refresh=True)
            except Exception:
                candles = []
        df = closed_candles_to_df(candles, tf)
        if len(df) < 40:
            continue

        last_price = float(df["close"].iloc[-1])
        signals_found: list[dict[str, Any]] = []

        try:
            if artemis_mod is not None:
                ctx = ScriptContext(df=df, symbol=sym, provider=prov, timeframe=tf, inputs={})
                res = artemis_mod.compute_artemis_core(ctx)
                checks = [
                    ("BULL", res["bull_final"], "bull"),
                    ("BEAR", res["bear_final"], "bear"),
                    ("BULL DIV", res["bull_div"], "bull"),
                    ("BEAR DIV", res["bear_div"], "bear"),
                    ("TP BULL", res["tp_to_bull_final"], "bull"),
                    ("TP BEAR", res["tp_to_bear_final"], "bear"),
                    ("EXIT BULL", res["exit_to_bull_final"], "bull"),
                    ("EXIT BEAR", res["exit_to_bear_final"], "bear"),
                ]
                for label, ser, side in checks:
                    tail = ser.iloc[-lookback:].fillna(False).tolist()
                    for offset, fired in enumerate(reversed(tail)):
                        if fired:
                            signals_found.append({"signal": label, "side": side, "bars_ago": offset})
                            break
            elif strat_script is not None:
                ctx = ScriptContext(df=df, symbol=sym, provider=prov, timeframe=tf, inputs=resolve_inputs(strat_script.inputs, {}))
                sigs = strat_script.module.generate_signals(ctx)
                for key, label, side in (
                    ("long_entry", "LONG ENTRY", "bull"),
                    ("short_entry", "SHORT ENTRY", "bear"),
                    ("long_exit", "LONG EXIT", "warn"),
                    ("short_exit", "SHORT EXIT", "warn"),
                ):
                    ser = sigs.get(key)
                    if ser is None:
                        continue
                    tail = ser.iloc[-lookback:].fillna(False).tolist()
                    for offset, fired in enumerate(reversed(tail)):
                        if fired:
                            signals_found.append({"signal": label, "side": side, "bars_ago": offset})
                            break
        except Exception:
            continue

        hits.append(
            {
                "symbol": sym,
                "display_name": item["display_name"],
                "provider": prov,
                "last_price": round(last_price, 4),
                "signals": signals_found,
            }
        )

    hits.sort(key=lambda h: (len(h["signals"]) > 0, -(min((s["bars_ago"] for s in h["signals"]), default=99))), reverse=True)
    return {"mode": payload.mode, "timeframe": tf, "lookback_bars": lookback, "items": hits}


# --- WebSockets ---
@app.websocket("/ws/live")
async def ws_live_price(websocket: WebSocket, symbol: str, timeframe: str = "1h", provider: str = "binance"):
    await websocket.accept()
    if provider != "binance":
        await websocket.send_json({"event": "info", "message": "Live WS only active for Binance crypto feeds"})
        try:
            while True:
                await asyncio.sleep(30)
                await websocket.send_json({"event": "ping"})
        except WebSocketDisconnect:
            return

    try:
        async for candle in market_data.stream_binance_kline(symbol, timeframe):
            await websocket.send_json({"event": "kline", "candle": candle})
            if candle.get("is_closed"):
                try:
                    await asyncio.to_thread(upsert_candles, symbol, provider, normalize_timeframe(timeframe), [candle])
                except Exception:
                    logger.exception("Could not cache closed candle for %s %s", symbol, timeframe)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        logger.debug("Live WS closed for %s: %s", symbol, exc)


@app.websocket("/ws/hot-reload")
async def ws_hot_reload(websocket: WebSocket):
    await websocket.accept()
    _hot_reload_clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        _hot_reload_clients.discard(websocket)

@app.get("/api/migration")
def migration_status():
    report = experiments.DATA_DIR / "snapshots" / "migration.json"
    if experiments.state["status"] == "idle" and report.exists():
        import json
        return json.loads(report.read_text(encoding="utf-8"))
    return experiments.state


@app.post("/api/migration/{action}")
def migration_control(action: str):
    if action == "start":
        experiments.start()
    elif action == "cancel":
        experiments.stop.set()
    return experiments.state
