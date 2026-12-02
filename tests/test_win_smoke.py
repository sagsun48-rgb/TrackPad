"""Import main.py and overlay.py as if on Windows with fake DLLs: catches typos in the Windows-only code."""
import sys, types, ctypes, os, time
os.environ["TRACKPAD_DATA"] = "/tmp/tpdata3"
calls = []
class Fn:
    def __init__(self, name): self.name, self.argtypes, self.restype = name, None, None
    def __call__(self, *a):
        calls.append((self.name, a))
        if self.name == "WaitForSingleObject": time.sleep(3600)
        return {"GetCurrentThreadId": 7, "GetMessageW": 0, "PeekMessageW": 0, "CreateMutexW": 11, "CreateEventW": 12,
                "MonitorFromWindow": 13}.get(self.name, 1)
class DLL:
    def __init__(self, name, use_last_error=False): self._n = name
    def __getattr__(self, k):
        f = Fn(k); setattr(self, k, f); return f
ctypes.WinDLL = DLL
ctypes.get_last_error = lambda: 0
sys.modules["winreg"] = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1,
    OpenKey=lambda *a: __import__("contextlib").nullcontext(object()), SetValueEx=lambda *a: calls.append(("SetValueEx", a)), DeleteValue=lambda *a: None)
import asyncio, subprocess, hashlib, base64, json, datetime, traceback, threading, io, math
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import PySide6.QtCore, PySide6.QtGui, PySide6.QtWidgets
real_platform = sys.platform
sys.platform = "win32"
sys.path.insert(0, "/home/claude/TrackPad3")
import main as tp
sys.platform = real_platform
assert tp.IS_WIN
print("work_area", tp.work_area())
tp.press_media("next"); print("keybd", [c for c in calls if c[0] == "keybd_event"])
print("single_instance", tp.single_instance(lambda: None))
tp.set_autostart(True); print("autostart", [c for c in calls if c[0] == "SetValueEx"][-1][1][-1])
app = tp.App()
class Handle:
    def ToInt64(self): return 99
app.window = types.SimpleNamespace(native=types.SimpleNamespace(Handle=Handle()), maximize=lambda: None, restore=lambda: None)
app.toggle_max(); app.toggle_max(); print("setwindowpos", [c for c in calls if c[0] == "SetWindowPos"])
fh = tp.FallbackHotkeys({"prev": "Ctrl+F6", "play": "F7", "next": "F8"}, print)
# run one iteration of the fallback loop body manually
import threading
t = threading.Thread(target=fh.run, daemon=True); t.start(); time.sleep(0.2)
print("fallback register", [c[1][1:] for c in calls if c[0] == "RegisterHotKey"])
sys.platform = "win32"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import overlay as ov
sys.platform = real_platform
assert ov.IS_WIN
ov.press_media("play")
from PySide6.QtWidgets import QApplication
qa = QApplication([])
hk = ov.Hotkeys(lambda a: None, lambda f: calls.append(("failed", f)))
hk.configure({"prev": "Ctrl+Alt+F6", "play": "Bogus", "hide": ""}, False)
hk._register(); print("helper register", [c[1][1:] for c in calls if c[0] == "RegisterHotKey"][-2:], [c for c in calls if c[0] == "failed"])
w = ov.Overlay(types.SimpleNamespace(send=lambda o: None))
w.set_visible(True); w.keep_on_top(); print("topmost", [c for c in calls if c[0] == "SetWindowPos"][-1][1][1:])
print("WINDOWS SMOKE OK")
