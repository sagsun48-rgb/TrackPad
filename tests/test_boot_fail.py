import json, inspect, sys, os
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0,"/home/claude/TrackPad3")
import main as tp, webview
from webview.util import load_js_files
from playwright.sync_api import sync_playwright
api=tp.Api(tp.App()); win=webview.create_window("t","about:blank",js_api=api); win.js_api_endpoint=None
js, fin = load_js_files(win, "edgechromium")
funcs=[{"func":n,"params":list(inspect.signature(getattr(api,n)).parameters)} for n in dir(api) if not n.startswith("_") and callable(getattr(api,n))]
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={"width":1280,"height":800})
    pg.add_init_script("window.chrome=window.chrome||{};window.chrome.webview={postMessage:m=>{}};")  # Python never answers
    pg.goto("file:///home/claude/TrackPad3/ui.html"); pg.wait_for_timeout(300)
    pg.screenshot(path="/tmp/wv2/boot_loading.png")
    pg.evaluate(js); pg.evaluate(fin % {"functions": json.dumps(funcs)})
    pg.wait_for_timeout(13500)
    print("fail shown:", pg.evaluate('document.getElementById("boot").classList.contains("fail")'))
    print("details:", pg.inner_text("#boot-err"))
    pg.screenshot(path="/tmp/wv2/boot_fail.png"); b.close()
