"""Windows AppContainer executor for user supplied indicator and strategy code.

Each call gets a fresh process, a clean environment and a private exchange folder.
The immutable runtime is readable by the AppContainer SID; only the exchange folder
is writable. Network capabilities are deliberately omitted.
"""
from __future__ import annotations

import ast
import atexit
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from ctypes import wintypes as w
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .script_sdk import ScriptContext

MAX_PAYLOAD_BYTES = 128 * 1024 * 1024
MAX_WRITABLE_BYTES = 256 * 1024 * 1024


class _SecurityCapabilities(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("capabilities", ctypes.c_void_p),
                ("count", w.DWORD), ("reserved", w.DWORD)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR),
                ("title", w.LPWSTR), ("x", w.DWORD), ("y", w.DWORD),
                ("xsize", w.DWORD), ("ysize", w.DWORD), ("xchars", w.DWORD),
                ("ychars", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD),
                ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("startup", _StartupInfo), ("attributes", ctypes.c_void_p)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE),
                ("process_id", w.DWORD), ("thread_id", w.DWORD)]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", w.DWORD), ("minimum_working_set", ctypes.c_size_t),
                ("maximum_working_set", ctypes.c_size_t), ("active_process_limit", w.DWORD),
                ("affinity", ctypes.c_size_t), ("priority_class", w.DWORD),
                ("scheduling_class", w.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
                ("read_operations", "write_operations", "other_operations",
                 "read_bytes", "write_bytes", "other_bytes")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", _IoCounters),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


def _function(lib: Any, name: str, args: list[Any], result: Any) -> Any:
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


def _check(ok: Any, operation: str) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), operation)


class AppContainerSandbox:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("L’exécution de scripts exige Windows AppContainer.")
        self.root = Path(tempfile.mkdtemp(prefix="artemis-appcontainer-runtime-")).resolve()
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.exchange = self.root / "exchange"
        self.exchange.mkdir()
        self.profile = "ArtemisView.Runtime." + uuid.uuid4().hex
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.userenv = ctypes.WinDLL("userenv", use_last_error=True)
        self.advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self.sid = None
        self.sid_text = None
        self._profile_created = False
        self._call_lock = threading.Lock()
        try:
            self._setup()
        except BaseException:
            self.close()
            raise

    def _setup(self) -> None:
        create = _function(self.userenv, "CreateAppContainerProfile",
                           [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD,
                            ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long)
        sid = ctypes.c_void_p()
        hr = create(self.profile, self.profile, "ArtemisView isolated script runtime", None, 0,
                    ctypes.byref(sid))
        if hr != 0:
            raise OSError(f"CreateAppContainerProfile failed: 0x{hr & 0xffffffff:08x}")
        self._profile_created = True
        self.sid = sid
        sid_to_string = _function(self.advapi, "ConvertSidToStringSidW",
                                  [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)], w.BOOL)
        sid_text = w.LPWSTR()
        _check(sid_to_string(sid, ctypes.byref(sid_text)), "ConvertSidToStringSidW")
        self.sid_text = sid_text

        source = Path(sys.base_prefix)
        dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
        shutil.copy2(source / "python.exe", self.runtime / "python.exe")
        for filename in ("python3.dll", dll, "vcruntime140.dll", "vcruntime140_1.dll"):
            if (source / filename).exists():
                shutil.copy2(source / filename, self.runtime / filename)
        shutil.copytree(source / "DLLs", self.runtime / "DLLs")
        shutil.copytree(source / "Lib", self.runtime / "Lib",
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests"))
        site_source = Path(sys.prefix) / "Lib" / "site-packages"
        shutil.copytree(site_source, self.runtime / "Lib" / "site-packages",
                        ignore=shutil.ignore_patterns("__pycache__", "test", "tests"))
        app_source = Path(__file__).resolve().parent
        shutil.copytree(app_source, self.runtime / "Lib" / "site-packages" / "app",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        repo = app_source.parents[1]
        shutil.copytree(repo / "scripts", self.runtime / "Lib" / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (self.runtime / "Lib" / "data").mkdir()
        # Exchange files are separate from code and runtime. AppContainer can only modify these.
        for folder, permission in ((self.runtime, "RX"), (self.exchange, "M")):
            subprocess.run(["icacls", str(folder), "/grant", f"*{sid_text.value}:(OI)(CI)({permission})",
                            "/T", "/C"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        subprocess.run(["icacls", str(self.runtime / "Lib" / "data"), "/grant",
                        f"*{sid_text.value}:(OI)(CI)(M)", "/T", "/C"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def run(self, request: dict[str, Any], timeout: float = 30) -> dict[str, Any]:
        with self._call_lock:
            # Only one request exists at a time; a script cannot inspect another caller's IPC payload.
            self._clear_exchange()
            token = uuid.uuid4().hex
            req_path, res_path = self.exchange / f"{token}.json", self.exchange / f"{token}.result.json"
            encoded = json.dumps(request, allow_nan=False, separators=(",", ":"))
            if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES:
                raise ValueError("La requête de script dépasse 128 Mio.")
            req_path.write_text(encoded, encoding="utf-8")
            try:
                return self._launch(req_path, res_path, timeout)
            finally:
                self._clear_exchange()

    def _clear_exchange(self) -> None:
        for entry in self.exchange.iterdir():
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink(missing_ok=True)

    def _launch(self, req_path: Path, res_path: Path, timeout: float) -> dict[str, Any]:
        init_attrs = _function(self.kernel, "InitializeProcThreadAttributeList",
                               [ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t)], w.BOOL)
        update = _function(self.kernel, "UpdateProcThreadAttribute",
                           [ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                            ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p], w.BOOL)
        delete_attrs = _function(self.kernel, "DeleteProcThreadAttributeList", [ctypes.c_void_p], None)
        create_process = _function(self.kernel, "CreateProcessW",
                                   [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL,
                                    w.DWORD, ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(_StartupInfoEx),
                                    ctypes.POINTER(_ProcessInfo)], w.BOOL)
        wait = _function(self.kernel, "WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD)
        close = _function(self.kernel, "CloseHandle", [w.HANDLE], w.BOOL)
        create_job = _function(self.kernel, "CreateJobObjectW", [ctypes.c_void_p, w.LPCWSTR], w.HANDLE)
        set_job = _function(self.kernel, "SetInformationJobObject",
                            [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL)
        assign = _function(self.kernel, "AssignProcessToJobObject", [w.HANDLE, w.HANDLE], w.BOOL)
        resume = _function(self.kernel, "ResumeThread", [w.HANDLE], w.DWORD)
        terminate = _function(self.kernel, "TerminateProcess", [w.HANDLE, w.UINT], w.BOOL)
        size = ctypes.c_size_t()
        init_attrs(None, 1, 0, ctypes.byref(size))
        attrs = ctypes.create_string_buffer(size.value)
        _check(init_attrs(attrs, 1, 0, ctypes.byref(size)), "InitializeProcThreadAttributeList")
        process = _ProcessInfo()
        job = None
        try:
            caps = _SecurityCapabilities(self.sid, None, 0, 0)
            _check(update(attrs, 0, 0x00020009, ctypes.byref(caps), ctypes.sizeof(caps), None, None),
                   "UpdateProcThreadAttribute")
            startup = _StartupInfoEx()
            startup.startup.cb, startup.attributes = ctypes.sizeof(startup), ctypes.cast(attrs, ctypes.c_void_p)
            job = create_job(None, None)
            if not job:
                _check(False, "CreateJobObjectW")
            limits = _ExtendedLimits()
            limits.basic.flags = 0x8 | 0x2000 | 0x100  # one process, terminate on close, memory cap
            limits.basic.active_process_limit = 1
            limits.process_memory = 1024 * 1024 * 1024
            _check(set_job(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)), "SetInformationJobObject")
            root = Path(os.environ["SystemRoot"])
            env = {"APPDATA": str(self.exchange), "LOCALAPPDATA": str(self.exchange),
                   "PATH": str(root / "System32"), "SystemDrive": root.drive,
                   "SystemRoot": str(root), "TEMP": str(self.exchange), "TMP": str(self.exchange),
                   "USERPROFILE": str(self.exchange), "WINDIR": str(root)}
            environment = ctypes.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in env.items()) + "\0\0")
            exe = self.runtime / "python.exe"
            worker = ("import pathlib,sys,traceback\ntry:\n from app.sandbox import _worker\n _worker()\n"
                      "except BaseException:\n pathlib.Path(sys.argv[-1]+'.boot').write_text(traceback.format_exc(),encoding='utf-8')\n raise")
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(exe), "-I", "-c", worker,
                                                                            str(req_path), str(res_path)]))
            _check(create_process(str(exe), command, None, None, False,
                                  0x80000 | 0x8000000 | 0x4 | 0x400, environment,
                                  str(self.runtime), ctypes.byref(startup), ctypes.byref(process)), "CreateProcessW")
            _check(assign(job, process.process), "AssignProcessToJobObject")
            if resume(process.thread) == 0xffffffff:
                _check(False, "ResumeThread")
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    terminate(process.process, 1)
                    raise TimeoutError(f"Script interrompu après {timeout:g} s")
                result = wait(process.process, min(250, max(1, int(remaining * 1000))))
                if result == 0:
                    break
                if result != 0x102:
                    raise TimeoutError(f"Le processus AppContainer n’a pas terminé (code {result}).")
                if self._writable_size() > MAX_WRITABLE_BYTES:
                    terminate(process.process, 1)
                    raise RuntimeError("Limite d’espace temporaire du script dépassée ; processus arrêté.")
            code = w.DWORD()
            _check(_function(self.kernel, "GetExitCodeProcess", [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL)
                   (process.process, ctypes.byref(code)), "GetExitCodeProcess")
            if code.value != 0:
                boot = res_path.with_suffix(res_path.suffix + ".boot")
                detail = (res_path.read_text(encoding="utf-8") if res_path.exists() else
                          boot.read_text(encoding="utf-8") if boot.exists() else f"exit={code.value}")
                raise RuntimeError(f"Échec du script isolé : {detail[:2000]}")
            if res_path.stat().st_size > MAX_PAYLOAD_BYTES:
                raise ValueError("La sortie de script dépasse 128 Mio.")
            result_obj = json.loads(res_path.read_text(encoding="utf-8"))
            return result_obj
        finally:
            if process.process:
                terminate(process.process, 0)
                close(process.thread)
                close(process.process)
            if job:
                close(job)
            delete_attrs(attrs)

    def _writable_size(self) -> int:
        total = 0
        for root in (self.exchange, self.runtime / "Lib" / "data"):
            try:
                for path in root.rglob("*"):
                    if path.is_file():
                        total += path.stat().st_size
                        if total > MAX_WRITABLE_BYTES:
                            return total
            except OSError:
                return MAX_WRITABLE_BYTES + 1
        return total

    def close(self) -> None:
        if getattr(self, "sid_text", None):
            _function(self.kernel, "LocalFree", [ctypes.c_void_p], ctypes.c_void_p)(
                ctypes.cast(self.sid_text, ctypes.c_void_p))
            self.sid_text = None
        if getattr(self, "sid", None):
            _function(self.kernel, "LocalFree", [ctypes.c_void_p], ctypes.c_void_p)(self.sid)
            self.sid = None
        if getattr(self, "_profile_created", False):
            _function(self.userenv, "DeleteAppContainerProfile", [w.LPCWSTR], ctypes.c_long)(self.profile)
            self._profile_created = False
        if self.root.exists():
            subprocess.run(["icacls", str(self.root), "/reset", "/T", "/C"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        shutil.rmtree(self.root, ignore_errors=True)


_sandbox: AppContainerSandbox | None = None
_sandbox_lock = threading.RLock()


def _get_sandbox() -> AppContainerSandbox:
    global _sandbox
    with _sandbox_lock:
        if _sandbox is None:
            _sandbox = AppContainerSandbox()
            atexit.register(_sandbox.close)
        return _sandbox


def _frame_payload(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(frame.to_json(orient="records", date_format="iso", double_precision=15))


def _context_payload(ctx: ScriptContext) -> dict[str, Any]:
    return {"df": _frame_payload(ctx.df), "symbol": ctx.symbol, "provider": ctx.provider,
            "timeframe": ctx.timeframe, "inputs": ctx.inputs, "overlay": ctx.overlay,
            "offline": ctx.offline, "mtf": {k: _frame_payload(v) for k, v in ctx._mtf_cache.items()}}


def _prefetch_script_timeframes(code: str, ctx: ScriptContext) -> None:
    """Resolve literal and input-backed security() timeframes in the trusted parent."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return
    bindings: dict[str, Any] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            resolved: Any = None
            if isinstance(value, ast.Constant):
                resolved = value.value
            elif (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                  and value.func.attr == "get" and isinstance(value.func.value, ast.Attribute)
                  and value.func.value.attr == "inputs" and value.args
                  and isinstance(value.args[0], ast.Constant)):
                key = str(value.args[0].value)
                default = value.args[1].value if len(value.args) > 1 and isinstance(value.args[1], ast.Constant) else None
                resolved = ctx.inputs.get(key, default)
            if resolved is not None:
                for target in targets:
                    if isinstance(target, ast.Name):
                        bindings[target.id] = resolved
    timeframes: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "security" and node.args):
            continue
        arg = node.args[0]
        value = arg.value if isinstance(arg, ast.Constant) else bindings.get(arg.id) if isinstance(arg, ast.Name) else None
        if isinstance(value, str) and value:
            timeframes.add(value)
    for timeframe in timeframes:
        normalized = timeframe
        if normalized not in ctx._mtf_cache and normalized != ctx.timeframe:
            try:
                ctx._get_tf_df(normalized)
            except Exception:
                # Offline contexts intentionally fail inside ScriptContext.security if missing.
                if ctx.offline:
                    raise


def _decode(value: Any, index: pd.Index) -> Any:
    if isinstance(value, dict) and set(value) == {"__series__"}:
        return pd.Series(value["__series__"], index=index)
    if isinstance(value, dict) and set(value) == {"__ndarray__"}:
        return np.asarray(value["__ndarray__"])
    if isinstance(value, dict):
        return {k: _decode(v, index) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v, index) for v in value]
    return value


def execute(script_path: Path | None, kind: str, operation: str, ctx: ScriptContext | None = None,
            source: str | None = None, timeout: float = 30, expected_digest: str | None = None) -> Any:
    """Run metadata, an SDK call, or generated script code inside AppContainer."""
    if not script_path and source is None:
        raise ValueError("Il faut un chemin de script ou du code source.")
    digest = hashlib.sha256(source.encode()).hexdigest() if source else expected_digest
    if script_path and not digest:
        raise ValueError("Empreinte de script absente.")
    script_source = None
    if script_path is not None:
        raw = script_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_digest:
            raise ValueError(f"Le script {script_path.name} a changé avant son exécution.")
        script_source = raw.decode("utf-8-sig")
        if ctx is not None:
            _prefetch_script_timeframes(script_source, ctx)
    elif source is not None and ctx is not None:
        _prefetch_script_timeframes(source, ctx)
    request: dict[str, Any] = {"operation": operation, "kind": kind,
                               "path": script_path.name if script_path else None,
                               "digest": digest, "source": source, "script_source": script_source,
                               "context": _context_payload(ctx) if ctx else None}
    response = _get_sandbox().run(request, timeout)
    if not response.get("ok"):
        raise RuntimeError(response.get("error", "Erreur du script isolé"))
    if ctx is not None and response.get("context_result"):
        for key, attr in (("plots", "plots"), ("hlines", "hlines"), ("fills", "fills"),
                          ("bgcolors", "bgcolors"), ("markers", "markers"),
                          ("status_tags", "status_tags")):
            setattr(ctx, attr, response["context_result"].get(key, []))
    value = response.get("result")
    return _decode(value, ctx.df.index if ctx is not None else pd.RangeIndex(0))


def execute_source(source: str, kind: str, operation: str, ctx: ScriptContext | None = None,
                   timeout: float = 30) -> Any:
    return execute(None, kind, operation, ctx=ctx, source=source, timeout=timeout)


def _encode(value: Any) -> Any:
    if isinstance(value, pd.Series):
        cleaned = value.replace([np.inf, -np.inf], np.nan).astype(object).where(value.notna(), None)
        return {"__series__": cleaned.tolist()}
    if isinstance(value, np.ndarray):
        return {"__ndarray__": value.tolist()}
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    if isinstance(value, (np.integer, np.floating, np.bool_)):
        return value.item()
    if pd.isna(value) if not isinstance(value, (dict, list, tuple)) else False:
        return None
    return value


def _worker() -> None:
    request_path, result_path = Path(sys.argv[-2]), Path(sys.argv[-1])
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
        from .config import INDICATORS_DIR, STRATEGIES_DIR
        from .script_sdk import Input
        kind, operation = request["kind"], request["operation"]
        if request.get("source") is not None or request.get("script_source") is not None:
            code = request.get("source") if request.get("source") is not None else request["script_source"]
            script_name = "<generated>"
            if request.get("script_source") is not None and hashlib.sha256(code.encode()).hexdigest() != request.get("digest"):
                raise ValueError("Le script a changé avant son exécution.")
        else:
            raise ValueError("Code source de script absent")
        module: dict[str, Any] = {"__name__": "artemis_isolated_script", "__file__": script_name}
        exec(compile(code, script_name, "exec"), module)
        if operation == "metadata":
            inputs = [x.to_dict() if isinstance(x, Input) else x for x in module.get("INPUTS", [])]
            result = {"id": module.get("ID"), "name": module.get("NAME"),
                      "description": module.get("DESCRIPTION", ""), "overlay": module.get("OVERLAY", False),
                      "profile": module.get("PROFILE"), "backtest_defaults": module.get("BACKTEST_DEFAULTS", {}),
                      "backtest_mode": module.get("BACKTEST_MODE"), "inputs": inputs}
            context_result = None
        else:
            raw = request["context"]
            ctx = ScriptContext(pd.DataFrame(raw["df"]), raw["symbol"], raw["provider"], raw["timeframe"],
                                raw["inputs"], raw["overlay"],
                                {k: pd.DataFrame(v) for k, v in raw["mtf"].items()}, raw["offline"])
            if operation == "calculate":
                module[operation](ctx)
                result = ctx.export()
            elif operation == "generate_signals":
                result = module[operation](ctx)
            elif operation == "compute_artemis_core":
                result = module[operation](ctx)
            elif operation == "sinewave":
                result = module[operation](ctx.close)
            else:
                raise ValueError(f"Opération non autorisée : {operation}")
            context_result = {"plots": ctx.plots, "hlines": ctx.hlines, "fills": ctx.fills,
                              "bgcolors": ctx.bgcolors, "markers": ctx.markers, "status_tags": ctx.status_tags}
        response = {"ok": True, "result": _encode(result), "context_result": context_result}
        encoded_response = json.dumps(response, allow_nan=False, separators=(",", ":"))
        if len(encoded_response.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("La sortie de script dépasse 128 Mio.")
        result_path.write_text(encoded_response, encoding="utf-8")
    except BaseException as exc:
        result_path.write_text(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}),
                               encoding="utf-8")
        raise SystemExit(1)
