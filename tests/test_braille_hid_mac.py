# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The HID displays on macOS (grillo/mac/hid.py): the report descriptor read by Grillo, the cells written, the keys
read, with a fake device. They run everywhere; no real display."""

import sys
import threading
import time
from types import SimpleNamespace

import pytest

from grillo import braille_hid as h
from grillo.mac import hid


def item(tag, value=None, size=None):
    """A short item of a report descriptor: its prefix without the size, and its value."""
    if value is None:
        return bytes([tag])
    size = size or (1 if value < 0x100 else 2 if value < 0x10000 else 4)
    return bytes([tag | {1: 1, 2: 2, 4: 3}[size]]) + value.to_bytes(size, "little")


PAGE, USAGE, USAGE_MIN, USAGE_MAX = 0x04, 0x08, 0x18, 0x28
SIZE, COUNT, REPORT, LOW, HIGH = 0x74, 0x94, 0x84, 0x14, 0x24
INPUT, OUTPUT, FEATURE, COLLECTION, END, PUSH, POP = 0x80, 0x90, 0xB0, 0xA0, 0xC0, 0xA4, 0xB4


def display(cells=4, rows=1, numbered=True):
    """A display of the standard: rows of cells, dots 1-8 and space, back and forward, a routing key for each cell."""
    def report(n):
        return item(REPORT, n) if numbered else b""

    out = item(PAGE, 0x41) + item(USAGE, 1) + item(COLLECTION, 1) + item(LOW, 0) + item(HIGH, 1)
    for row in range(rows):
        out += (report(row + 1) + item(USAGE, h.LINE) + item(COLLECTION, 2) + item(USAGE, h.CELL_8)
                + item(HIGH, 255, 2) + item(SIZE, 8) + item(COUNT, cells) + item(OUTPUT, 2) + item(END))
    out += report(9) + item(HIGH, 1) + item(SIZE, 1)
    out += item(USAGE_MIN, 0x201) + item(USAGE_MAX, 0x209) + item(COUNT, 9) + item(INPUT, 2)
    out += item(USAGE, 0x21A) + item(USAGE, 0x21B) + item(COUNT, 2) + item(INPUT, 2)
    out += item(COUNT, 5) + item(INPUT, 1)                                     # padding
    out += item(USAGE, h.ROUTING_1) + item(COLLECTION, 2) + item(USAGE, h.ROUTING_KEY) + item(COUNT, cells * rows)
    return out + item(INPUT, 2) + item(END) + item(END)


def test_the_rows_and_the_sizes_of_the_reports():
    d = hid.Descriptor(display(cells=40))
    assert d.braille()
    row, = d.values(h._OUTPUT)
    assert (row.ReportID, row.LinkUsage, row.u.UsageMin, row.ReportCount) == (1, h.LINE, h.CELL_8, 40)
    assert d.caps.OutputReportByteLength == 41 and d.caps.InputReportByteLength == 1 + 2 + 5


def test_without_report_numbers_the_sizes_still_count_the_byte_of_the_number():
    d = hid.Descriptor(display(cells=8, numbered=False))
    assert not d.numbered
    assert d.caps.OutputReportByteLength == 9 and d.caps.InputReportByteLength == 1 + 2 + 1


def test_a_keyboard_is_not_a_display():
    d = hid.Descriptor(item(PAGE, 1) + item(USAGE, 6) + item(COLLECTION, 1) + item(END))
    assert not d.braille()


def test_push_and_pop_long_items_and_a_cut_descriptor():
    d = hid.Descriptor(item(PAGE, 0x41) + item(USAGE, 1) + item(COLLECTION, 1) + item(SIZE, 8) + item(COUNT, 2)
                       + bytes([PUSH]) + item(SIZE, 1) + item(COUNT, 99) + bytes([POP]) + b"\xfe\x02\x00ab"
                       + item(USAGE, h.CELL_8) + item(OUTPUT, 2) + b"\x96\x01")
    assert d.values(h._OUTPUT)[0].ReportCount == 2


KEYBOARD_REPORT, LEDS = 7, 7


def keyboard(numbered=True):
    """A keyboard: eight modifiers, six keys, and the report of its lights."""
    number = item(REPORT, KEYBOARD_REPORT) if numbered else b""
    return (item(PAGE, 1) + item(USAGE, 6) + item(COLLECTION, 1) + number + item(PAGE, 7) + item(LOW, 0) + item(HIGH, 1)
            + item(USAGE_MIN, 0xE0) + item(USAGE_MAX, 0xE7) + item(SIZE, 1) + item(COUNT, 8) + item(INPUT, 2)
            + item(USAGE_MIN, 0) + item(USAGE_MAX, 0x65) + item(SIZE, 8) + item(COUNT, 6) + item(INPUT, 0)
            + item(PAGE, 8) + item(USAGE_MIN, 1) + item(USAGE_MAX, 5) + item(SIZE, 1) + item(COUNT, 8) + item(OUTPUT, 2)
            + item(END))


@pytest.mark.parametrize("descriptor", [keyboard() + display(cells=8), display(cells=8) + keyboard()])
def test_of_a_display_with_a_keyboard_only_the_part_of_the_display_counts(descriptor):
    d, alone = hid.Descriptor(descriptor), hid.Descriptor(display(cells=8))
    assert d.braille() and [r.ReportCount for r in d.values(h._OUTPUT)] == [8]
    assert len(d.buttons()) == len(alone.buttons())
    assert d.down(bytes([KEYBOARD_REPORT, 2, 4, 0, 0, 0, 0, 0])) is None
    assert d.size(hid.OUTPUT, 1) == 9


class FakeDevice:
    """What hid.Device does, without IOKit."""

    def __init__(self, descriptor):
        self.d = hid.Descriptor(descriptor)
        self.sent, self.released, self.fails = [], 0, False
        self.receive, self.gone = None, threading.Event()

    def send(self, report, kind=hid.OUTPUT):
        if self.fails:
            raise OSError("unplugged")
        self.sent.append(bytes(report))

    def read(self, receive, closed):
        self.receive = receive
        while not closed():
            if self.gone.wait(0.01):
                return False
        return True

    def release(self):
        self.released += 1


def wait(cond, seconds=3.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.005)
    return cond()


@pytest.fixture
def bar():
    made = []

    def make(**k):
        device, gestures, lost = FakeDevice(display(**k)), [], []
        b = hid.Bar("hid:1", device, "Finta", gestures.append, lost.append, blinks=False)
        made.append(b)
        assert wait(lambda: device.receive)
        return b, device, gestures, lost
    yield make
    for b in made:
        b.close()


def test_the_cells_are_written_in_the_report_of_their_row(bar):
    b, device, _, _ = bar(cells=3, rows=2)
    assert (b.cells, b.lines, b.columns) == (6, 2, 3)
    b.write([1, 2, 3, 4, 5, 6], None)
    assert wait(lambda: len(device.sent) == 2)
    assert device.sent == [bytes([1, 1, 2, 3]), bytes([2, 4, 5, 6])]


def test_without_report_numbers_the_first_byte_is_zero(bar):
    b, device, _, _ = bar(cells=3, numbered=False)
    b.write([7, 8, 9], 0)
    assert wait(lambda: device.sent)
    assert device.sent == [bytes([0, 7 | h.CURSOR, 8, 9])]


def test_dots_and_routing_keys_become_gestures(bar):
    _, device, gestures, _ = bar(cells=8)
    device.receive(bytes([9, 0b00000011, 0b00000001, 0]))     # dot 1, dot 2, space
    device.receive(bytes([9, 0, 0, 0]))
    assert gestures == [h.Gesture(frozenset({"punto1", "punto2", "spazio"}))]
    device.receive(bytes([9, 0, 0b00000100, 0]))              # forward
    device.receive(bytes([9, 0, 0, 0]))
    device.receive(bytes([9, 0, 0, 0b00100000]))              # the sixth cell
    device.receive(bytes([9, 0, 0, 0]))
    assert gestures[1:] == [h.Gesture(frozenset({"avanti"})), h.Gesture(frozenset(), (5,))]


def test_an_unplugged_display_is_lost_once_and_released(bar):
    b, device, _, lost = bar()
    device.gone.set()
    assert wait(lambda: device.released == 1)
    assert lost == [b]


def test_a_write_that_fails_loses_the_display(bar):
    b, device, _, lost = bar()
    device.fails = True
    b.write([1], None)
    assert wait(lambda: device.released == 1) and lost == [b]


def test_a_display_closed_by_grillo_is_released_and_not_lost(bar):
    b, device, _, lost = bar()
    b.close()
    assert wait(lambda: device.released == 1) and lost == []


def test_the_port_of_the_drivers_gives_and_takes_reports_as_on_windows(monkeypatch):
    device = FakeDevice(display(cells=8))
    device.vid, device.pid, device.product = 0x1234, 1, "Finta"
    monkeypatch.setattr(hid, "Device", lambda path: device)
    got = []
    p = hid.HidPort("hid:1", got.append)
    assert (p.vid, p.pid, p.product, p.write_size, p.read_size) == (0x1234, 1, "Finta", 9, 4)
    assert wait(lambda: device.receive)
    device.receive(bytes([9, 1]))
    assert got == [bytes([9, 1, 0, 0])] and p.wait_for(0.1)    # as long as the longest, like Windows
    p.write(bytes([1, 5]))
    assert device.sent == [bytes([1, 5, 0, 0, 0, 0, 0, 0, 0])]
    p.close()
    assert wait(lambda: device.released == 1)
    with pytest.raises(OSError):
        p.write(b"\1")


# What one types on the keyboard of a display, as its report brings it: never in the logs.
TYPED = bytes([KEYBOARD_REPORT, 2, 0x13, 0x04, 0x16, 0x16, 0x1A, 0x12])


def test_what_is_typed_on_the_keyboard_of_a_display_is_neither_read_nor_logged(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    device, gestures = FakeDevice(keyboard() + display(cells=8)), []
    b = hid.Bar("hid:1", device, "Mantis", gestures.append, lambda b: None, blinks=False)
    assert wait(lambda: device.receive)
    device.receive(TYPED)
    device.receive(bytes([KEYBOARD_REPORT]) + bytes(7))
    device.receive(bytes([9, 1, 0, 0]))
    device.receive(bytes([9, 0, 0, 0]))
    assert gestures == [h.Gesture(frozenset({"punto1"}))]
    b.close()
    other = FakeDevice(keyboard() + display(cells=8).replace(item(PAGE, 0x41), item(PAGE, 0x93)))
    other.vid, other.pid, other.product = 1, 1, "Finta"
    monkeypatch.setattr(hid, "Device", lambda path: other)
    got = []
    p = hid.HidPort("hid:1", got.append)
    assert wait(lambda: other.receive)
    other.receive(TYPED)
    other.receive(bytes([9, 1, 0, 0]))
    p.close()
    assert [r[0] for r in got] == [9]
    assert TYPED[1:].hex() not in caplog.text


@pytest.mark.parametrize("family, pid", [("baum", 0x0001), ("handytech", 0x0054), ("eurobraille", 0x1122)])
@pytest.mark.parametrize("numbered", [True, False])
def test_a_manufacturer_driver_writes_nothing_to_a_keyboard(monkeypatch, family, pid, numbered):
    import importlib

    from grillo import braille_io

    module = importlib.import_module(f"grillo.braille_vendors.{family}")
    device = FakeDevice(keyboard(numbered))
    device.vid, device.pid, device.product = 1, pid, "Tastiera"
    monkeypatch.setattr(hid, "Device", lambda path: device)
    monkeypatch.setattr(braille_io, "HidPort", hid.HidPort)
    monkeypatch.setattr(module, "HidPort", hid.HidPort, raising=False)
    for name in ("TIMEOUT", "WAIT"):
        monkeypatch.setattr(module, name, 0.01, raising=False)
    with pytest.raises(OSError):
        module.Driver(braille_io.Found("hid", 1, pid, "hid:1"), lambda g: None, lambda d: None)
    assert device.sent == [] and wait(lambda: device.released == 1)


def test_only_the_reports_of_the_descriptor_are_written(monkeypatch):
    device = FakeDevice(keyboard() + display(cells=8).replace(item(PAGE, 0x41), item(PAGE, 0x93)))
    device.vid, device.pid, device.product = 1, 1, "Finta"
    monkeypatch.setattr(hid, "Device", lambda path: device)
    p = hid.HidPort("hid:1", lambda r: None)
    for number in (0x42, LEDS):
        with pytest.raises(OSError):
            p.write(bytes([number, 1, 2]))
    p.write(bytes([1, 5]))
    assert [r[0] for r in device.sent] == [1]
    p.close()


@pytest.fixture
def registry(monkeypatch):
    """registry(name=[(page, usage), ...]): the HID devices present, the first pair the one macOS calls primary."""
    def fill(**devices):
        names = list(devices)
        monkeypatch.setattr(hid, "_each", lambda kind, look: [look(i + 1) for i in range(len(names))])
        monkeypatch.setattr(hid, "_path", lambda service: f"hid:{service}")
        monkeypatch.setattr(hid, "_service", lambda path: int(path[4:]))
        monkeypatch.setattr(hid, "_kit", lambda: (SimpleNamespace(IOObjectRelease=lambda s: 0),) * 3)
        monkeypatch.setattr(hid, "_text", lambda service, name: names[service - 1] if name == "Product" else "")
        monkeypatch.setattr(hid, "_number", lambda service, name: devices[names[service - 1]][0][0]
                            if name == "PrimaryUsagePage" else 1)
        monkeypatch.setattr(hid, "_pairs", lambda service: devices[names[service - 1]], raising=False)
    return fill


def test_a_display_with_a_keyboard_is_found(registry):
    registry(mantis=[(1, 6), (0x0C, 1), (0x41, 1)], tastiera=[(1, 6), (0x0C, 1)])
    assert hid.display_name("hid:1") == "mantis" and hid.display_name("hid:2") is None


def test_the_manufacturers_drivers_do_not_see_keyboards(registry):
    """One with something else beside is seen, as on Windows: of it only the something else is written and read."""
    registry(tastiera=[(1, 6)], telecomando=[(0x0C, 1)], mouse=[(1, 2), (1, 1)], mantis=[(1, 6), (0x41, 1)],
             tastiera_con_altro=[(1, 6), (0xFF00, 1)], brailliant=[(1, 6), (0x93, 1)], baum=[(0xFF00, 1)],
             barra=[(0x41, 1)], due=[(0x41, 1), (0xFF00, 1), (0x93, 1)])
    assert [(t.name, t.page) for t in hid.present()] == [
        ("mantis", 0x41), ("tastiera_con_altro", 0xFF00), ("brailliant", 0x93), ("baum", 0xFF00), ("barra", 0x41),
        ("due", 0x93)]


@pytest.mark.parametrize("result, errno", [(0xE00002C5, 32), (0xE00002E2, 1)])
def test_a_display_held_by_another_program_is_told_from_one_not_permitted(result, errno):
    assert hid.error(result, "x").errno == errno


# --- the search ---------------------------------------------------------------------------------

@pytest.fixture
def finder(monkeypatch):
    monkeypatch.setattr(h, "sys", SimpleNamespace(platform="prova"))   # the search thread ends at once
    monkeypatch.setattr(h, "MAC", True)
    monkeypatch.setattr(h, "paths", lambda: ["hid:mouse", "hid:barra"])
    monkeypatch.setattr(hid, "display_name", lambda p: "Orbit" if p == "hid:barra" else None)
    sent = []
    return h.Finder(sent.append), sent


def test_the_search_connects_the_standard_display(finder, monkeypatch):
    c, sent = finder
    device = FakeDevice(display())
    monkeypatch.setattr(hid, "Device", lambda path: device)
    c._find()
    assert sent == [("barra", c.bar)] and c.bar.name == "Orbit" and c._discarded == {"hid:mouse"}
    c.stop()


def test_a_display_held_by_voiceover_is_said_once_then_taken(finder, monkeypatch):
    c, sent = finder

    def busy(path):
        raise hid.error(0xE00002C5, path)
    monkeypatch.setattr(hid, "Device", busy)
    c._find()
    c._find()
    assert len(sent) == 1 and sent[0][0] == "barra_avviso" and "Orbit" in sent[0][1]
    monkeypatch.setattr(hid, "Device", lambda path: FakeDevice(display()))
    c._find()
    assert sent[-1] == ("barra", c.bar)
    c.stop()


def test_a_display_macos_does_not_permit_is_said_once(finder, monkeypatch):
    c, sent = finder

    def denied(path):
        raise hid.error(0xE00002E2, path)
    monkeypatch.setattr(hid, "Device", denied)
    c._find()
    c._find()
    assert len(sent) == 1 and sent[0][0] == "barra_avviso" and "Orbit" in sent[0][1]
    monkeypatch.setattr(hid, "Device", lambda path: FakeDevice(display()))
    c._find()     # given the permission
    assert sent[-1] == ("barra", c.bar)
    c.stop()


def test_a_manufacturer_display_macos_does_not_permit_is_said_once(finder, monkeypatch):
    from grillo import braille_io

    c, sent = finder

    def denied(*a):
        raise hid.error(0xE00002E2, "x")
    module = SimpleNamespace(NAME="Baum", DEVICES=[("hid", 1, 2)], Driver=denied, __name__="x.baum")
    c._modules = [module]
    monkeypatch.setattr(braille_io, "ports_present", lambda: ([], []))
    monkeypatch.setattr(braille_io, "hid_present", lambda skip, failed: [braille_io.Found("hid", 1, 2, "hid:barra", "Conny")])
    for _n in range(5):
        c._try_vendors()
    assert len(sent) == 1 and "Conny" in sent[0][1] and "hid:barra" not in c._discarded_vendors


# --- closing ------------------------------------------------------------------------------------

class SlowDisplay:
    """A driver whose closing waits: for a write that does not end, or for the pause its displays want."""

    def __new__(cls, end):
        from grillo import braille_io

        class Slow(braille_io.DisplayDriver):
            off = False

            def _turn_off(self):
                end.wait(5)
                self.off = True
        return Slow(lambda g: None, lambda d: None)


def test_a_display_slow_to_close_does_not_hold_the_reader(monkeypatch):
    from grillo import braille_io

    monkeypatch.setattr(braille_io, "MAC", True)
    end = threading.Event()
    d = SlowDisplay(end)
    began = time.monotonic()
    d.close()
    assert time.monotonic() - began < 0.15 and not d.off
    assert not braille_io.wait_closed(0.05)      # who needs the display free waits for it
    end.set()
    assert braille_io.wait_closed(2) and d.off


def test_waiting_while_a_display_begins_to_close(monkeypatch):
    from grillo import braille_io

    begun = threading.Event()

    class SlowStart(threading.Thread):
        def start(self):
            begun.set()
            time.sleep(0.1)
            super().start()
    monkeypatch.setattr(braille_io, "MAC", True)
    end = threading.Event()
    end.set()
    d = SlowDisplay(end)
    closing = threading.Thread(target=d.close, daemon=True)
    monkeypatch.setattr(braille_io, "threading", SimpleNamespace(Thread=SlowStart, current_thread=threading.current_thread))
    closing.start()
    assert begun.wait(2) and braille_io.wait_closed(2) and d.off


class StuckDevice(FakeDevice):
    """Its writes do not end until `free` is set."""

    def __init__(self, descriptor):
        super().__init__(descriptor)
        self.free, self.vid, self.pid, self.product = threading.Event(), 1, 2, "Finta"

    def send(self, report, kind=hid.OUTPUT):
        super().send(report, kind)
        self.free.wait(20)


def _opened(monkeypatch):
    opened = []

    def device(path):
        opened.append(StuckDevice(display(rows=2)))
        return opened[-1]
    monkeypatch.setattr(hid, "Device", device)
    return opened


def test_a_display_with_a_stuck_write_is_not_opened_again(finder, monkeypatch):
    """Three changes of the settings, or three Grillo+F5, left three writers on the same display."""
    from grillo import braille_io

    c, _sent = finder
    opened = _opened(monkeypatch)
    c._find()
    c.bar.write([1] * 8, None)
    assert wait(lambda: opened[0].sent)
    c.stop()
    for _n in range(2):
        sent = []
        again = h.Finder(sent.append)
        again._find()
        again.stop()
        assert len(opened) == 1 and not sent
    assert not braille_io.wait_closed(0.05)
    opened[0].free.set()
    assert braille_io.wait_closed(2) and opened[0].released == 1
    assert len(opened[0].sent) == 1              # the second row, by now old, is not sent
    again = h.Finder(sent.append)
    again._find()
    assert len(opened) == 2 and sent == [("barra", again.bar)]
    opened[1].free.set()
    again.stop()
    assert braille_io.wait_closed(2)


def test_a_manufacturer_display_with_a_stuck_write_is_not_opened_again(finder, monkeypatch):
    from grillo import braille_io

    c, sent = finder
    monkeypatch.setattr(braille_io, "MAC", True)
    opened = _opened(monkeypatch)

    class Driver(braille_io.DisplayDriver):
        cells = 8

        def __init__(self, t, *a):
            super().__init__(*a)
            self._convert = hid.HidPort(t.where, lambda r: None)
            self._start()

        def _send(self, cells):
            for row in (1, 2):
                self._convert.write(bytes([row, *cells[:4]]))

        def _turn_off(self):
            self._convert.write(bytes([1, 0xEE]))     # its goodbye
            self._convert.close()
    module = SimpleNamespace(NAME="Baum", DEVICES=[("hid", 1, 2)], Driver=Driver, __name__="x.baum")
    monkeypatch.setattr(braille_io, "ports_present", lambda: ([], []))
    monkeypatch.setattr(braille_io, "hid_present", lambda skip, failed: [braille_io.Found("hid", 1, 2, "hid:barra", "Conny")])
    c._modules = [module]
    assert c._try_vendors()
    c.bar.write([1] * 8, None)
    assert wait(lambda: opened[0].sent)
    c.stop()
    sent.clear()
    again = h.Finder(sent.append)
    again._modules = [module]
    for _n in range(4):
        again._try_vendors()
    assert len(opened) == 1 and not sent and not again._discarded_vendors
    opened[0].free.set()
    assert braille_io.wait_closed(2) and opened[0].released == 1
    assert [r[:2] for r in opened[0].sent] == [b"\1\1", b"\1\xee"]
    assert again._try_vendors() and len(opened) == 2
    opened[1].free.set()
    again.stop()
    assert braille_io.wait_closed(2)


def test_a_standard_display_counts_as_closed_only_when_released(finder, monkeypatch):
    from grillo import braille_io

    class Slow(FakeDevice):
        def read(self, receive, closed):
            super().read(receive, closed)
            time.sleep(0.3)          # the run loop looks up twice a second
            return True
    c, _sent = finder
    device = Slow(display())
    monkeypatch.setattr(hid, "Device", lambda path: device)
    c._find()
    c.stop()
    assert not braille_io.wait_closed(0.05) and device.released == 0
    assert braille_io.wait_closed(2) and device.released == 1


@pytest.mark.skipif(sys.platform == "win32", reason="le porte del Mac")
def test_a_serial_port_is_not_opened_again_before_it_is_closed(monkeypatch):
    import serial

    from grillo import braille_io

    monkeypatch.setattr(braille_io, "MAC", True)
    let_go, log = threading.Event(), []

    class Port:
        def __init__(self, *a, **k):
            log.append("open")

        def read(self, n):
            time.sleep(0.01)
            return b""

        def cancel_read(self):
            pass

        def cancel_write(self):
            log.append("write freed")

        def close(self):
            let_go.wait(5)
            log.append("closed")
    monkeypatch.setattr(serial, "Serial", Port)
    first = braille_io.SerialPort("/dev/cu.Finta", lambda b: None)
    first.close()
    with pytest.raises(OSError):
        braille_io.SerialPort("/dev/cu.Finta", lambda b: None)
    let_go.set()
    braille_io.SerialPort("/dev/cu.Finta", lambda b: None).close()
    assert log[:4] == ["open", "write freed", "closed", "open"]
    assert braille_io.wait_closed(2)


def test_the_next_search_waits_for_the_display_to_be_free(finder, monkeypatch):
    from grillo import braille_io

    c, _sent = finder
    order = []
    monkeypatch.setattr(h, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(braille_io, "wait_closed", lambda seconds: order.append("closed") or True, raising=False)
    monkeypatch.setattr(c, "_find", lambda: order.append("search") or c._stop.set())
    monkeypatch.setattr(c, "_warn_unsupported", lambda: None)
    c._run()
    assert order == ["closed", "search"]


@pytest.mark.skipif(sys.platform != "darwin", reason="serve macOS")
def test_the_real_devices_of_this_mac_are_listed():
    from grillo import braille_io

    assert all(p.startswith("hid:") for p in hid.paths())
    assert isinstance(hid.present(), list) and isinstance(braille_io.usb_present(), list)
    for pairs, primary in hid._each("IOHIDDevice", lambda s: (
            hid._property(s, "DeviceUsagePairs", lambda a: a.count()) and hid._pairs(s),
            (hid._number(s, "PrimaryUsagePage"), hid._number(s, "PrimaryUsage")))):
        assert pairs and primary in pairs
    for t in hid.present():
        assert isinstance(t.vid, int) and isinstance(t.name, str) and t.where in hid.paths()


# --- serial ports ---------------------------------------------------------------------------------

def _ports(monkeypatch, *ports):
    from serial.tools import list_ports

    from grillo import braille_io

    monkeypatch.setattr(braille_io, "MAC", True)
    monkeypatch.setattr(list_ports, "comports", lambda: [SimpleNamespace(**{
        "vid": None, "pid": None, "product": None, "description": "n/a", "hwid": "n/a", **p}) for p in ports])
    return braille_io.ports_present()


def test_the_ports_of_the_mac_usb_and_bluetooth(monkeypatch):
    from grillo import braille_vendors

    usb, bt = _ports(monkeypatch, {"device": "/dev/cu.usbmodem1", "vid": 0x1C71, "pid": 0xC005, "product": "Brailliant"},
                     {"device": "/dev/cu.Bluetooth-Incoming-Port"}, {"device": "/dev/cu.debug-console"},
                     {"device": "/dev/cu.OrbitReader20123"}, {"device": "/dev/cu.Esys-40-SerialPort"})
    assert [(t.vid, t.where) for t in usb] == [(0x1C71, "/dev/cu.usbmodem1")]
    assert [(t.where, t.bluetooth) for t in bt] == [("/dev/cu.OrbitReader20123", True), ("/dev/cu.Esys-40-SerialPort", True)]
    found = [[m.NAME for m in braille_vendors.for_device(t, braille_vendors.driver())] for t in bt]
    assert [len(x) for x in found] == [1, 1] and found[0] != found[1]


def test_a_port_of_the_mac_keeps_its_case(finder):
    assert h.Finder(lambda m: None, driver="baum", port="/dev/cu.OrbitReader20").port == "/dev/cu.OrbitReader20"
    assert h.Finder(lambda m: None, driver="baum", port="com5").port == "COM5"


def test_the_port_setting_on_each_system():
    from grillo import settings

    mac, windows = (settings._schema(p)["braille.port"] for p in ("darwin", "win32"))
    assert mac.convert("/dev/cu.OrbitReader20")[0] == "/dev/cu.OrbitReader20" and not mac.windows_only
    assert mac.convert("AUTO")[0] == "auto" and windows.convert("com7")[0] == "COM7"
    assert mac.convert("com7")[0] == "COM7"     # settings copied from Windows stay as they are
    with pytest.raises(ValueError):
        windows.convert("/dev/cu.OrbitReader20")
