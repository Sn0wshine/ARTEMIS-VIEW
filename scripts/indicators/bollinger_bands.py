from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "bollinger_bands"
NAME = "Bollinger Bands"
DESCRIPTION = "Bandes de Bollinger (SMA + écart-type population Pine)."
OVERLAY = True

INPUTS = [
    Input("length", "Length", "int", 20, min=2, max=200),
    Input("mult", "Multiplier", "float", 2.0, min=0.5, max=5.0, step=0.1),
]


def calculate(ctx: ScriptContext) -> None:
    basis, upper, lower = ta.bbands(ctx.close, int(ctx.inputs["length"]), float(ctx.inputs["mult"]))
    ctx.plot(basis, "BB Basis", color="#FF9800", linewidth=1.2)
    ctx.plot(upper, "BB Upper", color="#2962FF", linewidth=1.2)
    ctx.plot(lower, "BB Lower", color="#2962FF", linewidth=1.2)
    ctx.fill(upper, lower, color="rgba(41, 98, 255, 0.08)", title="BB Cloud")
