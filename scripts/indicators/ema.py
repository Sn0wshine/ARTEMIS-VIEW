from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "ema"
NAME = "EMA (Multi)"
DESCRIPTION = "Double Exponential Moving Average (Fast & Slow) sur le graphique principal."
OVERLAY = True

INPUTS = [
    Input("fast", "Fast EMA", "int", 20, min=2, max=500),
    Input("slow", "Slow EMA", "int", 50, min=2, max=500),
    Input("trend", "Trend EMA (0 = off)", "int", 200, min=0, max=1000),
]


def calculate(ctx: ScriptContext) -> None:
    fast = int(ctx.inputs["fast"])
    slow = int(ctx.inputs["slow"])
    trend = int(ctx.inputs["trend"])
    ctx.plot(ta.ema(ctx.close, fast), f"EMA {fast}", color="#2962FF", linewidth=1.6)
    ctx.plot(ta.ema(ctx.close, slow), f"EMA {slow}", color="#FF9800", linewidth=1.6)
    if trend > 0:
        ctx.plot(ta.ema(ctx.close, trend), f"EMA {trend}", color="#E91E63", linewidth=1.8)
