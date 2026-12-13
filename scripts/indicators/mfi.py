from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "mfi"
NAME = "MFI (Money Flow Index)"
DESCRIPTION = "RSI pondéré par les volumes (0–100)."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 14, min=2, max=100),
]


def calculate(ctx: ScriptContext) -> None:
    val = ta.mfi(ctx.high, ctx.low, ctx.close, ctx.volume, int(ctx.inputs["length"]))
    ctx.hline(80.0, "OB", "rgba(239, 83, 80, 0.4)", "dashed")
    ctx.hline(50.0, "Mid", "rgba(120, 123, 134, 0.25)", "dashed")
    ctx.hline(20.0, "OS", "rgba(38, 166, 154, 0.4)", "dashed")
    ctx.plot(val, "MFI", color="#AB47BC", linewidth=1.6)
