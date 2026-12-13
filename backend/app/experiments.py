"""Local versioned snapshots and resumable legacy simulations."""
import gzip
import hashlib
import json
import threading
from pathlib import Path
from .config import DATA_DIR
from .db import get_db, list_backtest_runs
from .script_sdk import resolve_inputs

lock = threading.Lock()
stop = threading.Event()
state = {"status": "idle", "done": 0, "total": 0, "details": []}


def snapshot(script, frame, ctx, request, provider, extra=None):
    root = DATA_DIR / "snapshots"
    root.mkdir(exist_ok=True)
    def store(data):
        digest = hashlib.sha256(data).hexdigest()
        path = root / (digest + ".gz")
        if not path.exists():
            import tempfile
            with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
                tmp.write(gzip.compress(data, compresslevel=1))
            Path(tmp.name).replace(path)
        return digest
    frames = {**ctx._mtf_cache, ctx.timeframe: frame}
    if extra is not None:
        frames["filter"] = extra
    return dict(version="2.0.0", provider=provider, request=request.model_dump(),
                script=store(script.path.read_bytes()),
                engine=store(Path(__file__).with_name("backtester.py").read_bytes()),
                data={tf: store(df.to_csv(index=False).encode()) for tf, df in frames.items()})


def migrate():
    from .main import BacktestRunRequest, run_backtest_endpoint, registry
    state.update(status="running", done=0, details=[])
    try:
        rows = list_backtest_runs(-1)
        completed = {r["params"].get("_original") for r in rows}
        pending = [r for r in rows if "_v2" not in r["params"] and r["id"] not in completed]
        state.update(total=len(pending))
        for row in pending:
            if stop.is_set():
                state.update(status="cancelled")
                return
            item = {"id": row["id"], "strategy": row["strategy_id"]}
            try:
                script = registry.get_strategy(row["strategy_id"])
                with get_db() as db:
                    sources = db.execute("SELECT DISTINCT provider FROM candles WHERE symbol=? AND timeframe=?",
                                         (row["symbol"], row["timeframe"])).fetchall()
                if not script or len(sources) != 1:
                    item["status"] = "Archive seule · script absent ou source indéterminée"
                else:
                    old = row["params"]
                    inputs = resolve_inputs(script.inputs, old)
                    for field in script.inputs:
                        if field.options and inputs[field.key] not in field.options:
                            inputs[field.key] = field.default
                    changes = {"ignored": sorted(set(old)-set(inputs)-{"train_pct","fill_on"}),
                               "defaults": [k for k,v in inputs.items() if old.get(k) != v]}
                    req = BacktestRunRequest(strategy_id=script.id, symbol=row["symbol"],
                        provider=sources[0][0], timeframe=row["timeframe"], inputs=inputs,
                        train_pct=old.get("train_pct",70), fill_on=old.get("fill_on","close"), save_run=True)
                    result = run_backtest_endpoint(req, original=row["id"], changes=changes)
                    item.update(status="Nouvelle simulation", run=result["run_id"], **changes)
            except Exception as exc:
                item.update(status="Erreur", reason=str(exc)[:240])
            state["details"].append(item)
            state["done"] += 1
        state.update(status="done")
    except Exception as exc:
        state.update(status="error", error=str(exc))


def start():
    with lock:
        if state["status"] == "running":
            return
        state.update(status="running")
        stop.clear()
        threading.Thread(target=migrate, daemon=True).start()
