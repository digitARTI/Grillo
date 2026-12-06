# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il disco del rotore a schermo, come quello di VoiceOver (solo per chi vede).

Un cerchio di vetro al centro dello schermo con la finestra in primo piano: i nomi dei modi in cerchio,
un indicatore sul bordo che ruota verso quello scelto, al centro il nome in grande e sotto il valore.
Compare quando il rotore gira e sparisce dopo un po' senza uso. Con la modalità touchpad accesa resta
anche una piccola etichetta «Rotore» in un angolo.

Non prende mai il primo piano, non si clicca, non compare nelle catture e non annuncia niente:
a parlare è già il lettore.
"""

import math

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import overlay
from ..overlay import Theme, _user32

DIAMETER = 320       # px logici
MARGIN = 8          # attorno al cerchio, perché il bordo non si tagli
DURATION_MS = 1500     # senza messaggi, poi sparisce
ANIMATION_MS = 150  # l'indicatore verso il modo scelto
NAMES_RADIUS = 118
NAME_WIDTH = 74
ACCENT = QColor(10, 132, 255)


def _without_taking_foreground(w: QWidget) -> None:
    """Il comportamento di una scheda di vetro (GlassCard): mai attiva, fuori dalle catture."""
    overlay.GlassCard.set_noactivate(w, True)
    if not _user32.SetWindowDisplayAffinity(int(w.winId()), overlay._WDA_EXCLUDEFROMCAPTURE):
        overlay.log.warning("Windows does not exclude the disc from captures")


class _Window(QWidget):
    """Finestra senza bordi, trasparente, sempre in primo piano e che lascia passare il mouse."""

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
    """«Rotore» in alto a destra dello schermo, finché la modalità touchpad è accesa."""

    def __init__(self):
        super().__init__()
        self.theme = Theme(overlay._dark())
        self.font_ = QFont(self.font())
        self.font_.setPointSize(11)
        self.font_.setBold(True)
        m = QFontMetrics(self.font_)
        self.setFixedSize(m.horizontalAdvance("Rotore") + 32, m.height() + 16)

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
        p.drawText(r, Qt.AlignCenter, "Rotore")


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

    # --- da fuori ------------------------------------------------------------------------------

    def display(self, modes: list[str], chosen: int, value: str) -> None:
        was_visible = self.isVisible()
        self.theme = Theme(overlay._dark())
        self.modes, self.chosen, self.value = list(modes), chosen, value
        target = self.angle_of(chosen)
        self._anim.stop()
        if target is not None:
            if was_visible:
                # Dal lato corto: da -90 a 180 si passa dall'altra parte invece di fare il giro largo.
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

    # --- posizione e disegno -------------------------------------------------------------------

    def _screen(self):
        """Lo schermo che contiene il centro della finestra in primo piano, o quello principale."""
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
        """Gradi (in senso orario, 0 a destra) del posto di un modo: il primo in alto."""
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
        if self.modes:  # l'indicatore sul bordo, verso il modo scelto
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
