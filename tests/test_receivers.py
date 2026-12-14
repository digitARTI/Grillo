# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the pure logic of the receivers (they also run on the Mac: no Windows)."""

from grillo import receivers as r


def test_clean():
    assert r.clean("      Copiato  \r\n negli appunti ") == "Copiato negli appunti"
    assert r.clean("") == "" and r.clean("   ") == "" and r.clean(None) == ""
    assert r.clean("a\x00b\x07c") == "abc"
    assert len(r.clean("x" * 100_000)) == r.LONG == 5000


def test_without_ssml():
    assert r.without_ssml('<speak>Riga <mark name="a"/>12 &amp; fine</speak>') == "Riga 12 & fine"
    assert r.without_ssml("<speak>ciao") == "ciao"
    assert r.without_ssml("testo semplice") == "testo semplice"
    assert r.without_ssml(None) == ""


def test_duplicates():
    d = r.Duplicates()
    assert d.new("Salvato", "nvda", 10.0)
    assert not d.new("Salvato", "jaws", 10.2)      # other channel, within half a second
    assert d.new("Salvato", "nvda", 10.3)          # same channel: it repeats
    assert d.new("Salvato", "jaws", 11.0)          # other channel, but more than half a second has passed
    assert d.new("Altro", "jaws", 11.1)


def test_can_start():
    assert r.can_start("nvda", {"explorer.exe"}, False)[0]
    assert not r.can_start("nvda", {"nvda.exe"}, False)[0]
    assert not r.can_start("jaws", {"jfw.exe"}, False)[0]
    assert not r.can_start("jaws", set(), True)[0]
    assert r.can_start("jaws", {"nvda.exe"}, False)[0]
    assert r.can_start("nvda", {"nvda.exe"}, False)[1]   # there is a reason to write in the log


def test_input():
    seen_ones = []
    i = r.Intake(seen_ones.append)
    i.text("   Copiato ", "jaws")
    i.text("", "nvda")
    i.text(None, "nvda")
    i.text("   ", "jaws")
    i.text("Copiato", "nvda")                       # duplicate from the other channel
    assert [(e[0], e[1], e[2]) for e in seen_ones] == [("detto_da_app", "Copiato", "jaws")]


def test_limited_queue():
    seen_ones = []
    i = r.Intake(seen_ones.append)
    for n in range(50):
        i.text(f"riga {n}", "nvda")
    assert len(seen_ones) == r.QUEUED == 20
    i.spoken()
    i.text("riga dopo", "nvda")
    assert len(seen_ones) == 21


# --- the NVDA receiver, with a fake child program that speaks the same protocol ---

import sys
import time

CHILD = r'''
import sys
righe = {lines!r}
for r in righe:
    sys.stdout.buffer.write(r.encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
if {stays!r}:
    sys.stdin.buffer.read()
'''


def _child(tmp_path, lines, stays=True):
    f = tmp_path / "figlio.py"
    f.write_text(CHILD.format(lines=lines, stays=stays), encoding="utf-8")
    return [sys.executable, str(f)]


def _wait_for(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_nvda_receives_text_and_ssml(tmp_path):
    seen_ones = []
    command = _child(tmp_path, ["pronto", "testo\tciao àè €", "ssml\t<speak>uno <mark name='m'/>due</speak>"])
    n = r.NvdaReceiver(r.Intake(seen_ones.append), command)
    assert n.start() and n.active
    assert _wait_for(lambda: len(seen_ones) == 2)
    assert [(e[1], e[2]) for e in seen_ones] == [("ciao àè €", "nvda"), ("uno due", "nvda")]
    n.stop()
    assert not n.active


def test_nvda_name_taken(tmp_path):
    n = r.NvdaReceiver(r.Intake(lambda e: None), _child(tmp_path, ["errore 1740"], stays=False))
    assert not n.start() and not n.active


def test_nvda_missing_program(tmp_path):
    n = r.NvdaReceiver(r.Intake(lambda e: None), [str(tmp_path / "non_esiste.exe")])
    assert not n.start() and not n.active


def test_nvda_dead_child_is_not_active(tmp_path):
    n = r.NvdaReceiver(r.Intake(lambda e: None), _child(tmp_path, ["pronto"], stays=False))
    assert n.start()
    assert _wait_for(lambda: not n.active)
    n.stop()                                        # stopping an already dead child is not an error


def test_nvda_restarts(tmp_path):
    seen_ones = []
    n = r.NvdaReceiver(r.Intake(seen_ones.append), _child(tmp_path, ["pronto", "testo\tuno"]))
    assert n.start() and _wait_for(lambda: len(seen_ones) == 1)
    n.stop()
    assert n.start() and n.active
    n.stop()


# --- the supervisor: it switches the receivers on and off ---------------------------------------

class Fake:
    """A fake receiver. failures: how many times start() fails before succeeding; -1 raises."""

    def __init__(self, intake, failures=0):
        self.active, self.failures = False, failures

    def start(self):
        if self.failures < 0:
            raise OSError("rotto")
        if self.failures:
            self.failures -= 1
            return False
        self.active = True
        return True

    def stop(self):
        self.active = False


class Clock:
    def __init__(self):
        self.hour = 100.0

    def __call__(self):
        return self.hour


def _receivers(open_ones=None, wants=lambda c: True, factories=None, foreign=lambda: False, clock=None):
    return r.Receivers(lambda e: None, wants, processes=lambda: set(open_ones or ()), each=0,
                        factories=factories or {"nvda": Fake, "jaws": Fake}, foreign=foreign,
                        clock=clock or Clock())


def test_steps_aside_and_comes_back():
    open_ones = {"explorer.exe"}
    r_ = _receivers(open_ones)
    r_.step()
    assert r_.active_ones() == {"nvda", "jaws"}
    open_ones.add("nvda.exe")
    r_.step()
    assert r_.active_ones() == {"jaws"}
    open_ones.discard("nvda.exe")
    r_.step()
    assert r_.active_ones() == {"nvda", "jaws"}
    open_ones.add("jfw.exe")
    r_.step()
    assert r_.active_ones() == {"nvda"}


def test_installed_jaws_does_not_register():
    r_ = _receivers(foreign=lambda: True)
    r_.step()
    assert r_.active_ones() == {"nvda"}


def test_with_ui_access_jaws_never_starts(caplog):
    """A core with uiAccess serves COM at high integrity (or medium + 16): an application at medium level does not
    find its class object (REGDB_E_CLASSNOTREG, seen on elitedesk). So the JAWS receiver stays off, says why in the
    log, writes nothing in the registry; NVDA's goes on."""
    built = []

    def jaws(intake):
        built.append(intake)
        return Fake(intake)

    r_ = r.Receivers(lambda e: None, lambda c: True, processes=lambda: set(), each=0,
                     factories={"nvda": Fake, "jaws": jaws}, foreign=lambda: False, clock=Clock(),
                     ui_access=lambda: True)
    with caplog.at_level("INFO", logger="grillo.receivers"):
        r_.step()
        r_.step()
    assert r_.active_ones() == {"nvda"} and built == []
    assert caplog.text.count("uiAccess") == 1


def test_without_ui_access_the_default_is_the_process(monkeypatch):
    from grillo import elevation

    monkeypatch.setattr(elevation, "has_ui_access", lambda: True)
    r_ = r.Receivers(lambda e: None, lambda c: True, processes=lambda: set(), each=0,
                     factories={"nvda": Fake, "jaws": Fake}, foreign=lambda: False, clock=Clock())
    r_.step()
    assert r_.active_ones() == {"nvda"}


def test_without_foreign_the_module_check_is_used(monkeypatch):
    """The reader builds Receivers without `foreign`: the default must be the module's foreign_progid,
    looked up when the object is built (so a patched one counts). A wrong name here stopped the reader at start."""
    built = r.Receivers(lambda e: None, lambda c: True, processes=lambda: set(), each=0,
                        factories={"nvda": Fake, "jaws": Fake}, clock=Clock())
    assert built._foreign is r.foreign_progid
    monkeypatch.setattr(r, "foreign_progid", lambda: True)
    r_ = r.Receivers(lambda e: None, lambda c: True, processes=lambda: set(), each=0,
                     factories={"nvda": Fake, "jaws": Fake}, clock=Clock())
    r_.step()
    assert r_.active_ones() == {"nvda"}


def test_setting_off_and_on_again():
    wanted = {"nvda"}
    r_ = _receivers(wants=lambda c: c in wanted)
    r_.step()
    assert r_.active_ones() == {"nvda"}
    wanted.add("jaws")
    wanted.discard("nvda")
    r_.step()
    assert r_.active_ones() == {"jaws"}


def test_restart_after_a_failed_start():
    clock = Clock()
    r_ = _receivers(factories={"nvda": lambda i: Fake(i, failures=1), "jaws": Fake}, clock=clock)
    r_.step()
    assert r_.active_ones() == {"jaws"}
    clock.hour += 1.0
    r_.step()
    assert r_.active_ones() == {"nvda", "jaws"}


def test_a_start_that_always_fails_is_retried_ever_less_often():
    attempts = []

    class Broken(Fake):
        def start(self):
            attempts.append(clock.hour)
            return False

    clock = Clock()
    r_ = _receivers(factories={"nvda": Broken, "jaws": Fake}, clock=clock)
    for _ in range(1200):                            # ten minutes, one round every half second
        r_.step()
        clock.hour += 0.5
    assert 8 <= len(attempts) <= 25                 # not 1200: it waits longer and longer, up to a minute
    assert attempts[-1] - attempts[-2] <= 60.0


def test_a_fallen_receiver_restarts_but_not_in_a_burst():
    starts = []

    class Fragile(Fake):
        def start(self):
            starts.append(clock.hour)
            self.active = True
            return True

    clock = Clock()
    r_ = _receivers(factories={"nvda": Fragile, "jaws": Fake}, clock=clock)
    for _ in range(120):
        r_.step()
        r_._receivers["nvda"].active = False        # it falls right after every start
        clock.hour += 0.5
    assert 3 <= len(starts) <= 12


def test_a_slow_channel_does_not_delay_the_other():
    import threading

    started, go = threading.Event(), threading.Event()

    class Slow(Fake):
        def start(self):
            started.set()
            go.wait(5)
            return super().start()

    open_ones = set()
    r_ = _receivers(open_ones, factories={"nvda": Fake, "jaws": Slow})
    r_.step_of("nvda")
    slow_thread = threading.Thread(target=r_.step_of, args=("jaws",))
    slow_thread.start()
    assert started.wait(2)
    open_ones.add("nvda.exe")
    r_.step_of("nvda")                              # it does not wait for JAWS, which is still starting
    assert "nvda" not in r_.active_ones()
    go.set()
    slow_thread.join(5)


def test_a_broken_receiver_does_not_stop_the_other():
    r_ = _receivers(factories={"nvda": lambda i: Fake(i, failures=-1), "jaws": Fake})
    r_.step()                                       # does not raise
    assert r_.active_ones() == {"jaws"}


def test_close_turns_everything_off():
    r_ = _receivers()
    r_.step()
    r_.close()
    assert r_.active_ones() == set()
    r_.step()                                       # after the shutdown it switches nothing on again
    assert r_.active_ones() == set()


# --- hostile or oversized text (final review) ---------------------------------------

def test_broken_and_long_ssml_does_not_block():
    t = time.perf_counter()
    assert r.without_ssml("<" * 100_000) is not None
    assert r.without_ssml("<speak>" + "a <b" * 200_000) is not None
    assert time.perf_counter() - t < 0.5


def test_huge_text_is_cut_before_working_on_it():
    t = time.perf_counter()
    assert len(r.clean("parola " * 5_000_000)) <= r.LONG
    assert time.perf_counter() - t < 0.5


def test_unpaired_surrogates_gone():
    assert r.clean("a\ud800b") == "ab"
    r.clean("a\ud800b").encode("utf-8")              # it can be written in the log


def test_in_pieces():
    assert r.in_chunks("corto") == ["corto"]
    assert r.in_chunks("") == []
    text = " ".join(f"parola{i}" for i in range(600))
    chunks = r.in_chunks(text)
    assert all(len(p) <= r.CHUNK for p in chunks) and " ".join(chunks) == text
    assert all(len(p) <= r.CHUNK for p in r.in_chunks("x" * 1000)) and "".join(r.in_chunks("x" * 1000)) == "x" * 1000


def test_backlog_a_continuous_flow_does_not_pile_up():
    a = r.Backlog()
    now, accepted = 0.0, 0
    for _ in range(900):                             # five minutes: three messages of two seconds each per second
        accepted += a.accept("x" * 30, now, generation=1)
        now += 1 / 3
    assert a.seconds(now) <= r.WAIT + 5         # never more than WAIT seconds of speech waiting
    assert 100 <= accepted < 450


def test_backlog_a_long_message_passes_and_a_key_resets():
    a = r.Backlog()
    assert a.accept("x" * 5000, 0.0, generation=1)     # on its own it passes, even if it lasts minutes
    assert not a.accept("dopo", 0.1, generation=1)     # nothing else is queued behind
    assert a.accept("dopo", 0.2, generation=2)         # a key silenced the voice: it starts again


def test_backlog_an_article_in_paragraphs_passes_all():
    a = r.Backlog()                                    # an app that reads: six paragraphs in a second
    assert all(a.accept("x" * 500, i * 0.1, generation=1) for i in range(6))


def test_backlog_voice_stop_resets_the_estimate():
    a = r.Backlog()
    assert a.accept("x" * 5000, 0.0, generation=1)     # estimated at five and a half minutes
    assert not a.accept("dopo", 100.0, generation=1)
    # The voice finished before the estimate (or was off): nothing is waiting, it is accepted.
    assert a.accept("dopo", 100.0, generation=1, stop=True)
    assert a.seconds(100.0) < 1


def test_duplicates_many_different_messages_do_not_cost():
    d = r.Duplicates()
    t = time.perf_counter()
    for i in range(20_000):
        d.new(f"messaggio {i}", "nvda", 10.0 + i * 1e-5)
    assert time.perf_counter() - t < 3.0             # generous: what counts is that it is not quadratic
    assert len(d._when) <= 20_000 and d.new("messaggio 1", "nvda", 20.0) and len(d._when) == 1


def test_full_input_does_not_work_and_does_not_fill_the_log(caplog):
    import logging

    seen_ones = []
    i = r.Intake(seen_ones.append)
    with caplog.at_level(logging.INFO, logger="grillo.receivers"):
        for n in range(5000):
            i.text(f"riga {n}", "nvda")
    assert len(seen_ones) == r.QUEUED
    assert len(caplog.records) <= 2                  # one notice, not one per discarded message
    assert len(i._duplicates._when) <= r.QUEUED


def test_jaws_object_is_silent_when_the_receiver_is_off(monkeypatch):
    seen_ones = []
    monkeypatch.setattr(r, "_jaws_intake", r.Intake(seen_ones.append))
    object = r.JawsObject()
    assert object.SayString("uno", False) is True
    monkeypatch.setattr(r, "_jaws_intake", None)   # Grillo stepped aside: the app still holds the object
    assert object.SayString("due", False) is False
    assert [e[1] for e in seen_ones] == ["uno"]


def test_nvda_huge_line_does_not_break_reading(tmp_path):
    seen_ones = []
    command = _child(tmp_path, ["pronto", "testo\t" + "x" * 3_000_000, "testo\tdopo"])
    n = r.NvdaReceiver(r.Intake(seen_ones.append), command)
    assert n.start()
    assert _wait_for(lambda: len(seen_ones) == 2, 10)
    assert len(seen_ones[0][1]) <= r.LONG and seen_ones[1][1] == "dopo"
    n.stop()


def test_nvda_if_reading_breaks_the_child_closes(tmp_path):
    class Broken:
        def text(self, raw, channel):
            raise MemoryError

    n = r.NvdaReceiver(Broken(), _child(tmp_path, ["pronto", "testo\tuno"]))
    assert n.start()
    assert _wait_for(lambda: not n.active)            # it does not stay "active" with nobody reading
    n.stop()


def test_nvda_does_not_write_to_the_log_at_every_attempt(tmp_path, caplog):
    import logging

    n = r.NvdaReceiver(r.Intake(lambda e: None), [str(tmp_path / "non_esiste.exe")])
    with caplog.at_level(logging.INFO, logger="grillo.receivers"):
        for _ in range(5):
            assert not n.start()
    assert not caplog.records and n.reason           # the supervisor writes the reason, once


def test_ssml_with_comments_and_cdata():
    assert r.without_ssml("<speak><!-- nota > per chi legge -->uno<![CDATA[ due ]]> tre</speak>") == "uno due tre"
    assert r.without_ssml("<speak>prima<!-- mai chiuso") == "prima"
    assert r.without_ssml("<!--" * 50_000 + "fine") is not None       # not quadratic


def test_ssml_cut_in_the_middle_of_a_marker_does_not_say_the_marker():
    ssml = "parola" + " " * 19_986 + '<break time="500ms"/> fine'    # the RAW cut falls inside the marker
    assert len(ssml) > r.RAW and "<" in ssml[:r.RAW][-10:]
    spoken = r.without_ssml(ssml)
    assert "<" not in spoken and "break" not in spoken
    assert r.without_ssml("due < tre") == "due < tre"                  # not cut: a lone "<" stays


def test_full_input_does_not_even_work_the_ssml(monkeypatch):
    processed = []
    i = r.Intake(lambda e: None)
    for n in range(r.QUEUED):
        i.text(f"<speak>riga {n}</speak>", "nvda", ssml=True)
    monkeypatch.setattr(r, "without_ssml", lambda ssml: processed.append(ssml) or "")
    i.text("<speak>in più</speak>", "nvda", ssml=True)
    assert not processed                                # queue full: discarded before any work


def test_ssml_input(tmp_path):
    seen_ones = []
    r.Intake(seen_ones.append).text("<speak>uno <mark name='m'/>due</speak>", "nvda", ssml=True)
    assert [e[1] for e in seen_ones] == ["uno due"]


def test_nvda_ready_with_a_later_version(tmp_path):
    # A newer program may add something after "ready": today's code accepts it.
    seen_ones = []
    n = r.NvdaReceiver(r.Intake(seen_ones.append), _child(tmp_path, ["pronto 2", "novita\tignorata", "testo\tuno"]))
    assert n.start()
    assert _wait_for(lambda: len(seen_ones) == 1) and seen_ones[0][1] == "uno"
    n.stop()
    assert not r.NvdaReceiver(r.Intake(seen_ones.append), _child(tmp_path, ["prontissimo"])).start()


def test_jaws_braille_string():
    assert r.braille_string('BrailleString("Salvato")') == "Salvato"
    assert r.braille_string(' BrailleString ( "a \\"b\\" c\\\\" ) ') == 'a "b" c\\'
    assert r.braille_string("BrailleString(\"\")") == ""
    for no in ('SayString("x")', 'BrailleString("x") + Beep()', "BrailleString(x)", None, 3,
               'BrailleString("' + "x" * (r.RAW + 100) + '")'):
        assert r.braille_string(no) is None


def test_app_braille_goes_in_the_queue_like_the_voice_but_on_its_own():
    seen_ones = []
    i = r.Intake(seen_ones.append)
    i.text("Salvato", "nvda")
    i.braille("Salvato", "nvda")      # the same text, but for the bar: it is not a duplicate of the voice
    i.braille("Salvato", "jaws")      # this one is, from the other channel
    i.braille("  ", "jaws")
    assert [(e[0], e[1], e[2]) for e in seen_ones] == [("detto_da_app", "Salvato", "nvda"),
                                                   ("braille_da_app", "Salvato", "nvda")]


def test_nvda_receives_the_braille(tmp_path):
    seen_ones = []
    n = r.NvdaReceiver(r.Intake(seen_ones.append), _child(tmp_path, ["pronto", "braille\tRiga 3 \x07colonna 5"]))
    assert n.start()
    assert _wait_for(lambda: len(seen_ones) == 1)
    assert seen_ones[0][:3] == ("braille_da_app", "Riga 3 colonna 5", "nvda")
    n.stop()
