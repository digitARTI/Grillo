# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the on-screen rotor disc (Qt offscreen): Windows is required, because overlay.py loads user32.

Run them on Windows (python -m pytest tests/test_disc_windows.py); elsewhere they are skipped.
"""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MODES = ["Velocità", "Volume", "Eco dei caratteri", "Eco delle parole"]


@pytest.fixture(scope="module")
def qapp():
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def disc(qapp, settings_tmp):
    from grillo.ui import disc as module

    d = module.Disc()
    yield d
    d.dismiss()
    d.deleteLater()


def wait_for(ms):
    from PySide6.QtTest import QTest

    QTest.qWait(ms)


def test_show_and_then_disappears(disc):
    from grillo.ui import disc as module

    disc.display(MODES, 1, "50")
    assert disc.isVisible()
    wait_for(module.DURATION_MS - 600)
    assert disc.isVisible()
    wait_for(900)
    assert not disc.isVisible()


def test_another_message_postpones_the_disappearance(disc):
    from grillo.ui import disc as module

    disc.display(MODES, 0, "3")
    wait_for(module.DURATION_MS - 500)
    disc.display(MODES, 1, "50")
    wait_for(900)
    assert disc.isVisible()
    assert disc.chosen == 1 and disc.value == "50"


def test_does_not_take_the_foreground(disc):
    from PySide6.QtCore import Qt

    assert disc.windowFlags() & Qt.WindowTransparentForInput
    assert disc.windowFlags() & Qt.WindowStaysOnTopHint
    assert disc.windowFlags() & Qt.Tool
    assert disc.testAttribute(Qt.WA_ShowWithoutActivating)
    assert disc.focusPolicy() == Qt.NoFocus


def test_hide_removes_the_disc(disc):
    disc.display(MODES, 0, "")
    disc.dismiss()
    assert not disc.isVisible()


def test_the_diameter_is_320(disc):
    assert disc.diameter == 320
    assert disc.width() >= 320 and disc.height() >= 320


def test_it_is_at_the_center_of_the_foreground_screen(disc, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    monkeypatch.setattr(disc, "_screen", lambda: screen)
    disc.display(MODES, 0, "")
    g = screen.geometry()
    assert abs(disc.frameGeometry().center().x() - g.center().x()) <= 1
    assert abs(disc.frameGeometry().center().y() - g.center().y()) <= 1


def test_without_a_foreground_window_the_main_screen_is_used(disc, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from grillo.ui import disc as module

    monkeypatch.setattr(module._user32, "GetForegroundWindow", lambda: 0)
    assert disc._screen() is QGuiApplication.primaryScreen()


def test_the_indicator_goes_toward_the_chosen_mode(disc):
    disc.display(MODES, 0, "")
    wait_for(50)
    assert disc.angle_of(0) == pytest.approx(-90)
    assert disc.angle_of(1) == pytest.approx(0)
    disc.display(MODES, 1, "")
    wait_for(300)
    assert disc.indicator_angle == pytest.approx(0, abs=0.5)
    disc.display(MODES, 3, "")  # from 1 to 3 through the short side: it does not take the long way round
    wait_for(300)
    assert disc.indicator_angle % 360 == pytest.approx(180, abs=0.5)


def test_an_oversized_choice_does_not_break_the_drawing(disc):
    disc.display([], 0, "")
    disc.display(["Solo"], 5, "x")
    disc.grab()


def test_the_rotor_label_stays_while_the_touchpad_is_on(disc):
    assert not disc.label.isVisible()
    disc.touchpad(True)
    assert disc.label.isVisible()
    disc.display(MODES, 0, "")
    wait_for(1700)
    assert not disc.isVisible() and disc.label.isVisible()
    disc.touchpad(False)
    assert not disc.label.isVisible()


def test_the_label_does_not_take_the_foreground(disc):
    from PySide6.QtCore import Qt

    assert disc.label.windowFlags() & Qt.WindowTransparentForInput
    assert disc.label.testAttribute(Qt.WA_ShowWithoutActivating)


def test_drawn_light_and_dark(disc, monkeypatch):
    from grillo import overlay

    for dark in (False, True):
        monkeypatch.setattr(overlay, "_dark", lambda s=dark: s)
        disc.display(MODES, 2, "attivo")
        assert not disc.grab().isNull()
        assert disc.theme.dark is dark


class FakeDisc:
    def __init__(self):
        self.calls = []

    def display(self, modes, chosen, value):
        self.calls.append(("mostra", modes, chosen, value))

    def dismiss(self):
        self.calls.append(("nascondi",))

    def touchpad(self, active):
        self.calls.append(("touchpad", active))


@pytest.fixture
def fake_ui():
    pytest.importorskip("grillo.ui")
    return SimpleNamespace(overlay=None, disc=FakeDisc())


def test_rotor_message_reaches_the_disc(fake_ui):
    from grillo.ui import Interface

    Interface._message(fake_ui, {"t": "rotore", "a": "interfaccia", "modi": MODES, "scelto": 1,
                                               "valore": "50"}, b"")
    Interface._message(fake_ui, {"t": "rotore_via"}, b"")
    Interface._message(fake_ui, {"t": "touchpad", "a": "interfaccia", "attivo": True}, b"")
    Interface._message(fake_ui, {"t": "touchpad", "a": "interfaccia", "attivo": False}, b"")
    assert fake_ui.disc.calls == [("mostra", MODES, 1, "50"), ("nascondi",),
                                                ("touchpad", True), ("touchpad", False)]


def test_the_demo_starts_and_ends(tmp_path):
    pytest.importorskip("PySide6")  # the demo opens the disc with Qt: PySide6 is not there in the GitHub tests
    import subprocess
    from pathlib import Path

    demo = Path(__file__).resolve().parent.parent / "tools" / "demo_disc.py"
    r = subprocess.run([sys.executable, str(demo), "--dry-run"], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                            "GRILLO_SETTINGS": str(tmp_path / "settings.json")})
    assert r.returncode == 0, r.stderr
