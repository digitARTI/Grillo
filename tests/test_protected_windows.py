# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Windows that Windows protects from Grillo (started as administrator, or with uiAccess): Grillo hears no
key there and reads almost nothing, so it says so instead of staying silent (key_guard.protected and the
reader's warning). They need Windows; elsewhere they are skipped."""

import ctypes
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ELEMENT = {"nome": "", "tipo": 50033, "classe": "", "tipo_locale": "pannello", "hwnd": 77, "pid": 9,
           "rect": (0, 0, 800, 600), "abilitato": True}


@pytest.fixture
def window():
    """A window of this very process (message-only): a normal program, and it exists even without a desktop."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    hwnd = user32.CreateWindowExW(0, "STATIC", "prova", 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)
    assert hwnd
    yield hwnd
    user32.DestroyWindow(wintypes.HWND(hwnd))


@pytest.fixture
def key_guard(monkeypatch):
    """Grillo as a normal program, without uiAccess (as in the tests and when run from the sources)."""
    from grillo import elevation, key_guard

    monkeypatch.setattr(key_guard, "_IO", [False])
    monkeypatch.setattr(elevation, "_UI_ACCESS", [False])
    return key_guard


def test_no_window_is_not_protected(key_guard):
    assert key_guard.protected(0) is False


def test_a_window_of_the_same_level_is_not_protected(key_guard, window, monkeypatch):
    from grillo import elevation

    # The window is of this very process: its real elevation is that of the tests, so Grillo's is the same.
    monkeypatch.setattr(key_guard, "_IO", [bool(elevation.process_elevated(key_guard.kernel32.GetCurrentProcess()))])
    assert key_guard.protected(window) is False


def test_an_administrator_window_is_protected(key_guard, window, monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "process_elevated", lambda process: True)
    assert key_guard.protected(window) is True


def test_a_uiaccess_window_is_protected(key_guard, window, monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "process_elevated", lambda process: False)
    monkeypatch.setattr(elevation, "process_ui_access", lambda process: True)
    assert key_guard.protected(window) is True
    assert key_guard.protection(window) == "ui_access"


def test_an_administrator_window_says_administrator(key_guard, window, monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "process_elevated", lambda process: True)
    monkeypatch.setattr(elevation, "process_ui_access", lambda process: True)
    assert key_guard.protection(window) == "administrator"


def test_grillo_as_administrator_sees_everyone(key_guard, window, monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "process_elevated", lambda process: True)
    monkeypatch.setattr(key_guard, "_IO", [True])
    assert key_guard.protected(window) is False


def test_grillo_with_uiaccess_reads_them_so_no_warning(key_guard, window, monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "process_elevated", lambda process: True)
    monkeypatch.setattr(elevation, "_UI_ACCESS", [True])  # Grillo installed: the launcher has uiAccess
    assert key_guard.protected(window) is False


def test_the_reader_says_why_it_is_silent(fake_reader, key_guard, monkeypatch, language):
    from grillo import reader

    monkeypatch.setattr(key_guard, "protection", lambda hwnd: "administrator")
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Gestione attività")
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: 900)
    fake_reader._window = -1  # another window was in front before
    fake_reader._focus(dict(ELEMENT), 1.0)
    said = " ".join(fake_reader.voice.spoken)
    assert reader._protected_warning("Gestione attività") in said
    if language == "it":  # the whole sentence, once: a broken catalog once said it twice
        assert said == ("Gestione attività: finestra da amministratore. Qui Grillo non sente i tasti e non può "
                        "leggerla; Alt+Tab per uscire.")


def test_a_normal_window_has_no_warning(fake_reader, key_guard, monkeypatch, language):
    from grillo import reader

    monkeypatch.setattr(key_guard, "protection", lambda hwnd: None)
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Blocco note")
    fake_reader._window = -1
    fake_reader._focus(dict(ELEMENT, nome="Testo", tipo=50030), 1.0)
    assert "Alt+Tab" not in " ".join(fake_reader.voice.spoken)


def test_after_the_warning_the_empty_panes_are_not_said(fake_reader, key_guard, monkeypatch):
    from grillo import reader

    monkeypatch.setattr(key_guard, "protection", lambda hwnd: "administrator")
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Gestione attività")
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: 4242)  # without a desktop it would be 0
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: 900)
    fake_reader._window = -1
    fake_reader._focus(dict(ELEMENT), 1.0)
    n = len(fake_reader.voice.spoken)
    fake_reader._focus(dict(ELEMENT, nome="Processi", tipo=50000), 2.0)  # the same window, another element
    assert len(fake_reader.voice.spoken) == n


def test_a_second_window_of_the_same_program_is_not_warned_again(fake_reader, key_guard, monkeypatch):
    from grillo import reader

    # Task Manager opens a passing window, then the real one: two windows, one program, one warning.
    front = [4242]
    monkeypatch.setattr(key_guard, "protection", lambda hwnd: "administrator")
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Gestione attività")
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: front[0])
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: 900)
    fake_reader._window = -1
    fake_reader._focus(dict(ELEMENT), 1.0)
    front[0] = 4343
    fake_reader._focus(dict(ELEMENT, hwnd=78), 2.0)
    assert len(fake_reader.voice.spoken) == 1


def test_another_protected_program_is_warned(fake_reader, key_guard, monkeypatch):
    from grillo import reader

    front = [4242]
    monkeypatch.setattr(key_guard, "protection", lambda hwnd: "administrator")
    monkeypatch.setattr(reader, "_title", lambda hwnd: {4242: "Gestione attività"}.get(hwnd, "Monitoraggio risorse"))
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: front[0])
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: hwnd)
    fake_reader._window = -1
    fake_reader._focus(dict(ELEMENT), 1.0)
    front[0] = 4343
    fake_reader._focus(dict(ELEMENT, hwnd=78), 2.0)
    assert fake_reader.voice.spoken == [reader._protected_warning("Gestione attività"),
                                        reader._protected_warning("Monitoraggio risorse")]


def test_a_uiaccess_app_is_not_called_an_administrator_window(fake_reader, key_guard, monkeypatch, language):
    from grillo import reader

    # Magnifier and Quick Assist have uiAccess: not started as administrator, Grillo installed reads them.
    monkeypatch.setattr(key_guard, "protection", lambda hwnd: "ui_access")
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Lente di ingr.")
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: 900)
    fake_reader._window = -1
    fake_reader._focus(dict(ELEMENT), 1.0)
    said = " ".join(fake_reader.voice.spoken)
    assert said == reader._protected_warning("Lente di ingr.", "ui_access")
    assert reader._protected_warning("Lente di ingr.", "ui_access") != reader._protected_warning("Lente di ingr.")
    if language == "it":
        assert said == ("Lente di ingr.: app protetta da Windows. Grillo la legge solo se è installato per tutti gli "
                        "utenti e usato da un account amministratore; Alt+Tab per uscire.")
