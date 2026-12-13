"""
Template pour créer un nouvel indicateur Python.
1. Copie ce fichier sans le `_` au début (ex: `mon_indicateur.py`).
2. Sauvegarde : l'application web le détecte automatiquement (hot-reload).
"""

from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "mon_indicateur"
NAME = "Mon Indicateur Custom"
DESCRIPTION = "Exemple d'indicateur personnalisé."
OVERLAY = False  # True = sur les bougies, False = sous-panneau dédié

INPUTS = [
    Input("length", "Période", "int", 14, min=2, max=200),
    Input("show_htf", "Afficher HTF 4H", "bool", True),
]


def calculate(ctx: ScriptContext) -> None:
    length = int(ctx.inputs["length"])
    my_rsi = ta.rsi(ctx.close, length)
    ctx.hline(70, "OB", "rgba(239,83,80,0.4)")
    ctx.hline(30, "OS", "rgba(38,166,154,0.4)")
    ctx.plot(my_rsi, f"RSI {length}", color="#2962FF", linewidth=1.6)

    if ctx.inputs["show_htf"]:
        # Exemple multi-timeframe garanti zéro lookahead :
        htf_rsi = ctx.security("4h", lambda d: ta.rsi(d["close"], length))
        ctx.plot(htf_rsi, "RSI 4H", color="#FF9800", linewidth=1.2)
