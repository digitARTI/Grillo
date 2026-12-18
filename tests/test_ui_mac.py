# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's interface on the Mac: menu, settings offered, window in front, accessory app, Grillo's windows in the lists."""

import sys
import types

import pytest

if sys.platform != "darwin":
    pytest.skip("only on macOS", allow_module_level=True)


def test_menu_has_no_update_items_on_mac():
    pytest.importorskip("PySide6")
    from grillo import ui

    keys = {k for k, __ in ui.MENU_ITEMS}
    assert not keys & {"aggiorna", "indietro", "modelli"}
    assert {"impostazioni", "esci"} <= keys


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
