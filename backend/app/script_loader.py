"""Dynamic loader + hot-reload registry for Python indicator & strategy scripts."""

from __future__ import annotations

import ast
import hashlib
import logging
from pathlib import Path
from typing import Any

from .config import INDICATORS_DIR, STRATEGIES_DIR
from .script_sdk import Input
from . import sandbox

logger = logging.getLogger(__name__)


def _static_metadata(source: bytes) -> dict[str, Any] | None:
    """Read literal metadata without executing a script in the server process."""
    try:
        tree = ast.parse(source.decode("utf-8-sig"))
    except (SyntaxError, UnicodeDecodeError):
        return None
    found: dict[str, Any] = {}
    names = {"ID": "id", "NAME": "name", "DESCRIPTION": "description", "OVERLAY": "overlay",
             "PROFILE": "profile", "BACKTEST_DEFAULTS": "backtest_defaults", "BACKTEST_MODE": "backtest_mode"}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            if target.id in names:
                try:
                    found[names[target.id]] = ast.literal_eval(value)
                except (ValueError, TypeError):
                    return None
            elif target.id == "INPUTS":
                if not isinstance(value, (ast.List, ast.Tuple)):
                    return None
                inputs = []
                for item in value.elts:
                    if not (isinstance(item, ast.Call) and
                            (isinstance(item.func, ast.Name) and item.func.id == "Input" or
                             isinstance(item.func, ast.Attribute) and item.func.attr == "Input")):
                        return None
                    try:
                        args = [ast.literal_eval(arg) for arg in item.args]
                        kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in item.keywords if kw.arg}
                        inputs.append(Input(*args, **kwargs).to_dict())
                    except (ValueError, TypeError):
                        return None
                found["inputs"] = inputs
    return found


class _SandboxedModule:
    """Compatibility facade for existing call sites; functions execute out of process."""

    def __init__(self, path: Path, kind: str, digest: str) -> None:
        self.path, self.kind, self.digest = path, kind, digest

    def __getattr__(self, name: str) -> Any:
        if name not in {"calculate", "generate_signals", "compute_artemis_core"}:
            raise AttributeError(name)

        def invoke(ctx: Any) -> Any:
            return sandbox.execute(self.path, self.kind, name, ctx=ctx,
                                   expected_digest=self.digest)
        return invoke


class LoadedScript:
    def __init__(self, path: Path, kind: str, module: Any = None,
                 metadata: dict[str, Any] | None = None) -> None:
        self.path = path
        self.loaded_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.kind = kind  # "indicator" | "strategy"
        self.module = module if module is not None else _SandboxedModule(path, kind, self.loaded_digest)
        metadata = metadata or {}
        self.id: str = metadata.get("id") or getattr(module, "ID", path.stem)
        self.name: str = metadata.get("name") or getattr(module, "NAME", path.stem.replace("_", " ").title())
        self.description: str = metadata.get("description", getattr(module, "DESCRIPTION", ""))
        self.overlay: bool = bool(metadata.get("overlay", getattr(module, "OVERLAY", False)))
        self.profile: str | None = metadata.get("profile", getattr(module, "PROFILE", None))
        self.backtest_defaults: dict[str, Any] = metadata.get("backtest_defaults", getattr(module, "BACKTEST_DEFAULTS", {}))
        self.backtest_mode: str | None = metadata.get("backtest_mode", getattr(module, "BACKTEST_MODE", None))
        inputs = metadata.get("inputs", getattr(module, "INPUTS", []))
        self.inputs: list[Input] = [Input(**x) if isinstance(x, dict) else x for x in inputs]
        self.mtime: float = path.stat().st_mtime

    def to_metadata(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "description": self.description,
            "overlay": self.overlay,
            "profile": self.profile,
            "backtest_defaults": self.backtest_defaults,
            "backtest_mode": self.backtest_mode,
            "file": self.path.name,
            "inputs": [inp.to_dict() for inp in self.inputs],
        }


class ScriptRegistry:
    def __init__(self) -> None:
        self._indicators: dict[str, LoadedScript] = {}
        self._strategies: dict[str, LoadedScript] = {}

    def _load_file(self, path: Path, kind: str) -> LoadedScript | None:
        if path.name.startswith("_") or path.suffix != ".py":
            return None
        try:
            source = path.read_bytes()
            digest_before = hashlib.sha256(source).hexdigest()
            metadata = _static_metadata(source)
            if metadata is None:
                metadata = sandbox.execute(path, kind, "metadata", expected_digest=digest_before)
            loaded = LoadedScript(path, kind, metadata=metadata)
            if loaded.loaded_digest != digest_before:
                raise ValueError(f"Le script a changé pendant son chargement : {path.name}")
            return loaded
        except Exception as exc:
            logger.error("Failed loading %s script %s: %s", kind, path.name, exc)
            return None

    def reload_all(self) -> None:
        new_indicators: dict[str, LoadedScript] = {}
        for p in sorted(INDICATORS_DIR.glob("*.py")):
            loaded = self._load_file(p, "indicator")
            if loaded:
                new_indicators[loaded.id] = loaded

        new_strategies: dict[str, LoadedScript] = {}
        for p in sorted(STRATEGIES_DIR.glob("*.py")):
            loaded = self._load_file(p, "strategy")
            if loaded:
                new_strategies[loaded.id] = loaded

        self._indicators = new_indicators
        self._strategies = new_strategies

    def list_indicators(self) -> list[dict[str, Any]]:
        if not self._indicators:
            self.reload_all()
        return [s.to_metadata() for s in self._indicators.values()]

    def list_strategies(self) -> list[dict[str, Any]]:
        if not self._strategies:
            self.reload_all()
        return [s.to_metadata() for s in self._strategies.values()]

    def get_indicator(self, script_id: str) -> LoadedScript | None:
        if not self._indicators:
            self.reload_all()
        return self._get_current(self._indicators, script_id, "indicator")

    def get_strategy(self, script_id: str) -> LoadedScript | None:
        if not self._strategies:
            self.reload_all()
        return self._get_current(self._strategies, script_id, "strategy")

    def _get_current(self, scripts: dict[str, LoadedScript], script_id: str, kind: str) -> LoadedScript | None:
        script = scripts.get(script_id)
        if not script:
            return None
        try:
            digest = hashlib.sha256(script.path.read_bytes()).hexdigest()
        except OSError:
            scripts.pop(script_id, None)
            return None
        if digest == script.loaded_digest:
            return script
        reloaded = self._load_file(script.path, kind)
        scripts.pop(script_id, None)
        if reloaded:
            scripts[reloaded.id] = reloaded
            if reloaded.id == script_id:
                return reloaded
        return None


registry = ScriptRegistry()
