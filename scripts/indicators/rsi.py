from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "rsi"
NAME = "RSI"
DESCRIPTION = "Relative Strength Index (Wilder RMA exact Pine Script)."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 14, min=2, max=100),
    Input("ma_length", "RSI MA Length", "int", 14, min=0, max=100),
]


def calculate(ctx: ScriptContext) -> None:
    rsi_val = ta.rsi(ctx.close, int(ctx.inputs["length"]))
    ctx.hline(70, "OB", "rgba(239, 83, 80, 0.4)", "dashed")
    ctx.hline(50, "Mid", "rgba(120, 123, 134, 0.25)", "dashed")
    ctx.hline(30, "OS", "rgba(38, 166, 154, 0.4)", "dashed")
    ctx.plot(rsi_val, "RSI", color="#7E57C2", linewidth=1.6)
    ma_len = int(ctx.inputs["ma_length"])
    if ma_len > 0:
        ctx.plot(ta.sma(rsi_val, ma_len), f"RSI SMA {ma_len}", color="#FFEB3B", linewidth=1.2)
