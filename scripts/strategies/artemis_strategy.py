"""
Artemis Momentum Strategy V1.
Réutilise directement les signaux exacts de `artemis_momentum.py` (BULL, BEAR, TP, EXIT, DIV)
pour backtester des règles d'entrée/sortie configurables dans l'UI.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd

from app.config import INDICATORS_DIR
from app.script_sdk import Input, ScriptContext

ID = "artemis_strategy"
NAME = "Artemis Momentum Strategy V1"
DESCRIPTION = "Stratégie de backtest basée sur les signaux Artemis (BULL/BEAR/DIV/TP/EXIT)."

INPUTS = [
    Input("FunctionFilter", "Function (0=CRSI, 1=VAM, 2=Sinewave)", "int", 1, min=0, max=2, group="Artemis"),
    Input("len", "Sensitivity (len)", "int", 10, min=2, max=100, group="Artemis"),
    Input("lengthSAR", "Trail Line Sensibility", "int", 40, min=2, max=200, group="Artemis"),
    Input(
        "method",
        "Method Trail Lines",
        "select",
        "2.Balanced",
        options=["1.Aggresive", "2.Balanced", "3.conservative"],
        group="Artemis",
    ),
    Input("enter_on_div", "Aussi entrer sur DIV (Bull/Bear) ?", "bool", True, group="Signaux"),
    Input("enter_on_tp_reversal", "Aussi entrer sur TP extrême ?", "bool", False, group="Signaux"),
    Input("exit_on_tp", "Sortir sur signal TP opposé ?", "bool", True, group="Signaux"),
    Input("exit_on_exit_signal", "Sortir sur signal EXIT opposé ?", "bool", True, group="Signaux"),
]


def _load_artemis_core():
    path = INDICATORS_DIR / "artemis_momentum.py"
    spec = importlib.util.spec_from_file_location("artemis_momentum_shared", str(path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod.compute_artemis_core


def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    compute_core = _load_artemis_core()
    res = compute_core(ctx)
    inp = ctx.inputs

    long_entry = res["bull_final"].copy()
    short_entry = res["bear_final"].copy()

    if inp.get("enter_on_div", True):
        long_entry = long_entry | res["bull_div"]
        short_entry = short_entry | res["bear_div"]

    if inp.get("enter_on_tp_reversal", False):
        long_entry = long_entry | res["tp_to_bull_final"]
        short_entry = short_entry | res["tp_to_bear_final"]

    long_exit = pd.Series(False, index=ctx.df.index)
    short_exit = pd.Series(False, index=ctx.df.index)

    if inp.get("exit_on_tp", True):
        long_exit = long_exit | res["tp_to_bear_final"]
        short_exit = short_exit | res["tp_to_bull_final"]

    if inp.get("exit_on_exit_signal", True):
        long_exit = long_exit | res["exit_to_bear_final"]
        short_exit = short_exit | res["exit_to_bull_final"]

    return {
        "long_entry": long_entry,
        "short_entry": short_entry,
        "long_exit": long_exit,
        "short_exit": short_exit,
    }
