# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The small windows of the interface, the first-start wizard and the overlay in Italian and in English
(Qt offscreen). Needs Windows (overlay.py loads user32) and PySide6; skipped elsewhere."""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def ui(qapp, impostazioni_tmp):
    from grillo import i18n

    dette = []
    yield SimpleNamespace(pid={}, invia=lambda a, m: None, dici=lambda testo, **k: dette.append(testo),
                          impostazioni_cambiate=lambda chiavi: [], dette=dette)
    i18n.set_language("it")


@pytest.mark.parametrize("lingua, titolo, prima, ultima", [
    ("it", "Menu di Grillo", "Impostazioni", "Esci da Grillo"),
    ("en", "Grillo menu", "Settings", "Exit Grillo"),
])
def test_menu_di_grillo(ui, lingua, titolo, prima, ultima):
    from grillo import i18n
    from grillo.interfaccia.finestre import MenuGrillo

    i18n.set_language(lingua)
    w = MenuGrillo(ui)
    assert w.windowTitle() == titolo
    assert w.elenco.item(0).text() == prima
    assert w.elenco.item(w.elenco.count() - 1).text() == ultima
    w.close()


@pytest.mark.parametrize("lingua, titolo, avanti, annulla, tasto", [
    ("it", "Grillo: primo avvio", "&Avanti", "Annulla", "Tasto Grillo"),
    ("en", "Grillo: first start", "&Next", "Cancel", "Grillo key"),
])
def test_procedura_guidata(ui, monkeypatch, lingua, titolo, avanti, annulla, tasto):
    # The real sounddevice starts PortAudio, which sets the COM mode of the thread for the tests after this one.
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(query_devices=lambda: []))
    from PySide6.QtWidgets import QWizard

    from grillo import i18n
    from grillo.interfaccia.guida import Guida

    i18n.set_language(lingua)
    w = Guida(ui)
    assert w.windowTitle() == titolo
    assert w.buttonText(QWizard.NextButton) == avanti
    assert w.buttonText(QWizard.CancelButton) == annulla
    assert w.tasto.accessibleName() == tasto
    assert w.pageIds() and w.page(w.pageIds()[0]).title() in ("Benvenuto in Grillo", "Welcome to Grillo")
    w.close()


@pytest.mark.parametrize("lingua, pronto", [("it", "Pronto"), ("en", "Ready")])
def test_overlay(qapp, impostazioni_tmp, lingua, pronto):
    from grillo import i18n, overlay

    i18n.set_language(lingua)
    try:
        ov = overlay.Overlay(on_event=lambda ev: None)
        ov._on_state("idle", "")
        assert ov._status == pronto
        assert ov._mic.toolTip() == ("Clicca per parlare e di nuovo per finire, oppure tieni premuto" if lingua == "it"
                                     else "Click to talk and again to finish, or hold down")
        ov.close()
    finally:
        i18n.set_language("it")
