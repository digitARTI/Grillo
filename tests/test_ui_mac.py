# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's interface on the Mac: menu, settings offered, window in front, accessory app, Grillo's windows in the lists."""

import sys
import types

import pytest

if sys.platform != "darwin":
    pytest.skip("only on macOS", allow_module_level=True)


def test_menu_from_source_has_no_update_items_on_mac(monkeypatch):
    pytest.importorskip("PySide6")
    from grillo import ui
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: False)
    keys = {k for k, __ in ui.menu_items()}
    assert not keys & {"aggiorna", "indietro"}
    assert {"impostazioni", "modelli", "segnala", "registra", "esci"} <= keys


def test_menu_of_the_app_updates_and_goes_back(monkeypatch):
    pytest.importorskip("PySide6")
    from grillo import ui
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: True)
    keys = [k for k, __ in ui.menu_items()]
    assert keys[-3:] == ["aggiorna", "indietro", "esci"]   # where Windows has them
    assert {"modelli", "segnala", "registra"} <= set(keys)


@pytest.mark.parametrize("item,message", [("aggiorna", "aggiorna"), ("indietro", "torna_indietro")])
def test_the_update_items_ask_the_supervisor(item, message):
    pytest.importorskip("PySide6")
    from grillo import ui

    sent = []
    face = types.SimpleNamespace(send=lambda to, msg: sent.append((to, msg)))
    ui.Interface.open_(face, item)
    assert sent == [("supervisore", {"t": message})]


def test_windows_only_settings_not_offered_on_mac():
    from grillo import settings

    for key in ("general.start_with_windows", "reader.secure_desktop", "reader.voice_onecore",
                "reader.voice_sapi5", "reader.voice_sapi5_other", "audio.microphone_api",
                "audio.speech_output_api"):
        assert settings.offered(settings.SCHEMA[key]) is False, key
    assert settings.offered(settings.SCHEMA["general.language"]) is True


def test_windows_only_settings_are_offered_on_windows(monkeypatch):
    from grillo import settings

    monkeypatch.setattr(settings.sys, "platform", "win32")
    assert settings.offered(settings.SCHEMA["general.start_with_windows"]) is True


def test_regular_apps_keeps_grillo_accessory(monkeypatch):
    pytest.importorskip("ApplicationServices")
    import psutil

    from grillo.mac import ax

    accessory = types.SimpleNamespace(activationPolicy=lambda: 1)
    fake = types.SimpleNamespace(
        NSApplicationActivationPolicyRegular=0,
        NSRunningApplication=types.SimpleNamespace(runningApplicationWithProcessIdentifier_=lambda pid: accessory))
    monkeypatch.setattr(ax, "AppKit", fake)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [types.SimpleNamespace(info={"pid": 42})])
    assert ax.regular_apps() == []
    assert ax.regular_apps(also={42}) == [accessory]
    assert ax.regular_apps(also={7}) == []


def test_core_keeps_the_pids_of_grillo():
    from grillo.core import Core

    reader = types.SimpleNamespace(voice=None, grillo_pids=set(), assistant_alive=False, ui_alive=False)
    core = Core.__new__(Core)
    core.l = reader
    core._message({"t": "pid", "pid": {"supervisore": 10, "interfaccia": 11}}, b"")
    assert reader.grillo_pids == {10, 11} and reader.ui_alive and not reader.assistant_alive


def test_bring_to_front_activates_on_mac(monkeypatch):
    pytest.importorskip("PySide6")
    from grillo import ui

    calls = []
    app = types.SimpleNamespace(activateIgnoringOtherApps_=lambda yes: calls.append(("activate", yes)))
    fake = types.SimpleNamespace(NSApplication=types.SimpleNamespace(sharedApplication=lambda: app))
    monkeypatch.setitem(sys.modules, "AppKit", fake)
    w = types.SimpleNamespace(show=lambda: calls.append("show"), raise_=lambda: calls.append("raise"),
                              activateWindow=lambda: calls.append("window"))
    ui.bring_to_front(w)
    assert calls == ["show", "raise", ("activate", True), "window"]


def test_announce_qt_does_nothing_on_mac():
    pytest.importorskip("PySide6")
    from grillo import ui

    assert ui.announce_qt("hello") is None


def test_a_reader_for_tests_has_no_grillo_pids():
    from grillo.reader import Reader

    assert Reader.for_tests(voice=None).grillo_pids == set()


# --- The reader's Apple voice in the settings window ----------------------------------------------

def test_the_mac_engine_combo_offers_only_piper_and_apple(monkeypatch):
    pytest.importorskip("PySide6")
    from grillo import settings
    from grillo.ui import settings_window as sw

    monkeypatch.setattr(sw.sys, "platform", "darwin")
    spec = settings.SCHEMA["reader.engine"]
    assert [s for s, __ in sw.engine_options(spec)] == ["piper", "apple"]
    monkeypatch.setattr(sw.sys, "platform", "win32")
    assert "onecore" in [s for s, __ in sw.engine_options(spec)]  # not filtered there


def test_the_apple_voice_combo_has_the_default_and_the_voices(monkeypatch):
    pytest.importorskip("PySide6")
    from grillo.mac import apple_voice
    from grillo.ui import settings_window as sw

    monkeypatch.setattr(apple_voice, "listing", lambda code: [
        {"id": "a.1", "nome": "Alice", "lingua": "it-IT"}, {"id": "a.2", "nome": "Federica", "lingua": "it-IT"}])
    rows = sw.apple_voice_rows("")
    assert rows[0][0] == "" and [s for s, __ in rows[1:]] == ["a.1", "a.2"]
    assert ("gone.1", "gone.1") in sw.apple_voice_rows("gone.1")   # a chosen voice no longer there is kept


def test_the_apple_voice_shows_only_with_the_apple_engine():
    pytest.importorskip("PySide6")
    from grillo.ui.settings_window import DEPENDS_ON

    assert DEPENDS_ON["reader.voice_apple"] == ("reader.engine", {"apple"})


def test_depends_on_points_to_existing_choices_on_each_platform():
    pytest.importorskip("PySide6")
    from grillo import settings
    from grillo.ui.settings_window import _depends_on

    for platform in ("win32", "darwin"):
        schema = settings._schema(platform)
        for key, (engine, apply) in _depends_on(platform).items():
            assert key in schema and apply <= set(schema[engine].choices), (platform, key)
    assert "reader.voice_apple" not in _depends_on("win32")


def test_tab_reaches_every_control_on_mac():
    """Live test 18/12: with the Mac's "keyboard navigation" off (the default), Tab in Grillo's windows skipped the
    buttons and the check boxes: the guide could not reach Next, the settings could not reach a check box."""
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt

    from grillo import overlay

    a = overlay.app()
    assert a.styleHints().tabFocusBehavior() == Qt.TabFocusBehavior.TabFocusAllControls


def test_grillo_questions_are_qt_dialogs_on_mac():
    """Live test 18/12: QMessageBox on the Mac is the system's alert, whose buttons Tab never reaches with the Mac's
    keyboard navigation off: "Continue without a key?" could only be answered No (Enter) or closed (Escape)."""
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt

    from grillo import overlay

    a = overlay.app()
    assert a.testAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)


def test_the_default_audio_device_is_not_windows_on_mac(monkeypatch):
    """Live test 18/12: the guide's microphone and speech output said "The Windows default" on the Mac."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QComboBox

    from grillo import audio_devices, overlay
    from grillo.i18n import _
    from grillo.ui import settings_window

    overlay.app()
    monkeypatch.setattr(audio_devices, "listing", lambda kind, api: [])
    w = QComboBox()
    settings_window.fill_devices(w, "input", "auto", "")
    assert w.itemText(0) == _("The system default")


def test_enter_opens_the_chosen_item_of_the_grillo_menu():
    """Live test 18/12: on the Mac a list activates its item with Command+O, not Enter, so Enter in the Grillo menu
    (Grillo+N) opened nothing."""
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from grillo import overlay
    from grillo.ui import windows

    overlay.app()
    opened = []
    menu = windows.MenuGrillo(types.SimpleNamespace(open_=opened.append))
    menu.listing.setCurrentRow(1)
    QTest.keyClick(menu.listing, Qt.Key.Key_Return)
    assert opened == ["comandi"]
    menu = windows.MenuGrillo(types.SimpleNamespace(open_=opened.append))
    QTest.keyClick(menu.listing, Qt.Key.Key_Enter)
    assert opened == ["comandi", "impostazioni"]
