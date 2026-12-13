from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "cci"
NAME = "CCI (Commodity Channel Index)"
DESCRIPTION = "Oscillateur CCI avec zones de surachat (+100) et survente (-100)."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 20, min=2, max=200),
]


def calculate(ctx: ScriptContext) -> None:
    val = ta.cci(ctx.high, ctx.low, ctx.close, int(ctx.inputs["length"]))
    ctx.hline(100.0, "+100", "rgba(239, 83, 80, 0.4)", "dashed")
    ctx.hline(0.0, "0", "rgba(120, 123, 134, 0.25)", "solid")
    ctx.hline(-100.0, "-100", "rgba(38, 166, 154, 0.4)", "dashed")
    ctx.plot(val, "CCI", color="#2962FF", linewidth=1.6)
