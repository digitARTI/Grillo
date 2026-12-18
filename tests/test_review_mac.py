# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Screen review on the Mac: the window area and the click."""

import sys
import types

import pytest

if sys.platform != "darwin":
    pytest.skip("the Mac side of the review", allow_module_level=True)

from grillo import command_gate, review, understand  # noqa: E402
from grillo.i18n import _  # noqa: E402
from grillo.mac import ax, keyboard  # noqa: E402


class Fake:
    """A fake window: close is None when the app does not expose a close button."""

    def __init__(self, close=None):
        self.close = close


@pytest.fixture
def window(monkeypatch):
    el = Fake((108, 56, 122, 70))
    monkeypatch.setattr(ax, "element", lambda w: el if w == 7 else None)
    monkeypatch.setattr(ax, "rect", lambda w: (100, 50, 900, 650))
    monkeypatch.setattr(ax, "identity", lambda e: 70 if e is el else 0)
    monkeypatch.setattr(ax, "attr", lambda e, name: ("button" if e.close else None) if name == "AXCloseButton" else name)
    monkeypatch.setattr(ax, "frame", lambda p, s: (108, 56, 122, 70) if (p, s) == ("AXPosition", "AXSize") else None)
    monkeypatch.setattr(command_gate, "input_allowed", lambda: True)
    return el


def test_area_leaves_out_the_title_bar(window, monkeypatch):
    assert review.area(7) == (100, 76, 900, 650)
    window.close = None
    assert review.area(7) == (100, 78, 900, 650)


def _clicks(monkeypatch, at):
    calls = []
    reviewed = ax.element(7)
    other = object()
    monkeypatch.setattr(ax, "_hit", lambda x, y: Hit(500))
    monkeypatch.setattr(ax, "_window_of", lambda hit: reviewed if at == 70 else other)
    monkeypatch.setattr(ax, "identity", lambda e: 70 if e is reviewed else 99)
    monkeypatch.setattr(keyboard, "click", lambda x, y, count=1, right=False: calls.append((x, y, count, right)))
    return calls


E = types.SimpleNamespace(center=(40, 60))


def test_click_on_the_reviewed_window_clicks_at_the_center(window, monkeypatch):
    calls = _clicks(monkeypatch, 70)
    assert review.click(E, 7) == ""
    assert calls == [(40, 60, 1, False)]


def test_double_and_right_click(window, monkeypatch):
    calls = _clicks(monkeypatch, 70)
    review.click(E, 7, how_many=2)
    review.click(E, 7, right=True)
    assert calls == [(40, 60, 2, False), (40, 60, 1, True)]


def test_no_click_when_another_window_is_there(window, monkeypatch):
    calls = _clicks(monkeypatch, 99)
    assert review.click(E, 7) == _("Another window is now at that point")
    assert calls == []


def test_no_click_when_the_window_was_forgotten(window, monkeypatch):
    calls = _clicks(monkeypatch, 70)
    assert review.click(E, 8) == _("Another window is now at that point")
    assert calls == []


class Hit:
    """A fake element under the point: no AXWindow, owned by an app."""

    def __init__(self, owner):
        self.owner = owner


def _bare(monkeypatch, owner, top, hit_ok=True):
    """The element under the point has no AXWindow; top is the pid of the first on-screen window there."""
    calls = _clicks(monkeypatch, 0)
    monkeypatch.setattr(ax, "_hit", lambda x, y: Hit(owner) if hit_ok else None)
    monkeypatch.setattr(ax, "_window_of", lambda hit: None)
    monkeypatch.setattr(ax, "pid_of", lambda e: e.owner)
    monkeypatch.setattr(ax, "pid", lambda w: 500)
    monkeypatch.setattr(ax, "_top_window", lambda x, y: (top, FRAME))
    return calls


FRAME = (100, 50, 900, 650)
INSIDE = types.SimpleNamespace(center=(400, 300))  # in the frame (100, 50, 900, 650) of the window


def test_element_without_a_window_of_the_same_app_is_clicked(window, monkeypatch):
    calls = _bare(monkeypatch, 500, 500)
    assert review.click(INSIDE, 7) == ""
    assert calls == [(400, 300, 1, False)]


def test_element_without_a_window_of_another_app_is_not_clicked(window, monkeypatch):
    calls = _bare(monkeypatch, 600, 500)
    assert review.click(INSIDE, 7) == _("Another window is now at that point")
    assert calls == []


def test_another_app_on_top_in_the_window_list_is_not_clicked(window, monkeypatch):
    calls = _bare(monkeypatch, 500, 600)
    assert review.click(INSIDE, 7) == _("Another window is now at that point")
    assert calls == []


def test_another_window_of_the_same_app_on_top_is_not_clicked(window, monkeypatch):
    calls = _bare(monkeypatch, 500, 500)
    monkeypatch.setattr(ax, "_top_window", lambda x, y: (500, (200, 100, 600, 400)))  # a dialog of the same app
    assert review.click(INSIDE, 7) == _("Another window is now at that point")
    assert calls == []
    monkeypatch.setattr(ax, "_top_window", lambda x, y: (500, (101, 51, 899, 651)))  # the window itself, 1 point off
    assert review.click(INSIDE, 7) == ""


def test_without_an_element_the_window_list_decides(window, monkeypatch):
    calls = _bare(monkeypatch, 500, 500, hit_ok=False)
    assert review.click(INSIDE, 7) == ""
    assert calls == [(400, 300, 1, False)]
    calls.clear()
    monkeypatch.setattr(ax, "_top_window", lambda x, y: (600, FRAME))
    assert review.click(INSIDE, 7) != ""
    assert calls == []


def test_point_outside_the_frame_is_not_clicked(window, monkeypatch):
    calls = _bare(monkeypatch, 500, 500)
    assert review.click(types.SimpleNamespace(center=(2000, 60)), 7) != ""
    assert calls == []


def _listed(monkeypatch, *windows):
    import Quartz

    monkeypatch.setattr(Quartz, "CGWindowListCopyWindowInfo", lambda *a: [
        {"kCGWindowLayer": layer, "kCGWindowOwnerPID": pid,
         "kCGWindowBounds": {"X": 100, "Y": 50, "Width": 800, "Height": 600}} for layer, pid in windows])


def test_a_floating_panel_of_another_app_is_seen(monkeypatch):
    _listed(monkeypatch, (3, 600), (0, 500))
    assert ax._top_window(400, 300)[0] == 600
    _listed(monkeypatch, (25, 700), (0, 500))  # the menu bar or the Dock is not a window to click
    assert ax._top_window(400, 300)[0] == 500


def test_understand_rectangle_and_title_on_the_mac(monkeypatch):
    monkeypatch.setattr(ax, "rect", lambda w: (1, 2, 3, 4))
    monkeypatch.setattr(ax, "title", lambda w: "Notes")
    assert understand._rectangle(5) == (1, 2, 3, 4)
    assert understand.title(5) == "Notes"


def test_keyboard_double_click_sets_the_click_state(monkeypatch):
    events, posted, fields = [], [], []
    monkeypatch.setattr(keyboard.Q, "CGEventCreateMouseEvent", lambda src, kind, pt, button: events.append(kind) or ("ev", kind))
    monkeypatch.setattr(keyboard.Q, "CGEventSetIntegerValueField", lambda ev, field, v: fields.append((ev, v)))
    monkeypatch.setattr(keyboard, "_post", posted.append)
    monkeypatch.setattr(keyboard.time, "sleep", lambda s: None)
    keyboard.click(5, 6, count=2)
    downs = [e for e in posted if e[1] == keyboard.Q.kCGEventLeftMouseDown]
    ups = [e for e in posted if e[1] == keyboard.Q.kCGEventLeftMouseUp]
    assert len(downs) == len(ups) == 2
    assert [v for ev, v in fields if ev in downs] == [1, 2]
    assert [v for ev, v in fields if ev in ups] == [1, 2]


def test_keyboard_right_click_uses_the_right_button(monkeypatch):
    posted, made = [], []
    monkeypatch.setattr(keyboard.Q, "CGEventCreateMouseEvent",
                        lambda src, kind, pt, button: made.append((kind, button)) or ("ev", kind))
    monkeypatch.setattr(keyboard.Q, "CGEventSetIntegerValueField", lambda ev, field, v: None)
    monkeypatch.setattr(keyboard, "_post", posted.append)
    monkeypatch.setattr(keyboard.time, "sleep", lambda s: None)
    keyboard.click(5, 6, right=True)
    Q = keyboard.Q
    assert [k for k, __ in made] == [Q.kCGEventMouseMoved, Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp]
    assert {b for __, b in made} == {Q.kCGMouseButtonRight}


def test_area_never_goes_below_the_bottom_of_the_window(window, monkeypatch):
    monkeypatch.setattr(ax, "frame", lambda p, s: (0, 0, 10, 5000))
    assert review.area(7) == (100, 650, 900, 650)
    monkeypatch.setattr(ax, "frame", lambda p, s: (0, 0, 10, -100))
    assert review.area(7) == (100, 50, 900, 650)


def test_the_review_reads_the_full_retina_picture(monkeypatch):
    from PIL import Image

    from grillo import ocr

    small, full = Image.new("RGB", (200, 100), "white"), Image.new("RGB", (400, 200), "white")
    monkeypatch.setattr(ocr, "grab_hires", lambda rect: (small, full))
    seen = []

    def read_image(img, origin=(0, 0), engine=None, gap=None, hires=None):
        seen.append((img, origin, hires))
        return [("Salva", (120, 70, 160, 80))]

    monkeypatch.setattr(ocr, "read_image", read_image)
    elements = review.read((100, 50, 300, 150))
    assert seen[0] == (small, (100, 50), full)
    assert [e.text for e in elements] == ["Salva"]
