"""Runs ui.html in Chromium with pywebview's real EdgeChromium bridge JS (window.chrome.webview.postMessage)
and the real Python App behind it, the way WebView2 on Windows does it."""
import os, sys, json, time, shutil, threading, queue, inspect
shutil.rmtree("/tmp/tpdata4", ignore_errors=True)
os.environ.update(TRACKPAD_DATA="/tmp/tpdata4", TRACKPAD_FAKE_MEDIA="1", TRACKPAD_FAKE_COVERS="/tmp/covers", QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "/home/claude/TrackPad3")
import main as tp
import webview
from webview.util import load_js_files
from playwright.sync_api import sync_playwright

app = tp.App()
api = tp.Api(app)
threading.Thread(target=tp.FakeMedia(app).run, daemon=True).start()
app.start_helper()
win = webview.create_window("t", "about:blank", js_api=api, frameless=True, easy_drag=False)
win.js_api_endpoint = None
js_code, finish = load_js_files(win, "edgechromium")
funcs = [{"func": n, "params": list(inspect.signature(getattr(api, n)).parameters)} for n in dir(api)
         if not n.startswith("_") and callable(getattr(api, n))]
inbox = queue.Queue()
errors = []
out = "/tmp/wv2"; os.makedirs(out, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.expose_binding("__host", lambda src, msg: inbox.put(msg))
    pg.add_init_script("window.chrome = window.chrome || {}; window.chrome.webview = {postMessage: m => window.__host(m)};")
    pg.goto(f"file://{sys.path[0]}/ui.html")
    pg.wait_for_timeout(300)
    pg.evaluate(js_code)                       # what pywebview injects on NavigationCompleted
    pg.evaluate(finish % {"functions": json.dumps(funcs)})
    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                fname, params, vid = inbox.get(timeout=0.05)
            except queue.Empty:
                pg.wait_for_timeout(20); continue
            try:
                res = getattr(api, fname)(*json.loads(params))
                ret = {"value": json.dumps(res)}
            except Exception as e:
                ret = {"isError": True, "value": json.dumps({"message": str(e), "name": type(e).__name__, "stack": ""})}
            pg.evaluate(f'window.pywebview._returnValuesCallbacks[{json.dumps(fname)}][{json.dumps(vid)}]({json.dumps(ret)})')
    pump(2.5)
    reg = pg.evaluate('!document.getElementById("reg").hidden'); app_shown = pg.evaluate('!document.getElementById("app").hidden')
    print("registration visible:", reg, "| app visible:", app_shown)
    pg.screenshot(path=f"{out}/1.png")
    if reg:
        pg.fill("#name", "Bridge"); pg.click("#start"); pump(2.5)
        print("name saved through bridge:", app.cfg["name"])
        print("track in footer:", pg.inner_text("#t"))
        pg.click("#b-next"); pump(1.5); print("next ->", app.track["title"])
        pg.click("#ov"); pump(2.5)
        print("overlay via bridge:", app.overlay_visible, "| button:", pg.inner_text("#ov"))
        pg.click("#nav >> text=Горячие клавиши"); pump(0.5); pg.click("button.k >> text=F9"); pump(0.5)
        print("hotkeys paused:", app.paused_keys); pg.keyboard.press("Control+F12"); pump(1)
        print("hide key:", app.cfg["keys"]["hide"], "| paused:", app.paused_keys)
        pg.screenshot(path=f"{out}/2.png")
        app.shutdown()
    print("page errors:", errors)
    b.close()
