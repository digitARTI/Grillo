# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della ricerca delle barre dei produttori (braille_hid.Cercatore._prova_produttori), con dispositivi
e driver finti: girano ovunque, con il thread di ricerca spento."""

from types import SimpleNamespace

import pytest

from grillo import braille_hid, braille_io, braille_vendors


class FakeDriver:
    """Un driver che fa quello che gli si dice: risponde, tace, trova la barra occupata, si perde subito."""
    outcome = "ok"
    created: list = []

    def __init__(self, t, on_gesture, on_lost, blinks=True):
        self.name, self.cells, self.closed = "Finta", 40, False
        FakeDriver.created.append(self)
        if FakeDriver.outcome == "occupata":
            raise OSError(32, "occupata")
        if FakeDriver.outcome == "muta":
            raise OSError("no response")
        if FakeDriver.outcome == "persa":
            on_lost(self)   # staccata mentre si collegava

    def close(self):
        self.closed = True


@pytest.fixture
def finder(monkeypatch):
    module = SimpleNamespace(NAME="Finto", DEVICES=[("hid", 0x1234, 0x0001), ("seriale", 0x0403, 0x6001)],
                             Driver=FakeDriver)
    found_ones = [braille_io.Found("hid", 0x1234, 0x0001, "hid-barra", "Barra finta", 0xFF00),
               braille_io.Found("hid", 0x046D, 0xC52B, "hid-mouse", "Mouse", 0x01),
               braille_io.Found("seriale", 0x0403, 0x6001, "COM7", "FTDI")]
    monkeypatch.setattr(braille_io, "hid_present", lambda skip=None, failed=None: [
        t for t in found_ones if t.kind == "hid" and t.where not in (skip or ())])
    monkeypatch.setattr(braille_io, "ports_present", lambda: ([t for t in found_ones if t.kind == "seriale"], []))
    monkeypatch.setattr(braille_hid, "paths", lambda: [t.where for t in found_ones if t.kind == "hid"])
    monkeypatch.setattr(braille_vendors, "driver", lambda: [module])
    FakeDriver.outcome, FakeDriver.created = "ok", []
    # Il thread di ricerca esce subito, anche su Windows: qui la ricerca la fanno le prove, un giro alla volta.
    monkeypatch.setattr(braille_hid, "sys", SimpleNamespace(platform="prova"))
    arrived = []
    c = braille_hid.Finder(arrived.append, vendors=True)
    return c, arrived


def test_the_bar_connects_and_the_generic_mouse_and_chips_are_not_touched(finder):
    c, arrived = finder
    assert c._try_vendors()
    assert c.bar is FakeDriver.created[0] and arrived == [("barra", c.bar)]
    assert len(FakeDriver.created) == 1   # né il mouse né il chip FTDI generico sono stati aperti


def test_a_busy_bar_is_said_once_and_retried_until_it_is_free(finder):
    c, arrived = finder
    FakeDriver.outcome = "occupata"
    for _ in range(5):
        assert not c._try_vendors()
    assert [m for m in arrived if m[0] == "barra_avviso"] == [
        ("barra_avviso", "La barra braille Barra finta è usata da un altro programma")]
    FakeDriver.outcome = "ok"
    assert c._try_vendors() and c.bar is not None


def test_a_bar_that_does_not_answer_is_retried_three_times_then_left(finder):
    c, _ = finder
    FakeDriver.outcome = "muta"
    for _ in range(5):
        c._try_vendors()
    assert len(FakeDriver.created) == 3
    assert "hid-barra" in c._discarded_vendors


def test_a_bar_lost_while_connecting_is_closed_and_not_kept(finder):
    c, arrived = finder
    FakeDriver.outcome = "persa"
    assert not c._try_vendors()
    assert c.bar is None and FakeDriver.created[0].closed and arrived == []


def test_a_search_stopped_while_connecting_closes_the_bar(finder, monkeypatch):
    c, arrived = finder
    real_init = FakeDriver.__init__

    def init_and_stop(self, *a, **k):
        real_init(self, *a, **k)
        c._stop.set()   # ferma() arriva mentre il driver si sta collegando

    monkeypatch.setattr(FakeDriver, "__init__", init_and_stop)
    assert not c._try_vendors()
    assert c.bar is None and FakeDriver.created[0].closed and arrived == []


def test_generic_chips_are_recognized_by_no_driver():
    t = braille_io.Found("seriale", 0x0403, 0x6001, "COM3")
    assert braille_vendors.for_device(t, braille_vendors.driver()) == []


def test_with_family_and_port_chosen_by_hand_that_port_is_tried_and_said_once(monkeypatch):
    monkeypatch.setattr(braille_hid, "sys", SimpleNamespace(platform="prova"))
    tried = []

    class Driver(FakeDriver):
        def __init__(self, t, *a, **k):
            tried.append((t.kind, t.where))
            super().__init__(t, *a, **k)

    module = SimpleNamespace(__name__="grillo.braille_vendors.eurobraille", NAME="Eurobraille", DEVICES=[],
                             Driver=Driver)
    monkeypatch.setattr(braille_vendors, "driver", lambda: [module])
    FakeDriver.outcome, FakeDriver.created = "muta", []
    arrived = []
    c = braille_hid.Finder(arrived.append, driver="eurobraille", port="com5")
    c._find()
    c._find()
    assert tried == [("seriale", "COM5"), ("seriale", "COM5")]
    assert [m for m in arrived if m[0] == "barra_avviso"] == [
        ("barra_avviso", "Nessuna barra Eurobraille risponde sulla porta COM5. Continuo a provare")]
    FakeDriver.outcome = "ok"
    c._find()
    assert c.bar is not None and arrived[-1] == ("barra", c.bar)


def test_a_bluetooth_bar_is_recognized_by_name_and_when_off_is_retried_every_so_often(finder, monkeypatch):
    c, arrived = finder
    bt = braille_io.Found("seriale", 0, 0, "COM9", "Esys 40 v2")
    bt.bluetooth = True
    module = SimpleNamespace(NAME="Eurobraille", DEVICES=[], BLUETOOTH_NAMES=("Esys",), Driver=FakeDriver)
    monkeypatch.setattr(braille_vendors, "driver", lambda: [module])
    monkeypatch.setattr(braille_io, "hid_present", lambda skip=None, failed=None: [])
    monkeypatch.setattr(braille_io, "ports_present", lambda: ([], [bt]))
    c._modules = None
    FakeDriver.outcome = "muta"                        # abbinata ma spenta
    c._try_vendors()
    c._try_vendors()
    assert len(FakeDriver.created) == 1                # la seconda volta aspetta: aprire la porta costa secondi
    assert "COM9" not in c._discarded_vendors              # non si lascia mai: la si può accendere dopo
    c._bt_after["COM9"] = 0.0
    FakeDriver.outcome = "ok"
    assert c._try_vendors() and c.bar is not None


def test_a_recognized_but_unsupported_bar_is_said_once(finder, monkeypatch):
    c, arrived = finder
    monkeypatch.setattr(braille_io, "usb_present", lambda: [(0x0F4E, 0x0111), (0x046D, 0xC52B)])
    for _ in range(4):
        c._usb_after = 0.0
        c._warn_unsupported()
    warnings = [m[1] for m in arrived if m[0] == "barra_avviso"]
    # Al primo giro no: una Focus recente compare un attimo come USB prima di essere una barra HID.
    assert len(warnings) == 1 and warnings[0].startswith("Hai collegato una barra Focus di Freedom Scientific")


def test_a_bluetooth_name_not_yet_readable_is_retried_later(finder, monkeypatch):
    c, arrived = finder
    bt = braille_io.Found("seriale", 0, 0, "COM9", "")
    bt.bluetooth = True
    monkeypatch.setattr(braille_io, "hid_present", lambda skip=None, failed=None: [])
    monkeypatch.setattr(braille_io, "ports_present", lambda: ([], [bt]))
    c._try_vendors()
    assert "COM9" not in c._discarded_vendors and c._bt_after["COM9"] > 0
