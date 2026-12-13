import numpy as np
import pandas as pd
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "macd"
NAME = "MACD"
DESCRIPTION = "Moving Average Convergence Divergence."
OVERLAY = False

INPUTS = [
    Input("fast", "Fast Length", "int", 12, min=2, max=100),
    Input("slow", "Slow Length", "int", 26, min=2, max=200),
    Input("signal", "Signal Smoothing", "int", 9, min=2, max=100),
]


def calculate(ctx: ScriptContext) -> None:
    macd_line, signal_line, hist = ta.macd(
        ctx.close, int(ctx.inputs["fast"]), int(ctx.inputs["slow"]), int(ctx.inputs["signal"])
    )
    hist_colors = pd.Series(
        np.where(hist >= 0, "rgba(38, 166, 154, 0.65)", "rgba(239, 83, 80, 0.65)"),
        index=ctx.df.index,
    )
    ctx.hline(0, "Zero", "rgba(120, 123, 134, 0.3)", "solid")
    ctx.plot(hist, "Histogram", color="#26A69A", style="histogram", colors=hist_colors)
    ctx.plot(macd_line, "MACD", color="#2962FF", linewidth=1.5)
    ctx.plot(signal_line, "Signal", color="#FF6D00", linewidth=1.4)
