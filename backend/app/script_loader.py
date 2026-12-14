"""Dynamic loader + hot-reload registry for Python indicator & strategy scripts."""

from __future__ import annotations

import importlib.util
import hashlib
import logging
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from .config import INDICATORS_DIR, STRATEGIES_DIR
from .script_sdk import Input

logger = logging.getLogger(__name__)


class LoadedScript:
    def __init__(self, path: Path, kind: str, module: ModuleType) -> None:
        self.path = path
        self.loaded_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.kind = kind  # "indicator" | "strategy"
        self.module = module
        self.id: str = getattr(module, "ID", path.stem)
        self.name: str = getattr(module, "NAME", path.stem.replace("_", " ").title())
        self.description: str = getattr(module, "DESCRIPTION", "")
        self.overlay: bool = bool(getattr(module, "OVERLAY", False))
        self.profile: str | None = getattr(module, "PROFILE", None)
        self.backtest_defaults: dict[str, Any] = getattr(module, "BACKTEST_DEFAULTS", {})
        self.backtest_mode: str | None = getattr(module, "BACKTEST_MODE", None)
        self.inputs: list[Input] = list(getattr(module, "INPUTS", []))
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
            mod_name = f"user_scripts.{kind}.{path.stem}"
            spec = importlib.util.spec_from_file_location(mod_name, str(path))
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            # Execute exactly the bytes whose digest is recorded, bypassing stale .pyc files.
            exec(compile(source, str(path), "exec"), module.__dict__)
            loaded = LoadedScript(path, kind, module)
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
