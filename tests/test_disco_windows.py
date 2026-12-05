# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del disco del rotore a schermo (Qt offscreen): serve Windows, perché overlay.py carica user32.

Si lanciano su Windows (python -m pytest tests/test_disco_windows.py); altrove si saltano.
"""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MODI = ["Velocità", "Volume", "Eco dei caratteri", "Eco delle parole"]


@pytest.fixture(scope="module")
def qapp():
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def disco(qapp, impostazioni_tmp):
    from grillo.interfaccia import disco as modulo

    d = modulo.Disco()
    yield d
    d.nascondi()
    d.deleteLater()


def aspetta(ms):
    from PySide6.QtTest import QTest

    QTest.qWait(ms)


def test_mostra_e_poi_sparisce(disco):
    from grillo.interfaccia import disco as modulo

    disco.mostra(MODI, 1, "50")
    assert disco.isVisible()
    aspetta(modulo.DURATA_MS - 600)
    assert disco.isVisible()
    aspetta(900)
    assert not disco.isVisible()


def test_un_altro_messaggio_rimanda_la_scomparsa(disco):
    from grillo.interfaccia import disco as modulo

    disco.mostra(MODI, 0, "3")
    aspetta(modulo.DURATA_MS - 500)
    disco.mostra(MODI, 1, "50")
    aspetta(900)
    assert disco.isVisible()
    assert disco.scelto == 1 and disco.valore == "50"


def test_non_prende_il_primo_piano(disco):
    from PySide6.QtCore import Qt

    assert disco.windowFlags() & Qt.WindowTransparentForInput
    assert disco.windowFlags() & Qt.WindowStaysOnTopHint
    assert disco.windowFlags() & Qt.Tool
    assert disco.testAttribute(Qt.WA_ShowWithoutActivating)
    assert disco.focusPolicy() == Qt.NoFocus


def test_nascondi_toglie_il_disco(disco):
    disco.mostra(MODI, 0, "")
    disco.nascondi()
    assert not disco.isVisible()


def test_il_diametro_e_320(disco):
    assert disco.diametro == 320
    assert disco.width() >= 320 and disco.height() >= 320


def test_sta_al_centro_dello_schermo_del_primo_piano(disco, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    schermo = QGuiApplication.primaryScreen()
    monkeypatch.setattr(disco, "_schermo", lambda: schermo)
    disco.mostra(MODI, 0, "")
    g = schermo.geometry()
    assert abs(disco.frameGeometry().center().x() - g.center().x()) <= 1
    assert abs(disco.frameGeometry().center().y() - g.center().y()) <= 1


def test_senza_finestra_in_primo_piano_si_usa_lo_schermo_principale(disco, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from grillo.interfaccia import disco as modulo

    monkeypatch.setattr(modulo._user32, "GetForegroundWindow", lambda: 0)
    assert disco._schermo() is QGuiApplication.primaryScreen()


def test_l_indicatore_va_verso_il_modo_scelto(disco):
    disco.mostra(MODI, 0, "")
    aspetta(50)
    assert disco.angolo_di(0) == pytest.approx(-90)
    assert disco.angolo_di(1) == pytest.approx(0)
    disco.mostra(MODI, 1, "")
    aspetta(300)
    assert disco.angolo_indicatore == pytest.approx(0, abs=0.5)
    disco.mostra(MODI, 3, "")  # da 1 a 3 passando dal lato corto: non fa il giro largo
    aspetta(300)
    assert disco.angolo_indicatore % 360 == pytest.approx(180, abs=0.5)


def test_una_scelta_fuori_misura_non_rompe_il_disegno(disco):
    disco.mostra([], 0, "")
    disco.mostra(["Solo"], 5, "x")
    disco.grab()


def test_l_etichetta_rotore_resta_finche_il_touchpad_e_acceso(disco):
    assert not disco.etichetta.isVisible()
    disco.touchpad(True)
    assert disco.etichetta.isVisible()
    disco.mostra(MODI, 0, "")
    aspetta(1700)
    assert not disco.isVisible() and disco.etichetta.isVisible()
    disco.touchpad(False)
    assert not disco.etichetta.isVisible()


def test_l_etichetta_non_prende_il_primo_piano(disco):
    from PySide6.QtCore import Qt

    assert disco.etichetta.windowFlags() & Qt.WindowTransparentForInput
    assert disco.etichetta.testAttribute(Qt.WA_ShowWithoutActivating)


def test_si_disegna_chiaro_e_scuro(disco, monkeypatch):
    from grillo import overlay

    for scuro in (False, True):
        monkeypatch.setattr(overlay, "_dark", lambda s=scuro: s)
        disco.mostra(MODI, 2, "attivo")
        assert not disco.grab().isNull()
        assert disco.tema.dark is scuro


class DiscoFinto:
    def __init__(self):
        self.chiamate = []

    def mostra(self, modi, scelto, valore):
        self.chiamate.append(("mostra", modi, scelto, valore))

    def nascondi(self):
        self.chiamate.append(("nascondi",))

    def touchpad(self, attivo):
        self.chiamate.append(("touchpad", attivo))


@pytest.fixture
def interfaccia_finta():
    pytest.importorskip("grillo.interfaccia")
    return SimpleNamespace(overlay=None, disco=DiscoFinto())


def test_messaggio_rotore_arriva_al_disco(interfaccia_finta):
    from grillo.interfaccia import Interfaccia

    Interfaccia._messaggio(interfaccia_finta, {"t": "rotore", "a": "interfaccia", "modi": MODI, "scelto": 1,
                                               "valore": "50"}, b"")
    Interfaccia._messaggio(interfaccia_finta, {"t": "rotore_via"}, b"")
    Interfaccia._messaggio(interfaccia_finta, {"t": "touchpad", "a": "interfaccia", "attivo": True}, b"")
    Interfaccia._messaggio(interfaccia_finta, {"t": "touchpad", "a": "interfaccia", "attivo": False}, b"")
    assert interfaccia_finta.disco.chiamate == [("mostra", MODI, 1, "50"), ("nascondi",),
                                                ("touchpad", True), ("touchpad", False)]


def test_la_demo_parte_e_finisce(tmp_path):
    pytest.importorskip("PySide6")  # la demo apre il disco con Qt: nelle prove di GitHub PySide6 non c'è
    import subprocess
    from pathlib import Path

    demo = Path(__file__).resolve().parent.parent / "tools" / "demo_disco.py"
    r = subprocess.run([sys.executable, str(demo), "--prova"], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                            "GRILLO_IMPOSTAZIONI": str(tmp_path / "impostazioni.json")})
    assert r.returncode == 0, r.stderr
