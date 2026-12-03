"""TrackPad: music switcher for Windows (main window, now-playing info, settings).

The overlay, tray icon and global hotkeys live in overlay.py, a separate process,
so a crash there never closes this window.
"""
import asyncio
import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # running as a PyInstaller TrackPad.exe
BASE = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)
IS_WIN = sys.platform == "win32"
DATA = Path(os.environ.get("TRACKPAD_DATA") or Path(os.environ.get("APPDATA") or Path.home()) / "TrackPad")
CONFIG, STATS, RECENT, COVERS = DATA / "config.json", DATA / "stats.json", DATA / "recent.json", DATA / "covers"
LOG, HELPER_LOG = DATA / "log.txt", DATA / "overlay.log"
VERSION = "3.1"
VIEWS = ("bar", "card", "dot")
KEY_ACTIONS = ("prev", "play", "next", "hide", "show")
DEFAULTS = {
    "name": "", "avatar": "", "color": "#b4ff5a", "lang": "ru", "accent": "#b4ff5a",
    "glass": 20, "alpha": 6, "radius": 20, "size": 100, "theme": "glass",
    "view": "bar", "on_top": True, "autostart": False, "tray": True, "hello": True,
    "keys": {"prev": "F6", "play": "F7", "next": "F8", "hide": "F9", "show": "F10"},
    "overlay_pos": {}, "overlay_visible": False,
}
EMPTY_TRACK = {"id": "", "title": "", "artist": "", "playing": False, "pos": 0.0, "dur": 0.0}
_log_lock = threading.Lock()


def log(*parts):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(p) for p in parts)
    with _log_lock:
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            if LOG.exists() and LOG.stat().st_size > 500_000:
                os.replace(LOG, LOG.with_name("log.old.txt"))
            with LOG.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    if sys.stderr:
        try:
            print(line, file=sys.stderr, flush=True)
        except Exception:
            pass


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = Path(path).with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as error:
        log("write", path, error)


def same_kind(value, default):
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(value, bool) and isinstance(default, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float))
    return isinstance(value, type(default))


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    saved = read_json(CONFIG, {})
    if not isinstance(saved, dict):
        saved = {}
    for key, value in saved.items():
        if key in DEFAULTS and key != "keys" and same_kind(value, DEFAULTS[key]):
            cfg[key] = value
    keys = saved.get("keys") if isinstance(saved.get("keys"), dict) else {}
    cfg["keys"] = {a: str(keys.get(a, DEFAULTS["keys"][a])) for a in KEY_ACTIONS}
    if cfg["view"] not in VIEWS:
        cfg["view"] = "bar"
    if cfg["lang"] not in ("ru", "en", "de", "uk"):
        cfg["lang"] = "ru"
    if not isinstance(cfg["overlay_pos"], dict):
        cfg["overlay_pos"] = {}
    return cfg


def track_id(title, artist):
    return hashlib.sha1(f"{title}\n{artist}".encode("utf-8", "replace")).hexdigest()[:16]


def image_kind(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    if data[:3] == b"GIF":
        return "gif", "image/gif"
    if data[:2] == b"BM":
        return "bmp", "image/bmp"
    return None, None


def tail(path, size=600):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", "replace").strip().splitlines()[-1][-300:]
    except (OSError, IndexError):
        return ""


# ---------------------------------------------------------------- Windows helpers
if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.keybd_event.argtypes = (ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t)
    _user32.keybd_event.restype = None
    _user32.SystemParametersInfoW.argtypes = (wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT)
    _user32.SystemParametersInfoW.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, wintypes.UINT)
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    _user32.MonitorFromWindow.restype = wintypes.HMONITOR
    _user32.MessageBoxW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
    _user32.MessageBoxW.restype = ctypes.c_int
    _user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.PeekMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                     wintypes.UINT)
    _user32.PeekMessageW.restype = wintypes.BOOL
    _kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel32.CreateEventW.restype = wintypes.HANDLE
    _kernel32.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel32.OpenEventW.restype = wintypes.HANDLE
    _kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
    _kernel32.SetEvent.restype = wintypes.BOOL
    _kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    _user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
    _user32.GetMonitorInfoW.restype = wintypes.BOOL


def press_media(action):
    vk = {"prev": 0xB1, "play": 0xB3, "next": 0xB0}.get(action)
    if IS_WIN and vk:
        _user32.keybd_event(vk, 0, 0x1, 0)
        _user32.keybd_event(vk, 0, 0x1 | 0x2, 0)


def work_area():
    """Logical size of the desktop without the taskbar (called before pywebview turns on DPI awareness)."""
    if IS_WIN:
        rect = wintypes.RECT()
        if _user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):
            return rect.right - rect.left, rect.bottom - rect.top
    return 1600, 1000


def message_box(text):
    if IS_WIN:
        try:
            _user32.MessageBoxW(None, text, "TrackPad", 0x10)
            return
        except Exception:
            pass
    print(text, file=sys.stderr)


def single_instance(on_show):
    """True if this is the first TrackPad; a second launch just brings the first one to the front."""
    if not IS_WIN:
        return True
    mutex = _kernel32.CreateMutexW(None, False, "Local\\TrackPad.Instance")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        event = _kernel32.OpenEventW(0x0002, False, "Local\\TrackPad.Show")
        if event:
            _kernel32.SetEvent(event)
        return False
    event = _kernel32.CreateEventW(None, False, False, "Local\\TrackPad.Show")

    def watch():
        while _kernel32.WaitForSingleObject(event, 0xFFFFFFFF) == 0:
            try:
                on_show()
            except Exception as error:
                log("show:", error)

    if event:
        threading.Thread(target=watch, daemon=True, name="instance").start()
    single_instance.handles = (mutex, event)
    return True


def set_autostart(enabled):
    if not IS_WIN:
        return
    import winreg
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")
    command = f'"{exe}" --tray' if FROZEN else f'"{exe}" "{BASE / "main.py"}" --tray'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "TrackPad", 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, "TrackPad")
                except FileNotFoundError:
                    pass
    except OSError as error:
        log("autostart:", error)


class FallbackHotkeys(threading.Thread):
    """Media hotkeys inside the main process, used only if the overlay process cannot start."""

    def __init__(self, keys, press):
        super().__init__(daemon=True, name="fallback-hotkeys")
        self.keys, self.press = keys, press

    def run(self):
        from keymap import parse_combo
        ids = {}
        for n, action in enumerate(("prev", "play", "next"), 1):
            mods, vk = parse_combo(self.keys.get(action))
            if vk and _user32.RegisterHotKey(None, n, mods | 0x4000, vk):
                ids[n] = action
        msg = wintypes.MSG()
        while True:
            while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0312 and int(msg.wParam) in ids:
                    self.press(ids[int(msg.wParam)])
            time.sleep(0.05)


# ---------------------------------------------------------------- now playing (Windows media session)
class Media(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True, name="media")
        self.app = app

    def run(self):
        if os.environ.get("TRACKPAD_FAKE_MEDIA"):
            return FakeMedia(self.app).run()
        if not IS_WIN:
            self.app.media_error = "Windows only"
            return
        try:
            import winrt.runtime
            try:
                winrt.runtime.init_apartment(winrt.runtime.MTA)
            except Exception:
                pass
            from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
            import winrt.windows.storage.streams as streams
        except Exception as error:
            self.app.media_error = f"{type(error).__name__}: {error}"
            log("media import:", self.app.media_error)
            return
        while not self.app.quitting:
            try:
                asyncio.run(self.loop(Manager, streams))
            except Exception:
                log("media loop:", traceback.format_exc())
                time.sleep(3)

    async def loop(self, Manager, streams):
        manager = await Manager.request_async()
        last_id, tries, stable, last_tick, last_error = None, 0, 0, time.time(), ""
        while not self.app.quitting:
            now = time.time()
            try:
                session = manager.get_current_session()
                if session is None:
                    self.app.set_track(None)
                else:
                    info = await session.try_get_media_properties_async()
                    title = (info.title or "").strip() if info else ""
                    artist = ((info.artist or info.album_artist or "").strip()) if info else ""
                    playing = int(session.get_playback_info().playback_status) == 4
                    line = session.get_timeline_properties()
                    dur = (line.end_time - line.start_time).total_seconds()
                    pos = (line.position - line.start_time).total_seconds()
                    if playing:
                        try:
                            updated = line.last_updated_time
                            if updated and updated.year > 2000:
                                if updated.tzinfo is None:
                                    updated = updated.replace(tzinfo=timezone.utc)
                                pos += max(0.0, (datetime.now(timezone.utc) - updated).total_seconds())
                        except Exception:
                            pass
                    if not 0 < dur < 86400:
                        dur = pos = 0.0
                    tid = track_id(title, artist) if title else ""
                    if tid != last_id:
                        last_id, tries, stable = tid, 0, 0
                    else:
                        stable += 1
                    # wait one beat after a track change: some players swap the picture a moment later
                    if tid and stable >= 1 and tries < 8 and not self.app.cover_file(tid) and info and info.thumbnail:
                        tries += 1
                        data = await self.read_thumbnail(info.thumbnail, streams)
                        if data:
                            self.app.save_cover(tid, data)
                    self.app.set_track({"id": tid, "title": title, "artist": artist, "playing": playing,
                                        "pos": max(0.0, min(pos, dur)), "dur": dur})
                    if playing and title:
                        self.app.add_seconds(min(now - last_tick, 5))
            except Exception as error:
                text = repr(error)
                if "closed" not in text.lower() and text != last_error:
                    log("media:", text)
                last_error = text
            last_tick = now
            await asyncio.sleep(0.5)

    @staticmethod
    async def read_thumbnail(ref, streams):
        stream = await ref.open_read_async()
        try:
            size = int(stream.size)
            if not 0 < size <= 10_000_000:
                return None
            buf = streams.Buffer(size)
            result = await stream.read_async(buf, size, streams.InputStreamOptions.READ_AHEAD)
            target = result if result is not None else buf
            try:
                return bytes(target) or None
            except TypeError:
                data = bytearray(int(target.length))
                streams.DataReader.from_buffer(target).read_bytes(data)
                return bytes(data) or None
        except Exception as error:
            log("thumbnail:", repr(error))
            return None
        finally:
            try:
                stream.close()
            except Exception:
                pass


class FakeMedia:
    """Pretend player used to test the app away from Windows (TRACKPAD_FAKE_MEDIA=1)."""
    SONGS = [("Neon Skyline", "Lumen Drive", 214), ("Глубина", "Северный ветер", 187), ("Paper Planes", "Avenue 9", 236),
             ("Midnight Static", "Kairo", 199), ("Ocean Eyes in Space", "Nova & The Tides", 251)]

    def __init__(self, app):
        self.app, self.index, self.playing, self.pos = app, 0, True, 42.0
        app.fake = self

    def control(self, action):
        if action == "play":
            self.playing = not self.playing
        else:
            self.index = (self.index + (1 if action == "next" else -1)) % len(self.SONGS)
            self.pos = 0.0

    def run(self):
        covers = sorted(Path(os.environ.get("TRACKPAD_FAKE_COVERS", "/nonexistent")).glob("*.png"))
        last = time.time()
        while not self.app.quitting:
            now = time.time()
            if self.playing:
                self.pos += now - last
                self.app.add_seconds(now - last)
            last = now
            title, artist, dur = self.SONGS[self.index]
            if self.pos >= dur:
                self.control("next")
            tid = track_id(title, artist)
            if covers and not self.app.cover_file(tid):
                self.app.save_cover(tid, covers[self.index % len(covers)].read_bytes())
            self.app.set_track({"id": tid, "title": title, "artist": artist, "playing": self.playing,
                                "pos": self.pos, "dur": float(dur)})
            time.sleep(0.25)


# ---------------------------------------------------------------- app core
class App:
    def __init__(self):
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self.cfg = load_config()
        self.stats = read_json(STATS, {})
        self.stats = {k: self.stats.get(k, v) for k, v in {"day": "", "today": 0, "total": 0, "seconds": 0}.items()}
        recent = read_json(RECENT, [])
        self.recent = [r for r in recent if isinstance(r, dict) and r.get("id")] if isinstance(recent, list) else []
        self.track = dict(EMPTY_TRACK, t=time.time())
        self.overlay_visible = False
        self.failed = []
        self.media_error = ""
        self.helper = None
        self.helper_error = ""
        self.helper_starts = []
        self.paused_keys = False
        self.window = None
        self.win_state = "normal"
        self.saved_rect = None
        self.quitting = False
        self.fake = None
        self.fallback = None
        self._sent = None
        self._covers_cache = {}

    # ---- state for the page
    def state(self, first=False, full=False):
        with self._lock:
            t = dict(self.track)
            if t["playing"] and t["dur"]:
                t["pos"] = min(t["dur"], t["pos"] + time.time() - t["t"])
            self.roll_day()
            cfg = dict(self.cfg)
            if not (first or full):
                cfg.pop("avatar", None)  # big picture: the page keeps its own copy
            data = {
                "cfg": cfg,
                "track": {k: t[k] for k in EMPTY_TRACK},
                "cover": bool(t["id"] and self.cover_file(t["id"])),
                "recent": [{"id": r["id"], "title": r.get("title", ""), "artist": r.get("artist", ""),
                            "dur": r.get("dur", 0), "cover": bool(self.cover_file(r["id"]))} for r in self.recent],
                "failed": list(self.failed),
                "stats": dict(self.stats),
                "overlay": self.overlay_visible,
                "helper": self.helper_alive(),
                "helper_error": self.helper_error,
                "media_error": self.media_error,
                "version": VERSION,
            }
        if first:
            data["greetings"] = read_json(BASE / "greetings.json", {})
        return data

    def roll_day(self):
        today = time.strftime("%Y-%m-%d")
        if self.stats["day"] != today:
            self.stats.update(day=today, today=0)

    def add_seconds(self, seconds):
        with self._lock:
            self.stats["seconds"] = round(self.stats["seconds"] + max(0.0, seconds), 1)
            if int(self.stats["seconds"]) % 15 == 0:
                write_json(STATS, self.stats)

    # ---- covers
    def cover_file(self, cid):
        if not cid:
            return None
        for ext in ("jpg", "png", "webp", "gif", "bmp"):
            path = COVERS / f"{cid}.{ext}"
            if path.exists():
                return path
        return None

    def save_cover(self, cid, data):
        ext, _mime = image_kind(data)
        if not ext:
            return
        try:
            COVERS.mkdir(parents=True, exist_ok=True)
            (COVERS / f"{cid}.{ext}").write_bytes(data)
        except OSError as error:
            log("cover:", error)
            return
        self._covers_cache.pop(cid, None)
        self.push_track(force=True)

    def cover_url(self, cid):
        if cid in self._covers_cache:
            return self._covers_cache[cid]
        path = self.cover_file(cid)
        if not path:
            return ""
        data = path.read_bytes()
        _ext, mime = image_kind(data)
        url = f"data:{mime};base64," + base64.b64encode(data).decode("ascii") if mime else ""
        if len(self._covers_cache) > 40:
            self._covers_cache.clear()
        self._covers_cache[cid] = url
        return url

    def prune_covers(self):
        keep = {r["id"] for r in self.recent} | {self.track["id"]}
        for path in COVERS.glob("*.*") if COVERS.exists() else []:
            if path.stem not in keep:
                try:
                    path.unlink()
                except OSError:
                    pass

    # ---- track updates from the media thread
    def set_track(self, info):
        info = dict(info or EMPTY_TRACK)
        with self._lock:
            old_id = self.track["id"]
            self.track = {**EMPTY_TRACK, **info, "t": time.time()}
            if info.get("id") and info["id"] != old_id and info.get("title"):
                self.recent = [r for r in self.recent if r.get("id") != info["id"]]
                self.recent.insert(0, {"id": info["id"], "title": info["title"], "artist": info.get("artist", ""),
                                       "dur": round(info.get("dur") or 0)})
                del self.recent[12:]
                write_json(RECENT, self.recent)
                self.roll_day()
                self.stats["today"] += 1
                self.stats["total"] += 1
                write_json(STATS, self.stats)
                self.prune_covers()
            elif info.get("id") and self.recent and self.recent[0].get("id") == info["id"] and info.get("dur"):
                self.recent[0]["dur"] = round(info["dur"])
        self.push_track()

    # ---- settings
    def save(self, changes):
        changes = changes if isinstance(changes, dict) else {}
        with self._lock:
            for key, value in changes.items():
                if key not in DEFAULTS or key in ("overlay_pos", "overlay_visible"):
                    continue
                if key == "keys":
                    if isinstance(value, dict):
                        self.cfg["keys"] = {a: str(value.get(a, self.cfg["keys"][a])) for a in KEY_ACTIONS}
                    continue
                if key == "view" and value not in VIEWS:
                    continue
                if same_kind(value, DEFAULTS[key]):
                    self.cfg[key] = value
            write_json(CONFIG, self.cfg)
        if "autostart" in changes:
            set_autostart(bool(self.cfg["autostart"]))
        self.push_config()
        return self.state(full=True)

    def reset(self):
        """'Log out': forget the profile, stats and history, keep the app settings."""
        with self._lock:
            for key in ("name", "avatar", "color"):
                self.cfg[key] = DEFAULTS[key]
            write_json(CONFIG, self.cfg)
            self.stats = {"day": time.strftime("%Y-%m-%d"), "today": 0, "total": 0, "seconds": 0}
            write_json(STATS, self.stats)
            self.recent = []
            write_json(RECENT, self.recent)
            self.prune_covers()
        return self.state(first=True)

    # ---- player buttons
    def control(self, action):
        if action not in ("prev", "play", "next"):
            return
        if self.fake:
            self.fake.control(action)
        else:
            press_media(action)

    # ---- overlay process
    def helper_alive(self):
        return self.helper is not None and self.helper.poll() is None

    def helper_cfg(self):
        keys = ("view", "accent", "theme", "radius", "alpha", "size", "on_top", "lang", "keys", "overlay_pos")
        return {k: self.cfg[k] for k in keys}

    def start_helper(self):
        with self._lock:
            if self.quitting or self.helper_alive():
                return
            now = time.time()
            self.helper_starts = [t for t in self.helper_starts if now - t < 120]
            if len(self.helper_starts) >= 4:
                return
            self.helper_starts.append(now)
            exe = Path(sys.executable)
            if IS_WIN and exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
                exe = exe.with_name("pythonw.exe")
            helper_cmd = [str(exe), "--overlay"] if FROZEN else [str(exe), str(BASE / "overlay.py")]
            try:
                DATA.mkdir(parents=True, exist_ok=True)
                with open(HELPER_LOG, "a", encoding="utf-8") as err:
                    self.helper = subprocess.Popen(
                        helper_cmd, cwd=str(BASE), stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=err, creationflags=0x08000000 if IS_WIN else 0)
            except Exception as error:
                self.helper = None
                self.helper_error = f"{type(error).__name__}: {error}"
                log("overlay start:", self.helper_error)
                return
            threading.Thread(target=self.read_helper, args=(self.helper,), daemon=True, name="helper").start()

    def read_helper(self, proc):
        try:
            for raw in proc.stdout:
                try:
                    msg = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                try:
                    self.on_helper(msg)
                except Exception:
                    log("helper event:", traceback.format_exc())
        except Exception as error:
            log("helper read:", error)
        code = proc.wait()
        if self.quitting:
            return
        with self._lock:
            self.overlay_visible = False
        self.helper_error = f"exit {code}: {tail(HELPER_LOG)}"
        log("overlay stopped:", self.helper_error)
        time.sleep(1.5)
        self.start_helper()
        time.sleep(0.5)
        if not self.helper_alive() and IS_WIN and self.fallback is None:
            self.fallback = FallbackHotkeys(self.cfg["keys"], self.control)
            self.fallback.start()

    def send_helper(self, obj):
        proc = self.helper
        if proc is None or proc.poll() is not None:
            return False
        data = (json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii")
        with self._send_lock:
            try:
                proc.stdin.write(data)
                proc.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def push_config(self):
        self.send_helper({"cmd": "config", "cfg": self.helper_cfg()})

    def push_track(self, force=False):
        with self._lock:
            t = dict(self.track)
            cover = self.cover_file(t["id"])
            key = (t["id"], t["title"], t["artist"], t["playing"], round(t["dur"]), str(cover))
            now = time.time()
            if not force and self._sent:
                old_key, old_pos, old_t = self._sent
                expected = old_pos + (now - old_t if t["playing"] else 0)
                if key == old_key and abs(expected - t["pos"]) < 1.5 and now - old_t < 15:
                    return
            self._sent = (key, t["pos"], now)
        self.send_helper({"cmd": "track", "track": {**t, "t": now, "cover": str(cover) if cover else ""}})

    def on_helper(self, msg):
        ev = msg.get("ev")
        if ev == "ready":
            self.helper_error = ""
            self.push_config()
            self.push_track(force=True)
            if self.paused_keys:
                self.send_helper({"cmd": "hotkeys", "paused": True})
            if self.cfg.get("overlay_visible"):
                self.send_helper({"cmd": "overlay", "visible": True})
        elif ev == "overlay":
            with self._lock:
                self.overlay_visible = bool(msg.get("visible"))
                self.cfg["overlay_visible"] = self.overlay_visible
                write_json(CONFIG, self.cfg)
        elif ev == "pos" and msg.get("view") in VIEWS:
            with self._lock:
                self.cfg["overlay_pos"][msg["view"]] = [int(msg.get("x", 0)), int(msg.get("y", 0))]
                write_json(CONFIG, self.cfg)
        elif ev == "set":
            changes = {k: v for k, v in (msg.get("changes") or {}).items() if k in ("view", "on_top")}
            if changes:
                self.save(changes)
        elif ev == "open":
            self.show_main()
        elif ev == "quit":
            self.quit()
        elif ev == "hotkeys":
            self.failed = [str(k) for k in msg.get("failed") or []]

    def set_overlay(self, visible=None):
        if not self.helper_alive():
            self.helper_starts = []
            self.start_helper()
            return False
        return self.send_helper({"cmd": "overlay", "visible": visible})

    def pause_hotkeys(self, paused):
        self.paused_keys = bool(paused)
        self.send_helper({"cmd": "hotkeys", "paused": self.paused_keys})

    # ---- main window
    def hwnd(self):
        try:
            return int(self.window.native.Handle.ToInt64())
        except Exception:
            return 0

    def window_action(self, action):
        w = self.window
        if w is None:
            return
        try:
            if action == "min":
                w.minimize()
            elif action == "max":
                self.toggle_max()
            elif action == "close":
                if self.cfg.get("tray") and self.helper_alive():
                    w.hide()
                else:
                    self.quit()
        except Exception as error:
            log("window", action, error)

    def toggle_max(self):
        hwnd = self.hwnd()
        if not (IS_WIN and hwnd):  # no window handle: let pywebview do it
            if self.win_state == "max":
                self.window.restore()
            else:
                self.window.maximize()
            return
        if self.saved_rect:
            x, y, w, h = self.saved_rect
            self.saved_rect = None
        else:
            rect = wintypes.RECT()
            _user32.GetWindowRect(hwnd, ctypes.byref(rect))
            self.saved_rect = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
            work = info.rcWork
            x, y, w, h = work.left, work.top, work.right - work.left, work.bottom - work.top
        _user32.SetWindowPos(hwnd, None, x, y, w, h, 0x4 | 0x10)  # SWP_NOZORDER | SWP_NOACTIVATE

    def show_main(self):
        w = self.window
        if w is None:
            return
        try:
            if self.win_state == "min":
                w.restore()
            w.show()
        except Exception as error:
            log("show main:", error)

    def on_closing(self):
        if self.quitting:
            return True
        if self.cfg.get("tray") and self.helper_alive():
            threading.Thread(target=self.window.hide, daemon=True).start()
            return False
        self.quitting = True
        self.send_helper({"cmd": "quit"})
        return True

    def quit(self):
        if self.quitting and self.window is None:
            return
        self.quitting = True
        self.send_helper({"cmd": "quit"})
        try:
            if self.window is not None:
                self.window.destroy()
        except Exception as error:
            log("destroy:", error)

    def shutdown(self):
        self.quitting = True
        write_json(STATS, self.stats)
        proc = self.helper
        if proc and proc.poll() is None:
            self.send_helper({"cmd": "quit"})
            try:
                proc.stdin.close()
                proc.wait(timeout=3)
            except Exception:
                proc.kill()


class Api:
    """Everything the page can call. State lives in self._app (underscore: hidden from the page)."""

    def __init__(self, app):
        self._app = app

    def get_state(self, first=False):
        return self._app.state(bool(first))

    def get_cover(self, cid):
        return self._app.cover_url(str(cid))

    def save(self, changes):
        return self._app.save(changes)

    def reset(self):
        return self._app.reset()

    def control(self, action):
        self._app.control(action)

    def overlay(self, visible=None):
        return self._app.set_overlay(visible)

    def window(self, action):
        self._app.window_action(action)

    def pause_hotkeys(self, paused):
        self._app.pause_hotkeys(paused)

    def log(self, message):
        log("ui:", str(message)[:500])


def main():
    app = App()
    if not single_instance(app.show_main):
        return
    log(f"TrackPad {VERSION} start, python {sys.version.split()[0]}")
    try:
        import webview
    except ImportError as error:
        message_box(f"Не хватает компонента: {error}\nЗапусти start.bat ещё раз.")
        return
    try:  # pywebview's own errors go to a file too (there is no console under pyw)
        import logging
        handler = logging.FileHandler(DATA / "webview.log", encoding="utf-8")
        handler.setLevel(logging.WARNING)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger("pywebview").addHandler(handler)
    except OSError:
        pass
    area_w, area_h = work_area()
    width, height = max(900, min(1280, area_w - 80)), max(600, min(800, area_h - 60))
    window = webview.create_window(
        "TrackPad", str(BASE / "ui.html"), js_api=Api(app), width=width, height=height,
        min_size=(min(900, width), min(600, height)), background_color="#0c0b14", frameless=True, easy_drag=False,
        hidden="--tray" in sys.argv)
    app.window = window
    window.events.closing += app.on_closing
    window.events.minimized += lambda: setattr(app, "win_state", "min")
    window.events.maximized += lambda: setattr(app, "win_state", "max")
    window.events.restored += lambda: setattr(app, "win_state", "normal")

    def background():
        Media(app).start()
        app.start_helper()

    try:
        webview.start(background, icon=str(BASE / "icon.ico"))
    finally:
        app.shutdown()
        log("TrackPad stop")


if __name__ == "__main__":
    if "--overlay" in sys.argv:  # TrackPad.exe starts itself as the overlay helper process
        import overlay
        overlay.run()
        sys.exit(0)
    try:
        main()
    except Exception:
        log("fatal:", traceback.format_exc())
        message_box("TrackPad не запустился. Подробности в файле:\n" + str(LOG))
        raise
