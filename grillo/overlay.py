# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's overlay on the PC: a small glass card always in front.

It shows Grillo's sphere with its state, a line of notifications (clicking it reads it in
full) and the minimal controls: microphone (click to start and click to finish, or hold
down), Stop, Confirm and Cancel when needed, and a menu with "Write to Grillo",
"New conversation" and "Exit".

- It never takes the foreground: clicking it does not take from Grillo the window it is working on.
  Only to write to Grillo does it become active, and after sending the foreground goes back where it was.
- It does not appear in screen captures: Grillo does not read it with OCR and does not send it to the
  model (and it is not even seen when sharing the screen in Teams). If Grillo must click
  with the mouse a point covered by the overlay, the overlay steps away for a moment (step_aside).
- It draws the glass itself, without Windows acrylic (which with "transparency effects"
  off, as happens on company PCs, becomes a solid box): it photographs the area of the
  screen behind it (itself excluded), blurs it and puts over it a light or
  dark veil according to the Windows theme. The photo is redone 5 times a second, and it is redrawn
  only if it has changed.

It is dragged with the mouse and remembers where it was left (overlay.ini).
The same glass card (GlassCard) also makes the installation window.
To see it without Grillo:  .venv\\Scripts\\python tools\\demo_overlay.py
"""

import ctypes
import ctypes.wintypes as wt
import logging
import math
import queue
import sys
import threading
import time
from typing import Callable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QIcon,
                           QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from .config import ROOT
from .i18n import N_, _, ngettext
from .install_mode import data_dir
from .settings import read

log = logging.getLogger("grillo.overlay")

TITLE = "Grillo"  # like screen.OWN_TITLE: with this title Grillo knows the window is its own and does not work in it
WIDTH = 380       # width of the overlay card
RADIUS = 22
MARGIN = 16       # transparent space around the card, for the shadow
EDGE = 16         # distance from the screen edge in the initial position
ICON = ROOT / "grillo" / "risorse" / "grillo.ico"

# --- Windows ----------------------------------------------------------------------------
MAC = sys.platform == "darwin"
if sys.platform == "win32":
    # Own instances of the DLLs: the argtypes set here do not affect the calls of other modules.
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32")
    for _name, _args, _res in (
            ("SetWindowDisplayAffinity", [wt.HWND, wt.DWORD], wt.BOOL),
            ("GetWindowLongPtrW", [wt.HWND, ctypes.c_int], ctypes.c_ssize_t),
            ("SetWindowLongPtrW", [wt.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t),
            ("GetWindowRect", [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL),
            ("GetForegroundWindow", [], wt.HWND),
            ("SetForegroundWindow", [wt.HWND], wt.BOOL),
            ("IsWindow", [wt.HWND], wt.BOOL),
            ("GetDC", [wt.HWND], wt.HDC),
            ("ReleaseDC", [wt.HWND, wt.HDC], ctypes.c_int)):
        _f = getattr(_user32, _name)
        _f.argtypes, _f.restype = _args, _res
    for _name, _args, _res in (
            ("CreateCompatibleDC", [wt.HDC], wt.HDC),
            ("CreateCompatibleBitmap", [wt.HDC, ctypes.c_int, ctypes.c_int], wt.HBITMAP),
            ("SelectObject", [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ),
            ("BitBlt", [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int,
                        ctypes.c_int, wt.DWORD], wt.BOOL),
            ("GetDIBits", [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT], ctypes.c_int),
            ("DeleteObject", [wt.HGDIOBJ], wt.BOOL),
            ("DeleteDC", [wt.HDC], wt.BOOL)):
        _f = getattr(_gdi32, _name)
        _f.argtypes, _f.restype = _args, _res

_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004 and later
_SRCCOPY = 0x00CC0020


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD), ("bmiColors", wt.DWORD * 3)]


def _grab(x: int, y: int, w: int, h: int) -> Image.Image | None:
    """A piece of screen in real pixels (without the windows excluded from captures, like the overlay)."""
    screen = _user32.GetDC(None)
    if not screen:
        return None
    mem = _gdi32.CreateCompatibleDC(screen)
    bmp = _gdi32.CreateCompatibleBitmap(screen, w, h)
    old = _gdi32.SelectObject(mem, bmp)
    try:
        if not _gdi32.BitBlt(mem, 0, 0, w, h, screen, x, y, _SRCCOPY):
            return None  # for example with the PC locked
        info = _BitmapInfo(biSize=40, biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32)
        buf = ctypes.create_string_buffer(w * h * 4)
        if not _gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(info), 0):
            return None
        return Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        _gdi32.SelectObject(mem, old)
        _gdi32.DeleteObject(bmp)
        _gdi32.DeleteDC(mem)
        _user32.ReleaseDC(None, screen)


def _window_rect(hwnd: int) -> tuple[int, int, int, int]:
    if MAC:  # in points, as the mouse of the tools: the window that has this NSView
        from PySide6.QtWidgets import QApplication

        for w in QApplication.topLevelWidgets():
            if int(w.winId()) == hwnd:
                g = w.frameGeometry()
                return g.left(), g.top(), g.left() + g.width(), g.top() + g.height()
        return 0, 0, 0, 0
    r = wt.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


# --- appearance ------------------------------------------------------------------------

def _dark() -> bool:
    theme = read("appearance.theme")  # system | light | dark (GRILLO_OVERLAY_THEME for tests)
    if theme != "system":
        return theme == "dark"
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


class Theme:
    """Colors of the card, light or dark like Windows apps."""

    def __init__(self, dark: bool):
        self.dark = dark
        if dark:
            self.text, self.text2 = QColor(245, 245, 247), QColor(235, 235, 245, 165)
            self.tint, self.solid = QColor(30, 30, 33, 150), QColor(36, 36, 40, 240)
            self.sheen = QColor(255, 255, 255, 26)
            self.edge_top, self.edge_bottom = QColor(255, 255, 255, 85), QColor(255, 255, 255, 22)
            self.hairline, self.shadow = QColor(0, 0, 0, 120), 150
            self.button, self.button_hover, self.button_down = (QColor(255, 255, 255, 30), QColor(255, 255, 255, 52),
                                                                QColor(255, 255, 255, 16))
            self.field = QColor(0, 0, 0, 70)
        else:
            self.text, self.text2 = QColor(29, 29, 31), QColor(60, 60, 67, 175)
            self.tint, self.solid = QColor(255, 255, 255, 170), QColor(246, 246, 248, 245)
            self.sheen = QColor(255, 255, 255, 95)
            self.edge_top, self.edge_bottom = QColor(255, 255, 255, 240), QColor(255, 255, 255, 120)
            self.hairline, self.shadow = QColor(0, 0, 0, 34), 70
            self.button, self.button_hover, self.button_down = (QColor(255, 255, 255, 150), QColor(255, 255, 255, 220),
                                                                QColor(0, 0, 0, 20))
            self.field = QColor(255, 255, 255, 175)


def css(c: QColor) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.3f})"


def html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# state -> (sphere color, text next to "Grillo", to translate with _() when shown): Apple's
# system colors
STATES = {
    "avvio": ("#8E8E93", N_("Getting ready…")),
    "idle": ("#30D158", N_("Ready")),
    "listening": ("#0A84FF", N_("Listening…")),
    "thinking": ("#FFB340", N_("Thinking…")),
    "speaking": ("#30D158", N_("Answering")),
    "confirm": ("#FF9F0A", N_("I need your confirmation")),
    "error": ("#FF453A", N_("There is a problem")),
    "off": ("#8E8E93", N_("Panel disconnected")),
}


def _state_text(state: str) -> str:
    """The text of a state, in Grillo's language."""
    text = STATES.get(state, STATES["idle"])[1]
    return _(text)


BLUE, ORANGE, RED = QColor("#0A84FF"), QColor("#FF9F0A"), QColor("#FF453A")

# Icons from the system font (Segoe Fluent Icons on Windows 11, Segoe MDL2 Assets on Windows 10).
MIC, STOP, MORE, SEND, KEYBOARD, CLOSE, CHECK, NEW = "", "", "", "", "", "", \
    "", ""


# On macOS there are no Segoe icons: the same icons as Unicode symbols of the system font (the microphone,
# which Unicode has only as a color emoji, is drawn).
_MAC_SYMBOLS = {STOP: "\u25a0", MORE: "\u22ef", SEND: "\u2191", KEYBOARD: "\u270e", CLOSE: "\u2715",
                CHECK: "\u2713", NEW: "+"}


# The text of the buttons: the system font of macOS is wider than Segoe UI, and the menu row has to fit.
LABEL_PX = 12 if MAC else 13


def text_font(px: float, weight=QFont.Normal) -> QFont:
    if MAC:
        f = QFontDatabase.systemFont(QFontDatabase.GeneralFont)
        f.setPixelSize(round(px))
        f.setWeight(weight)
        return f
    families = set(QFontDatabase.families())
    f = QFont("Segoe UI Variable Text" if "Segoe UI Variable Text" in families else "Segoe UI")
    f.setPixelSize(round(px))
    f.setWeight(weight)
    return f


def draw_glyph(p: QPainter, rect: QRectF, glyph: str, px: float) -> None:
    """Draws one of the icons above, centered in rect."""
    if not MAC:
        p.setFont(_icon_font(px))
        p.drawText(rect, Qt.AlignCenter, glyph)
        return
    if glyph == MIC:  # a capsule on a stand
        s, c = px / 15, rect.center()
        pen = QPen(p.pen().color(), 1.6 * s)
        pen.setCapStyle(Qt.RoundCap)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - 3 * s, c.y() - 7 * s, 6 * s, 10 * s), 3 * s, 3 * s)
        p.drawArc(QRectF(c.x() - 5.5 * s, c.y() - 3 * s, 11 * s, 9 * s), 180 * 16, 180 * 16)
        p.drawLine(QPointF(c.x(), c.y() + 6 * s), QPointF(c.x(), c.y() + 8 * s))
        p.restore()
        return
    p.setFont(text_font(px, QFont.DemiBold))
    p.drawText(rect, Qt.AlignCenter, _MAC_SYMBOLS.get(glyph, glyph))


def _icon_font(px: float) -> QFont:
    f = QFont("Segoe Fluent Icons" if "Segoe Fluent Icons" in set(QFontDatabase.families()) else "Segoe MDL2 Assets")
    f.setPixelSize(round(px))
    return f


# --- the glass card ---------------------------------------------------------------------

class GlassCard(QWidget):
    """A borderless window made of a glass card with a shadow, which is dragged by the glass.

    overlay=True: always in front, out of the taskbar and never taking
    the foreground. overlay=False: a normal window (the installation).
    Subclasses put the controls inside and redefine restyle, dropped and clicked."""

    def __init__(self, card_width: int, overlay: bool):
        flags = Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        super().__init__(None, flags | (Qt.Tool | Qt.WindowStaysOnTopHint if overlay else Qt.Window))
        self.setAttribute(Qt.WA_TranslucentBackground)
        if overlay:
            self.setAttribute(Qt.WA_ShowWithoutActivating)
            if MAC:
                # A Tool window on macOS hides when its app stops being the active one: once Grillo has been
                # active (the Write field) the card disappeared as soon as the work app came back in front.
                self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))
        self._noactivate = overlay
        self.card_width = card_width
        self.setFixedWidth(card_width + 2 * MARGIN)
        self.theme = Theme(_dark())
        self._native = False
        self._can_frost = False
        self._glass: QImage | None = None
        self._glass_key: bytes | None = None
        self._shadow: QImage | None = None
        self._press: tuple[QPoint, QPoint] | None = None
        self.dragging = False
        self._frost_timer = QTimer(self, interval=200, timeout=self._refrost)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._retheme)

    # to be redefined
    def restyle(self) -> None:
        """Colors of the controls when the Windows theme changes."""

    def dropped(self) -> None:
        """End of a drag."""

    def clicked(self, pos: QPoint) -> None:
        """Click on the glass (not on a control), without dragging."""

    def set_noactivate(self, on: bool) -> None:
        if MAC:
            # A Tool window that does not accept focus is a non-activating panel for Qt on macOS: clicking it
            # leaves the work app in front. Changing the flag hides the window: it is shown again.
            if bool(self.windowFlags() & Qt.WindowDoesNotAcceptFocus) != on:
                self.setWindowFlag(Qt.WindowDoesNotAcceptFocus, on)
                self.show()
            return
        hwnd = int(self.winId())
        ex = _user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
        _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ex | _WS_EX_NOACTIVATE if on else ex & ~_WS_EX_NOACTIVATE)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._native:
            self._native = True
            if self._noactivate:
                self.set_noactivate(True)
            if MAC:
                # No frosted glass on macOS (it would need a capture without the card): the card's own color.
                self._exclude_from_captures_mac()
                return
            # Outside captures: Grillo does not read the card and the card can photograph what is behind it.
            self._can_frost = bool(_user32.SetWindowDisplayAffinity(int(self.winId()), _WDA_EXCLUDEFROMCAPTURE))
            if not self._can_frost:
                log.warning("Windows does not exclude the card from captures: no blurred glass")
        self._frost_timer.start()
        QTimer.singleShot(0, self._refrost)

    def _exclude_from_captures_mac(self) -> None:
        """Asks macOS to leave the card out of screen captures (NSWindowSharingNone), so OCR does not read it.
        Recent macOS versions may capture it anyway: then the tools see it as Grillo's (screen.is_own)."""
        try:
            import objc

            view = objc.objc_object(c_void_p=int(self.winId()))
            view.window().setSharingType_(0)
        except Exception:
            log.warning("macOS does not exclude the card from captures", exc_info=True)

    def hideEvent(self, e):
        self._frost_timer.stop()
        super().hideEvent(e)

    def resizeEvent(self, e):
        self._shadow = None
        self._glass_key = None
        if self.isVisible():
            QTimer.singleShot(0, self._refrost)
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = (e.globalPosition().toPoint(), self.pos())
            self.dragging = False

    def mouseMoveEvent(self, e):
        if not self._press:
            return
        delta = e.globalPosition().toPoint() - self._press[0]
        if self.dragging or delta.manhattanLength() > 4:
            self.dragging = True
            self.move(self._press[1] + delta)

    def mouseReleaseEvent(self, e):
        if not self._press:
            return
        self._press = None
        if self.dragging:
            self.dragging = False
            self._glass_key = None
            self._refrost()
            self.dropped()
        else:
            self.clicked(e.position().toPoint())

    def _retheme(self, *_):
        self.theme = Theme(_dark())
        self.restyle()
        self._shadow = None
        self._glass_key = None
        self._refrost()
        self.update()

    def _refrost(self) -> None:
        """Redoes the glass background: photo of the area behind the card, blurred and more saturated."""
        if not self._can_frost or not self.isVisible() or self.dragging:
            return
        left, top, right, bottom = _window_rect(int(self.winId()))
        dpr = (right - left) / max(1, self.width())
        m, pad = round(MARGIN * dpr), round(12 * dpr)
        w, h = right - left - 2 * m + 2 * pad, bottom - top - 2 * m + 2 * pad
        if w < 8 or h < 8:
            return
        img = _grab(left + m - pad, top + m - pad, w, h)
        if img is None:
            return
        small = img.resize((max(2, w // 4), max(2, h // 4)), Image.BILINEAR)
        key = small.tobytes()
        if key == self._glass_key:
            return  # nothing has changed behind
        self._glass_key = key
        small = ImageEnhance.Color(small.filter(ImageFilter.GaussianBlur(4))).enhance(1.6)
        big = small.resize((w, h), Image.BICUBIC).crop((pad, pad, w - pad, h - pad))
        self._glass = QImage(big.tobytes("raw", "RGB"), big.width, big.height, big.width * 3,
                             QImage.Format_RGB888).copy()
        self.update()

    def _make_shadow(self) -> QImage:
        dpr = self.devicePixelRatioF()
        w, h = round(self.width() * dpr), round(self.height() * dpr)
        mask = Image.new("L", (w, h), 0)
        m, r = MARGIN * dpr, RADIUS * dpr
        ImageDraw.Draw(mask).rounded_rectangle((m, m + 5 * dpr, w - m, h - m + 3 * dpr), r, fill=self.theme.shadow)
        mask = mask.filter(ImageFilter.GaussianBlur(9 * dpr))
        black = Image.new("L", (w, h), 0)
        img = Image.merge("RGBA", (black, black, black, mask))
        q = QImage(img.tobytes(), w, h, w * 4, QImage.Format_RGBA8888).copy()
        q.setDevicePixelRatio(dpr)
        return q

    def paintEvent(self, _):
        t = self.theme
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self._shadow is None:
            self._shadow = self._make_shadow()
        p.drawImage(QPointF(0, 0), self._shadow)
        card = QRectF(MARGIN, MARGIN, self.width() - 2 * MARGIN, self.height() - 2 * MARGIN)
        path = QPainterPath()
        path.addRoundedRect(card, RADIUS, RADIUS)
        p.save()
        p.setClipPath(path)
        if self._can_frost and self._glass is not None:
            p.drawImage(card, self._glass)
            p.fillRect(card, t.tint)
        else:
            p.fillRect(card, t.solid)
        sheen = QLinearGradient(0, card.top(), 0, card.top() + card.height() * 0.6)
        sheen.setColorAt(0, t.sheen)
        sheen.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillRect(card, sheen)
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(t.hairline, 1))
        p.drawRoundedRect(card.adjusted(-0.5, -0.5, 0.5, 0.5), RADIUS + 0.5, RADIUS + 0.5)
        edge = QLinearGradient(0, card.top(), 0, card.bottom())
        edge.setColorAt(0, t.edge_top)
        edge.setColorAt(1, t.edge_bottom)
        p.setPen(QPen(edge, 1))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), RADIUS - 0.5, RADIUS - 0.5)


# --- pieces of the card -----------------------------------------------------------------

class Orb(QWidget):
    """Grillo's sphere: it breathes when ready, pulses with the voice, spins when working."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFixedSize(44, 44)
        self.mode = "avvio"
        self.color = QColor(STATES["avvio"][0])
        self._target = QColor(self.color)
        self.level = 0.0
        self._shown = 0.0
        self._timer = QTimer(self, interval=33, timeout=self._tick)
        self._timer.start()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._target = QColor(STATES.get(mode, STATES["idle"])[0])
        self._timer.setInterval(33 if mode in ("listening", "speaking", "thinking", "avvio") else 80)

    def _tick(self) -> None:
        k = 0.2
        self.color = QColor.fromRgbF(*(a + (b - a) * k for a, b in zip(self.color.getRgbF()[:3],
                                                                         self._target.getRgbF()[:3])))
        self._shown += (self.level - self._shown) * 0.35
        self.level *= 0.9  # without new levels the sphere comes to rest
        if self.isVisible():
            self.update()

    def paintEvent(self, _):
        t = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = self.color
        cx, cy = self.width() / 2, self.height() / 2
        if self.mode in ("listening", "speaking"):
            scale = 1 + 0.2 * self._shown + 0.02 * math.sin(t * 5)
        elif self.mode in ("thinking", "avvio"):
            scale = 1 + 0.03 * math.sin(t * 4)
        elif self.mode == "idle":
            scale = 1 + 0.035 * math.sin(t * 1.6)
        else:
            scale = 1.0
        r = 13.5 * scale
        glow = QRadialGradient(cx, cy, r * 1.6)
        glow.setColorAt(0.5, QColor(c.red(), c.green(), c.blue(), 120))
        glow.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), r * 1.6, r * 1.6)
        body = QRadialGradient(cx - r * 0.35, cy - r * 0.45, r * 1.7)
        body.setColorAt(0, c.lighter(165))
        body.setColorAt(0.45, c)
        body.setColorAt(1, c.darker(160))
        p.setBrush(body)
        p.drawEllipse(QPointF(cx, cy), r, r)
        spec = QRadialGradient(cx - r * 0.25, cy - r * 0.5, r * 0.6)
        spec.setColorAt(0, QColor(255, 255, 255, 190))
        spec.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(spec)
        p.drawEllipse(QPointF(cx - r * 0.25, cy - r * 0.48), r * 0.62, r * 0.4)
        if self.mode in ("thinking", "avvio"):  # an arc of light that goes around
            ring = QConicalGradient(cx, cy, -t * 220 % 360)
            ring.setColorAt(0, QColor(c.red(), c.green(), c.blue(), 230))
            ring.setColorAt(0.35, QColor(c.red(), c.green(), c.blue(), 0))
            ring.setColorAt(1, QColor(c.red(), c.green(), c.blue(), 0))
            p.setPen(QPen(ring, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r + 4.5, r + 4.5)


class GlassButton(QAbstractButton):
    """Glass button: round with an icon, or pill-shaped with a text."""

    def __init__(self, card: GlassCard, glyph: str = "", text: str = "", tip: str = "",
                 accent: QColor | None = None, size: int = 34, focusable: bool = False):
        super().__init__(card)
        self._card = card
        self.glyph, self.label, self.accent = glyph, text, accent
        self.setToolTip(tip)
        if text:
            self.setAccessibleName(text)
            if tip:
                self.setAccessibleDescription(tip)
        self.setCursor(Qt.PointingHandCursor)
        # The overlay must never take the foreground: its buttons stay without focus (they are
        # used with Grillo's keys). Normal windows, like the installer, want them with Tab.
        self.setFocusPolicy(Qt.StrongFocus if focusable else Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover)
        if text:
            width = QFontMetrics(text_font(LABEL_PX, QFont.DemiBold)).horizontalAdvance(text) + (52 if glyph else 34)
            self.setFixedSize(width, size)
        else:
            self.setFixedSize(size, size)

    def setToolTip(self, tip: str) -> None:
        super().setToolTip(tip)
        if not getattr(self, "label", ""):  # an icon-only button takes its name from the tooltip
            self.setAccessibleName(tip)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.isEnabled():
            self.click()  # Enter activates the button with the focus, like Space
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e):
        self.update()
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self.update()
        super().focusOutEvent(e)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):
        t = self._card.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.35)
        hover, down = self.underMouse() and self.isEnabled(), self.isDown()
        if self.accent is not None:
            fill = self.accent.darker(118) if down else self.accent.lighter(108) if hover else QColor(self.accent)
            fg = QColor(255, 255, 255)
        else:
            fill = t.button_down if down else t.button_hover if hover else t.button
            fg = t.text
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.fillPath(path, fill)
        edge = QLinearGradient(0, 0, 0, rect.height())
        edge.setColorAt(0, QColor(255, 255, 255, 60 if t.dark else 200))
        edge.setColorAt(1, QColor(255, 255, 255, 10 if t.dark else 60))
        p.setPen(QPen(edge, 1))
        p.drawPath(path)
        if self.hasFocus():  # the focus ring: whoever uses the keyboard must see where it is
            ring = QColor(t.text)
            ring.setAlpha(230)
            p.setPen(QPen(ring, 2.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), rect.height() / 2, rect.height() / 2)
        p.setPen(fg)
        if self.label:
            x = 16
            if self.glyph:
                draw_glyph(p, QRectF(x, 0, 16, rect.height()), self.glyph, 13)
                x += 22
            p.setFont(text_font(LABEL_PX, QFont.DemiBold))
            p.drawText(QRectF(x, 0, rect.width() - x - 14, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, self.label)
        else:
            draw_glyph(p, rect, self.glyph, 15)


class Notes(QWidget):
    """The notification line: at most two lines, with dots if the text is longer."""

    def __init__(self, card: GlassCard):
        super().__init__(card)
        self._card = card
        self.text = ""
        self.setFont(text_font(12.5))
        self.setFixedHeight(QFontMetrics(self.font()).lineSpacing() * 2)

    def set_text(self, text: str) -> None:
        self.text = " ".join(text.split())
        self.setAccessibleName(self.text)  # painted by hand: VoiceOver and the other readers read the name
        self.setCursor(Qt.PointingHandCursor if self.truncated() else Qt.ArrowCursor)
        self.update()

    def _lines(self) -> list[str]:
        fm, width = QFontMetrics(self.font()), max(10, self.width())
        if fm.horizontalAdvance(self.text) <= width:
            return [self.text] if self.text else []
        words, first = self.text.split(" "), ""
        while words and fm.horizontalAdvance((first + " " + words[0]).strip()) <= width:
            first = (first + " " + words.pop(0)).strip()
        if not first:  # a single word longer than the line
            return [fm.elidedText(self.text, Qt.ElideRight, width)]
        return [first, fm.elidedText(" ".join(words), Qt.ElideRight, width)]

    def truncated(self) -> bool:
        return " ".join(self._lines()) != self.text

    def resizeEvent(self, e):
        self.setCursor(Qt.PointingHandCursor if self.truncated() else Qt.ArrowCursor)
        super().resizeEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setPen(self._card.theme.text2)
        line = QFontMetrics(self.font()).lineSpacing()
        for i, text in enumerate(self._lines()):
            p.drawText(QRectF(0, i * line, self.width(), line), Qt.AlignLeft | Qt.AlignVCenter, text)


# --- the overlay -------------------------------------------------------------------------

class Overlay(GlassCard):
    """Grillo's overlay. The public methods can be called from any thread."""

    _sig_state = Signal(str, str)
    _sig_text = Signal(str, str)
    _sig_level = Signal(float)
    _sig_notice = Signal(str)
    _sig_confirm = Signal(str, int)
    _sig_quit = Signal(int)
    _sig_aside = Signal()
    _sig_alone = Signal(str)

    def __init__(self, on_event: Callable[[dict], None] | None = None, hint: str = ""):
        super().__init__(WIDTH, overlay=True)
        self.setWindowTitle(TITLE)
        self.on_event = on_event  # receives the same events as the display: talk, cancel, confirm, typed...
        self.hint = hint or _("Click the microphone, or hold down the Grillo panel, and speak")
        self.phase = "avvio"
        self._gui_thread = threading.get_ident()
        self._events: queue.Queue[dict] = queue.Queue()
        threading.Thread(target=self._deliver, name="overlay", daemon=True).start()
        self._note_full = ""       # full text of the notification
        self._detail_kind = ""     # "" | "note" | "confirm"
        self._mic_toggled = False  # microphone turned on with a click: it turns off with the next click
        self._mic_pressed_at = 0.0
        self._prev_fg = None       # foreground window before writing to Grillo
        self._settings = QSettings(str(data_dir() / "overlay.ini"), QSettings.IniFormat)
        self._anchor = self._load_anchor()
        self._status = _state_text("avvio")
        self._countdown = QTimer(self, interval=1000, timeout=self._tick_countdown)
        self._confirm_left = 0

        self._build()
        self.restyle()
        self._sig_state.connect(self._on_state)
        self._sig_text.connect(self._on_text)
        self._sig_level.connect(self._on_level)
        self._sig_notice.connect(self._on_notice)
        self._sig_confirm.connect(self._on_confirm)
        self._sig_quit.connect(lambda code: QApplication.exit(code))
        self._sig_aside.connect(self._aside, Qt.BlockingQueuedConnection)
        self._sig_alone.connect(self.set_alone)
        self._on_state("avvio", "")
        self._on_notice(_("Getting ready: loading the voice and the transcription…"))

    # --- API (any thread) -----------------------------------------------------------------

    def state(self, s: str, msg: str = "", icon: str = "") -> None:
        self._sig_state.emit(s, msg)

    def text(self, role: str, msg: str) -> None:
        self._sig_text.emit(role, msg)

    def level(self, v: float) -> None:
        self._sig_level.emit(float(v))

    def notice(self, msg: str) -> None:
        self._sig_notice.emit(msg)

    def confirm(self, what: str, seconds: int = 30, n: int = 0) -> None:
        self._sig_confirm.emit(what, seconds)

    def quit(self, code: int = 0) -> None:
        self._sig_quit.emit(code)

    def alone(self, message: str) -> None:
        """Only a notice, without Grillo behind it (for example if Grillo cannot start)."""
        self._sig_alone.emit(message)

    def step_aside(self, x: int, y: int) -> None:
        """Grillo is about to click with the mouse at (x, y), in real pixels: if the overlay covers that
        point it hides for a couple of seconds, and the click reaches the app underneath."""
        if not self._native or not self.isVisible():
            return
        left, top, right, bottom = _window_rect(int(self.winId()))
        if left <= x < right and top <= y < bottom:
            if threading.get_ident() == self._gui_thread:
                self._aside()
            else:
                self._sig_aside.emit()  # wait for the overlay to be hidden

    # --- construction ---------------------------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(MARGIN + 12, MARGIN + 11, MARGIN + 12, MARGIN + 12)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        self._orb = Orb(self)
        head.addWidget(self._orb)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        self._title = QLabel(self)
        self._title.setFont(text_font(13.5))
        self._title.setTextFormat(Qt.RichText)
        self._note = Notes(self)
        texts.addWidget(self._title)
        texts.addWidget(self._note)
        head.addLayout(texts, 1)
        self._mic = GlassButton(self, MIC, tip=_("Click to talk and again to finish, or hold down"))
        self._mic.pressed.connect(self._mic_down)
        self._mic.released.connect(self._mic_up)
        self._stop = GlassButton(self, STOP, tip=_("Stop Grillo"))
        self._stop.clicked.connect(lambda: self._emit({"t": "cancel"}))
        self._more = GlassButton(self, MORE, tip=_("More"))
        self._more.clicked.connect(self._toggle_menu)
        self._close = GlassButton(self, CLOSE, tip=_("Close"))
        self._close.clicked.connect(lambda: self._emit({"t": "esci"}))
        self._close.hide()
        for b in (self._mic, self._stop, self._more, self._close):
            head.addWidget(b, 0, Qt.AlignVCenter)
        root.addLayout(head)

        # long text: the whole notification or the action to confirm
        self._detail = QLabel(self)
        self._detail.setWordWrap(True)
        self._detail.setFont(text_font(13))
        self._detail.setTextInteractionFlags(Qt.NoTextInteraction)
        self._detail_box = QScrollArea(self)
        self._detail_box.setWidget(self._detail)
        self._detail_box.setWidgetResizable(True)
        self._detail_box.setFrameShape(QScrollArea.NoFrame)
        self._detail_box.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._detail_box.setFocusPolicy(Qt.NoFocus)
        self._detail_box.viewport().setAutoFillBackground(False)
        self._detail_box.hide()
        root.addWidget(self._detail_box)

        self._confirm_row = QWidget(self)
        row = QHBoxLayout(self._confirm_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addStretch(1)
        no = GlassButton(self, CLOSE, _("Cancel"), size=32)
        no.clicked.connect(lambda: self._answer_confirm(False))
        yes = GlassButton(self, CHECK, _("Confirm"), accent=ORANGE, size=32)
        yes.clicked.connect(lambda: self._answer_confirm(True))
        row.addWidget(no)
        row.addWidget(yes)
        self._confirm_row.hide()
        root.addWidget(self._confirm_row)

        self._input_row = QWidget(self)
        row = QHBoxLayout(self._input_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._input = QLineEdit(self._input_row)
        self._input.setAccessibleName(_("Write to Grillo"))
        self._input.setPlaceholderText(_("Write to Grillo and press Enter"))
        self._input.setFont(text_font(13))
        self._input.setFixedHeight(32)
        self._input.returnPressed.connect(self._send_input)
        self._input.installEventFilter(self)
        send = GlassButton(self, SEND, tip=_("Send"), accent=BLUE, size=32)
        send.clicked.connect(self._send_input)
        row.addWidget(self._input, 1)
        row.addWidget(send)
        self._input_row.hide()
        root.addWidget(self._input_row)

        self._menu_row = QWidget(self)
        row = QHBoxLayout(self._menu_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for glyph, label, action in ((KEYBOARD, _("Write"), self._open_input),
                                     (NEW, _("New conversation"), self._new_conversation),
                                     (CLOSE, _("Exit"), lambda: self._emit({"t": "esci"}))):
            b = GlassButton(self, glyph, label, size=30)
            b.clicked.connect(action)
            row.addWidget(b)
        row.addStretch(1)
        self._menu_row.hide()
        root.addWidget(self._menu_row)

    def restyle(self) -> None:
        t = self.theme
        self._detail.setStyleSheet(f"color:{css(t.text)}; background:transparent;")
        self._detail_box.setStyleSheet(
            "QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}"
            "QScrollBar:vertical{background:transparent; width:6px; margin:0;}"
            f"QScrollBar::handle:vertical{{background:{css(t.text2)}; border-radius:3px; min-height:20px;}}"
            "QScrollBar::add-line, QScrollBar::sub-line{height:0;} QScrollBar::add-page, QScrollBar::sub-page{"
            "background:transparent;}")
        self._input.setStyleSheet(
            f"QLineEdit{{background:{css(t.field)}; color:{css(t.text)}; border:1px solid "
            f"{css(QColor(255, 255, 255, 40 if t.dark else 200))}; border-radius:16px; padding:0 12px;"
            f"selection-background-color:{css(BLUE)};}}")
        self._set_title()

    def _set_title(self) -> None:
        t = self.theme
        self._title.setText(f"<span style='color:{css(t.text)}; font-weight:600'>Grillo</span>"
                            f"<span style='color:{css(t.text2)}'>&nbsp;·&nbsp;{html(self._status)}</span>")

    # --- state -----------------------------------------------------------------------------

    def _on_state(self, s: str, msg: str) -> None:
        self.phase = s
        label = _state_text(s)
        if s == "thinking" and msg:
            label = msg.rstrip(".").rstrip("…") + "…" if msg.endswith(("...", "…")) else msg
        self._status = label
        self._set_title()
        self._orb.set_mode(s)
        if s in ("error", "idle") and msg:
            self._on_notice(msg)
        elif s == "idle" and not self._note_full:
            self._on_notice(self.hint)
        if s != "confirm" and self._confirm_row.isVisible():
            self._countdown.stop()
            self._confirm_row.hide()
            self._note.set_text(self._note_full)
            if self._detail_kind == "confirm":
                self._show_detail("")
        self._mic.setEnabled(s in ("idle", "listening", "speaking", "error", "off") and self.on_event is not None)
        if s != "listening":
            self._mic_toggled = False
        self._mic.accent = RED if s == "listening" else None
        self._mic.setToolTip(_("Click to finish") if s == "listening" else
                             _("Click to talk and again to finish, or hold down"))
        self._stop.setVisible(s in ("thinking", "speaking"))
        self._mic.update()
        self._relayout()

    def _on_text(self, role: str, msg: str) -> None:
        self._on_notice(f"«{msg}»" if role == "user" else msg)

    def _on_notice(self, msg: str) -> None:
        self._note_full = msg
        self._note.set_text(msg)
        if self._detail_kind == "note":
            self._show_detail(msg if self._note.truncated() else "", "note")

    def _on_level(self, v: float) -> None:
        self._orb.level = max(self._orb.level, min(1.0, v / 100))

    def _on_confirm(self, what: str, seconds: int) -> None:
        self._confirm_left = seconds
        self._tick_countdown(step=False)
        self._confirm_row.show()
        self._show_detail(what, "confirm")
        self._countdown.start()

    def _tick_countdown(self, step: bool = True) -> None:
        if step:
            self._confirm_left = max(0, self._confirm_left - 1)
        if self._confirm_left:
            self._note.set_text(ngettext(
                "Read and confirm. If you do not answer, I cancel in {n} second.",
                "Read and confirm. If you do not answer, I cancel in {n} seconds.",
                self._confirm_left).format(n=self._confirm_left))
        else:
            self._countdown.stop()

    def _answer_confirm(self, ok: bool) -> None:
        self._countdown.stop()
        self._emit({"t": "confirm", "v": ok, "src": "overlay"})

    def _show_detail(self, text: str, kind: str = "") -> None:
        self._detail_kind = kind if text else ""
        self._detail.setText(text)
        if text:
            h = self._detail.heightForWidth(WIDTH - 24 - 8)
            self._detail_box.setFixedHeight(min(220, max(20, h)))
        self._detail_box.setVisible(bool(text))
        self._relayout()

    def set_alone(self, message: str) -> None:
        """Only a notice, without Grillo behind it: the close button stays."""
        self.on_event = None
        for b in (self._mic, self._stop, self._more):
            b.hide()
        self._close.show()
        self._on_state("error", message)
        if self._note.truncated():  # a notice is read in full, without having to click it
            self._show_detail(message, "note")
            self._note.set_text(_("Read below what to do"))

    # --- controls ----------------------------------------------------------------------------

    def _emit(self, ev: dict) -> None:
        if ev.get("t") == "esci" and self.on_event is None:
            QApplication.exit(0)
            return
        self._events.put(ev)

    def _deliver(self) -> None:
        # Events go to Grillo from a single thread, in order: the interface never waits.
        while True:
            ev = self._events.get()
            try:
                if self.on_event:
                    self.on_event(ev)
            except Exception:
                log.exception("Overlay event not handled: %s", ev)

    def _mic_down(self) -> None:
        if self.phase == "listening" and self._mic_toggled:
            self._mic_toggled = False
            self._emit({"t": "talk", "s": "up"})
            return
        self._mic_pressed_at = time.monotonic()
        self._emit({"t": "talk", "s": "down"})

    def _mic_up(self) -> None:
        if not self._mic_pressed_at:
            return
        held = time.monotonic() - self._mic_pressed_at
        self._mic_pressed_at = 0.0
        if held < 0.4:  # click: it keeps listening until the next click
            self._mic_toggled = True
            if self.phase == "listening":
                self._note.set_text(_("Go ahead and speak, then click the microphone again"))
        else:           # held down: releasing it ends
            self._emit({"t": "talk", "s": "up"})

    def _toggle_menu(self) -> None:
        self._menu_row.setVisible(not self._menu_row.isVisible())
        self._relayout()

    def _new_conversation(self) -> None:
        self._menu_row.hide()
        self._emit({"t": "nuova"})
        self._relayout()

    def _open_input(self) -> None:
        self._menu_row.hide()
        self._input_row.show()
        self._relayout()
        if MAC:
            from . import desktop

            fg = desktop.foreground()
            self._prev_fg = fg or None
            self.set_noactivate(False)
            from AppKit import NSApplication

            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            self.activateWindow()
            self._input.setFocus()
            return
        hwnd = int(self.winId())
        fg = _user32.GetForegroundWindow()
        if fg and fg != hwnd:
            self._prev_fg = fg
        self.set_noactivate(False)
        self.activateWindow()
        _user32.SetForegroundWindow(hwnd)
        if _user32.GetForegroundWindow() != hwnd:  # Windows does not always grant it: the tools' trick
            from .tools import bring_to_front

            bring_to_front(hwnd)
        self._input.setFocus()

    def _close_input(self) -> None:
        self._input.clear()
        self._input_row.hide()
        self.set_noactivate(True)
        self._relayout()
        if MAC:
            if self._prev_fg:
                from .mac import ax

                ax.bring_to_front(self._prev_fg)  # the work app goes back in front
            self._prev_fg = None
            return
        if self._prev_fg and _user32.IsWindow(self._prev_fg):
            _user32.SetForegroundWindow(self._prev_fg)  # the foreground goes back to the work window
        self._prev_fg = None

    def _send_input(self) -> None:
        text = self._input.text().strip()
        self._close_input()
        if text:
            self._emit({"t": "typed", "msg": text})

    def eventFilter(self, obj, ev):
        if obj is self._input and ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key_Escape:
            self._close_input()
            return True
        return super().eventFilter(obj, ev)

    def clicked(self, pos: QPoint) -> None:
        # click on the notification: opens it in full (or closes it again)
        if self._note.geometry().contains(pos) and self._detail_kind != "confirm":
            self._show_detail("" if self._detail_kind == "note" else
                              (self._note_full if self._note.truncated() else ""), "note")

    # --- position --------------------------------------------------------------------------

    def _aside(self) -> None:
        self.hide()
        QTimer.singleShot(2500, self._back)

    def _back(self) -> None:
        if not self.isVisible():
            self.show()

    def _relayout(self) -> None:
        """Puts the card back at the right size, fixed on the edge where it was left."""
        layout = self.layout()
        layout.activate()
        h = layout.sizeHint().height()
        x, edge, bottom = self._anchor
        card_h = h - 2 * MARGIN
        y = edge - card_h if bottom else edge
        area = self._area()
        y = max(area.top() + 4, min(y, area.bottom() - card_h - 4))
        self.setGeometry(x - MARGIN, y - MARGIN, WIDTH + 2 * MARGIN, h)
        self.update()

    def _area(self):
        screen = QGuiApplication.screenAt(QPoint(self._anchor[0] + WIDTH // 2, self._anchor[1])) \
            or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _load_anchor(self) -> tuple[int, int, bool]:
        area = QGuiApplication.primaryScreen().availableGeometry()
        default = (area.right() + 1 - EDGE - WIDTH, area.bottom() + 1 - EDGE, True)
        try:
            x, edge, bottom = (int(self._settings.value(k)) for k in ("x", "edge", "bottom"))
        except (TypeError, ValueError):
            return default
        if not any(s.availableGeometry().contains(QPoint(x + WIDTH // 2, edge)) for s in QGuiApplication.screens()):
            return default  # the screen it was on is no longer there
        return x, edge, bool(bottom)

    def dropped(self) -> None:
        card = self.geometry().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        area = self._area()
        bottom = card.center().y() > area.center().y()  # in the lower half it grows upward
        self._anchor = (card.left(), card.bottom() + 1 if bottom else card.top(), bottom)
        for k, v in zip(("x", "edge", "bottom"), self._anchor):
            self._settings.setValue(k, int(v))
        self._relayout()


def app() -> QApplication:
    """The Qt application (only one per process), to be created before the overlay."""
    a = QApplication.instance()
    if not a:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        a = QApplication(sys.argv[:1])
        a.setQuitOnLastWindowClosed(False)  # the overlay hides for a moment during Grillo's clicks
        a.setApplicationName("Grillo")
    if MAC:
        # Tab reaches buttons and check boxes too, as on Windows: Qt follows the Mac's "keyboard navigation",
        # off by default, and without it Tab only goes to the lists and the text fields.
        a.styleHints().setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
        # The questions (QMessageBox) drawn by Qt, not the system's alert: Tab does not reach the alert's buttons,
        # so only its default answer could be given from the keyboard.
        a.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    return a


def parse_arguments(argv: list[str] | None = None):
    """--notice TEXT; --avviso, the Italian spelling up to 0.2.1, still works (docs/compat-contracts.md 5.11)."""
    import argparse

    parser = argparse.ArgumentParser(prog="grillo.overlay")
    parser.add_argument("--notice", help="the text to show (required)", dest="notice")
    parser.add_argument("--avviso", dest="notice", help=argparse.SUPPRESS, default=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.notice is None:
        parser.error("the following arguments are required: --notice")
    return args


def main() -> None:
    """python -m grillo.overlay --notice "text": shows only a notice (used by the agent)."""
    args = parse_arguments()
    a = app()
    ov = Overlay()
    ov.set_alone(args.notice)
    ov.show()
    sys.exit(a.exec())


if __name__ == "__main__":
    main()
