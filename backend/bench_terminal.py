"""Synthetic indicator serialization benchmark; does not touch market data."""

import gc
import gzip
import json
import time
import tracemalloc

import numpy as np
import pandas as pd

from app.script_sdk import ScriptContext


def measure(bars: int, indicators: int = 12, plots_per_indicator: int = 2) -> dict:
    times = np.arange(bars, dtype="int64") * 3600 + 1_700_000_000
    close = 100 + np.sin(np.arange(bars) / 25) * 10
    frame = pd.DataFrame({"time": times, "open": close, "high": close + 1,
                          "low": close - 1, "close": close, "volume": 100.})
    gc.collect()
    tracemalloc.start()
    started = time.perf_counter()
    outputs = []
    for i in range(indicators):
        ctx = ScriptContext(frame, "TEST", "synthetic", "1h", {})
        for j in range(plots_per_indicator):
            ctx.plot(ctx.close + i + j / 10, title=f"signal {i}-{j}")
        outputs.append(ctx.export())
    encoded = json.dumps(outputs, separators=(",", ":")).encode()
    compressed = gzip.compress(encoded, compresslevel=2)
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"bars": bars, "indicators": indicators, "plots": indicators * plots_per_indicator,
            "points": bars * indicators * plots_per_indicator, "json_bytes": len(encoded),
            "gzip_bytes": len(compressed), "python_peak_bytes": peak, "seconds": round(elapsed, 3)}


if __name__ == "__main__":
    for count in (6000, 20000):
        print(json.dumps(measure(count), ensure_ascii=False), flush=True)
