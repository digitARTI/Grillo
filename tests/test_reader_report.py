# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo+Shift+N in the reader: it only sends a message, with the window and the element it already knows. The window in
front is a fake, so these tests run everywhere."""

import json
from types import SimpleNamespace

import pytest

from grillo import command_gate, diagnosis

ELEMENT = {"nome": "Lettera a Luisa", "valore": "testo segreto", "aiuto": "aiutino", "tipo": 50004, "classe": "Edit",
           "pid": 70, "hwnd": 6, "rect": (1, 2, 3, 4), "colonne": ["Saldo"], "abilitato": True, "intervallo": None}
OURS, TRAY = 900, 901


class Channel:
    def __init__(self):
        self.sent = []

    def send(self, msg, data=b""):
        json.dumps(msg)
        self.sent.append(msg)
        return True


@pytest.fixture
def r(fake_reader, monkeypatch):
    """The reader on Windows, with the window 5 of the process 70 in front (r.front changes it)."""
    from grillo import reader

    fake_reader.channel, fake_reader.front = Channel(), 5
    fake_reader.grillo_pids = {77}
    fake_reader._last_element = dict(ELEMENT)
    monkeypatch.setattr(reader.platform, "MAC", False)
    monkeypatch.setattr(reader, "_foreground", lambda: fake_reader.front)
    monkeypatch.setattr(reader, "_window_pid", lambda w: 77 if w == OURS else 70 + w)
    monkeypatch.setattr(reader.desktop, "class_name", lambda w: "Shell_TrayWnd" if w == TRAY else "Notepad")
    monkeypatch.setattr(reader.events, "focus_now", lambda *a, **k: pytest.fail("a question to the program"), raising=False)
    fake_reader.voice.origin = 100.0  # when the key was pressed
    return fake_reader


def test_the_command_sends_the_window_and_the_masked_element(r):
    r.report_problem()
    (msg,) = r.channel.sent
    assert {k: v for k, v in msg.items() if k != "elemento"} == {
        "t": "segnala", "a": "supervisore", "modo": "tasto", "doppio": False, "hwnd": 5}
    assert msg["elemento"]["nome"] == "<15 characters>" and msg["elemento"]["tipo"] == 50004
    assert not [t for t in ("Luisa", "segreto", "aiutino", "Saldo") if t in json.dumps(msg)]
    assert r.voice.spoken == []  # the supervisor speaks


def test_without_an_element_it_goes_all_the_same(r):
    r._last_element = None
    r.report_problem()
    assert r.channel.sent[0]["elemento"] == {}


def test_two_presses_right_away_are_double(r):
    from grillo.reader import DOUBLE_PRESS

    r.report_problem()
    r.voice.origin += DOUBLE_PRESS * 0.9
    r.report_problem()
    r.voice.origin += DOUBLE_PRESS * 1.1
    r.report_problem()
    assert [m["doppio"] for m in r.channel.sent] == [False, True, False]


def test_the_first_press_is_never_double(r):
    r.voice.origin = 0.01  # a computer just started
    r.report_problem()
    assert r.channel.sent[0]["doppio"] is False


def test_alone_it_says_that_it_cannot(r):
    r.channel = None
    r.report_problem()
    assert r.voice.spoken[-1] == "La segnalazione di un problema funziona solo quando Grillo è avviato normalmente"


@pytest.fixture
def mac(r, monkeypatch):
    """The reader on the Mac, with the process 70 in front (r.signals.front changes it)."""
    from grillo import reader

    monkeypatch.setattr(reader.platform, "MAC", True)
    for name in ("_foreground", "_window_pid"):
        monkeypatch.setattr(reader, name, lambda *a: pytest.fail("a question to the app"))
    r.signals = SimpleNamespace(front=70)
    return r


def test_on_the_mac_the_message_has_the_process_and_nothing_is_asked(mac):
    """The number of a window means nothing in the process that collects, and asking it may wait for the app."""
    mac.report_problem()
    assert (mac.channel.sent[0]["modo"], mac.channel.sent[0]["hwnd"]) == ("tasto", 70)
    assert mac.channel.sent[0]["elemento"]["nome"] == "<15 characters>"


def test_on_the_mac_the_menu_reports_the_app_used_before_it(mac):
    mac._note_window()
    mac.signals.front, mac._last_element = 77, {"nome": "Segnala un problema", "tipo": 50011, "pid": 77}
    mac._note_window()
    mac._channel({"t": "segnala", "modo": "foto", "da": "supervisore", "richiesta": 3})
    (msg,) = mac.channel.sent
    assert (msg["hwnd"], msg["richiesta"], msg["elemento"]["classe"]) == (70, 3, "Edit")


def test_on_the_mac_without_notifications_it_goes_all_the_same(mac):
    mac.signals = None
    mac.report_problem()
    assert mac.channel.sent[0]["hwnd"] == 0


def test_it_is_a_command_that_only_reads_and_not_on_the_secure_desktop():
    assert "report_problem" in command_gate.READING and "report_problem" in command_gate.SECURE_REFUSED


def test_the_menu_reports_the_window_used_before_it(r):
    r._note_window()
    r.front, r._last_element = OURS, {"nome": "Segnala un problema", "tipo": 50007, "pid": 77}
    r._note_window()
    r._channel({"t": "segnala", "modo": "foto", "da": "supervisore", "richiesta": 3})
    (msg,) = r.channel.sent
    assert (msg["modo"], msg["hwnd"], msg["doppio"], msg["richiesta"]) == ("foto", 5, False, 3)
    assert msg["elemento"]["classe"] == "Edit"


def test_back_from_the_menu_its_item_is_not_the_element_of_the_window(r):
    menu = {"nome": "Impostazioni", "tipo": 50011, "pid": 77, "classe": "QMenu", "hwnd": 9}
    r._note_window()
    r._last_element = menu  # the window in front is already the one from before, the focus has not been read yet
    r._note_window()
    assert r._used == (5, ELEMENT)
    r.front = 8
    r._note_window()
    assert r._used == (8, None)


def test_the_notification_area_is_not_the_window_used(r):
    r._note_window()
    r.front = TRAY
    r._note_window()
    r.front = OURS
    r._note_window()
    r._channel({"t": "segnala", "modo": "registra"})
    assert r.channel.sent[0]["hwnd"] == 5 and r.channel.sent[0]["modo"] == "registra"


def test_the_last_window_follows_the_person(r):
    r._note_window()
    r.front = 8
    r._note_window()
    r.front = 0  # for a moment nothing is in front
    r._note_window()
    r._channel({"t": "segnala", "modo": "foto"})
    assert r.channel.sent[0]["hwnd"] == 8


@pytest.mark.parametrize("mode", ["tasto", "altro", None])
def test_another_mode_from_the_channel_is_ignored(r, mode):
    r._channel({"t": "segnala", "modo": mode})
    assert r.channel.sent == []


def test_the_reader_s_loop_remembers_the_window(r, monkeypatch):
    from grillo import reader

    seen = []
    monkeypatch.setattr(r, "_note_window", lambda: seen.append(1))
    monkeypatch.setattr(r, "_watch_turn", lambda now: r.closed.set())
    r._q.put(("esci",))
    monkeypatch.setitem(reader._JOBS, "esci", "_look_again")
    monkeypatch.setattr(r, "_look_again", lambda: None)
    r.voice.mark = lambda *a: None
    r._run()
    assert seen


def test_the_card_holds_only_simple_values():
    card = diagnosis.element_card({**ELEMENT, "boh": object(), "id_auto": "15"})
    assert card["id_auto"] == "15" and "rect" not in card and "boh" not in card and "intervallo" not in card
