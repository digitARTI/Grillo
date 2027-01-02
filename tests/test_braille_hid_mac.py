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


@pytest.mark.skipif(sys.platform != "darwin", reason="serve macOS")
def test_the_real_devices_of_this_mac_are_listed():
    from grillo import braille_io

    assert all(p.startswith("hid:") for p in hid.paths())
    assert isinstance(hid.present(), list) and isinstance(braille_io.usb_present(), list)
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
