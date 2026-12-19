"""Compatibility probe for a Windows AppContainer, not an execution backend."""
from __future__ import annotations

import ctypes
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from ctypes import wintypes as w
from pathlib import Path

if sys.platform != "win32":
    raise SystemExit("Windows is required")

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
userenv = ctypes.WinDLL("userenv", use_last_error=True)
advapi = ctypes.WinDLL("advapi32", use_last_error=True)


class SecurityCapabilities(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("capabilities", ctypes.c_void_p),
                ("count", w.DWORD), ("reserved", w.DWORD)]


class StartupInfo(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR),
                ("title", w.LPWSTR), ("x", w.DWORD), ("y", w.DWORD),
                ("xsize", w.DWORD), ("ysize", w.DWORD), ("xchars", w.DWORD),
                ("ychars", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD),
                ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [("startup", StartupInfo), ("attributes", ctypes.c_void_p)]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE),
                ("process_id", w.DWORD), ("thread_id", w.DWORD)]


class BasicLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", w.DWORD), ("minimum_working_set", ctypes.c_size_t),
                ("maximum_working_set", ctypes.c_size_t), ("active_process_limit", w.DWORD),
                ("affinity", ctypes.c_size_t), ("priority_class", w.DWORD),
                ("scheduling_class", w.DWORD)]


class IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
                ("read_operations", "write_operations", "other_operations",
                 "read_bytes", "write_bytes", "other_bytes")]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", BasicLimits), ("io", IoCounters),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


def api(lib, name, args, result):
    fn = getattr(lib, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def check(ok, operation):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), operation)


create_profile = api(userenv, "CreateAppContainerProfile",
                     [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD,
                      ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long)
delete_profile = api(userenv, "DeleteAppContainerProfile", [w.LPCWSTR], ctypes.c_long)
sid_to_string = api(advapi, "ConvertSidToStringSidW",
                    [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)], w.BOOL)
init_attrs = api(kernel, "InitializeProcThreadAttributeList",
                 [ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t)], w.BOOL)
update_attrs = api(kernel, "UpdateProcThreadAttribute",
                   [ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                    ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p], w.BOOL)
delete_attrs = api(kernel, "DeleteProcThreadAttributeList", [ctypes.c_void_p], None)
create_process = api(kernel, "CreateProcessW",
                     [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL,
                      w.DWORD, ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(StartupInfoEx),
                      ctypes.POINTER(ProcessInfo)], w.BOOL)
wait = api(kernel, "WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD)
exit_code = api(kernel, "GetExitCodeProcess", [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL)
close = api(kernel, "CloseHandle", [w.HANDLE], w.BOOL)
local_free = api(kernel, "LocalFree", [ctypes.c_void_p], ctypes.c_void_p)
create_job = api(kernel, "CreateJobObjectW", [ctypes.c_void_p, w.LPCWSTR], w.HANDLE)
set_job = api(kernel, "SetInformationJobObject",
              [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL)
assign_job = api(kernel, "AssignProcessToJobObject", [w.HANDLE, w.HANDLE], w.BOOL)
resume_thread = api(kernel, "ResumeThread", [w.HANDLE], w.DWORD)
terminate_process = api(kernel, "TerminateProcess", [w.HANDLE, w.UINT], w.BOOL)


def main():
    root = Path(tempfile.mkdtemp(prefix="artemis-appcontainer-")).resolve()
    sentinel_name = "ARTEMIS_SANDBOX_PROBE_SECRET"
    previous_sentinel = os.environ.get(sentinel_name)
    os.environ[sentinel_name] = "must-not-reach-child"
    profile = "ArtemisView.Probe." + uuid.uuid4().hex
    sid = ctypes.c_void_p()
    sid_text = w.LPWSTR()
    attrs = None
    initialized = False
    created = False
    job = None
    listener = None
    try:
        hr = create_profile(profile, profile, "ArtemisView compatibility probe", None, 0,
                            ctypes.byref(sid))
        if hr != 0:
            raise OSError(f"CreateAppContainerProfile failed: 0x{hr & 0xffffffff:08x}")
        created = True
        check(sid_to_string(sid, ctypes.byref(sid_text)), "ConvertSidToStringSidW")
        # Only the disposable copy receives an ACL change.
        runtime = root / "runtime"
        runtime.mkdir()
        source = Path(sys.base_prefix)
        python_dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
        for filename in ("python.exe", "python3.dll", python_dll,
                         "vcruntime140.dll", "vcruntime140_1.dll"):
            shutil.copy2(source / filename, runtime / filename)
        shutil.copytree(source / "DLLs", runtime / "DLLs")
        shutil.copytree(source / "Lib", runtime / "Lib",
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests"))
        site_source = Path(sys.prefix) / "Lib" / "site-packages"
        site_target = runtime / "Lib" / "site-packages"
        shutil.copytree(site_source, site_target,
                        ignore=shutil.ignore_patterns("__pycache__", "test", "tests"))
        backend = Path(__file__).resolve().parent
        shutil.copytree(backend / "app", site_target / "app",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (runtime / "Lib" / "data").mkdir()
        repo = backend.parent
        shutil.copytree(repo / "scripts", runtime / "Lib" / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        examples = runtime / "examples"
        examples.mkdir()
        shutil.copy2(repo / "scripts" / "indicators" / "ema.py", examples / "ema.py")
        shutil.copy2(repo / "scripts" / "strategies" / "bench_buy_and_hold.py", examples / "buy_and_hold.py")
        secret = root / "outside.txt"
        secret.write_text("test data", encoding="utf-8")
        subprocess.run(["icacls", str(runtime), "/grant", f"*{sid_text.value}:(OI)(CI)(RX)", "/T", "/C"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        size = ctypes.c_size_t()
        init_attrs(None, 1, 0, ctypes.byref(size))
        attrs = ctypes.create_string_buffer(size.value)
        check(init_attrs(attrs, 1, 0, ctypes.byref(size)), "InitializeProcThreadAttributeList")
        initialized = True
        caps = SecurityCapabilities(sid, None, 0, 0)
        check(update_attrs(attrs, 0, 0x00020009, ctypes.byref(caps), ctypes.sizeof(caps),
                           None, None), "UpdateProcThreadAttribute")
        startup = StartupInfoEx()
        startup.startup.cb = ctypes.sizeof(startup)
        startup.attributes = ctypes.cast(attrs, ctypes.c_void_p)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        code = """
import os, socket, subprocess, sys
from pathlib import Path
import numpy as np
import pandas as pd
assert pd.Series(np.array([1.0, 2.0])).sum() == 3.0
assert 'ARTEMIS_SANDBOX_PROBE_SECRET' not in os.environ
path = Path(sys.argv[1])
failures = 0
try:
    path.read_text()
    failures |= 1
except PermissionError:
    pass
try:
    path.write_text('changed')
    failures |= 2
except PermissionError:
    pass
try:
    (Path(sys.executable).parent / 'unexpected.txt').write_text('changed')
    failures |= 16
except PermissionError:
    pass
try:
    sock = socket.create_connection(('127.0.0.1', int(sys.argv[2])), timeout=2)
    sock.close()
    failures |= 4
except OSError:
    pass
try:
    child = subprocess.Popen([sys.executable, '-c', 'pass'])
    child.wait(timeout=5)
    failures |= 8
except OSError:
    pass
sys.exit(failures)
"""
        job = create_job(None, None)
        check(job, "CreateJobObjectW")
        limits = ExtendedLimits()
        limits.basic.flags = 0x00000008 | 0x00002000 | 0x00000100  # process count, kill on close, memory
        limits.basic.active_process_limit = 1
        limits.process_memory = 1024 * 1024 * 1024
        check(set_job(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)), "SetInformationJobObject")
        # A fresh environment avoids leaking credentials inherited by the server.
        system_root = os.environ["SystemRoot"]
        clean_env = {
            "APPDATA": str(runtime),
            "LOCALAPPDATA": str(runtime),
            "PATH": str(Path(system_root) / "System32"),
            "SystemDrive": Path(system_root).drive,
            "SystemRoot": system_root,
            "TEMP": str(runtime),
            "TMP": str(runtime),
            "USERPROFILE": str(runtime),
            "WINDIR": system_root,
        }
        environment = ctypes.create_unicode_buffer(
            "\0".join(f"{key}={value}" for key, value in sorted(clean_env.items(), key=lambda item: item[0].upper()))
            + "\0\0"
        )
        def launch(source_code, timeout_ms, expect_timeout=False):
            process = ProcessInfo()
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline([
                str(runtime / "python.exe"), "-I", "-c", source_code, str(secret), str(port)
            ]))
            check(create_process(str(runtime / "python.exe"), command, None, None, False,
                                 0x00080000 | 0x08000000 | 0x00000004 | 0x00000400,
                                 environment, str(runtime),
                                 ctypes.byref(startup), ctypes.byref(process)), "CreateProcessW")
            try:
                check(assign_job(job, process.process), "AssignProcessToJobObject")
                if resume_thread(process.thread) == 0xffffffff:
                    raise ctypes.WinError(ctypes.get_last_error())
                result = wait(process.process, timeout_ms)
                if expect_timeout and result == 0x102:
                    check(terminate_process(process.process, 1), "TerminateProcess")
                    if wait(process.process, 5000) != 0:
                        raise TimeoutError("Timed-out child was not stopped")
                    return
                if result != 0:
                    raise TimeoutError(f"Child did not exit: {result}")
                if expect_timeout:
                    raise RuntimeError("Expected the infinite loop to time out")
                child_code = w.DWORD()
                check(exit_code(process.process, ctypes.byref(child_code)), "GetExitCodeProcess")
                print(f"AppContainer access test exit code: {child_code.value}")
                if child_code.value:
                    raise RuntimeError("An access test failed or Python could not start")
            finally:
                terminate_process(process.process, 1)
                close(process.thread)
                close(process.process)

        launch(code, 30000)
        if secret.read_text(encoding="utf-8") != "test data":
            raise RuntimeError("Protected file was changed")
        smoke = """
import pandas as pd
from pathlib import Path
from app.script_sdk import ScriptContext
root = Path(__import__('sys').executable).parent / 'examples'
frame = pd.DataFrame({'time': range(100), 'open': [2.0]*100, 'high': [3.0]*100,
                      'low': [1.0]*100, 'close': [2.0]*100, 'volume': [1.0]*100})
ctx = ScriptContext(frame, 'TEST', 'synthetic', '1h',
                    {'fast': 20, 'slow': 50, 'trend': 0}, offline=True)
indicator = {}
exec(compile((root / 'ema.py').read_bytes(), 'ema.py', 'exec'), indicator)
indicator['calculate'](ctx)
assert len(ctx.export()['plots']) == 2
strategy = {}
exec(compile((root / 'buy_and_hold.py').read_bytes(), 'buy_and_hold.py', 'exec'), strategy)
signals = strategy['generate_signals'](ctx)
assert len(signals['long_entry']) == 100
assert int(signals['long_entry'].sum()) == 1
"""
        launch(smoke, 30000)
        print("Indicator and strategy SDK execution succeeded inside AppContainer")
        launch("while True: pass", 1500, expect_timeout=True)
        print("Infinite loop terminated after timeout")
    finally:
        if previous_sentinel is None:
            os.environ.pop(sentinel_name, None)
        else:
            os.environ[sentinel_name] = previous_sentinel
        if listener is not None:
            listener.close()
        if job:
            close(job)
        if initialized:
            delete_attrs(attrs)
        if sid_text:
            local_free(ctypes.cast(sid_text, ctypes.c_void_p))
        if sid:
            local_free(sid)
        if created:
            hr = delete_profile(profile)
            if hr != 0:
                print(f"Profile cleanup failed: 0x{hr & 0xffffffff:08x}", file=sys.stderr)
        if root.parent == Path(tempfile.gettempdir()).resolve() and root.name.startswith("artemis-appcontainer-"):
            shutil.rmtree(root)


if __name__ == "__main__":
    main()
