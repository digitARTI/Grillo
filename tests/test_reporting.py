# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""reporting.py: when a report starts, stops and what is said. The process, the clock and the voice are fakes."""

import json
import queue
import threading
import time

import pytest

from grillo import reporting, supervisor
from grillo.i18n import _

ELEMENT = {"nome": "<14 characters>", "tipo": 50004}
ANSWER = {"ok": True, "where": "desktop", "name": "Segnalazione.txt", "clipboard": True, "texts": False}


class FakeProcess:
    """report_run: it answers when the test wants; kill() and a closed stdin are remembered."""

    def __init__(self, request):
        self.request, self.stopped, self.closed, self.killed = request, False, False, False
        self.answers_on_close = None
        self._out = queue.Queue()
        self.stdin = self.stdout = self

    def write(self, data):
        self.stopped = self.stopped or data == b"stop\n"

    def flush(self):
        pass

    def close(self):
        self.closed = True
        if self.answers_on_close is not None:
            self.answer(self.answers_on_close)

    def readline(self, size=-1):
        return self._out.get()

    def answer(self, what):
        self._out.put(what if isinstance(what, bytes) else json.dumps(what).encode() + b"\n")

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed = True
        self._out.put(b"")


@pytest.fixture
def r(monkeypatch):
    """A Reporter with its fakes: said, started, time (r.now)."""
    started, said = [], []

    def start(request):
        started.append(FakeProcess(request))
        return started[-1]

    r = reporting.Reporter(said.append, start, lambda: r.now)
    r.now, r.started, r.said = 100.0, started, said
    return r


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    assert condition()


PREPARING = _("Preparing the report, stay in this window.")
STARTED = _("Recording started. Do again what does not work, then press Grillo plus Shift plus N again.")
STILL = _("I am still preparing the report.")
FAILED = _("I could not prepare the report.")
SAVED = _("Report saved on the Desktop. To send it, open the chat and press Control plus V.")


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    """The sentences are those of Windows, unless a test says otherwise."""
    monkeypatch.setattr(reporting, "MAC", False)


def test_the_phrases_are_in_italian():
    assert PREPARING == "Preparo la segnalazione, resta in questa finestra."
    assert STARTED == ("Registrazione avviata. Rifai quello che non funziona, poi premi di nuovo Grillo più Maiuscolo "
                       "più N.")
    assert STILL == "Sto ancora preparando la segnalazione."
    assert FAILED == "Non sono riuscito a preparare la segnalazione."
    assert SAVED == "Segnalazione salvata sul Desktop. Per inviarla, apri la chat e premi Control più V."
    assert _("Recording stopped after five minutes.") == "Registrazione fermata dopo cinque minuti."


def test_one_press_is_a_photograph(r):
    r.press(5, ELEMENT, False)
    assert r.said == [PREPARING]
    assert r.started[0].request == {"mode": "photo", "hwnd": 5, "element": ELEMENT}
    r.started[0].answer(ANSWER)
    until(lambda: r.said == [PREPARING, SAVED])
    r.press(6, ELEMENT, False)
    assert len(r.started) == 2


def test_two_presses_are_a_recording_and_the_photograph_leaves_nothing(r):
    r.press(5, ELEMENT, False)
    r.press(5, ELEMENT, True)
    assert r.started[0].killed and r.started[1].request["mode"] == "record"
    time.sleep(0.1)
    assert r.said == [PREPARING, STARTED]  # not "I could not" for the photograph stopped on purpose


def test_a_third_press_right_away_does_not_stop_the_recording(r):
    r.press(5, ELEMENT, False)
    r.press(5, ELEMENT, True)
    r.now += 0.9
    r.press(5, ELEMENT, True)
    assert not r.started[1].stopped and len(r.started) == 2 and r.said == [PREPARING, STARTED]
    r.now += 0.2
    r.press(5, ELEMENT, False)
    assert r.started[1].stopped
    r.started[1].answer(ANSWER)
    until(lambda: r.said[-1] == SAVED)
    assert len(r.started) == 2


def test_a_press_while_it_is_saving_starts_nothing(r):
    r.press(5, ELEMENT, False)
    r.now += 3
    r.press(5, ELEMENT, False)
    assert r.said[-1] == STILL and len(r.started) == 1
    r.record(5, ELEMENT)
    assert r.said[-1] == STILL and len(r.started) == 1


def test_a_press_after_the_end_of_the_recording_starts_nothing(r):
    r.record(5, ELEMENT)
    r.now += 10
    r.press(5, ELEMENT, False)
    r.press(5, ELEMENT, True)
    assert r.said[-1] == STILL and len(r.started) == 1 and not r.started[0].killed


def test_the_recording_from_the_menu(r):
    r.record(5, ELEMENT)
    assert r.said == [STARTED] and r.started[0].request["mode"] == "record"
    r.now += 5
    r.record(5, ELEMENT)
    assert r.started[0].stopped


def test_five_minutes_stop_the_recording(r):
    r.record(5, ELEMENT)
    r.now += 299
    r.look()
    assert not r.started[0].stopped
    r.now += 1
    r.look()
    r.look()
    assert r.started[0].stopped and r.said == [STARTED, _("Recording stopped after five minutes.")]


@pytest.mark.parametrize("answer", [b"", b"nonsense\n", b"[]\n", {"ok": False, "error": "OSError"}])
def test_a_process_that_fails_is_said(r, answer):
    r.press(5, ELEMENT, False)
    r.started[0].answer(answer)
    until(lambda: r.said == [PREPARING, FAILED])
    r.press(5, ELEMENT, False)
    assert len(r.started) == 2


def test_a_process_that_does_not_start_is_said(monkeypatch):
    said = []

    def start(request):
        raise OSError("no")

    r = reporting.Reporter(said.append, start, time.monotonic)
    r.press(5, ELEMENT, False)
    assert said[-1] == FAILED
    r.record(5, ELEMENT)
    assert said[-1] == FAILED


def test_a_silent_photograph_is_closed(r):
    r.press(5, ELEMENT, False)
    r.now += 49
    r.look()
    assert not r.started[0].killed
    r.now += 2
    r.look()
    assert r.started[0].killed and r.said == [PREPARING, FAILED]
    time.sleep(0.1)
    assert r.said == [PREPARING, FAILED]


def test_a_recording_silent_after_the_end_is_closed(r):
    r.record(5, ELEMENT)
    r.now += 100
    r.press(5, ELEMENT, False)
    r.now += 29
    r.look()
    assert not r.started[0].killed
    r.now += 2
    r.look()
    assert r.started[0].killed and r.said[-1] == FAILED


def test_closing_lets_the_process_save(r):
    r.record(5, ELEMENT)
    r.started[0].answers_on_close = ANSWER
    begin = time.monotonic()
    r.close()
    assert r.started[0].closed and not r.started[0].killed and time.monotonic() - begin < 1
    assert r.said == [STARTED]
    r.press(5, ELEMENT, False)
    assert len(r.started) == 1  # Grillo is closing


@pytest.fixture
def ours(tmp_path, monkeypatch):
    """Grillo's own folder of the reports, with one in it."""
    folder = tmp_path / "segnalazioni"
    folder.mkdir()
    (folder / ANSWER["name"]).write_text("x")
    monkeypatch.setattr(reporting.report, "folders", lambda: [(tmp_path, "desktop"), (folder, "grillo")])
    return folder


def _closed_while_saving(r, **change):
    r.record(5, ELEMENT)
    r.started[-1].answers_on_close = {**ANSWER, **change}
    r.close()


def test_a_report_saved_in_grillo_s_folder_while_closing_is_said_once_at_the_next_start(r, ours):
    _closed_while_saving(r, where="grillo")
    assert r.said == [STARTED]
    assert reporting.saved_while_closing() == ("Mentre Grillo si chiudeva ho salvato la segnalazione nella cartella segnalazioni, "
                                               "dentro quella di Grillo. Il file si chiama Segnalazione.txt.")
    assert reporting.saved_while_closing() == ""
    assert [f.name for f in ours.iterdir()] == [ANSWER["name"]]


@pytest.mark.parametrize("change", [{"where": "desktop"}, {"where": "grillo", "ok": False}])
def test_nothing_to_say_at_the_next_start(r, ours, change):
    _closed_while_saving(r, **change)
    assert reporting.saved_while_closing() == ""


@pytest.mark.parametrize("content", [b"", b"\xff", b"gone.txt", b"../elsewhere.txt", b"x" * 10_000])
def test_a_note_that_is_not_ours_says_nothing(ours, content):
    (ours.parent / "elsewhere.txt").write_text("x")
    (ours / reporting.TO_SAY).write_bytes(content)
    assert reporting.saved_while_closing() == ""
    assert not (ours / reporting.TO_SAY).exists()


def test_closing_does_not_wait_for_ever(r, monkeypatch):
    monkeypatch.setattr(reporting, "CLOSE_WAIT", 0.2)
    r.record(5, ELEMENT)
    begin = time.monotonic()
    r.close()
    assert r.started[0].killed and time.monotonic() - begin < 1


def test_closing_with_nothing_to_do(r):
    r.close()
    assert r.said == []


@pytest.mark.parametrize("change, expected", [
    ({}, "Segnalazione salvata sul Desktop. Per inviarla, apri la chat e premi Control più V."),
    ({"where": "documents"}, "Segnalazione salvata in Documenti. Per inviarla, apri la chat e premi Control più V."),
    ({"where": "grillo"}, "Segnalazione salvata nella cartella di Grillo. Per inviarla, apri la chat e premi Control più V."),
    ({"clipboard": False}, "Segnalazione salvata sul Desktop. Il file si chiama Segnalazione.txt."),
    ({"texts": True}, "Segnalazione salvata sul Desktop. Per inviarla, apri la chat e premi Control più V. I diari contengono "
                      "testi dello schermo: rileggi tutto prima di inviare.")])
def test_what_is_said_at_the_end(change, expected):
    assert reporting.outcome({**ANSWER, **change}) == expected


# --- from the menu: the reader knows the window -----------------------------------------------------

def test_the_menu_does_not_wait_for_a_reader_that_does_not_answer(r):
    r.asked("photo")
    r.now += 1
    r.look()
    assert r.started == []
    r.now += 1.5
    r.look()
    assert r.started[0].request == {"mode": "photo", "hwnd": 0, "element": {}}
    r.look()
    assert len(r.started) == 1


def test_the_answer_of_the_reader_counts_once(r):
    r.asked("record")
    r.record(5, ELEMENT)
    r.now += 5
    r.look()
    assert len(r.started) == 1 and not r.started[0].stopped


# --- in the supervisor ------------------------------------------------------------------------------

class Hub:
    def __init__(self, linked=("nucleo", "interfaccia")):
        self.links, self.sent = linked, []

    def send(self, who, msg, data=b""):
        self.sent.append((who, msg))
        return who in self.links


@pytest.fixture
def sup(monkeypatch):
    s = supervisor.Supervisor.__new__(supervisor.Supervisor)
    s.hub, s.children, calls = Hub(), {}, []
    s.calls = calls

    class Fake:
        press = staticmethod(lambda *a: calls.append(("press", *a)))
        record = staticmethod(lambda *a: calls.append(("record", *a)))
        asked = staticmethod(lambda *a: calls.append(("asked", *a)) or 7)
        answered = staticmethod(lambda number: number == 7)

    s.reporter = Fake
    monkeypatch.setattr(supervisor.sys, "platform", "win32")
    return s


def message(mode, **more):
    return {"t": "segnala", "a": "supervisore", "modo": mode, "doppio": False, "hwnd": 5, "elemento": ELEMENT, **more}


def test_the_message_of_the_reader(sup):
    sup._message("nucleo", message("tasto"), b"")
    sup._message("nucleo", message("tasto", doppio=True), b"")
    sup._message("nucleo", message("foto", richiesta=7), b"")
    sup._message("nucleo", message("registra", richiesta=7), b"")
    assert sup.calls == [("press", 5, ELEMENT, False), ("press", 5, ELEMENT, True), ("press", 5, ELEMENT, False),
                         ("record", 5, ELEMENT)]


@pytest.mark.parametrize("wrong", [{"modo": "altro"}, {"modo": None}, {"hwnd": "5"}, {"hwnd": True}, {"hwnd": -1},
                                   {"elemento": "x"}, {"elemento": None}, {"doppio": "yes"}])
def test_a_wrong_message_starts_nothing(sup, wrong):
    sup._message("nucleo", message("tasto", **{k: v for k, v in wrong.items() if k != "modo"}) | wrong, b"")
    assert sup.calls == []


def test_the_menu_asks_the_reader_for_the_window(sup):
    sup._message("interfaccia", {"t": "segnala", "modo": "registra"}, b"")
    assert sup.calls == [("asked", "record")]
    assert sup.hub.sent == [("nucleo", {"t": "segnala", "modo": "registra", "richiesta": 7})]


@pytest.mark.parametrize("number", [6, None, "7"])
def test_an_expired_answer_of_the_reader_is_thrown_away(sup, number):
    sup._message("nucleo", message("registra", richiesta=number), b"")
    assert sup.calls == []


def test_nobody_else_can_ask(sup):
    sup._message("assistente", message("tasto"), b"")
    assert sup.calls == []


@pytest.mark.parametrize("system, works", [("darwin", True), ("linux", False)])
def test_on_the_mac_too(sup, monkeypatch, system, works):
    monkeypatch.setattr(supervisor.sys, "platform", system)
    sup._message("nucleo", message("tasto"), b"")
    assert bool(sup.calls) is works


@pytest.mark.parametrize("where, place", [("desktop", "on the Desktop"), ("documents", "in Documents"),
                                          ("grillo", "in Grillo's folder")])
def test_on_the_mac_the_keys_are_those_of_the_mac(monkeypatch, where, place):
    monkeypatch.setattr(reporting, "MAC", True)
    monkeypatch.setattr(reporting, "_", lambda text: text)
    monkeypatch.setattr(reporting, "pgettext", lambda context, text: text)
    said = reporting.outcome({"where": where, "name": "a.txt", "clipboard": True})
    assert said == f"Report saved {place}. To send it, open the chat and press Command plus V."
    assert reporting.outcome({"where": where, "name": "a.txt"}) == f"Report saved {place}. The file is called a.txt."


def test_on_the_mac_in_italian_the_desktop_is_the_scrivania(monkeypatch):
    monkeypatch.setattr(reporting, "MAC", True)
    for answer in ({"clipboard": True}, {"clipboard": False}):
        assert reporting.outcome({"where": "desktop", "name": "a.txt", **answer}).startswith(
            "Segnalazione salvata sulla Scrivania.")
    assert "premi Comando più V" in reporting.outcome({"where": "desktop", "clipboard": True})


def test_the_process_is_grillo_s_own_python(sup, monkeypatch):
    started = {}

    class Popen:
        def __init__(self, command, **k):
            import io

            started.update(command=command, **k)
            self.stdin = self
            self.sent = b""
            self.stdout = io.BytesIO()

        def write(self, data):
            started["line"] = data

        def flush(self):
            pass

    monkeypatch.setattr(supervisor.subprocess, "Popen", Popen)
    monkeypatch.setattr(supervisor.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setenv("GRILLO_CHANNEL", "secret")
    sup._start_report({"mode": "photo", "hwnd": 5, "element": ELEMENT})
    assert started["command"][0] == supervisor.sys.executable and started["command"][-2:] == ["-m", "grillo.report_run"]
    assert "GRILLO_CHANNEL" not in started["env"]
    assert json.loads(started["line"]) == {"mode": "photo", "hwnd": 5, "element": ELEMENT, "processes": []}


def test_threads_do_not_stay(r):
    before = threading.active_count()
    r.press(5, ELEMENT, False)
    r.started[0].answer(ANSWER)
    until(lambda: threading.active_count() <= before)
