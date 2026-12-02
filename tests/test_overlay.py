import os, sys, time, json, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/home/claude/TrackPad3")
import overlay as ov
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import Qt, QPoint, QPointF, QEvent

app = QApplication([])
hub = ov.Hub(app, standalone=True)
sent, media = [], []
hub.send = lambda o: sent.append(o)
ov.press_media = lambda a: media.append(a)
w = hub.overlay

def ev(kind, local, button=Qt.MouseButton.LeftButton, buttons=Qt.MouseButton.LeftButton):
    local = QPointF(local)
    glob = QPointF(w.pos()) + local
    return QMouseEvent(kind, local, glob, button, buttons, Qt.KeyboardModifier.NoModifier)

def click(name):
    print("click", w.view, w.isVisible(), w.expand, list(w.button_layout()))
    w.repaint()
    c, r = w.button_layout()[name]
    w.mouseMoveEvent(ev(QEvent.Type.MouseMove, c, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton))
    w.mousePressEvent(ev(QEvent.Type.MouseButtonPress, c))
    w.mouseReleaseEvent(ev(QEvent.Type.MouseButtonRelease, c, buttons=Qt.MouseButton.NoButton))

track = {"id": "a", "title": "Song", "artist": "Artist", "playing": True, "pos": 10, "dur": 100, "t": time.time(), "cover": ""}
for view in ("bar", "card", "dot"):
    hub.handle({"cmd": "config", "cfg": {"view": view, "lang": "ru"}})
    hub.handle({"cmd": "track", "track": track})
    hub.handle({"cmd": "overlay", "visible": True})
    assert w.isVisible(), view
    if view == "dot":
        w.repaint(); assert w.hit(w.body_rect().center()) is None, "collapsed dot has no buttons"
        w.enterEvent(None) if False else w.set_expand(1.0)
        for _ in range(60): w.on_tick()
        assert abs(w.expand - 1) < 1e-6 and w.width() == int(220 + 2 * w.M + 0.999), (w.expand, w.width())
    for name in ("prev", "play", "next"):
        click(name)
    print(view, "size", w.width(), w.height(), "media", media[-3:])
    assert media[-3:] == ["prev", "play", "next"], media
    # play was clicked once -> optimistic pause
    assert hub.overlay.track["playing"] is False
    hub.handle({"cmd": "track", "track": {**track, "t": time.time()}})
    # drag from an empty spot
    body = w.body_rect()
    start = QPointF(body.left() + (body.height() / 2 if view == "dot" else (60 if view == "bar" else 30)), body.top() + (body.height() / 2 if view != "card" else 30))
    if view == "dot" and w.flip:
        start = QPointF(body.right() - body.height() / 2, body.center().y())
    if view == "card":
        start = QPointF(body.center().x(), body.top() + 8)
    old = w.pos()
    w.mousePressEvent(ev(QEvent.Type.MouseButtonPress, start))
    w.mouseMoveEvent(ev(QEvent.Type.MouseMove, start + QPointF(40, 25), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    w.mouseReleaseEvent(ev(QEvent.Type.MouseButtonRelease, start + QPointF(40, 25), buttons=Qt.MouseButton.NoButton))
    pos_ev = [e for e in sent if e.get("ev") == "pos"][-1]
    ex = old.x() + 40 + ((w.width() - w.full_size(expand=0.0)[0]) if view == "dot" and w.flip else 0)
    assert pos_ev["view"] == view and (pos_ev["x"], pos_ev["y"]) == (ex, old.y() + 25), (pos_ev, old)
    print(view, "drag ok", pos_ev)
    hub.handle({"cmd": "overlay", "visible": None})
    assert not w.isVisible()
assert [e for e in sent if e.get("ev") == "overlay"][-1] == {"ev": "overlay", "visible": False}
# styles via menu actions
m = hub.make_menu(overlay=True)
acts = [a for a in m.actions() if a.text() == "Glass Card"]
acts[0].trigger(); assert sent[-1] == {"ev": "set", "changes": {"view": "card"}} and w.view == "card"
tm = hub.make_menu()
print("tray menu:", [a.text() for a in tm.actions() if a.text()])
assert ov.parse_combo("Ctrl+Alt+F6") == (3, 0x75) and ov.parse_combo("F10") == (0, 0x79) and ov.parse_combo("Shift+Num5") == (4, 0x65)
# idle: no title -> eq logo and idle text
hub.handle({"cmd": "track", "track": {"title": "", "artist": "", "playing": False, "cover": ""}})
assert w.labels() == ("Ничего не играет", "TrackPad")
print("unit OK")

# IPC: real subprocess
p = subprocess.Popen([sys.executable, "/home/claude/TrackPad3/overlay.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
def rd():
    return json.loads(p.stdout.readline())
assert rd() == {"ev": "ready"}
def wr(o):
    p.stdin.write((json.dumps(o, ensure_ascii=False) + "\n").encode()); p.stdin.flush()
wr({"cmd": "config", "cfg": {"view": "dot", "lang": "uk", "keys": {"prev": "F6"}}})
wr({"cmd": "track", "track": {"title": "Пісня ✨ 日本", "artist": "Гурт", "playing": True, "pos": 1, "dur": 10, "t": time.time(), "cover": "/tmp/prev/cover.png"}})
wr({"cmd": "overlay", "visible": True})
print("ipc:", rd())
wr({"cmd": "overlay", "visible": None})
print("ipc:", rd())
wr({"cmd": "quit"})
p.wait(timeout=10)
print("helper exit", p.returncode, p.stderr.read().decode()[-300:])

# flip: dot near the right edge opens to the left and keeps its right edge
hub.cfg = {**ov.DEFAULT_CFG, "view": "dot"}; w.set_config(hub.cfg); w.set_visible(True)
area = w.screen().availableGeometry()
w.move(area.right() - w.width() - 5, 300); right = w.x() + w.width()
w.set_expand(1.0)
for _ in range(60): w.on_tick()
assert w.flip and w.x() + w.width() == right and w.width() == 256, (w.flip, w.x(), w.width(), right)
lay = w.button_layout(); circle_x = w.body_rect().right() - w.body_rect().height() / 2
assert lay["next"][0].x() < circle_x - 30 and lay["prev"][0].x() > w.body_rect().left(), lay
w.expand_to = 0.0
for _ in range(60): w.on_tick()
assert w.width() == 100 and w.x() + w.width() == right
print("flip OK")
