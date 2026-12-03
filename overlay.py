"""TrackPad helper: overlay above games, tray icon and global hotkeys.

main.py starts this file as a separate process and talks to it with JSON lines
over stdin/stdout, so a problem here never takes the main window down.
"""
import io
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

from keymap import parse_combo

if "--preview" in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene, QMenu,
                               QSystemTrayIcon, QWidget)

BASE = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)
IS_WIN = sys.platform == "win32"

TR = {
    "ru": {"open": "Открыть TrackPad", "show": "Показать оверлей", "hide": "Скрыть оверлей",
           "prev": "Предыдущий трек", "play": "Пауза / плей", "next": "Следующий трек", "quit": "Выход",
           "idle": "Ничего не играет", "style": "Вид оверлея"},
    "en": {"open": "Open TrackPad", "show": "Show overlay", "hide": "Hide overlay",
           "prev": "Previous track", "play": "Play / pause", "next": "Next track", "quit": "Quit",
           "idle": "Nothing playing", "style": "Overlay style"},
    "de": {"open": "TrackPad öffnen", "show": "Overlay anzeigen", "hide": "Overlay ausblenden",
           "prev": "Vorheriger Titel", "play": "Play / Pause", "next": "Nächster Titel", "quit": "Beenden",
           "idle": "Nichts läuft", "style": "Overlay-Stil"},
    "uk": {"open": "Відкрити TrackPad", "show": "Показати оверлей", "hide": "Сховати оверлей",
           "prev": "Попередній трек", "play": "Пауза / плей", "next": "Наступний трек", "quit": "Вихід",
           "idle": "Нічого не грає", "style": "Вигляд оверлея"},
}
VIEWS = [("bar", "Mini Bar"), ("card", "Glass Card"), ("dot", "Neon Dot")]
DEFAULT_CFG = {"view": "bar", "accent": "#b4ff5a", "theme": "glass", "radius": 20, "alpha": 6, "size": 100,
               "on_top": True, "lang": "ru", "keys": {}, "overlay_pos": {}}
FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"]


def log(*parts):
    if sys.stderr:
        try:
            print(time.strftime("%H:%M:%S"), *parts, file=sys.stderr, flush=True)
        except Exception:
            pass


# ---------------------------------------------------------------- Windows bits
if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
    user32.GetMessageW.restype = ctypes.c_int
    user32.PeekMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                    wintypes.UINT)
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.PostThreadMessageW.restype = wintypes.BOOL
    user32.keybd_event.argtypes = (ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t)
    user32.keybd_event.restype = None
    user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT)
    user32.SetWindowPos.restype = wintypes.BOOL
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

MEDIA_VK = {"prev": 0xB1, "play": 0xB3, "next": 0xB0}


def press_media(action):
    vk = MEDIA_VK.get(action)
    if IS_WIN and vk:
        user32.keybd_event(vk, 0, 0x1, 0)
        user32.keybd_event(vk, 0, 0x1 | 0x2, 0)


class Hotkeys(threading.Thread):
    """RegisterHotKey on its own thread: only the chosen keys are caught, nothing else is read."""
    WM_HOTKEY, WM_RELOAD = 0x0312, 0x8001

    def __init__(self, on_action, on_failed):
        super().__init__(daemon=True, name="hotkeys")
        self._on_action, self._on_failed = on_action, on_failed
        self._lock = threading.Lock()
        self._keys, self._paused, self._tid, self._ids = {}, False, 0, {}

    def configure(self, keys, paused):
        with self._lock:
            self._keys, self._paused, tid = dict(keys or {}), bool(paused), self._tid
        if tid:
            user32.PostThreadMessageW(tid, self.WM_RELOAD, 0, 0)

    def run(self):
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates this thread's message queue
        with self._lock:
            self._tid = kernel32.GetCurrentThreadId()
        self._register()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY:
                action = self._ids.get(int(msg.wParam))
                if action:
                    self._on_action(action)
            elif msg.message == self.WM_RELOAD:
                self._register()

    def _register(self):
        for hotkey_id in list(self._ids):
            user32.UnregisterHotKey(None, hotkey_id)
        self._ids = {}
        with self._lock:
            keys, paused = dict(self._keys), self._paused
        failed = []
        if not paused:
            for hotkey_id, (action, combo) in enumerate(keys.items(), 1):
                mods, vk = parse_combo(combo)
                if vk and user32.RegisterHotKey(None, hotkey_id, mods | 0x4000, vk):
                    self._ids[hotkey_id] = action
                elif combo:
                    failed.append(combo)
        self._on_failed(failed)


# ---------------------------------------------------------------- drawing helpers
def font(px, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(FAMILIES)
    f.setPixelSize(max(1, round(px)))
    f.setWeight(weight)
    return f


def blur(img, radius):
    """Gaussian-like blur of a QImage through QGraphicsBlurEffect (falls back to a soft rescale)."""
    try:
        scene = QGraphicsScene()
        item = QGraphicsPixmapItem(QPixmap.fromImage(img))
        effect = QGraphicsBlurEffect()
        effect.setBlurRadius(radius)
        effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
        item.setGraphicsEffect(effect)
        scene.addItem(item)
        out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        area = QRectF(0, 0, img.width(), img.height())
        scene.render(painter, area, area)
        painter.end()
        return out
    except Exception as error:
        log("blur:", error)
        small = img.scaled(max(1, img.width() // 10), max(1, img.height() // 10),
                           Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return small.scaled(img.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)


def square(img, size):
    side = min(img.width(), img.height())
    crop = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
    return crop.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)


def gray(img):
    return img.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)


def icon_path(kind):
    """Media icons in a [-1, 1] box."""
    path = QPainterPath()
    if kind == "play":
        path.moveTo(-0.5, -0.78)
        path.lineTo(0.82, 0.0)
        path.lineTo(-0.5, 0.78)
        path.closeSubpath()
    elif kind == "pause":
        path.addRoundedRect(QRectF(-0.62, -0.72, 0.44, 1.44), 0.12, 0.12)
        path.addRoundedRect(QRectF(0.18, -0.72, 0.44, 1.44), 0.12, 0.12)
    else:  # next; prev is mirrored
        path.moveTo(-0.78, -0.72)
        path.lineTo(0.42, 0.0)
        path.lineTo(-0.78, 0.72)
        path.closeSubpath()
        path.addRoundedRect(QRectF(0.48, -0.72, 0.26, 1.44), 0.1, 0.1)
    return path


EQ_HEIGHTS = [100, 80, 60, 40, 20]


def draw_eq(painter, rect, c1, c2, phase=None):
    """The TrackPad logo: five bars that make a play sign; they dance while music plays."""
    k = min(rect.width() / 106, rect.height() / 104)
    ox = rect.center().x() - 53 * k
    cy = rect.center().y()
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0, c1)
    grad.setColorAt(1, c2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    for i, base in enumerate(EQ_HEIGHTS):
        h = base
        if phase is not None:
            h = max(16.0, base * (0.5 + 0.5 * abs(math.sin(phase * (2.1 + i * 0.53) + i * 1.7))))
        painter.drawRoundedRect(QRectF(ox + i * 22 * k, cy - h / 2 * k, 14 * k, h * k), 7 * k, 7 * k)


# ---------------------------------------------------------------- overlay window
class Overlay(QWidget):
    M = 18  # room around the panel for its shadow and glow

    def __init__(self, hub):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.hub = hub
        self.setWindowTitle("TrackPad Overlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setMouseTracking(True)
        self.cfg = dict(DEFAULT_CFG)
        self.track = {"id": "", "title": "", "artist": "", "playing": False, "pos": 0, "dur": 0, "t": time.time(),
                      "cover": ""}
        self.cover = self.cover_soft = None
        self.cover_path = None
        self.hover = self.pressed = None
        self.expand = self.expand_to = 0.0
        self.flip = False  # Neon Dot near the right screen edge opens to the left
        self.right_edge = 0
        self.drag_from = self.drag_start = None
        self.dragging = False
        self.shadows = {}
        self.t0 = time.monotonic()
        self.anim = QTimer(self)
        self.anim.timeout.connect(self.on_tick)
        self.collapse = QTimer(self)
        self.collapse.setSingleShot(True)
        self.collapse.timeout.connect(lambda: self.set_expand(0.0))
        self.top_timer = QTimer(self)
        self.top_timer.setInterval(1200)
        self.top_timer.timeout.connect(self.keep_on_top)
        self.resize_to_fit()

    # ---- config and state
    @property
    def s(self):
        return max(0.7, min(1.4, float(self.cfg.get("size", 100)) / 100))

    @property
    def view(self):
        return self.cfg.get("view") if self.cfg.get("view") in ("bar", "card", "dot") else "bar"

    def tr(self, key):
        return TR.get(self.cfg.get("lang"), TR["ru"])[key]

    def mono(self):
        return self.cfg.get("theme") == "mono"

    def accent(self):
        return QColor("#ffffff") if self.mono() else QColor(self.cfg.get("accent") or "#b4ff5a")

    def eq_colors(self):
        if self.mono():
            return QColor("#ffffff"), QColor("#bdbdc6")
        acc = self.accent()
        if acc.name().lower() == "#b4ff5a":
            return QColor("#dcff3c"), QColor("#00ebaa")
        return acc.lighter(125), acc

    def playing(self):
        return bool(self.track.get("title")) and bool(self.track.get("playing"))

    def set_config(self, cfg):
        old_view = self.view
        self.cfg = {**DEFAULT_CFG, **(cfg or {})}
        if self.view != old_view:
            self.expand = self.expand_to = 0.0
            self.flip = False
            self.hover = self.pressed = None
        self.resize_to_fit()
        if self.isVisible():
            self.place()
            self.keep_on_top()
        self.update_anim()
        self.update()

    def set_track(self, track):
        self.track = {**self.track, **(track or {})}
        path = self.track.get("cover") or ""
        if path != self.cover_path:
            self.cover_path = path
            self.cover = self.cover_soft = None
            if path and os.path.isfile(path):
                img = QImage(path)
                if not img.isNull():
                    self.cover = square(img, 320)
                    small = square(img, 72)
                    pad = QImage(small.width() + 40, small.height() + 40, QImage.Format.Format_ARGB32_Premultiplied)
                    pad.fill(Qt.GlobalColor.transparent)
                    p = QPainter(pad)
                    p.drawImage(QRectF(0, 0, pad.width(), pad.height()), small)  # stretched so edges stay filled
                    p.end()
                    self.cover_soft = blur(pad, 14).copy(20, 20, small.width(), small.height())
        self.update_anim()
        self.update()

    def cover_img(self, soft=False):
        img = self.cover_soft if soft else self.cover
        if img is None or not self.track.get("title"):
            return None
        return gray(img) if self.mono() else img

    def progress(self):
        dur = float(self.track.get("dur") or 0)
        if dur <= 0 or not self.track.get("title"):
            return None
        pos = float(self.track.get("pos") or 0)
        if self.track.get("playing"):
            pos += time.time() - float(self.track.get("t") or time.time())
        return max(0.0, min(1.0, pos / dur))

    # ---- geometry
    def body_size(self):
        s = self.s
        if self.view == "card":
            return 250 * s, 384 * s
        if self.view == "dot":
            d = 64 * s
            return d + (220 * s - d) * self.expand, d
        return 440 * s, 72 * s

    def body_rect(self):
        w, h = self.body_size()
        return QRectF(self.M, self.M, w, h)

    def full_size(self, expand=None):
        if expand is not None and self.view == "dot":
            keep, self.expand = self.expand, expand
            w, h = self.body_size()
            self.expand = keep
        else:
            w, h = self.body_size()
        return math.ceil(w + 2 * self.M), math.ceil(h + 2 * self.M)

    def resize_to_fit(self):
        w, h = self.full_size()
        self.setFixedSize(w, h)

    def button_layout(self):
        """Centres and radii of prev / play / next for the current view."""
        s, body = self.s, self.body_rect()
        if self.view == "card":
            art_bottom = body.top() + 18 * s + body.width() - 36 * s
            cy, cx = art_bottom + 110 * s, body.center().x()
            return {"prev": (QPointF(cx - 64 * s, cy), 21 * s), "play": (QPointF(cx, cy), 25 * s),
                    "next": (QPointF(cx + 64 * s, cy), 21 * s)}
        if self.view == "dot":
            if self.expand <= 0.05:
                return {}
            d, cy = body.height(), body.center().y()
            if self.flip:
                x0 = body.right() - d - 128 * s
            else:
                x0 = body.left() + d + 4 * s
            return {"prev": (QPointF(x0 + 14 * s, cy), 17 * s), "play": (QPointF(x0 + 60 * s, cy), 21 * s),
                    "next": (QPointF(x0 + 106 * s, cy), 17 * s)}
        nx, cy = body.right() - 32 * s, body.center().y()
        return {"prev": (QPointF(nx - 92 * s, cy), 18 * s), "play": (QPointF(nx - 46 * s, cy), 20 * s),
                "next": (QPointF(nx, cy), 18 * s)}

    def radius(self, body):
        s, r = self.s, float(self.cfg.get("radius", 20))
        if self.view == "dot":
            return body.height() / 2
        if self.view == "card":
            return min(body.width() / 2, (r + 10) * s)
        return min(body.height() / 2, (r + 6) * s)

    def default_pos(self):
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        w, h = self.full_size(expand=0.0)
        if area is None:
            return QPoint(40, 40)
        return QPoint(area.right() - w - 12, area.bottom() - h - 12)

    def place(self):
        saved = (self.cfg.get("overlay_pos") or {}).get(self.view)
        pos = QPoint(int(saved[0]), int(saved[1])) if isinstance(saved, (list, tuple)) and len(saved) == 2 else None
        w, h = self.full_size(expand=0.0)
        if pos is not None:
            centre = pos + QPoint(w // 2, h // 2)
            if not any(scr.availableGeometry().contains(centre) for scr in QGuiApplication.screens()):
                pos = None
        self.move(pos or self.default_pos())

    # ---- visibility
    def set_visible(self, visible):
        if visible:
            if not self.isVisible():
                self.place()
                self.show()
            self.keep_on_top()
            self.top_timer.start()
        else:
            self.hide()
            self.top_timer.stop()
        self.update_anim()

    def keep_on_top(self):
        if not (IS_WIN and self.isVisible()):
            return
        try:
            insert = -1 if self.cfg.get("on_top", True) else -2  # HWND_TOPMOST / HWND_NOTOPMOST
            # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
            user32.SetWindowPos(int(self.winId()), insert, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x200)
        except Exception as error:
            log("top:", error)

    # ---- animation
    def update_anim(self):
        moving = abs(self.expand - self.expand_to) > 0.002
        need = self.isVisible() and (moving or self.playing())
        if need:
            interval = 16 if moving else 50
            if not self.anim.isActive() or self.anim.interval() != interval:
                self.anim.start(interval)
        elif self.anim.isActive():
            self.anim.stop()

    def set_expand(self, target):
        if self.view != "dot":
            return
        if target == 0.0 and (self.dragging or self.underMouse()):
            return
        if target > 0 and self.expand <= 0.001:
            screen = self.screen()
            area = screen.availableGeometry() if screen else None
            self.flip = bool(area and self.x() + self.width() / 2 > area.center().x())
            self.right_edge = self.x() + self.width()
        self.expand_to = target
        self.update_anim()

    def on_tick(self):
        if abs(self.expand - self.expand_to) > 0.002:
            self.expand += (self.expand_to - self.expand) * 0.28
            if abs(self.expand - self.expand_to) < 0.01:
                self.expand = self.expand_to
            self.resize_to_fit()
            if self.flip:
                self.move(self.right_edge - self.width(), self.y())
        self.update_anim()
        self.update()

    # ---- painting
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        body = self.body_rect()
        rad = self.radius(body)
        path = QPainterPath()
        path.addRoundedRect(body, rad, rad)
        self.draw_shadow(p, body, rad, path)
        self.draw_glass(p, body, path)
        if self.view == "card":
            self.draw_card(p, body)
        elif self.view == "dot":
            self.draw_dot(p, body, path)
        else:
            self.draw_bar(p, body, path)
        p.end()

    def draw_shadow(self, p, body, rad, path):
        dpr = self.devicePixelRatioF()
        key = (round(body.width()), round(body.height()), round(rad), dpr)
        img = self.shadows.get(key)
        if img is None:
            w, h = body.width() + 2 * self.M, body.height() + 2 * self.M
            img = QImage(math.ceil(w * dpr), math.ceil(h * dpr), QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.scale(dpr, dpr)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(0, 0, 0, 150))
            inset = 3 * self.s
            q.drawRoundedRect(body.adjusted(inset, inset + 5 * self.s, -inset, -inset + 4 * self.s), rad, rad)
            q.end()
            img = blur(img, 11 * self.s * dpr)
            q = QPainter(img)  # cut the panel out so the game shows through the glass evenly
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.scale(dpr, dpr)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            q.fillPath(path, QColor(0, 0, 0))
            q.end()
            if len(self.shadows) > 60:
                self.shadows.clear()
            self.shadows[key] = img
        p.drawImage(QRectF(0, 0, body.width() + 2 * self.M, body.height() + 2 * self.M), img)

    def glass_opacity(self):
        alpha = float(self.cfg.get("alpha", 6))
        return max(0.6, min(0.98, 0.8 + (alpha - 6) / 19 * 0.18))

    def draw_glass(self, p, body, path):
        p.save()
        p.setClipPath(path)
        p.setOpacity(self.glass_opacity())
        soft = self.cover_img(soft=True)
        if soft is not None:
            side = max(body.width(), body.height())
            p.drawImage(QRectF(body.center().x() - side / 2, body.center().y() - side / 2, side, side), soft)
            p.fillPath(path, QColor(14, 12, 24, 135))
        else:
            grad = QLinearGradient(body.topLeft(), body.bottomRight())
            grad.setColorAt(0, QColor(70, 40, 128) if not self.mono() else QColor(60, 60, 66))
            grad.setColorAt(1, QColor(16, 86, 92) if not self.mono() else QColor(28, 28, 32))
            p.fillPath(path, grad)
            glow = QRadialGradient(QPointF(body.left() + body.width() * 0.15, body.top()), body.width() * 0.75)
            acc = QColor(self.accent())
            acc.setAlpha(60)
            glow.setColorAt(0, acc)
            glow.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillPath(path, glow)
            p.fillPath(path, QColor(12, 10, 22, 120))
        shine = QLinearGradient(body.topLeft(), QPointF(body.left(), body.top() + body.height() * 0.6))
        shine.setColorAt(0, QColor(255, 255, 255, 34))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(path, shine)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 64), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    def labels(self):
        if self.track.get("title"):
            return self.track["title"], self.track.get("artist") or ""
        return self.tr("idle"), "TrackPad"

    def draw_texts(self, p, rect, size1, size2, center=False, top=None):
        title, artist = self.labels()
        f1, f2 = font(size1, QFont.Weight.Bold), font(size2)
        m1, m2 = QFontMetricsF(f1), QFontMetricsF(f2)
        gap = 2 * self.s
        total = m1.height() + gap + m2.height()
        y = rect.center().y() - total / 2 if top is None else top
        align = (Qt.AlignmentFlag.AlignHCenter if center else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        p.setFont(f1)
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRectF(rect.left(), y, rect.width(), m1.height()), align,
                   m1.elidedText(title, Qt.TextElideMode.ElideRight, rect.width()))
        p.setFont(f2)
        p.setPen(QColor(190, 186, 210))
        p.drawText(QRectF(rect.left(), y + m1.height() + gap, rect.width(), m2.height()), align,
                   m2.elidedText(artist, Qt.TextElideMode.ElideRight, rect.width()))

    def draw_art(self, p, rect, rad, framed):
        path = QPainterPath()
        path.addRoundedRect(rect, rad, rad)
        img = self.cover_img()
        if img is not None:
            p.save()
            p.setClipPath(path)
            p.drawImage(rect, img)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 46), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            return
        if framed:
            p.fillPath(path, QColor(9, 8, 14, 215))
            inner = rect.adjusted(rect.width() * 0.25, rect.height() * 0.25, -rect.width() * 0.25,
                                  -rect.height() * 0.25)
        else:
            inner = rect.adjusted(rect.width() * 0.08, rect.height() * 0.08, -rect.width() * 0.08,
                                  -rect.height() * 0.08)
        c1, c2 = self.eq_colors()
        draw_eq(p, inner, c1, c2, self.phase() if self.playing() else None)

    def phase(self):
        return time.monotonic() - self.t0

    def draw_buttons(self, p, btns, alpha=1.0):
        for name, (centre, r) in btns.items():
            p.save()
            p.setOpacity(alpha)
            p.translate(centre)
            if self.pressed == name and self.hover == name:
                p.scale(0.9, 0.9)
            if name == "play":
                col = self.accent()
                if self.hover == "play":
                    col = col.lighter(112)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(0, 0), r, r)
                kind, k, col_icon = ("pause" if self.playing() else "play"), r * 0.42, QColor(20, 18, 30)
            else:
                if self.hover == name:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 34))
                    p.drawEllipse(QPointF(0, 0), r, r)
                kind, k, col_icon = "next", r * 0.44, QColor(255, 255, 255, 240)
                if name == "prev":
                    p.scale(-1, 1)
            p.scale(k, k)
            p.setPen(QPen(col_icon, 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(col_icon)
            p.drawPath(icon_path(kind))
            p.restore()

    def draw_bar(self, p, body, path):
        s, cy = self.s, body.center().y()
        art = QRectF(body.left() + 12 * s, body.top() + 12 * s, body.height() - 24 * s, body.height() - 24 * s)
        self.draw_art(p, art, 12 * s, framed=False)
        btns = self.button_layout()
        left = art.right() + 13 * s
        right = btns["prev"][0].x() - btns["prev"][1] - 8 * s
        self.draw_texts(p, QRectF(left, body.top(), right - left, body.height()), 14.5 * s, 12.5 * s)
        self.draw_buttons(p, btns)
        frac = self.progress()
        if frac is not None:
            p.save()
            p.setClipPath(path)
            line = QRectF(body.left(), body.bottom() - 3 * s, body.width(), 3 * s)
            p.fillRect(line, QColor(255, 255, 255, 26))
            p.fillRect(QRectF(line.left(), line.top(), line.width() * frac, line.height()), self.accent())
            p.restore()

    def draw_card(self, p, body):
        s = self.s
        pad = 18 * s
        art = QRectF(body.left() + pad, body.top() + pad, body.width() - 2 * pad, body.width() - 2 * pad)
        self.draw_art(p, art, 18 * s, framed=True)
        self.draw_texts(p, QRectF(art.left(), 0, art.width(), 0), 16 * s, 13 * s, center=True,
                        top=art.bottom() + 14 * s)
        bar = QRectF(art.left(), art.bottom() + 66 * s, art.width(), 5 * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 46))
        p.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)
        frac = self.progress()
        if frac:
            p.setBrush(self.accent())
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(bar.height(), bar.width() * frac), bar.height()),
                              bar.height() / 2, bar.height() / 2)
        self.draw_buttons(p, self.button_layout())

    def draw_dot(self, p, body, path):
        s, e = self.s, self.expand
        d = body.height()
        c = QPointF(body.right() - d / 2 if self.flip else body.left() + d / 2, body.center().y())
        acc = self.accent()
        ring = 1.0 - e
        if ring > 0.01:
            glow = QRadialGradient(c, d / 2 + 14 * s)
            g1, g2 = QColor(acc), QColor(acc)
            g1.setAlpha(int(110 * ring))
            g2.setAlpha(0)
            glow.setColorAt((d / 2 - 6 * s) / (d / 2 + 14 * s), g1)
            glow.setColorAt(1, g2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(c, d / 2 + 14 * s, d / 2 + 14 * s)
            ring_col = QColor(acc)
            ring_col.setAlphaF(ring)
            p.setPen(QPen(ring_col, 3 * s))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, d / 2 - 4.5 * s, d / 2 - 4.5 * s)
        c1, c2 = self.eq_colors()
        draw_eq(p, QRectF(c.x() - 15 * s, c.y() - 15 * s, 30 * s, 30 * s), c1, c2,
                self.phase() if self.playing() else None)
        btns = self.button_layout()
        if btns:
            p.save()
            p.setClipPath(path)
            self.draw_buttons(p, btns, alpha=max(0.0, min(1.0, (e - 0.25) / 0.75)))
            p.restore()

    # ---- mouse
    def hit(self, pos):
        if self.view == "dot" and self.expand < 0.7:
            return None
        for name, (centre, r) in self.button_layout().items():
            if math.hypot(pos.x() - centre.x(), pos.y() - centre.y()) <= r + 3 * self.s:
                return name
        return None

    def enterEvent(self, event):
        self.collapse.stop()
        self.set_expand(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.hover:
            self.hover = None
            self.update()
        if self.view == "dot" and not self.dragging:
            self.collapse.start(650)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.show_menu(event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        name = self.hit(event.position())
        if name:
            self.pressed = name
            self.update()
            return
        self.drag_start = event.globalPosition()
        self.drag_from = event.globalPosition() - QPointF(self.pos())
        self.dragging = False

    def mouseMoveEvent(self, event):
        if self.drag_from is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition() - self.drag_start
            if not self.dragging and abs(delta.x()) + abs(delta.y()) > 4:
                self.dragging = True
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            if self.dragging:
                self.move((event.globalPosition() - self.drag_from).toPoint())
            return
        name = self.hit(event.position())
        if name != self.hover:
            self.hover = name
            self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.pressed:
            name, self.pressed = self.pressed, None
            if self.hit(event.position()) == name:
                self.hub.media(name)
            self.update()
            return
        if self.dragging:
            x = self.x()
            if self.view == "dot" and self.flip:
                self.right_edge = self.x() + self.width()
                x = self.right_edge - self.full_size(expand=0.0)[0]
            self.cfg.setdefault("overlay_pos", {})[self.view] = [x, self.y()]
            self.hub.send({"ev": "pos", "view": self.view, "x": x, "y": self.y()})
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.drag_from = self.drag_start = None
        self.dragging = False

    def show_menu(self, where):
        menu = self.hub.make_menu(overlay=True)
        menu.exec(where)


MENU_CSS = """
QMenu { background: #1c1828; color: #f4f2ff; border: 1px solid rgba(255,255,255,46); border-radius: 12px;
        padding: 6px; font-size: 13px; }
QMenu::item { padding: 8px 22px 8px 14px; border-radius: 8px; }
QMenu::item:selected { background: rgba(255,255,255,30); }
QMenu::item:disabled { color: #8d89a3; }
QMenu::separator { height: 1px; background: rgba(255,255,255,32); margin: 5px 10px; }
QMenu::indicator { width: 14px; height: 14px; }
"""


# ---------------------------------------------------------------- controller
class Hub(QObject):
    inbox = Signal(dict)
    hotkey = Signal(str)
    hotkeys_failed = Signal(list)

    def __init__(self, app, standalone=False):
        super().__init__()
        self.app = app
        self.out_lock = threading.Lock()
        self.cfg = dict(DEFAULT_CFG)
        self.paused = False
        self.overlay = Overlay(self)
        self.tray = None
        self.hotkeys = None
        self.inbox.connect(self.handle)
        self.hotkey.connect(self.on_hotkey)
        self.hotkeys_failed.connect(lambda failed: self.send({"ev": "hotkeys", "failed": failed}))
        if standalone:
            return
        if IS_WIN:
            self.hotkeys = Hotkeys(self.hotkey.emit, self.hotkeys_failed.emit)
            self.hotkeys.start()
        self.make_tray()
        if sys.stdin is not None:
            threading.Thread(target=self.read_stdin, daemon=True, name="stdin").start()
        self.send({"ev": "ready"})

    # ---- talking to main.py
    def read_stdin(self):
        try:
            for line in io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace"):
                line = line.strip()
                if line:
                    try:
                        self.inbox.emit(json.loads(line))
                    except ValueError:
                        log("bad message:", line[:200])
        except Exception as error:
            log("stdin:", error)
        self.inbox.emit({"cmd": "quit"})

    def send(self, obj):
        if sys.stdout is None:
            return
        data = (json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii")
        with self.out_lock:
            try:
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
            except Exception:
                pass

    def handle(self, msg):
        try:
            cmd = msg.get("cmd")
            if cmd == "config":
                self.cfg = {**DEFAULT_CFG, **(msg.get("cfg") or {})}
                self.overlay.set_config(self.cfg)
                self.update_tray()
                if self.hotkeys:
                    self.hotkeys.configure(self.cfg.get("keys"), self.paused)
            elif cmd == "track":
                self.overlay.set_track(msg.get("track"))
                self.update_tray()
            elif cmd == "overlay":
                visible = msg.get("visible")
                self.set_overlay(not self.overlay.isVisible() if visible is None else bool(visible))
            elif cmd == "hotkeys":
                self.paused = bool(msg.get("paused"))
                if self.hotkeys:
                    self.hotkeys.configure(self.cfg.get("keys"), self.paused)
            elif cmd == "quit":
                if self.tray:
                    self.tray.hide()
                self.app.quit()
        except Exception as error:
            log("handle:", repr(error))

    # ---- actions
    def media(self, action):
        press_media(action)
        if action == "play" and self.overlay.track.get("title"):
            t = self.overlay.track
            if t.get("playing") and t.get("dur"):
                t["pos"] = float(t.get("pos") or 0) + time.time() - float(t.get("t") or time.time())
            t["playing"], t["t"] = not t.get("playing"), time.time()
            self.overlay.update_anim()
            self.overlay.update()

    def on_hotkey(self, action):
        if action in MEDIA_VK:
            self.media(action)
        elif action in ("show", "hide"):
            self.set_overlay(action == "show")

    def set_overlay(self, visible):
        self.overlay.set_visible(visible)
        self.update_tray()
        self.send({"ev": "overlay", "visible": bool(visible)})

    def set_view(self, view):
        self.send({"ev": "set", "changes": {"view": view}})
        self.cfg["view"] = view
        self.overlay.set_config(self.cfg)

    def open_main(self):
        self.send({"ev": "open"})

    def quit_all(self):
        self.send({"ev": "quit"})
        QTimer.singleShot(3000, self.app.quit)

    # ---- tray and menus
    def tr(self, key):
        return TR.get(self.cfg.get("lang"), TR["ru"])[key]

    def make_menu(self, overlay=False):
        menu = QMenu()
        menu.setStyleSheet(MENU_CSS)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if overlay:
            head = menu.addAction(self.tr("style"))
            head.setEnabled(False)
            for key, name in VIEWS:
                act = menu.addAction(name)
                act.setCheckable(True)
                act.setChecked(self.overlay.view == key)
                act.triggered.connect(lambda _checked=False, k=key: self.set_view(k))
            menu.addSeparator()
            menu.addAction(self.tr("hide")).triggered.connect(lambda: self.set_overlay(False))
            menu.addAction(self.tr("open")).triggered.connect(self.open_main)
            return menu
        self.tray_actions = {"open": menu.addAction(""), "toggle": menu.addAction("")}
        self.tray_actions["open"].triggered.connect(self.open_main)
        self.tray_actions["toggle"].triggered.connect(lambda: self.set_overlay(not self.overlay.isVisible()))
        menu.addSeparator()
        for action in ("prev", "play", "next"):
            self.tray_actions[action] = menu.addAction("")
            self.tray_actions[action].triggered.connect(lambda _checked=False, a=action: self.media(a))
        menu.addSeparator()
        self.tray_actions["quit"] = menu.addAction("")
        self.tray_actions["quit"].triggered.connect(self.quit_all)
        self.label_tray()
        return menu

    def label_tray(self):
        for key, act in getattr(self, "tray_actions", {}).items():
            if key == "toggle":
                act.setText(self.tr("hide") if self.overlay.isVisible() else self.tr("show"))
            else:
                act.setText(self.tr(key))

    def make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(BASE / "icon.ico"))
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.activated.connect(self.on_tray)
        self.tray_menu = self.make_menu()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.setToolTip("TrackPad")
        self.tray.show()

    def update_tray(self):
        if not self.tray:
            return
        self.label_tray()  # the menu is built once; only its labels change (it may be open right now)
        t = self.overlay.track
        tip = f"TrackPad\n{t.get('title')} — {t.get('artist')}" if t.get("title") else "TrackPad"
        self.tray.setToolTip(tip[:120])

    def on_tray(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_main()


# ---------------------------------------------------------------- preview (used for testing the look)
def preview(out_dir, cover=None, background=None):
    app = QApplication(sys.argv[:1])
    hub = Hub(app, standalone=True)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bg = QImage(str(background)) if background else QImage()
    track = {"id": "x", "title": "Blinding Lights — Extended Mix", "artist": "The Weeknd", "playing": True,
             "pos": 72, "dur": 200, "t": time.time(), "cover": str(cover or "")}
    shots = [("bar", {}, 0, None), ("bar", {"cover": ""}, 0, None), ("bar", {}, 0, "play"),
             ("card", {}, 0, None), ("card", {"cover": ""}, 0, None),
             ("dot", {}, 0, None), ("dot", {}, 1, "next"), ("dot", {"playing": False}, 0.5, None),
             ("bar", {"title": "", "playing": False}, 0, None)]
    for n, (view, change, expand, hover) in enumerate(shots):
        hub.cfg = {**DEFAULT_CFG, "view": view}
        hub.overlay.set_config(hub.cfg)
        hub.overlay.set_track({**track, **change, "t": time.time()})
        hub.overlay.expand = hub.overlay.expand_to = expand
        hub.overlay.resize_to_fit()
        hub.overlay.hover = hover
        hub.overlay.repaint()
        shot = hub.overlay.grab().toImage()
        shot.setDevicePixelRatio(1.0)
        canvas = QImage(shot.size(), QImage.Format.Format_ARGB32_Premultiplied)
        if bg.isNull():
            canvas.fill(QColor(90, 120, 150))
        else:
            canvas = bg.scaled(shot.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation).copy(0, 0, shot.width(), shot.height())
            canvas = canvas.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, shot)
        painter.end()
        canvas.save(str(out / f"{n}_{view}.png"))
        shot.save(str(out / f"{n}_{view}_alpha.png"))
    print("saved", len(shots))


def main():
    if "--preview" in sys.argv:
        args = sys.argv[sys.argv.index("--preview") + 1:]
        preview(*args)
        return
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("TrackPad")
    hub = Hub(app)
    code = app.exec()
    hub.overlay.hide()
    if hub.tray:
        hub.tray.hide()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream and stream.flush()
        except Exception:
            pass
    os._exit(code)  # the stdin reader thread may still be blocked; skip interpreter teardown


def run():
    try:
        main()
    except Exception:
        import traceback
        log(traceback.format_exc())
        raise


if __name__ == "__main__":
    run()
