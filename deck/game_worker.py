"""On-demand CT frame telemetry. Parent pipe EOF ends the SDK session."""

import ctypes as c
import json
import os
from pathlib import Path
import sys
import threading
import time

import psutil

from .frames import Frames
from .window_api import foreground, identity

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ["ProgramFiles"]) / "NVIDIA Corporation/FrameViewSDK/SDK/Public_Release"
EXCLUDED = {
    "dwm", "explorer", "shellexperiencehost", "startmenuexperiencehost",
    "searchhost", "systemsettings", "taskmgr", "applicationframehost",
    "windowsterminal", "conhost", "powershell", "pwsh", "cmd",
    "chrome", "firefox", "msedge", "msedgewebview2", "brave", "opera",
    "code", "codex", "chatgpt", "discord", "steam", "steamwebhelper",
    "epicgameslauncher", "epicwebhelper", "battle.net", "eadesktop",
    "nvidia overlay", "gamebar", "gamebarftserver", "xboxpcapp",
}


def app_name(pid):
    try:
        name = Path(psutil.Process(pid).name()).stem if pid else ""
    except psutil.Error:
        return ""
    return "" if name.lower() in EXCLUDED else name


def physical_cores():
    # SYSTEM_LOGICAL_PROCESSOR_INFORMATION on x64, one processor group.
    class Info(c.Structure):
        _fields_ = [("mask", c.c_size_t), ("relationship", c.c_uint32),
                    ("payload", c.c_uint64 * 2)]

    length = c.c_ulong()
    query = c.windll.kernel32.GetLogicalProcessorInformation
    query(None, c.byref(length))
    info = (Info * (length.value // c.sizeof(Info)))()
    if not query(info, c.byref(length)):
        return []
    return [[i for i in range(64) if entry.mask & (1 << i)]
            for entry in info if entry.relationship == 0]


def core_load(groups):
    load = psutil.cpu_percent(percpu=True)
    return [round(sum(load[i] for i in group) / len(group))
            for group in groups if group and max(group) < len(load)]


def monitor(stop, emit):
    frequency = c.c_longlong()
    c.windll.kernel32.QueryPerformanceFrequency(c.byref(frequency))
    frames = Frames(frequency.value)
    buf = c.create_string_buffer(65536)
    groups = physical_cores()
    psutil.cpu_percent(percpu=True)
    with os.add_dll_directory(str(SDK)):
        sdk = c.CDLL(str(ROOT / "vendor/ct-frameview/ct-frameview.dll"))
        sdk.closeFrames.restype = None
        try:
            target = sdk.refreshRate()
            if not 20 <= target <= 1000:
                target = 120
            result = sdk.openFrames()
            if result:
                raise OSError(f"FrameView session error {result}")
            previous, app = None, ""
            due = time.perf_counter() + .5
            while not stop.is_set():
                now = time.perf_counter()
                pid = identity(foreground())[1]
                if pid != previous:
                    previous, app = pid, app_name(pid)
                    frames.focus(pid if app else None, now)
                    emit(dict(state="waiting", target=target))
                for _ in range(8):
                    size = sdk.readFrames(buf, len(buf))
                    if size < 0:
                        raise OSError("FrameView disconnected")
                    if not size:
                        break
                    frames.feed(buf[:size])
                if now >= due:
                    stats = frames.snapshot(time.perf_counter(), target)
                    emit(dict(state="live" if stats else "waiting", target=target,
                              app=app if stats else "", cores=core_load(groups), **stats))
                    due = now + .5
                stop.wait(.05)
        finally:
            sdk.closeFrames()


def main():
    stop = threading.Event()

    def parent():
        try:
            os.read(sys.stdin.fileno(), 1)
        finally:
            stop.set()

    threading.Thread(target=parent, daemon=True).start()
    try:
        monitor(stop, lambda data: print(json.dumps(data, separators=(",", ":")), flush=True))
    except BrokenPipeError:
        pass
    except OSError as error:
        print(f"Gaming: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
