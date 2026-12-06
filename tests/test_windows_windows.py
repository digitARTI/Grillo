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
def ui(qapp, settings_tmp):
    from grillo import i18n

    spoken = []
    yield SimpleNamespace(pid={}, send=lambda a, m: None, say=lambda text, **k: spoken.append(text),
                          settings_changed=lambda keys: [], spoken=spoken)
    i18n.set_language("it")


@pytest.mark.parametrize("language, title, before, last", [
    ("it", "Menu di Grillo", "Impostazioni", "Esci da Grillo"),
    ("en", "Grillo menu", "Settings", "Exit Grillo"),
])
def test_grillo_menu(ui, language, title, before, last):
    from grillo import i18n
    from grillo.ui.windows import MenuGrillo

    i18n.set_language(language)
    w = MenuGrillo(ui)
    assert w.windowTitle() == title
    assert w.listing.item(0).text() == before
    assert w.listing.item(w.listing.count() - 1).text() == last
    w.close()


@pytest.mark.parametrize("language, title, forward, cancel, key", [
    ("it", "Grillo: primo avvio", "&Avanti", "Annulla", "Tasto Grillo"),
    ("en", "Grillo: first start", "&Next", "Cancel", "Grillo key"),
])
def test_wizard(ui, monkeypatch, language, title, forward, cancel, key):
    # The real sounddevice starts PortAudio, which sets the COM mode of the thread for the tests after this one.
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(query_devices=lambda: []))
    from PySide6.QtWidgets import QWizard

    from grillo import i18n
    from grillo.ui.guide import Guide

    i18n.set_language(language)
    w = Guide(ui)
    assert w.windowTitle() == title
    assert w.buttonText(QWizard.NextButton) == forward
    assert w.buttonText(QWizard.CancelButton) == cancel
    assert w.key.accessibleName() == key
    assert w.pageIds() and w.page(w.pageIds()[0]).title() in ("Benvenuto in Grillo", "Welcome to Grillo")
    w.close()


@pytest.mark.parametrize("language, ready_flag", [("it", "Pronto"), ("en", "Ready")])
def test_overlay(qapp, settings_tmp, language, ready_flag):
    from grillo import i18n, overlay

    i18n.set_language(language)
    try:
        ov = overlay.Overlay(on_event=lambda ev: None)
        ov._on_state("idle", "")
        assert ov._status == ready_flag
        assert ov._mic.toolTip() == ("Clicca per parlare e di nuovo per finire, oppure tieni premuto" if language == "it"
                                     else "Click to talk and again to finish, or hold down")
        ov.close()
    finally:
        i18n.set_language("it")
