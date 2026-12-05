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

DIAMETRO = 320       # px logici
MARGINE = 8          # attorno al cerchio, perché il bordo non si tagli
DURATA_MS = 1500     # senza messaggi, poi sparisce
ANIMAZIONE_MS = 150  # l'indicatore verso il modo scelto
RAGGIO_NOMI = 118
LARGHEZZA_NOME = 74
ACCENTO = QColor(10, 132, 255)


def _senza_prendere_il_primo_piano(w: QWidget) -> None:
    """Il comportamento di una scheda di vetro (GlassCard): mai attiva, fuori dalle catture."""
    overlay.GlassCard.set_noactivate(w, True)
    if not _user32.SetWindowDisplayAffinity(int(w.winId()), overlay._WDA_EXCLUDEFROMCAPTURE):
        overlay.log.warning("Windows non esclude il disco dalle catture")


class _Finestra(QWidget):
    """Finestra senza bordi, trasparente, sempre in primo piano e che lascia passare il mouse."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.Tool
                         | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self._nativa = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self._nativa:
            self._nativa = True
            _senza_prendere_il_primo_piano(self)


class Etichetta(_Finestra):
    """«Rotore» in alto a destra dello schermo, finché la modalità touchpad è accesa."""

    def __init__(self):
        super().__init__()
        self.tema = Theme(overlay._dark())
        self.font_ = QFont(self.font())
        self.font_.setPointSize(11)
        self.font_.setBold(True)
        m = QFontMetrics(self.font_)
        self.setFixedSize(m.horizontalAdvance("Rotore") + 32, m.height() + 16)

    def mostra(self) -> None:
        self.tema = Theme(overlay._dark())
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - self.width() - 16, g.top() + 16)
        self.show()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(self.tema.hairline, 1))
        p.setBrush(self.tema.solid)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setFont(self.font_)
        p.setPen(self.tema.text)
        p.drawText(r, Qt.AlignCenter, "Rotore")


class Disco(_Finestra):
    def __init__(self):
        super().__init__()
        self.diametro = DIAMETRO
        self.setFixedSize(DIAMETRO + 2 * MARGINE, DIAMETRO + 2 * MARGINE)
        self.tema = Theme(overlay._dark())
        self.modi: list[str] = []
        self.scelto = 0
        self.valore = ""
        self.angolo_indicatore = -90.0
        self.etichetta = Etichetta()
        self._anim = QVariantAnimation(self, duration=ANIMAZIONE_MS)
        self._anim.valueChanged.connect(self._gira_indicatore)
        self._scompare = QTimer(self, singleShot=True, interval=DURATA_MS, timeout=self.nascondi)

    # --- da fuori ------------------------------------------------------------------------------

    def mostra(self, modi: list[str], scelto: int, valore: str) -> None:
        era_visibile = self.isVisible()
        self.tema = Theme(overlay._dark())
        self.modi, self.scelto, self.valore = list(modi), scelto, valore
        bersaglio = self.angolo_di(scelto)
        self._anim.stop()
        if bersaglio is not None:
            if era_visibile:
                # Dal lato corto: da -90 a 180 si passa dall'altra parte invece di fare il giro largo.
                delta = (bersaglio - self.angolo_indicatore + 180) % 360 - 180
                self._anim.setStartValue(self.angolo_indicatore)
                self._anim.setEndValue(self.angolo_indicatore + delta)
                self._anim.start()
            else:
                self.angolo_indicatore = bersaglio
        if not era_visibile:
            self._al_centro()
            self.show()
        self.update()
        self._scompare.start()

    def nascondi(self) -> None:
        self._scompare.stop()
        self._anim.stop()
        self.hide()

    def touchpad(self, attivo: bool) -> None:
        if attivo:
            self.etichetta.mostra()
        else:
            self.etichetta.hide()

    # --- posizione e disegno -------------------------------------------------------------------

    def _schermo(self):
        """Lo schermo che contiene il centro della finestra in primo piano, o quello principale."""
        hwnd = _user32.GetForegroundWindow()
        if hwnd:
            sinistra, alto, destra, basso = overlay._window_rect(hwnd)
            s = QGuiApplication.screenAt(QPoint((sinistra + destra) // 2, (alto + basso) // 2))
            if s is not None:
                return s
        return QGuiApplication.primaryScreen()

    def _al_centro(self) -> None:
        g = self._schermo().geometry()
        self.move(g.center() - QPoint(self.width() // 2, self.height() // 2))

    def angolo_di(self, indice: int) -> float | None:
        """Gradi (in senso orario, 0 a destra) del posto di un modo: il primo in alto."""
        if not self.modi or not 0 <= indice < len(self.modi):
            return None
        return -90 + 360 * indice / len(self.modi)

    def _gira_indicatore(self, v) -> None:
        self.angolo_indicatore = float(v)
        self.update()

    def paintEvent(self, e):
        t, c = self.tema, QRectF(self.rect()).center()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cerchio = QRectF(c.x() - DIAMETRO / 2, c.y() - DIAMETRO / 2, DIAMETRO, DIAMETRO)
        p.setPen(QPen(t.hairline, 1))
        p.setBrush(t.solid)
        p.drawEllipse(cerchio)
        p.setPen(QPen(t.edge_top, 1.5))
        p.setBrush(t.sheen)
        p.drawEllipse(cerchio.adjusted(2, 2, -2, -2))
        piccolo = QFont(self.font())
        piccolo.setPointSize(10)
        mp = QFontMetrics(piccolo)
        for i, nome in enumerate(self.modi):
            a = math.radians(self.angolo_di(i))
            x, y = c.x() + RAGGIO_NOMI * math.cos(a), c.y() + RAGGIO_NOMI * math.sin(a)
            scelto = i == self.scelto
            p.setFont(piccolo)
            p.setPen(t.text if scelto else t.text2)
            testo = mp.elidedText(nome, Qt.ElideRight, LARGHEZZA_NOME)
            p.drawText(QRectF(x - LARGHEZZA_NOME / 2, y - 10, LARGHEZZA_NOME, 20), Qt.AlignCenter, testo)
        if self.modi:  # l'indicatore sul bordo, verso il modo scelto
            a = math.radians(self.angolo_indicatore)
            r = DIAMETRO / 2 - 9
            p.setPen(Qt.NoPen)
            p.setBrush(ACCENTO)
            p.drawEllipse(QRectF(c.x() + r * math.cos(a) - 6, c.y() + r * math.sin(a) - 6, 12, 12))
        if 0 <= self.scelto < len(self.modi):
            grande = QFont(self.font())
            grande.setPointSize(18)
            grande.setBold(True)
            p.setFont(grande)
            p.setPen(t.text)
            nome = QFontMetrics(grande).elidedText(self.modi[self.scelto], Qt.ElideRight, 150)
            p.drawText(QRectF(c.x() - 75, c.y() - 34, 150, 36), Qt.AlignCenter, nome)
            if self.valore:
                p.setFont(piccolo)
                p.setPen(t.text2)
                p.drawText(QRectF(c.x() - 75, c.y() + 6, 150, 24), Qt.AlignCenter, self.valore)
