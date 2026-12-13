import numpy as np
import pandas as pd
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "roc"
NAME = "ROC (Rate of Change)"
DESCRIPTION = "Taux de variation en pourcentage sur N barres."
OVERLAY = False

INPUTS = [
    Input("length", "Length", "int", 12, min=1, max=200),
]


def calculate(ctx: ScriptContext) -> None:
    val = ta.roc(ctx.close, int(ctx.inputs["length"]))
    ctx.hline(0.0, "Zero", "rgba(120, 123, 134, 0.35)", "solid")
    colors = pd.Series(
        np.where(val >= 0, "rgba(38, 166, 154, 0.7)", "rgba(239, 83, 80, 0.7)"),
        index=ctx.df.index,
    )
    ctx.plot(val, "ROC %", color="#2962FF", style="histogram", colors=colors)
