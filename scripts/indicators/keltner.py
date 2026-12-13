from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "keltner"
NAME = "Keltner Channels"
DESCRIPTION = "Canaux de Keltner (EMA ± ATR × mult) sur le graphique principal."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 20, min=2, max=200),
    Input("mult", "ATR Multiplier", "float", 2.0, min=0.5, max=5.0, step=0.1),
]


def calculate(ctx: ScriptContext) -> None:
    basis, upper, lower = ta.keltner(
        ctx.high, ctx.low, ctx.close, int(ctx.inputs["length"]), float(ctx.inputs["mult"])
    )
    ctx.plot(basis, "KC Basis", color="#FF9800", linewidth=1.2)
    ctx.plot(upper, "KC Upper", color="#26A69A", linewidth=1.3)
    ctx.plot(lower, "KC Lower", color="#26A69A", linewidth=1.3)
