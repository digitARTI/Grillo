# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The rotor on the trackpad on macOS (grillo/mac/touchpad.py): the fingers of MultitouchSupport, availability, turning
off, and the link with the Reader. No hardware: the library, the event tap and the pointer are fake.

parse_fingers is pure and runs everywhere; the rest only on macOS.
"""

import ctypes
import math
import queue
import struct
import sys
from types import SimpleNamespace

import pytest

from grillo.gestures import Gestures
from grillo.i18n import _
from grillo.mac import touchpad as mt

MAC = pytest.mark.skipif(sys.platform != "darwin", reason="solo su macOS")


def finger(ident: int, state: int, x: float, y: float) -> bytes:
    """One finger as MultitouchSupport gives it: 96 bytes, identifier @16, state @20, x and y @32 (y upwards)."""
    head = struct.pack("<i4xdiiiiff", 7, 1.5, ident, state, ident, 1, x, y)
    return head + bytes(96 - len(head))


def test_parse_fingers():
    raw = finger(3, 4, 0.25, 0.75) + finger(5, 3, 0.5, 0.5) + finger(9, 5, 0.1, 0.1)
    assert mt.parse_fingers(raw, 3) == {3: (0.25, 0.25), 5: (0.5, 0.5)}


def test_parse_fingers_out_of_range():
    raw = finger(1, 4, 1.7, 0.5) + finger(2, 4, 0.5, -0.2) + finger(4, 4, 0.3, 0.4)
    assert mt.parse_fingers(raw, 3) == {4: (pytest.approx(0.3), pytest.approx(0.6))}


def test_parse_fingers_short_buffer_reads_what_is_there():
    raw = finger(1, 4, 0.2, 0.2)
    assert mt.parse_fingers(raw, 2) == {1: (pytest.approx(0.2), pytest.approx(0.8))}


def test_rotation_from_frames():
    # Two fingers turning 70 degrees clockwise as the person sees the trackpad (y upwards: the angle decreases).
    said = []
    g = Gestures(said.append)
    t = 0.0
    for step in range(15):
        a = math.radians(90 - 5 * step)
        x, y = 0.2 * math.cos(a), 0.2 * math.sin(a)
        raw = finger(1, 4, 0.5 + x, 0.5 + y) + finger(2, 4, 0.5 - x, 0.5 - y)
        g.frame(mt.parse_fingers(raw, 2), t)
        t += 0.02
    g.frame({}, t)
    assert said == ["gira+", "gira+"]


# --- availability ---

def test_available_with_a_trackpad(monkeypatch):
    monkeypatch.setattr(mt, "_device_list", lambda: [(11, 176), (12, 107)])
    assert mt.available() == ""


def test_available_with_only_the_touch_bar(language, monkeypatch):
    monkeypatch.setattr(mt, "_device_list", lambda: [(11, 176)])
    assert mt.available() == _("No trackpad: use the rotor from the keyboard")
    if language == "it":  # anchor
        assert mt.available() == "Nessun trackpad: il rotore si usa da tastiera"


def test_available_without_the_library(language, monkeypatch):
    def broken():
        raise OSError("no MultitouchSupport")

    monkeypatch.setattr(mt, "_device_list", broken)
    assert mt.available() == _("The rotor on the trackpad is not available on this Mac")
    if language == "it":  # anchor
        assert mt.available() == "Il rotore sul trackpad non c'è su questo Mac"


# --- the Touchpad without hardware ---

class FakeLib:
    """MultitouchSupport: remembers the calls; with fail, every call raises."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name, args[0]))
            if self.fail:
                raise OSError(name)
            return 0
        return call


@pytest.fixture
def pointer(monkeypatch):
    """The pointer: the list of the CGAssociateMouseAndMouseCursorPosition calls (True = attached)."""
    calls = []
    monkeypatch.setattr(mt, "_associate", calls.append)
    return calls


def test_turn_off_never_raises(monkeypatch, pointer):
    lib = FakeLib(fail=True)
    monkeypatch.setattr(mt, "_load", lambda: (lib, None))
    t = mt.Touchpad(lambda d, t: None)
    t._devices = [21, 22]
    t._active = True
    t.turn_off()
    assert not t.active and pointer[-1] is True
    assert ("MTDeviceStop", 21) in lib.calls and ("MTDeviceStop", 22) in lib.calls
    t.turn_off()  # again: nothing left to stop
    assert pointer[-1] is True


def test_turn_off_without_the_library(monkeypatch, pointer):
    def broken():
        raise OSError("gone")

    monkeypatch.setattr(mt, "_load", broken)
    t = mt.Touchpad(lambda d, t: None)
    t._devices = [21]
    t.turn_off()
    assert pointer == [True]


def test_active_false_reattaches_the_pointer_at_once(pointer):
    t = mt.Touchpad(lambda d, t: None)
    t._active = True
    t.active = False  # from the keys thread: Esc or Grillo+Shift+T
    assert pointer == [True] and not t.active


def test_frames_from_the_library(monkeypatch):
    got = []
    t = mt.Touchpad(lambda d, t: got.append(d))
    t._devices = [21]
    t._active = True
    buf = finger(1, 4, 0.25, 0.75) + finger(2, 3, 0.5, 0.5)
    data = ctypes.create_string_buffer(buf, len(buf))
    t._contact_frame(21, ctypes.addressof(data), 2, 0.0, 1)
    t._contact_frame(21, None, 0, 0.0, 2)  # the fingers lift: one empty frame
    t._contact_frame(21, None, 0, 0.0, 3)  # and no more
    assert got == [{1: (0.25, 0.25), 2: (0.5, 0.5)}, {}]


def test_frames_while_not_active_are_dropped():
    got = []
    t = mt.Touchpad(lambda d, t: got.append(d))
    t._devices = [21]
    buf = finger(1, 4, 0.25, 0.75)
    data = ctypes.create_string_buffer(buf, len(buf))
    t._contact_frame(21, ctypes.addressof(data), 1, 0.0, 1)
    assert got == []


def test_an_error_in_the_frames_calls_on_crash(monkeypatch, pointer):
    crashed = []
    t = mt.Touchpad(lambda d, t: None, on_crash=lambda: crashed.append(1))
    t._devices = [21]
    t._active = True

    def broken(raw, count):
        raise ValueError("bad frame")

    monkeypatch.setattr(mt, "parse_fingers", broken)
    buf = finger(1, 4, 0.25, 0.75)
    data = ctypes.create_string_buffer(buf, len(buf))
    assert t._contact_frame(21, ctypes.addressof(data), 1, 0.0, 1) == 0  # never raises into the framework
    t._contact_frame(21, ctypes.addressof(data), 1, 0.0, 2)
    assert crashed == [1] and not t.active and pointer == [True]


def test_the_callback_outlives_the_mode():
    """MultitouchSupport may call back after a failed unregister: the callback must never be freed with the mode."""
    import gc
    import weakref

    got = []
    t = mt.Touchpad(lambda d, t: got.append(d))
    callback = weakref.ref(t._callback)
    del t
    gc.collect()
    assert callback() is not None
    assert callback()(21, None, 0, 0.0, 1) == 0  # no mode left: nothing done, and no crash


def test_the_callback_reaches_the_mode():
    got = []
    t = mt.Touchpad(lambda d, t: got.append(d))
    t._devices, t._active = [21], True
    buf = finger(1, 4, 0.25, 0.75)
    data = ctypes.create_string_buffer(buf, len(buf))
    t._callback(21, ctypes.addressof(data), 1, 0.0, 1)
    assert got == [{1: (0.25, 0.25)}]


def test_finger_ids_of_two_trackpads_never_change():
    """The identifiers are the trackpad's place times 1000 plus the finger's, also before the other one sends."""
    got = []
    t = mt.Touchpad(lambda d, t: got.append(d))
    t._devices, t._active = [21, 22], True
    buf = finger(3, 4, 0.25, 0.75)
    data = ctypes.create_string_buffer(buf, len(buf))
    t._contact_frame(22, ctypes.addressof(data), 1, 0.0, 1)  # the second trackpad first
    t._contact_frame(21, ctypes.addressof(data), 1, 0.0, 2)
    assert got == [{1003: (0.25, 0.25)}, {3: (0.25, 0.25), 1003: (0.25, 0.25)}]


@MAC
def test_the_tap_thread_finds_quartz_loaded():
    """Every name of Quartz that the tap's thread reads is loaded before it starts (see mac.load_now)."""
    import inspect
    import re

    names = set(mt._QUARTZ_NAMES.split())
    used = set()
    for fn in (mt.Touchpad._run, mt.Touchpad._on_event, mt.Touchpad._close_tap, mt._injected):
        used |= set(re.findall(r"\b_?Q\.(\w+)", inspect.getsource(fn)))
    assert used and used <= names, sorted(used - names)


@MAC
def test_the_tap_swallows_only_the_mouse_while_active(monkeypatch):
    Q = mt._quartz()
    monkeypatch.setattr(mt, "_injected", lambda event: False)
    t = mt.Touchpad(lambda d, t: None)
    t._swallow = mt._swallowed()
    t._active = True
    ev = object()
    for typ in (Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseDragged, Q.kCGEventScrollWheel,
                Q.kCGEventRightMouseUp):
        assert t._on_event(None, typ, ev, None) is None
    for typ in (Q.kCGEventKeyDown, Q.kCGEventFlagsChanged, 29, 30):  # keys and the gestures of macOS
        assert t._on_event(None, typ, ev, None) is ev
    t._active = False
    assert t._on_event(None, Q.kCGEventMouseMoved, ev, None) is ev
    assert not mt._mask() & (1 << Q.kCGEventKeyDown | 1 << 29 | 1 << 30 | 1 << Q.kCGEventFlagsChanged)


@MAC
def test_the_tap_lets_the_clicks_of_a_program_pass():
    Q = mt._quartz()
    t = mt.Touchpad(lambda d, t: None)
    t._swallow, t._active = mt._swallowed(), True
    click = Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseDown, (10, 10), Q.kCGMouseButtonLeft)  # from this process
    assert t._on_event(None, Q.kCGEventLeftMouseDown, click, None) is click


# --- the Reader on the Mac ---

class FakeTouchpad:
    def __init__(self, on_fingers, on_crash=None):
        self.on_fingers, self.on_crash = on_fingers, on_crash
        self.active = False
        self.off = 0

    def turn_on(self):
        self.active = True

    def turn_off(self):
        self.active = False
        self.off += 1


@pytest.fixture
def reader_mac(fake_reader, monkeypatch):
    if sys.platform != "darwin":
        pytest.skip("solo su macOS")
    reader = sys.modules["grillo.reader"]
    monkeypatch.setattr(mt, "available", lambda: "")
    monkeypatch.setattr(mt, "Touchpad", FakeTouchpad)
    l = fake_reader
    l.touchpad, l._gestures = None, None
    l.keys = SimpleNamespace(on_esc=None, close=lambda: None, _down=set())
    l.commands = reader.commands.active_ones({})
    l.voice.sound = lambda name: l.voice.spoken.append(f"[{name}]")
    l.voice.silence = lambda: l.voice.spoken.append("[taci]")
    l._q = queue.Queue()
    return l


def _drain(l):
    while not l._q.empty():
        ev = l._q.get_nowait()
        getattr(l, sys.modules[type(l).__module__]._JOBS[ev[0]])(*ev[1:])


def test_reader_mac_without_trackpad(language, reader_mac, monkeypatch):
    l = reader_mac
    monkeypatch.setattr(mt, "available", lambda: _("No trackpad: use the rotor from the keyboard"))
    monkeypatch.setattr(mt, "Touchpad", lambda *a: pytest.fail("nothing must start"))
    l.touchpad_mode()
    assert l.voice.spoken == [_("No trackpad: use the rotor from the keyboard")]
    assert l.touchpad is None and l.keys.on_esc is None


def test_reader_mac_turns_on(language, reader_mac, monkeypatch):
    l = reader_mac
    frames = []

    class Recorder:
        def __init__(self, on_gesture):
            pass

        def frame(self, fingers, t):
            frames.append((fingers, t))

        def deadline(self):
            return None

    monkeypatch.setattr(sys.modules["grillo.reader"], "Gestures", Recorder)
    l._on_command(False, True, 0x54, False)  # Grillo+Shift+T
    _drain(l)
    tp = l.touchpad
    assert isinstance(tp, FakeTouchpad) and tp.active and l.keys.on_esc is not None
    assert _("Rotor on the touchpad, the mouse is frozen too. Escape to leave") in l.voice.spoken
    tp.on_fingers({1: (0.5, 0.5)}, 3.0)
    _drain(l)
    assert frames == [({1: (0.5, 0.5)}, 3.0)]
    l._on_command(False, True, 0x54, False)  # again: off
    assert not tp.active and tp.off == 0     # the pointer is free before the reader's thread moves
    _drain(l)
    assert tp.off == 1 and l.touchpad is None and l.voice.spoken[-1] == _("Normal touchpad")


def test_esc_releases_from_hook_thread(reader_mac):
    # The reader's thread is stuck on an app that does not answer: nothing is drained, the pointer is free anyway.
    l = reader_mac
    l.touchpad_mode()
    tp = l.touchpad
    l.keys.on_esc()
    assert not tp.active and tp.off == 0
    _drain(l)
    assert tp.off == 1 and l.touchpad is None and l.keys.on_esc is None



@pytest.mark.parametrize("system, there, not_there", [("darwin", "trackpad", "Windows 11"), ("win32", "Windows 11", "trackpad")])
def test_the_help_says_what_each_system_needs(monkeypatch, system, there, not_there):
    """On the Mac the rotor on the touchpad needs a trackpad, not Windows 11; on Windows nothing changes."""
    from grillo import commands
    monkeypatch.setattr(commands.sys, "platform", system)
    help_text = commands._explanations()["touchpad_mode"]
    assert there in help_text and not_there not in help_text
