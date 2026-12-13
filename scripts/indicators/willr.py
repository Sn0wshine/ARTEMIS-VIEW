from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "willr"
NAME = "Williams %R"
DESCRIPTION = "Oscillateur de momentum Williams %R (-100 à 0)."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 14, min=2, max=100),
]


def calculate(ctx: ScriptContext) -> None:
    val = ta.willr(ctx.high, ctx.low, ctx.close, int(ctx.inputs["length"]))
    ctx.hline(-20.0, "OB", "rgba(239, 83, 80, 0.4)", "dashed")
    ctx.hline(-50.0, "Mid", "rgba(120, 123, 134, 0.25)", "dashed")
    ctx.hline(-80.0, "OS", "rgba(38, 166, 154, 0.4)", "dashed")
    ctx.plot(val, "Williams %R", color="#26A69A", linewidth=1.6)
