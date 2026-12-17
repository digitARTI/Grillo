# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of touchpad mode: restoring the Windows gestures, availability, decoding of the
fingers and the link with the Reader. No hardware: user32 and SystemParametersInfo are fake, and
no real mouse hook or Raw Input is installed.

Run them on Windows (python -m pytest tests/test_touchpad_windows.py); elsewhere they are skipped.
"""

import ctypes
import json
import queue
import sys
import threading
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

GESTURES = ("tapEnabled", "tapAndDragEnabled", "twoFingerTapEnabled", "panEnabled", "zoomEnabled")


@pytest.fixture
def tp(tmp_path, monkeypatch):
    """The touchpad module with the restore file in tmp_path."""
    module = pytest.importorskip("grillo.touchpad")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return module


class FakeUser32:
    """SystemParametersInfoW with a fake touchpad, and just enough of the thread (window, Raw Input,
    mouse hook, message queue) to make it run without touching anything real."""

    def __init__(self, module, present=True, get_ok=True):
        self.state = module.TOUCHPAD_PARAMETERS()
        self.state.versionNumber = 1
        self.state.touchpadPresent = int(present)
        for n in GESTURES:
            setattr(self.state, n, 1)
        self.get_ok = get_ok
        self.set_ok = True
        self.slow_hook: threading.Event | None = None  # if set, SetWindowsHookExW waits for it to be switched on
        self.quit_lost = False  # PostThreadMessageW that does not arrive (thread queue not created yet)
        self.set = []            # the gesture values at every SET
        self.hook = None         # the mouse hook function, if installed
        self.hook_ok = True
        self.removed = []          # hooks removed
        self.raw = []            # dwFlags of every RegisterRawInputDevices
        self.destroyed = []
        self.code: dict[int, queue.Queue] = {}  # the message queue of each thread
        self._lock = threading.Lock()
        self.thread_hook = self.thread_raw = None  # in which thread the hook is installed and Raw Input registered

    def pending_queue(self, tid):
        with self._lock:
            return self.code.setdefault(tid, queue.Queue())

    def SystemParametersInfoW(self, action, dim, ptr, fl):
        p = ptr._obj
        if action == 0xAE:
            if not self.get_ok:
                return 0
            ctypes.memmove(ctypes.addressof(p), ctypes.addressof(self.state), ctypes.sizeof(p))
            return 1
        if action == 0xAF:
            if not self.set_ok:
                return 0
            ctypes.memmove(ctypes.addressof(self.state), ctypes.addressof(p), ctypes.sizeof(p))
            self.set.append({n: getattr(p, n) for n in GESTURES})
            return 1
        raise AssertionError(hex(action))

    def gestures(self):
        return {n: getattr(self.state, n) for n in GESTURES}

    # the touchpad thread
    def CreateWindowExW(self, *a):
        return 99

    def DestroyWindow(self, h):
        self.destroyed.append(h)
        return 1

    def RegisterRawInputDevices(self, arr, n, dim):
        self.raw.append(arr[0].dwFlags)
        self.thread_raw = self.thread_raw or threading.get_native_id()
        return 1

    def SetWindowsHookExW(self, which_one, proc, hmod, tid):
        assert which_one == 14  # WH_MOUSE_LL
        if self.slow_hook is not None:
            assert self.slow_hook.wait(10)
        if not self.hook_ok:
            return None
        self.hook, self.thread_hook = proc, threading.get_native_id()
        return 1234

    def UnhookWindowsHookEx(self, h):
        self.removed.append(h)
        return 1

    def CallNextHookEx(self, h, code, wparam, lparam):
        return 0

    def GetMessageW(self, msg, h, a, b):
        what = self.pending_queue(threading.get_native_id()).get(timeout=5)
        if what == "errore":
            raise RuntimeError("caduta finta")
        return 0  # WM_QUIT

    def DispatchMessageW(self, msg):
        return 0

    def PostThreadMessageW(self, tid, msg, w, l):
        if self.quit_lost:
            return 0
        self.pending_queue(tid).put("quit")
        return 1

    def PeekMessageW(self, msg, h, a, b, remove):
        return 0


@pytest.fixture
def fake(tp, monkeypatch):
    u = FakeUser32(tp)
    monkeypatch.setattr(tp, "user32", u)
    monkeypatch.setattr(tp, "kernel32", SimpleNamespace(GetModuleHandleW=lambda name: 1))
    return u


def mouse(flags=0):
    """An MSLLHOOKSTRUCT (pt, mouseData, flags, time, extra) and its address, as Windows passes it."""
    from ctypes import wintypes

    class MSLL(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long), ("dati", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_void_p)]
    m = MSLL(0, 0, 0, flags, 0, None)
    mouse.alive.append(m)
    return ctypes.addressof(m)


mouse.alive = []


# --- the restore file ---

def test_restore_after_a_crash(tp, fake):
    tp._turn_off_gestures()                      # what turn_on does: it saves, then switches off
    assert tp._file().exists()
    assert fake.gestures() == dict.fromkeys(GESTURES, 0)
    fake.set.clear()
    # Grillo crashes here. At the next start:
    assert tp.reset_if_needed() is True
    assert fake.set == [dict.fromkeys(GESTURES, 1)]
    assert not tp._file().exists()


def test_the_restore_only_puts_back_the_saved_gestures(tp, fake):
    fake.state.zoomEnabled = 0             # already off before: it stays off
    fake.state.cursorSpeed = 7
    tp._turn_off_gestures()
    fake.state.cursorSpeed = 12            # changed by the user in the meantime: it is not touched
    tp.reset_if_needed()
    assert fake.gestures() == {**dict.fromkeys(GESTURES, 1), "zoomEnabled": 0}
    assert fake.state.cursorSpeed == 12


def test_no_file_no_restore(tp, fake):
    assert tp.reset_if_needed() is False
    assert fake.set == []


def test_a_damaged_file_is_removed(tp, fake):
    tp._file().parent.mkdir(parents=True, exist_ok=True)
    tp._file().write_text("{non è json", encoding="utf-8")
    assert tp.reset_if_needed() is False
    assert not tp._file().exists() and fake.set == []


def test_if_windows_does_not_answer_the_file_stays(tp, fake):
    tp._turn_off_gestures()
    fake.get_ok = False
    assert tp.reset_if_needed() is False
    assert tp._file().exists()               # it is retried at the next start


# --- available ---

def test_available_on_windows_10(language, tp, fake, monkeypatch):
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(build=19045))
    assert tp.available() == _("Touchpad mode needs Windows 11")
    if language == "it":  # anchor
        assert tp.available() == "La modalità touchpad vuole Windows 11"


def test_available_without_precision_touchpad(language, tp, monkeypatch):
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(build=22631))
    phrase = _("No precision touchpad: use the rotor from the keyboard")
    if language == "it":  # anchor
        assert phrase == "Nessun touchpad di precisione: il rotore si usa da tastiera"
    monkeypatch.setattr(tp, "user32", FakeUser32(tp, present=False))
    assert tp.available() == phrase
    monkeypatch.setattr(tp, "user32", FakeUser32(tp, get_ok=False))
    assert tp.available() == phrase
    monkeypatch.setattr(tp, "user32", FakeUser32(tp))
    assert tp.available() is None


def test_the_structure_is_that_of_windows(tp):
    assert ctypes.sizeof(tp.TOUCHPAD_PARAMETERS) == 44
    assert ctypes.sizeof(tp.HIDP_VALUE_CAPS) == 72
    assert ctypes.sizeof(tp.HIDP_CAPS) == 64


# --- decoding (pure part: values already extracted from the report -> fingers) ---

LIM = (0, 1000, 0, 500)   # x min, x max, y min, y max


def C(tp, id, points_to, x, y, lim=LIM):
    return tp.Contact(id, points_to, x, y, lim)


def test_decode_a_report_with_two_fingers(tp):
    m = tp.Assembly()
    assert m.report(2, [C(tp, 0, True, 250, 100), C(tp, 1, True, 1000, 500)]) == {0: (0.25, 0.2), 1: (1.0, 1.0)}


def test_decode_logical_limits_do_not_start_from_zero(tp):
    m = tp.Assembly()
    assert m.report(1, [C(tp, 3, True, 150, 300, (100, 300, 200, 400))]) == {3: (0.25, 0.5)}
    # outside the limits (it happens at the edges): it is kept within 0..1
    assert m.report(1, [C(tp, 3, True, 50, 900, (100, 300, 200, 400))]) == {3: (0.0, 1.0)}


def test_decode_lifted_finger_is_not_there_and_at_the_end_the_frame_is_empty(tp):
    m = tp.Assembly()
    assert m.report(2, [C(tp, 0, True, 0, 0), C(tp, 1, False, 500, 250)]) == {0: (0.0, 0.0)}
    assert m.report(1, [C(tp, 0, False, 0, 0)]) == {}


def test_decode_spaces_beyond_the_count_are_ignored(tp):
    # a report with five finger collections but a single contact: the others have random values
    m = tp.Assembly()
    rest = [C(tp, 7, True, 900, 400) for _ in range(4)]
    assert m.report(1, [C(tp, 2, True, 500, 250)] + rest) == {2: (0.5, 0.5)}


def test_decode_hybrid_mode_one_frame_in_two_reports(tp):
    # five fingers on a touchpad that sends two per report: three reports, the count only in the first
    m = tp.Assembly()
    assert m.report(3, [C(tp, 0, True, 0, 0), C(tp, 1, True, 1000, 0)]) is None
    assert m.report(0, [C(tp, 2, True, 0, 500), C(tp, 9, True, 1, 1)]) == {
        0: (0.0, 0.0), 1: (1.0, 0.0), 2: (0.0, 1.0)}


def test_decode_an_unpaired_continuation_report_is_thrown_away(tp):
    m = tp.Assembly()
    assert m.report(0, [C(tp, 0, True, 0, 0)]) is None
    # and a new frame arriving before the end of the old one replaces it
    assert m.report(3, [C(tp, 0, True, 0, 0)]) is None
    assert m.report(1, [C(tp, 5, True, 1000, 500)]) == {5: (1.0, 1.0)}


def test_decode_without_count_every_report_is_a_frame(tp):
    m = tp.Assembly()
    assert m.report(None, [C(tp, 0, True, 500, 0), C(tp, 1, False, 0, 0)]) == {0: (0.5, 0.0)}


def test_decode_a_contact_without_confidence_is_not_a_finger(tp):
    m = tp.Assembly()
    palm = tp.Contact(1, True, 500, 250, LIM, confidence=False)
    assert m.report(2, [C(tp, 0, True, 0, 0), palm]) == {0: (0.0, 0.0)}


def test_decode_damaged_limits_do_not_divide_by_zero(tp):
    m = tp.Assembly()
    assert m.report(1, [C(tp, 0, True, 5, 5, (10, 10, 0, 0))]) == {0: (0.0, 0.0)}


# --- turn on and off (thread with fake user32) ---

def test_gestures_on_off_and_mouse_block_off_restores(tp, fake):
    t = tp.Touchpad(lambda d, t: None)
    t.turn_on()
    try:
        assert t.active
        assert fake.gestures() == dict.fromkeys(GESTURES, 0) and tp._file().exists()
        assert fake.raw == [0x100]                            # RIDEV_INPUTSINK
        assert fake.hook(0, 0x0201, mouse()) == 1             # a click: stopped
        assert fake.hook(0, 0x0201, mouse(flags=0x1)) == 0    # a click sent by a program (Grillo): it passes
    finally:
        t.turn_off()
    assert not t.active
    assert fake.gestures() == dict.fromkeys(GESTURES, 1) and not tp._file().exists()
    assert fake.removed == [1234] and fake.raw[-1] == 0x1      # hook removed, Raw Input gone (RIDEV_REMOVE)
    assert fake.destroyed == [99]
    assert fake.hook(0, 0x0201, mouse()) == 0                 # and if Windows called it again: it passes


def test_turning_off_twice_does_not_break(tp, fake):
    t = tp.Touchpad(lambda d, t: None)
    t.turn_on()
    t.turn_off()
    t.turn_off()
    assert len(fake.set) == 2                                 # one to switch off, one to put back


def test_if_the_hook_does_not_start_everything_goes_back_as_it_was(tp, fake):
    fake.hook_ok = False
    t = tp.Touchpad(lambda d, t: None)
    with pytest.raises(OSError):
        t.turn_on()
    assert not t.active
    assert fake.gestures() == dict.fromkeys(GESTURES, 1) and not tp._file().exists()
    assert fake.raw == [0x100, 0x1] and fake.destroyed == [99]


def test_slow_thread_and_lost_quit_the_mouse_does_not_stay_stuck(tp, fake, monkeypatch):
    monkeypatch.setattr(tp, "_WAIT", 0.1)
    fake.slow_hook, fake.quit_lost = threading.Event(), True
    t = tp.Touchpad(lambda d, t: None)
    th = []
    real_thread = threading.Thread

    def thread(*a, **k):
        th.append(real_thread(*a, **k))
        return th[-1]

    monkeypatch.setattr(tp.threading, "Thread", thread)
    with pytest.raises(OSError):
        t.turn_on()                                            # it did not wait for the hook: already off
    assert fake.gestures() == dict.fromkeys(GESTURES, 1)
    fake.slow_hook.set()                                     # the hook arrives now, and the WM_QUIT is lost
    for x in th:                                               # the touchpad thread and the hook's
        x.join(5)
        assert not x.is_alive()
    assert not t.active and fake.removed == [1234] and fake.raw == [0x100, 0x1]


def test_old_restore_failed_the_mode_does_not_start(tp, fake):
    tp._turn_off_gestures()                                         # Grillo crashes: the real gestures (on) are in the file
    fake.set_ok = False                                       # and at the restart the restore does not succeed
    t = tp.Touchpad(lambda d, t: None)
    with pytest.raises(OSError):
        t.turn_on()
    assert json.loads(tp._file().read_text(encoding="utf-8")) == dict.fromkeys(GESTURES, True)
    assert fake.hook is None


def test_if_the_thread_falls_everything_is_put_back_and_it_is_said(tp, fake):
    dropped = threading.Event()
    t = tp.Touchpad(lambda d, t: None, on_crash=dropped.set)
    t.turn_on()
    mouse = t._mouse_thread
    fake.pending_queue(t._thread.native_id).put("errore")
    assert dropped.wait(5)
    mouse.join(5)
    assert not mouse.is_alive()
    assert not t.active
    assert fake.gestures() == dict.fromkeys(GESTURES, 1) and not tp._file().exists()
    assert fake.removed == [1234]
    t.turn_off()                                                 # after the crash: nothing doubled
    assert len(fake.set) == 2


def test_the_mouse_hook_has_its_own_thread(tp, fake):
    # The hook thread only does GetMessage: decoding (Raw Input) is in the other one and does not slow it.
    t = tp.Touchpad(lambda d, t: None)
    t.turn_on()
    touchpad, mouse = t._thread, t._mouse_thread
    try:
        assert fake.thread_raw == touchpad.native_id
        assert fake.thread_hook == mouse.native_id != touchpad.native_id
    finally:
        t.turn_off()
    assert not touchpad.is_alive() and not mouse.is_alive()
    assert fake.removed == [1234] and fake.raw[-1] == 0x1


def test_if_the_hook_thread_falls_everything_is_turned_off(tp, fake):
    dropped = threading.Event()
    t = tp.Touchpad(lambda d, t: None, on_crash=dropped.set)
    t.turn_on()
    touchpad, mouse = t._thread, t._mouse_thread
    fake.pending_queue(mouse.native_id).put("errore")
    assert dropped.wait(5)
    touchpad.join(5)
    assert not t.active and not touchpad.is_alive() and not mouse.is_alive()
    assert fake.removed == [1234] and fake.raw[-1] == 0x1 and fake.destroyed == [99]
    assert fake.gestures() == dict.fromkeys(GESTURES, 1) and not tp._file().exists()
    t.turn_off()
    assert len(fake.set) == 2


# --- the Reader ---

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
def reader_tp(fake_reader, monkeypatch):
    reader = pytest.importorskip("grillo.reader")
    monkeypatch.setattr(reader.touchpad, "available", lambda: None)
    monkeypatch.setattr(reader.touchpad, "Touchpad", FakeTouchpad)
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


def test_the_touchpad_mode_enters_and_exits_with_the_same_key(language, reader_tp):
    l = reader_tp
    l.touchpad_mode()
    assert l.touchpad.active and l.keys.on_esc is not None
    assert l.voice.spoken[0] == _("Rotor on the touchpad, the mouse is frozen too. Escape to leave")
    if language == "it":  # anchor
        assert l.voice.spoken[0] == "Rotore sul touchpad, anche il mouse è fermo. Esc per uscire"
    tp = l.touchpad
    l.touchpad_mode()
    assert tp.off == 1 and l.touchpad is None and l.keys.on_esc is None
    assert l.voice.spoken[-1] == _("Normal touchpad")
    if language == "it":  # anchor
        assert l.voice.spoken[-1] == "Touchpad normale"


def test_the_touchpad_mode_exits_with_esc(language, reader_tp):
    l = reader_tp
    l.touchpad_mode()
    tp = l.touchpad
    l.keys.on_esc()                         # from the hook thread: the mouse is released at once, the rest is queued
    assert not tp.active and tp.off == 0
    _drain(l)
    assert tp.off == 1 and l.touchpad is None and l.keys.on_esc is None
    assert l.voice.spoken[-1] == _("Normal touchpad")
    if language == "it":  # anchor
        assert l.voice.spoken[-1] == "Touchpad normale"


def test_grillo_capital_t_unblocks_the_mouse_from_the_hook(language, reader_tp):
    # The Reader's thread may be stuck (UI Automation on a hung app): the mouse must not wait for it.
    l = reader_tp
    l.touchpad_mode()
    tp = l.touchpad
    l._on_command(False, False, 0x27, True)  # another command: the mode stays
    assert tp.active
    l._on_command(False, True, 0x54, False)  # Grillo+Shift+T, from the hook thread
    assert not tp.active and tp.off == 0
    _drain(l)
    assert tp.off == 1 and l.touchpad is None
    assert l.voice.spoken[-1] == _("Normal touchpad")
    if language == "it":  # anchor
        assert l.voice.spoken[-1] == "Touchpad normale"


def test_without_touchpad_mode_the_command_only_goes_in_the_queue(reader_tp):
    l = reader_tp
    l._on_command(False, True, 0x54, False)
    ev = l._q.get_nowait()
    assert ev[:4] == ("comando", False, True, 0x54) and ev[5] is False and l._q.empty()


def test_the_touchpad_mode_exits_if_the_thread_falls(language, reader_tp):
    l = reader_tp
    l.touchpad_mode()
    tp = l.touchpad
    tp.active = False                        # the touchpad has already put everything back by itself
    tp.on_crash()
    _drain(l)
    assert l.touchpad is None and l.keys.on_esc is None and tp.off == 1
    assert l.voice.spoken[-1] == _("Normal touchpad")
    if language == "it":  # anchor
        assert l.voice.spoken[-1] == "Touchpad normale"


def test_an_esc_or_a_fall_of_an_old_time_does_not_turn_off_the_new_one(reader_tp):
    l = reader_tp
    l.touchpad_mode()
    old_value, old_esc = l.touchpad, l.keys.on_esc
    l.touchpad_mode()                    # leaves
    l.touchpad_mode()                    # and comes back in
    new = l.touchpad
    old_value.on_crash()
    old_esc()
    _drain(l)
    assert l.touchpad is new and new.off == 0


def test_closing_the_reader_turns_off_the_touchpad(reader_tp):
    l = reader_tp
    l.touchpad_mode()
    tp = l.touchpad
    l.receivers = SimpleNamespace(close=lambda: None)
    l.voice.wait_for = lambda s: None
    l.closed = threading.Event()
    l.closing = threading.Event()
    l.close(from_outside=True)
    assert tp.off == 1 and l.touchpad is None


def test_the_touchpad_mode_not_available_says_so(language, reader_tp, monkeypatch):
    reader = pytest.importorskip("grillo.reader")
    monkeypatch.setattr(reader.touchpad, "available", lambda: _("Touchpad mode needs Windows 11"))
    reader_tp.touchpad_mode()
    assert reader_tp.voice.spoken == [_("Touchpad mode needs Windows 11")] and reader_tp.touchpad is None
    if language == "it":  # anchor
        assert reader_tp.voice.spoken == ["La modalità touchpad vuole Windows 11"]


def test_the_touchpad_mode_that_does_not_start_says_so(language, reader_tp, monkeypatch):
    reader = pytest.importorskip("grillo.reader")

    class Broken(FakeTouchpad):
        def turn_on(self):
            raise OSError("niente hook")

    monkeypatch.setattr(reader.touchpad, "Touchpad", Broken)
    reader_tp.touchpad_mode()
    assert reader_tp.voice.spoken == [_("Touchpad mode did not start")]
    if language == "it":  # anchor
        assert reader_tp.voice.spoken == ["La modalità touchpad non è partita"]
    assert reader_tp.touchpad is None and reader_tp.keys.on_esc is None


def test_the_fingers_go_through_the_queue_and_become_gestures(reader_tp, monkeypatch):
    l = reader_tp
    done = []
    for name in ("rotor_right", "rotor_left", "rotor_up", "rotor_down", "object_next",
                 "object_previous", "object_activate"):
        monkeypatch.setattr(l, sys.modules[type(l).__module__].commands.method(name),
                            lambda name=name: done.append(name), raising=False)
    l.rotor_context = lambda: "altro"
    l.touchpad_mode()
    # a finger sliding to the right, from the touchpad thread: queued, not at once
    l.touchpad.on_fingers({0: (0.2, 0.5)}, 1.0)
    l.touchpad.on_fingers({0: (0.6, 0.5)}, 1.1)
    l.touchpad.on_fingers({}, 1.2)
    assert done == []
    _drain(l)
    assert done == ["object_next"]
    for name in ("gira+", "gira-", "su", "giu", "sinistra", "doppio_tocco"):
        l._gesture(name)
    assert done[1:] == ["rotor_right", "rotor_left", "rotor_up", "rotor_down", "object_previous",
                         "object_activate"]
    l._gesture("tocco_due")
    assert l.voice.spoken[-1] == "[taci]"


def test_in_the_page_the_gestures_are_the_arrows_and_enter_of_navigation(reader_tp, monkeypatch):
    l = reader_tp
    quick_ones = []
    monkeypatch.setattr(l, "_quick", lambda ca, m, vk, t: quick_ones.append((ca, m, vk)), raising=False)
    l.rotor_context = lambda: "web"
    for name in ("destra", "sinistra", "doppio_tocco"):
        l._gesture(name)
    assert quick_ones == [(False, False, 0x28), (False, False, 0x26), (False, False, 0x0D)]


# --- Esc to the Reader only while the mode is on (keys.py) ---

def test_esc_goes_to_the_reader_only_if_asked(monkeypatch):
    module = pytest.importorskip("grillo.keys")
    t = module.Keys.__new__(module.Keys)
    passed, esc = [], []
    t.on_key = lambda vk, ch: passed.append(vk)
    t.on_command = lambda *a: None
    t.on_quick, t.quick_ones, t.also_injected, t.capture, t.on_release, t.on_esc = None, None, False, None, None, None
    t.grillo, t.grillo_name = module.GRILLO_KEYS["insert"]
    t._down, t._grillo, t._used, t._swallowed, t._last_stroke, t._leave = set(), 0, False, set(), (0, 0.0), 0
    monkeypatch.setattr(t, "_character", lambda vk, scan: "")

    def press(vk, down=True):
        return t._key(down, SimpleNamespace(vk=vk, flags=0, scan=0))

    assert not press(0x1B) and not press(0x1B, False)          # without the mode: Esc passes
    t.on_esc = lambda: esc.append(1)
    assert press(0x1B) and press(0x1B, False)                  # swallowed, the release too
    assert esc == [1]
    assert not press(0x41) and not press(0x41, False)          # the other keys pass
    press(0x11)
    assert not press(0x1B)                                     # Ctrl+Esc belongs to Windows
    assert esc == [1]


# --- the restore at Reader start and from the supervisor ---

def test_the_reader_puts_the_touchpad_back_before_starting(monkeypatch):
    reader = pytest.importorskip("grillo.reader_start")
    done = []

    class Stopped(Exception):
        pass

    def new_reader(*a, **k):
        done.append("lettore")
        raise Stopped

    kernel32 = SimpleNamespace(CreateMutexW=lambda *a: 1)
    monkeypatch.setattr(reader, "ctypes", SimpleNamespace(WinDLL=lambda *a, **k: kernel32, get_last_error=lambda: 0,
                                                           c_void_p=ctypes.c_void_p))
    monkeypatch.setattr(reader, "reader_present", lambda yes: False)
    monkeypatch.setattr(reader.receivers, "remove_registration", lambda: None)
    monkeypatch.setattr(reader.touchpad, "reset_if_needed", lambda: done.append("ripristino"))
    monkeypatch.setattr(reader, "Reader", new_reader)
    with pytest.raises(Stopped):
        reader.main()
    assert done == ["ripristino", "lettore"]


def test_the_reader_starts_even_if_the_restore_fails(monkeypatch):
    reader = pytest.importorskip("grillo.reader_start")
    done = []

    class Stopped(Exception):
        pass

    def broken():
        raise OSError("finto")

    def new_reader(*a, **k):
        done.append("lettore")
        raise Stopped

    kernel32 = SimpleNamespace(CreateMutexW=lambda *a: 1)
    monkeypatch.setattr(reader, "ctypes", SimpleNamespace(WinDLL=lambda *a, **k: kernel32, get_last_error=lambda: 0,
                                                           c_void_p=ctypes.c_void_p))
    monkeypatch.setattr(reader, "reader_present", lambda yes: False)
    monkeypatch.setattr(reader.receivers, "remove_registration", lambda: None)
    monkeypatch.setattr(reader.touchpad, "reset_if_needed", broken)
    monkeypatch.setattr(reader, "Reader", new_reader)
    with pytest.raises(Stopped):
        reader.main()
    assert done == ["lettore"]


@pytest.fixture
def supervisor(tp, monkeypatch):
    module = pytest.importorskip("grillo.supervisor")
    done = []
    monkeypatch.setattr(tp, "reset_if_needed", lambda: done.append("ripristino"))
    s = module.Supervisor.__new__(module.Supervisor)
    s.exit = threading.Event()
    s._round_at = __import__("time").monotonic()
    s.hub = SimpleNamespace(to_all=lambda msg: None)
    s._secure_lock, s.secure_notified = threading.Lock(), False
    s._say = lambda text: None
    s._send_pid = lambda: None
    s._tell_windows_soon = lambda who: None  # a thread of its own, which would look for what __init__ makes
    monkeypatch.setattr(module.aggiorna, "on_trial", lambda root: False)
    monkeypatch.setattr(module.aggiorna, "_root", lambda: None)
    return module, s, done


def test_the_supervisor_puts_the_touchpad_back_if_it_gives_up_on_the_core(supervisor):
    module, s, done = supervisor
    import time
    for who in ("interfaccia", "nucleo"):
        f = module.Child(who)
        f.process = SimpleNamespace(poll=lambda: 1)
        f.starts = [time.monotonic()] * (module.RESTARTS + 1)
        s.children = {who: f}
        s._look()
        assert f.give_up
    assert done == ["ripristino"]                             # only for the core


def test_the_supervisor_puts_the_touchpad_back_when_it_exits(supervisor):
    module, s, done = supervisor
    s.children = {"nucleo": module.Child("nucleo")}
    s.close()
    assert done == ["ripristino"]


def test_the_supervisor_restore_never_raises(supervisor, tp, monkeypatch):
    module, s, done = supervisor

    def broken():
        raise OSError("finto")

    monkeypatch.setattr(tp, "reset_if_needed", broken)
    module.reset_touchpad()
