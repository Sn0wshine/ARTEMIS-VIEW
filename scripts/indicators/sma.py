from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "sma"
NAME = "SMA"
DESCRIPTION = "Simple Moving Average sur le graphique principal."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 20, min=2, max=500),
    Input("color", "Color", "color", "#26A69A"),
]


def calculate(ctx: ScriptContext) -> None:
    length = int(ctx.inputs["length"])
    color = str(ctx.inputs["color"])
    ctx.plot(ta.sma(ctx.close, length), f"SMA {length}", color=color, linewidth=1.6)
