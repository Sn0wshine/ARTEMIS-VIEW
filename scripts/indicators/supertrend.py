import numpy as np
import pandas as pd
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "supertrend"
NAME = "Supertrend"
DESCRIPTION = "Supertrend Pine Script v5 exact."
OVERLAY = True

INPUTS = [
    Input("factor", "Factor", "float", 3.0, min=0.5, max=10.0, step=0.1),
    Input("atr_period", "ATR Period", "int", 10, min=2, max=100),
]


def calculate(ctx: ScriptContext) -> None:
    st, direction = ta.supertrend(
        ctx.high, ctx.low, ctx.close, float(ctx.inputs["factor"]), int(ctx.inputs["atr_period"])
    )
    colors = pd.Series(
        np.where(direction < 0, "#26A69A", "#EF5350"),
        index=ctx.df.index,
    )
    ctx.plot(st, "Supertrend", color="#26A69A", linewidth=1.8, colors=colors)
