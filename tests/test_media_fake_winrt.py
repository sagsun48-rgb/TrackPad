import sys, types, asyncio, datetime, threading, time, os, shutil, enum
shutil.rmtree("/tmp/tpdata2", ignore_errors=True)
os.environ["TRACKPAD_DATA"] = "/tmp/tpdata2"
sys.path.insert(0, "/home/claude/TrackPad3")
PNG = open("/tmp/covers/c2.png", "rb").read()

async def ret(v): return v
class Status(enum.IntEnum):
    PLAYING = 4; PAUSED = 5
class Buffer(bytearray):
    def __init__(self, cap): super().__init__(); self.cap = cap
    @property
    def length(self): return len(self)
class Stream:
    size = len(PNG)
    async def read_async(self, buf, count, opts):
        assert opts == "READ_AHEAD"; buf.extend(PNG[:count]); return buf
    def close(self): self.closed = True
class Thumb:
    def open_read_async(self): return ret(Stream())
class Info:
    def __init__(self, title): self.title, self.artist, self.album_artist, self.thumbnail = title, "", "Album Guy", Thumb()
class Session:
    title = "Song A"
    def try_get_media_properties_async(self): return ret(Info(self.title))
    def get_playback_info(self): return types.SimpleNamespace(playback_status=Status.PLAYING)
    def get_timeline_properties(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        return types.SimpleNamespace(start_time=datetime.timedelta(0), end_time=datetime.timedelta(seconds=200),
                                     position=datetime.timedelta(seconds=50), last_updated_time=now - datetime.timedelta(seconds=10))
SESSION = Session()
class Manager:
    @classmethod
    def request_async(cls): return ret(types.SimpleNamespace(get_current_session=lambda: SESSION))
mods = {}
for name in ["winrt", "winrt.runtime", "winrt.windows", "winrt.windows.media", "winrt.windows.media.control", "winrt.windows.storage", "winrt.windows.storage.streams"]:
    mods[name] = types.ModuleType(name); sys.modules[name] = mods[name]
mods["winrt"].runtime = mods["winrt.runtime"]; mods["winrt"].windows = mods["winrt.windows"]
mods["winrt.windows"].media = mods["winrt.windows.media"]; mods["winrt.windows"].storage = mods["winrt.windows.storage"]
mods["winrt.windows.media"].control = mods["winrt.windows.media.control"]; mods["winrt.windows.storage"].streams = mods["winrt.windows.storage.streams"]
mods["winrt.runtime"].MTA = 1; mods["winrt.runtime"].init_apartment = lambda a: None
mods["winrt.windows.media.control"].GlobalSystemMediaTransportControlsSessionManager = Manager
mods["winrt.windows.storage.streams"].Buffer = Buffer
mods["winrt.windows.storage.streams"].InputStreamOptions = types.SimpleNamespace(READ_AHEAD="READ_AHEAD")
import main as tp
tp.IS_WIN = True
app = tp.App()
m = tp.Media(app); m.start()
time.sleep(2.2)
t = app.track
print("track", t["title"], t["artist"], round(t["pos"]), t["dur"], t["playing"])
assert t["title"] == "Song A" and t["artist"] == "Album Guy" and 59 <= t["pos"] <= 63 and t["dur"] == 200
cf = app.cover_file(t["id"]); print("cover", cf)
assert cf and cf.read_bytes() == PNG
SESSION.title = "Song B"; time.sleep(1.6)
print("recent", [r["title"] for r in app.recent], "stats", app.stats)
assert [r["title"] for r in app.recent] == ["Song B", "Song A"] and app.stats["total"] == 2
assert app.cover_file(app.track["id"]) is not None
st = app.state(); assert "avatar" not in st["cfg"] and st["cover"] and st["recent"][0]["cover"]
assert app.cover_url(app.track["id"]).startswith("data:image/png;base64,")
app.quitting = True; time.sleep(0.8)
print("fake winrt OK")
