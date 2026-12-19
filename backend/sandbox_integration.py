"""Machine-local integration check for the AppContainer script executor.

Run with: ``.venv/Scripts/python.exe sandbox_integration.py``
The probe uses only synthetic candles and removes its temporary files/profile.
"""
from __future__ import annotations

import hashlib
import os
import socket
import tempfile
import time
from pathlib import Path

import pandas as pd

from app import sandbox
from app.script_loader import registry
from app.script_sdk import ScriptContext
from app.lab_engine import build_discovered_strategy_code


def main() -> None:
    indicators, strategies = registry.list_indicators(), registry.list_strategies()
    script_root = Path(__file__).resolve().parents[1] / "scripts"
    expected_indicators = sum(1 for path in (script_root / "indicators").glob("*.py") if not path.name.startswith("_"))
    expected_strategies = sum(1 for path in (script_root / "strategies").glob("*.py") if not path.name.startswith("_"))
    assert len(indicators) == expected_indicators, (len(indicators), expected_indicators)
    assert len(strategies) == expected_strategies, (len(strategies), expected_strategies)
    print(f"Registry metadata: {len(indicators)} indicators, {len(strategies)} strategies")

    times = list(range(100))
    frame = pd.DataFrame({"time": times, "open": [2.0] * 100, "high": [3.0] * 100,
                          "low": [1.0] * 100, "close": [2.0] * 100, "volume": [1.0] * 100})
    indicator = registry.get_indicator("ema")
    strategy = registry.get_strategy("bench_buy_and_hold")
    assert indicator and strategy
    ctx = ScriptContext(frame, "TEST", "synthetic", "1h",
                        {"fast": 20, "slow": 50, "trend": 0}, offline=True)
    indicator.module.calculate(ctx)
    assert len(ctx.plots) == 2
    print("Indicator: EMA produced 2 plots")

    strat_ctx = ScriptContext(frame, "TEST", "synthetic", "1h", {}, offline=True)
    signals = strategy.module.generate_signals(strat_ctx)
    assert len(signals["long_entry"]) == 100 and int(signals["long_entry"].sum()) == 1
    print("Strategy: Buy & Hold returned 4 aligned signal series")

    mtf = registry.get_indicator("bollinger_mtf")
    assert mtf
    tf_frames = {}
    for tf, step in (("4h", 14400), ("1d", 86400), ("1w", 604800)):
        t = list(range(0, 100 * 3600, step))
        tf_frames[tf] = pd.DataFrame({"time": t, "open": [2.0] * len(t), "high": [3.0] * len(t),
                                      "low": [1.0] * len(t), "close": [2.0] * len(t), "volume": [1.0] * len(t)})
    mtf_ctx = ScriptContext(frame.assign(time=[i * 3600 for i in times]), "TEST", "synthetic", "1h",
                            {"length": 20}, mtf_cache=tf_frames, offline=True)
    mtf.module.calculate(mtf_ctx)
    assert len(mtf_ctx.plots) == 9 and len(mtf_ctx.status_tags) == 1
    print("Multi-timeframe indicator: 9 plots used preloaded closed-candle frames")

    _, generated = build_discovered_strategy_code("ema_9_21", "none", "ema_9_21_x")
    generated_meta = sandbox.execute_source(generated, "strategy", "metadata")
    generated_inputs = {item["key"]: item["default"] for item in generated_meta["inputs"]}
    generated_ctx = ScriptContext(frame, "TEST", "synthetic", "1h", generated_inputs, offline=True)
    generated_signals = sandbox.execute_source(generated, "strategy", "generate_signals", generated_ctx)
    assert len(generated_signals["long_entry"]) == 100
    print("Wizard-generated strategy source: metadata and signals executed in AppContainer")

    descriptor, raw_path = tempfile.mkstemp(prefix="artemis-protected-")
    os.close(descriptor)
    test_path = Path(raw_path).resolve()
    test_path.write_text("protected", encoding="utf-8")
    workspace_path = Path(__file__).with_name(".appcontainer-protected-probe")
    workspace_path.write_text("workspace-protected", encoding="utf-8")
    env_key = "ARTEMIS_SANDBOX_SENTINEL"
    old_value = os.environ.get(env_key)
    os.environ[env_key] = "must-not-cross"
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    access_code = f'''import os, socket, subprocess, sys
from pathlib import Path
paths = [Path({str(test_path)!r}), Path({str(workspace_path)!r})]
checks = []
for path in paths:
 try: path.read_text(); checks.append(1)
 except OSError: checks.append(0)
 try: path.write_text("changed"); checks.append(1)
 except OSError: checks.append(0)
try:
 s=socket.create_connection(("127.0.0.1", {port}), timeout=.5); s.close(); checks.append(1)
except OSError: checks.append(0)
try:
 p=subprocess.Popen([os.environ.get("PYTHON_EXE", "cmd.exe"), "/c", "exit", "0"]); p.wait(timeout=1); checks.append(1)
except OSError: checks.append(0)
checks.append(1 if os.getenv({env_key!r}) else 0)
try: (Path(sys.executable).parent / "unexpected_probe.txt").write_text("changed"); checks.append(1)
except OSError: checks.append(0)
def generate_signals(ctx):
 import pandas as pd
 return {{"long_entry": pd.Series(checks + [False] * (len(ctx.df) - len(checks)), dtype=bool)}}
'''
    try:
        started = time.monotonic()
        access_result = sandbox.execute_source(access_code, "strategy", "generate_signals", strat_ctx)
        checks = access_result["long_entry"].iloc[:8].tolist()
        assert checks == [False] * 8, checks
        assert test_path.read_text(encoding="utf-8") == "protected"
        assert workspace_path.read_text(encoding="utf-8") == "workspace-protected"
        print("Boundary checks: temp/workspace files, network, child process, runtime writes and inherited environment denied")

        writable_limit = sandbox.MAX_WRITABLE_BYTES
        sandbox.MAX_WRITABLE_BYTES = 1024 * 1024
        try:
            fill_exchange = '''import sys
from pathlib import Path
Path(sys.argv[-2]).with_name("oversize-probe.bin").write_bytes(b"x" * (2 * 1024 * 1024))
while True: pass
'''
            try:
                sandbox.execute_source(fill_exchange, "strategy", "generate_signals", strat_ctx, timeout=10)
            except RuntimeError as exc:
                assert "Limite d’espace temporaire" in str(exc), exc
                assert not list(sandbox._sandbox.exchange.iterdir())
                print("Temporary storage quota: overflowing worker terminated and exchange cleaned")
            else:
                raise AssertionError("Temporary storage limit was not enforced")
        finally:
            sandbox.MAX_WRITABLE_BYTES = writable_limit

        try:
            sandbox.execute_source("while True: pass", "strategy", "generate_signals", strat_ctx, timeout=1.5)
        except TimeoutError:
            elapsed = time.monotonic() - started
            assert elapsed < 30, elapsed
            print(f"Timeout: infinite loop terminated (total boundary run {elapsed:.1f}s)")
        else:
            raise AssertionError("Infinite loop was not terminated")
    finally:
        listener.close()
        test_path.unlink(missing_ok=True)
        workspace_path.unlink(missing_ok=True)
        if old_value is None:
            os.environ.pop(env_key, None)
        else:
            os.environ[env_key] = old_value
        if sandbox._sandbox:
            runtime_root = sandbox._sandbox.root
            sandbox._sandbox.close()
            sandbox._sandbox = None
            assert not runtime_root.exists(), runtime_root


if __name__ == "__main__":
    main()
