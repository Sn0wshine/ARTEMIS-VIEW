"""Local versioned snapshots and resumable legacy simulations."""
import gzip
import hashlib
import importlib.metadata
import json
import math
import platform
import threading
import zlib
from pathlib import Path
from .config import DATA_DIR, SCRIPTS_DIR
from .db import get_db, list_backtest_runs
from .script_sdk import resolve_inputs

lock = threading.Lock()
stop = threading.Event()
state = {"status": "idle", "done": 0, "total": 0, "details": []}


def current_components():
    """Fingerprint every local module used for market alignment and backtests."""
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path(__file__).parent.glob("*.py"))}


LOADED_COMPONENTS = current_components()


def runtime_environment():
    packages = {}
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata.get("Name")
        if name:
            packages[name.lower().replace("_", "-")] = distribution.version
    return {"python": platform.python_version(), "platform": platform.platform(),
            "packages": dict(sorted(packages.items()))}


def script_files():
    result = {}
    if not SCRIPTS_DIR.exists():
        return result
    for path in sorted(SCRIPTS_DIR.rglob("*")):
        if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
            continue
        if path.is_symlink():
            raise ValueError(f"Lien symbolique non pris en charge dans les scripts : {path.name}")
        if path.is_file():
            result[path.relative_to(SCRIPTS_DIR).as_posix()] = path.read_bytes()
    return result


def script_tree():
    return {name: hashlib.sha256(data).hexdigest() for name, data in script_files().items()}


def migration_key(original, meta):
    value = {"original": original, "components": meta["components"], "environment": meta["environment"],
             "script_tree": meta["script_tree"], "script": meta["script"]}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def snapshot(script, frame, ctx, request, provider, extra=None, *, expected_script=None,
             expected_components=None, expected_environment=None, expected_tree=None):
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
    script_bytes = script.path.read_bytes()
    components = current_components()
    environment = runtime_environment()
    scripts = script_files()
    tree = {name: hashlib.sha256(data).hexdigest() for name, data in scripts.items()}
    if components != LOADED_COMPONENTS:
        raise ValueError("Les composants chargés ne correspondent plus aux fichiers. Redémarre le backend.")
    if expected_script is not None and hashlib.sha256(script_bytes).hexdigest() != expected_script:
        raise ValueError("La stratégie a changé pendant le calcul")
    if expected_components is not None and components != expected_components:
        raise ValueError("Les composants ont changé pendant le calcul")
    if expected_environment is not None and environment != expected_environment:
        raise ValueError("L'environnement Python a changé pendant le calcul")
    if expected_tree is not None and tree != expected_tree:
        raise ValueError("Les fichiers de scripts ont changé pendant le calcul")
    return dict(version="2.0.0", provider=provider, request=request.model_dump(), components=components,
                environment=environment, snapshot_format=2, script_tree={name: store(data) for name, data in scripts.items()},
                script=store(script_bytes),
                engine=store(Path(__file__).with_name("backtester.py").read_bytes()),
                data={tf: store(df.to_csv(index=False).encode()) for tf, df in frames.items()})


def read_snapshot(digest, root=None):
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Empreinte d'instantané invalide")
    root = root or DATA_DIR / "snapshots"
    try:
        data = gzip.decompress((root / (digest + ".gz")).read_bytes())
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise ValueError("Instantané manquant ou illisible") from exc
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Instantané corrompu : empreinte incorrecte")
    return data


def verify_run(run, registry):
    """Replay a saved run using its recorded candles and matching loaded code."""
    from io import BytesIO
    import pandas as pd
    from .backtester import BacktestConfig
    from .lab_engine import apply_htf_filter_to_signals, resolve_htf_candidates, run_backtest_with_split
    from .main import BacktestRunRequest
    from .market_data import normalize_timeframe
    from .script_sdk import ScriptContext

    meta = run.get("params", {}).get("_v2")
    if not isinstance(meta, dict) or meta.get("snapshot_format") != 2:
        raise ValueError("Instantanés ou versions d'environnement incomplets pour cette expérience")
    components = current_components()
    if components != LOADED_COMPONENTS:
        raise ValueError("Les composants chargés ne correspondent plus aux fichiers. Redémarre le backend.")
    if meta.get("components") != components:
        raise ValueError("Les composants de calcul ont changé depuis l'expérience")
    if meta.get("environment") != runtime_environment():
        raise ValueError("L'environnement Python ou ses dépendances ont changé")
    if meta.get("script_tree") != script_tree():
        raise ValueError("Les fichiers de scripts ou leurs dépendances locales ont changé")
    for digest in meta["script_tree"].values():
        read_snapshot(digest)
    script = registry.get_strategy(run["strategy_id"])
    script_bytes = read_snapshot(meta.get("script"))
    if script is None or script.loaded_digest != hashlib.sha256(script_bytes).hexdigest():
        raise ValueError("La version chargée de la stratégie ne correspond pas à l'instantané")
    if hashlib.sha256(script.path.read_bytes()).hexdigest() != script.loaded_digest:
        raise ValueError("La stratégie a changé depuis son chargement")
    if hashlib.sha256(read_snapshot(meta.get("engine"))).hexdigest() != components["backtester.py"]:
        raise ValueError("L'instantané du moteur ne correspond pas à la version chargée")
    request = BacktestRunRequest(**meta["request"])
    if request.forward_start or not request.save_run:
        raise ValueError("Ce type d'expérience ne peut pas être vérifié")
    if request.strategy_id != run["strategy_id"] or request.symbol != run["symbol"] or request.timeframe != run["timeframe"]:
        raise ValueError("Les paramètres enregistrés ne correspondent pas à l'expérience")
    data = meta.get("data")
    if not isinstance(data, dict):
        raise ValueError("Données d'instantanés manquantes")
    def frame(digest):
        return pd.read_csv(BytesIO(read_snapshot(digest)), float_precision="round_trip")
    tf = normalize_timeframe(request.timeframe)
    if tf not in data:
        raise ValueError("Historique principal manquant")
    frames = {name: frame(digest) for name, digest in data.items()}
    base = frames.pop(tf)
    filter_frame = frames.pop("filter", None)
    if meta.get("filter_from_cache") != (filter_frame is not None):
        raise ValueError("Instantané du filtre HTF manquant ou incohérent")
    ctx = ScriptContext(df=base, symbol=request.symbol, provider=meta["provider"], timeframe=tf,
                        inputs=resolve_inputs(script.inputs, request.inputs), mtf_cache=frames, offline=True)
    signals = script.module.generate_signals(ctx)
    if request.htf_filter and request.htf_filter not in ("none", "htf_none", "off", "auto"):
        htf = resolve_htf_candidates(tf, request.htf_tf or "auto")
        if not htf:
            raise ValueError("Unité de temps du filtre HTF indisponible")
        signals = apply_htf_filter_to_signals(signals, base, tf, request.htf_tf or "auto",
                                               request.htf_filter, filter_frame)
    fields = BacktestConfig.__dataclass_fields__
    cfg = BacktestConfig(**{name: getattr(request, name) for name in fields})
    replay = run_backtest_with_split(base, signals, cfg, train_pct=request.train_pct)
    differences = [key for key, value in run["metrics"].items() if replay["metrics"].get(key) != value]
    if meta.get("split") != replay.get("split"):
        differences.append("split")
    return {"id": run["id"], "status": "match" if not differences else "different",
            "differences": differences, "metrics": replay["metrics"], "split": replay.get("split"),
            "limitations": "Les ressources externes et les modules personnalisés ne sont pas isolés ni tous capturés."}


def resolve_legacy_inputs(schema, old):
    """Resolve each legacy input independently and report every substitution."""
    inputs, missing, replaced = {}, [], {}
    for field in schema:
        present = field.key in old
        try:
            if field.type in ("int", "float") and present and not math.isfinite(float(old[field.key])):
                raise ValueError("valeur non finie")
            value = resolve_inputs([field], old)[field.key]
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("valeur non finie")
            if field.options and value not in field.options:
                raise ValueError("valeur hors des choix proposés")
        except (ValueError, TypeError, OverflowError):
            value = resolve_inputs([field], {})[field.key]
        inputs[field.key] = value
        if not present:
            missing.append(field.key)
        elif old[field.key] != value or type(old[field.key]) is not type(value):
            original = old[field.key]
            if isinstance(original, float) and not math.isfinite(original):
                original = str(original)
            replaced[field.key] = {"original": original, "used": value}
    return inputs, missing, replaced


def migrate():
    from .main import BacktestRunRequest, run_backtest_endpoint, registry
    state.update(status="running", done=0, details=[])
    try:
        rows = list_backtest_runs(-1)
        components = current_components()
        environment = runtime_environment()
        tree = script_tree()
        completed = {}
        for result in rows:
            provenance = result["params"].get("_v2")
            original = result["params"].get("_original")
            if (original is not None and isinstance(provenance, dict)
                    and provenance.get("components") == components
                    and provenance.get("environment") == environment
                    and provenance.get("script_tree") == tree):
                completed.setdefault(original, set()).add(provenance.get("script"))
        pending = []
        for row in rows:
            if "_v2" in row["params"]:
                continue
            script = registry.get_strategy(row["strategy_id"])
            try:
                digest = hashlib.sha256(script.path.read_bytes()).hexdigest() if script else None
            except OSError:
                digest = None
            if digest not in completed.get(row["id"], set()):
                pending.append(row)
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
                if not script or not script.path.is_file() or len(sources) != 1:
                    item["status"] = "Archive seule · script absent ou source indéterminée"
                else:
                    old = row["params"]
                    inputs, missing, replaced = resolve_legacy_inputs(script.inputs, old)
                    train_pct = old.get("train_pct", 70)
                    try:
                        if isinstance(train_pct, bool) or int(train_pct) != float(train_pct) or not 20 <= int(train_pct) <= 100:
                            raise ValueError("train_pct")
                        train_pct = int(train_pct)
                    except (ValueError, TypeError, OverflowError):
                        replaced["train_pct"] = {"original": old.get("train_pct"), "used": 70}
                        train_pct = 70
                    fill_on = old.get("fill_on", "close")
                    if fill_on not in ("close", "next_open"):
                        replaced["fill_on"] = {"original": fill_on, "used": "close"}
                        fill_on = "close"
                    changes = {"ignored": sorted(set(old)-set(inputs)-{"train_pct","fill_on"}),
                               "defaults": sorted(set(missing) | set(replaced)),
                               "missing_inputs": missing, "replaced": replaced,
                               "assumptions": ["Fournisseur déduit du cache actuel", "Historique disponible actuellement",
                                               "Frais, glissement et risque absents des archives : réglages actuels"]}
                    req = BacktestRunRequest(strategy_id=script.id, symbol=row["symbol"],
                        provider=sources[0][0], timeframe=row["timeframe"], inputs=inputs,
                        train_pct=train_pct, fill_on=fill_on, save_run=True)
                    result = run_backtest_endpoint(req, original=row["id"], changes=changes)
                    item.update(status="Nouvelle simulation", run=result["run_id"], **changes)
            except Exception as exc:
                item.update(status="Erreur", reason=str(exc)[:240])
            state["details"].append(item)
            state["done"] += 1
        state.update(status="done")
    except Exception as exc:
        state.update(status="error", error=str(exc))
    finally:
        # Keep the latest report after a restart without exposing partial JSON.
        import os
        import tempfile
        directory = DATA_DIR / "snapshots"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as report:
                json.dump(state, report, ensure_ascii=False)
                temporary = report.name
            os.replace(temporary, directory / "migration.json")
        except OSError:
            state["report_error"] = "Le bilan de migration n'a pas pu être sauvegardé."


def start():
    with lock:
        if state["status"] == "running":
            return
        state.update(status="running")
        stop.clear()
        threading.Thread(target=migrate, daemon=True).start()
