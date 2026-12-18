# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The rotor disc on screen, like VoiceOver's (for sighted users only).

A glass circle in the middle of the screen with the foreground window: the mode names in a circle,
an indicator on the edge that turns toward the chosen one, the name in large type in the middle and the value below.
It appears when the rotor turns and disappears after a while without use. With touchpad mode on, a
small "Rotor" label also stays in a corner.

It never takes the foreground, cannot be clicked, does not show in captures and announces nothing:
the reader already speaks.
"""

import math

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import overlay
from ..i18n import _
from ..overlay import MAC, Theme

try:
    from ..overlay import _user32  # Windows: the DLL (the tests of the disc patch it here)
except ImportError:  # the Mac has none: the paths that use it are Windows only
    _user32 = None

DIAMETER = 320       # logical px
MARGIN = 8          # around the circle, so the edge is not cut off
DURATION_MS = 1500     # without messages, then it disappears
ANIMATION_MS = 150  # the indicator toward the chosen mode
NAMES_RADIUS = 118
NAME_WIDTH = 74
ACCENT = QColor(10, 132, 255)


def _without_taking_foreground(w: QWidget) -> None:
    """The behavior of a glass card (GlassCard): never active, outside captures."""
    overlay.GlassCard.set_noactivate(w, True)
    if MAC:
        overlay.GlassCard._exclude_from_captures_mac(w)
        return
    if not _user32.SetWindowDisplayAffinity(int(w.winId()), overlay._WDA_EXCLUDEFROMCAPTURE):
        overlay.log.warning("Windows does not exclude the disc from captures")


class _Window(QWidget):
    """Borderless, transparent window, always on top, that lets the mouse through."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.Tool
                         | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self._native = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self._native:
            self._native = True
            _without_taking_foreground(self)


class Label(_Window):
    """"Rotor" at the top right of the screen, while touchpad mode is on."""

    def __init__(self):
        super().__init__()
        self.theme = Theme(overlay._dark())
        self.font_ = QFont(self.font())
        self.font_.setPointSize(11)
        self.font_.setBold(True)
        m = QFontMetrics(self.font_)
        self.setFixedSize(m.horizontalAdvance(_("Rotor")) + 32, m.height() + 16)

    def display(self) -> None:
        self.theme = Theme(overlay._dark())
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - self.width() - 16, g.top() + 16)
        self.show()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(self.theme.hairline, 1))
        p.setBrush(self.theme.solid)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setFont(self.font_)
        p.setPen(self.theme.text)
        p.drawText(r, Qt.AlignCenter, _("Rotor"))


class Disc(_Window):
    def __init__(self):
        super().__init__()
        self.diameter = DIAMETER
        self.setFixedSize(DIAMETER + 2 * MARGIN, DIAMETER + 2 * MARGIN)
        self.theme = Theme(overlay._dark())
        self.modes: list[str] = []
        self.chosen = 0
        self.value = ""
        self.indicator_angle = -90.0
        self.label = Label()
        self._anim = QVariantAnimation(self, duration=ANIMATION_MS)
        self._anim.valueChanged.connect(self._rotate_indicator)
        self._disappear = QTimer(self, singleShot=True, interval=DURATION_MS, timeout=self.dismiss)

    # --- from outside ------------------------------------------------------------------------

    def display(self, modes: list[str], chosen: int, value: str) -> None:
        was_visible = self.isVisible()
        self.theme = Theme(overlay._dark())
        self.modes, self.chosen, self.value = list(modes), chosen, value
        target = self.angle_of(chosen)
        self._anim.stop()
        if target is not None:
            if was_visible:
                # By the short way: from -90 to 180 it goes around the other side instead of the long way.
                delta = (target - self.indicator_angle + 180) % 360 - 180
                self._anim.setStartValue(self.indicator_angle)
                self._anim.setEndValue(self.indicator_angle + delta)
                self._anim.start()
            else:
                self.indicator_angle = target
        if not was_visible:
            self._center()
            self.show()
        self.update()
        self._disappear.start()

    def dismiss(self) -> None:
        self._disappear.stop()
        self._anim.stop()
        self.hide()

    def touchpad(self, active: bool) -> None:
        if active:
            self.label.display()
        else:
            self.label.hide()

    # --- position and drawing ----------------------------------------------------------------

    def _screen(self):
        """The screen that holds the center of the foreground window, or the main one."""
        if MAC:  # no foreground window to ask: the screen the mouse is on
            s = QGuiApplication.screenAt(QCursor.pos())
            return s if s is not None else QGuiApplication.primaryScreen()
        hwnd = _user32.GetForegroundWindow()
        if hwnd:
            left, top, right, low = overlay._window_rect(hwnd)
            s = QGuiApplication.screenAt(QPoint((left + right) // 2, (top + low) // 2))
            if s is not None:
                return s
        return QGuiApplication.primaryScreen()

    def _center(self) -> None:
        g = self._screen().geometry()
        self.move(g.center() - QPoint(self.width() // 2, self.height() // 2))

    def angle_of(self, index: int) -> float | None:
        """Degrees (clockwise, 0 at the right) of a mode's place: the first at the top."""
        if not self.modes or not 0 <= index < len(self.modes):
            return None
        return -90 + 360 * index / len(self.modes)

    def _rotate_indicator(self, v) -> None:
        self.indicator_angle = float(v)
        self.update()

    def paintEvent(self, e):
        t, c = self.theme, QRectF(self.rect()).center()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        circle = QRectF(c.x() - DIAMETER / 2, c.y() - DIAMETER / 2, DIAMETER, DIAMETER)
        p.setPen(QPen(t.hairline, 1))
        p.setBrush(t.solid)
        p.drawEllipse(circle)
        p.setPen(QPen(t.edge_top, 1.5))
        p.setBrush(t.sheen)
        p.drawEllipse(circle.adjusted(2, 2, -2, -2))
        small = QFont(self.font())
        small.setPointSize(10)
        mp = QFontMetrics(small)
        for i, name in enumerate(self.modes):
            a = math.radians(self.angle_of(i))
            x, y = c.x() + NAMES_RADIUS * math.cos(a), c.y() + NAMES_RADIUS * math.sin(a)
            chosen = i == self.chosen
            p.setFont(small)
            p.setPen(t.text if chosen else t.text2)
            text = mp.elidedText(name, Qt.ElideRight, NAME_WIDTH)
            p.drawText(QRectF(x - NAME_WIDTH / 2, y - 10, NAME_WIDTH, 20), Qt.AlignCenter, text)
        if self.modes:  # the indicator on the edge, toward the chosen mode
            a = math.radians(self.indicator_angle)
            r = DIAMETER / 2 - 9
            p.setPen(Qt.NoPen)
            p.setBrush(ACCENT)
            p.drawEllipse(QRectF(c.x() + r * math.cos(a) - 6, c.y() + r * math.sin(a) - 6, 12, 12))
        if 0 <= self.chosen < len(self.modes):
            big = QFont(self.font())
            big.setPointSize(18)
            big.setBold(True)
            p.setFont(big)
            p.setPen(t.text)
            name = QFontMetrics(big).elidedText(self.modes[self.chosen], Qt.ElideRight, 150)
            p.drawText(QRectF(c.x() - 75, c.y() - 34, 150, 36), Qt.AlignCenter, name)
            if self.value:
                p.setFont(small)
                p.setPen(t.text2)
                p.drawText(QRectF(c.x() - 75, c.y() + 6, 150, 24), Qt.AlignCenter, self.value)
