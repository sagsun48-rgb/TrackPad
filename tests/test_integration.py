import os, sys, threading, time, json, subprocess, shutil, traceback
shutil.rmtree("/tmp/tpdata", ignore_errors=True)
os.environ.update(TRACKPAD_DATA="/tmp/tpdata", TRACKPAD_FAKE_MEDIA="1", TRACKPAD_FAKE_COVERS="/tmp/covers",
                  QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu", QT_QPA_PLATFORM="xcb")
sys.path.insert(0, "/home/claude/TrackPad3")
import main as tp
holder = {}
results = []
class TApp(tp.App):
    def __init__(self):
        super().__init__(); holder["app"] = self
tp.App = TApp
def shot(name):
    subprocess.run(["import", "-window", "root", f"/tmp/it/{name}.png"], check=False)
def check(name, cond):
    results.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name, flush=True)
def driver():
    try:
        while "app" not in holder or holder["app"].window is None: time.sleep(0.1)
        app = holder["app"]; w = app.window
        w.events.loaded.wait(60); time.sleep(3)
        js = w.evaluate_js
        check("registration shown", js('!document.getElementById("reg").hidden'))
        js('document.getElementById("name").value="Tester"; document.getElementById("start").click()'); time.sleep(2.5)
        check("name saved", app.cfg["name"] == "Tester")
        check("helper alive", app.helper_alive())
        check("track from fake media", app.track["title"] == "Neon Skyline")
        check("cover saved", app.cover_file(app.track["id"]) is not None)
        check("page shows track", "Neon Skyline" in js('document.getElementById("t").textContent'))
        time.sleep(1.5)
        check("cover painted in footer", js('document.getElementById("cv").classList.contains("has")'))
        shot("1_home")
        js('document.getElementById("ov").click()'); time.sleep(2.5)
        check("overlay visible (helper event)", app.overlay_visible)
        check("overlay button says hide", "Скрыть" in js('document.getElementById("ov").textContent'))
        shot("2_overlay")
        js('document.getElementById("b-next").click()'); time.sleep(1.5)
        check("next track", app.track["title"] == "Глубина")
        check("recent has 2", len(app.recent) == 2)
        js('document.getElementById("pp").click()'); time.sleep(1.2)
        check("paused", app.track["playing"] is False)
        # hotkeys page + capture
        js('[...document.querySelectorAll("#nav button")][2].click()'); time.sleep(0.6)
        js('[...document.querySelectorAll("button.k")][3].click()'); time.sleep(0.6)
        check("hotkeys paused while capturing", app.paused_keys is True)
        js('window.dispatchEvent(new KeyboardEvent("keydown",{key:"F11",code:"F11",bubbles:true}))'); time.sleep(1.2)
        check("hotkey saved", app.cfg["keys"]["hide"] == "F11")
        check("hotkeys resumed", app.paused_keys is False)
        # overlay style via settings
        app.save({"view": "dot"}); time.sleep(1)
        shot("3_dot")
        # helper crash -> restart
        old = app.helper.pid; app.helper.kill(); time.sleep(4.5)
        check("helper restarted", app.helper_alive() and app.helper.pid != old)
        check("overlay shown again after restart", app.overlay_visible)
        # close with tray on -> hidden, still running
        js('document.getElementById("w-close").click()'); time.sleep(1.5)
        check("still running after close (tray)", not app.quitting)
        app.show_main(); time.sleep(1.5)
        stats = json.load(open("/tmp/tpdata/stats.json"))
        check("stats total 2", stats["total"] == 2)
        cfgf = json.load(open("/tmp/tpdata/config.json"))
        check("config persisted", cfgf["name"] == "Tester" and cfgf["view"] == "dot" and cfgf["overlay_visible"] is True)
        app.quit()
    except Exception:
        traceback.print_exc()
        holder["app"].quit()
os.makedirs("/tmp/it", exist_ok=True)
threading.Thread(target=driver, daemon=True).start()
t0 = time.time()
tp.main()
print("main returned after", round(time.time() - t0, 1), "s; helper alive:", holder["app"].helper_alive())
print("RESULT", sum(ok for _, ok in results), "/", len(results))
