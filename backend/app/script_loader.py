"""Dynamic loader + hot-reload registry for Python indicator & strategy scripts."""

from __future__ import annotations

import importlib.util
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
            mod_name = f"user_scripts.{kind}.{path.stem}"
            spec = importlib.util.spec_from_file_location(mod_name, str(path))
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
            return LoadedScript(path, kind, module)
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
        script = self._indicators.get(script_id)
        # Auto-reload if file modified on disk
        if script and script.path.exists() and script.path.stat().st_mtime > script.mtime:
            reloaded = self._load_file(script.path, "indicator")
            if reloaded:
                self._indicators[script_id] = reloaded
                return reloaded
        return script

    def get_strategy(self, script_id: str) -> LoadedScript | None:
        if not self._strategies:
            self.reload_all()
        script = self._strategies.get(script_id)
        if script and script.path.exists() and script.path.stat().st_mtime > script.mtime:
            reloaded = self._load_file(script.path, "strategy")
            if reloaded:
                self._strategies[script_id] = reloaded
                return reloaded
        return script


registry = ScriptRegistry()
