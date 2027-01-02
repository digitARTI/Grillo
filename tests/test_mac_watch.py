# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What a key changed in the programs without a module of their own, on macOS (grillo/mac/watch.py), on fake
accessibility trees: no real app is asked. Only on macOS (PyObjC)."""

import json
import sys
import time
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import i18n  # noqa: E402
from grillo.app_modules import Registry  # noqa: E402
from grillo.app_modules.watch import Followed  # noqa: E402
from grillo.consequences import SETTLE_MAX, Settler, snapshot  # noqa: E402
from grillo.mac import ax, watch  # noqa: E402

WINDOW, BUTTON, EDIT, TEXT = 50032, 50000, 50004, 50020


class Node:
    def __init__(self, role, children=(), **values):
        self.values = {"AXRole": role, "AXPosition": (10, 10), "AXSize": (50, 20), **values}
        self.children, self.parent = list(children), None
        for c in self.children:
            c.parent = self

    def get(self, name):
        return {"AXChildren": self.children or None, "AXParent": self.parent}.get(name, self.values.get(name))


def text(value, **values):
    return Node("AXStaticText", AXValue=value, **values)


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """Window 7 of the program "radio", with d.window inside, and the module of a reader whose focus is on it."""
    i18n.set_language("it")
    d = SimpleNamespace(clock=100.0, front=7, on=True, hangs=False, each=0.0, asked=0, busy_until=0.0)

    def asked(el, names, strict=False):
        """One question to the program, which takes d.each seconds; with d.hangs it gives no answer. Until
        d.busy_until (real time, perf_counter) it does not answer, and then it does."""
        time.sleep(max(0.0, d.busy_until - time.perf_counter()))
        d.asked += 1
        d.clock += d.each
        if d.hangs and strict:
            raise ax.Hung
        return [None if d.hangs or el is None else el.get(n) for n in names]
    monkeypatch.setattr(ax, "attrs", asked)
    monkeypatch.setattr(ax, "attr", lambda el, n: asked(el, [n])[0])
    monkeypatch.setattr(ax, "answer", lambda el, n: asked(el, [n], strict=True)[0])
    monkeypatch.setattr(ax, "point", lambda v: v)
    monkeypatch.setattr(ax, "size", lambda v: v)
    monkeypatch.setattr(ax, "identity", id)
    monkeypatch.setattr(ax, "same", lambda a, b: a is b)
    monkeypatch.setattr(ax, "element", lambda w: d.window if w == 7 else None)
    monkeypatch.setattr("grillo.app_modules.programs.for_window", lambda w: "radio")
    monkeypatch.setattr("grillo.settings.read", lambda key: d.on)
    monkeypatch.setattr(watch.time, "monotonic", lambda: d.clock)
    monkeypatch.setattr("grillo.app_modules.watch.time.monotonic", lambda: d.clock)
    monkeypatch.setattr(watch, "_in_background", lambda fn: fn())
    d.reader = SimpleNamespace(_last_element={"tipo": WINDOW}, _front=lambda: d.front, _object=lambda: d.here, again=[])
    d.reader.fields_again = d.reader.again.append
    d.module = watch.MacWatchModule(d.reader, Followed(tmp_path / "f.json"))
    d.reader.module = d.module
    d.file = tmp_path / "f.json"

    def fill(*children):
        d.window = Node("AXWindow", children, AXPosition=(0, 0), AXSize=(400, 300))
    d.fill = fill

    def found():
        """The fields after the search: the module does it from watch(), and asks the reader to take them."""
        d.module.fields(7)
        d.module.watch(0)
        return d.module.fields(7)
    d.found = found
    return d


def texts(fields):
    return [v.raw for v in snapshot(fields).values()]


def test_the_short_texts_and_the_fields_of_the_window_are_watched(desk):
    desk.fill(text("Totale 3"), Node("AXGroup", [Node("AXTextField", AXValue="0:12")]),
              Node("AXTextField", AXSubrole="AXSecureTextField", AXValue="segreto"), text("x" * 300), text("  "),
              text("fuori", AXPosition=(10, 900)))
    assert texts(desk.found()) == ["Totale 3", "0:12"]
    assert desk.reader.again == [7]


def test_the_title_of_the_window_is_not_watched(desk):
    title = text("Documento 1")
    desk.fill(title, text("Totale"))
    desk.window.values["AXTitleUIElement"] = title
    assert texts(desk.found()) == ["Totale"]


@pytest.mark.parametrize("role", ["AXWebArea", "AXTable", "AXOutline", "AXList", "AXBrowser", "AXToolbar", "AXTextArea"])
def test_not_what_has_its_own_way_to_be_read(desk, role):
    desk.fill(Node(role, [text("riga")], AXSize=(300, 200)), text("Totale"))
    assert texts(desk.found()) == ["Totale"]


def test_the_window_is_searched_only_where_the_focus_says_nothing(desk, monkeypatch):
    desk.fill(text("Totale"))
    searched = []
    monkeypatch.setattr(watch, "_in_background", searched.append)
    desk.reader._last_element = {"tipo": BUTTON}
    desk.module.fields(7)
    desk.module.watch(0)
    assert searched == []
    desk.reader._last_element = {"tipo": WINDOW}
    desk.front = 8
    desk.module.watch(0)
    assert searched == []
    desk.front = 7
    desk.module.watch(0)
    desk.module.watch(0)
    assert len(searched) == 1 and desk.reader.again == []   # once, and never on the reader's thread


def test_the_setting_turns_off_what_is_found_by_itself(desk):
    desk.on = False
    desk.fill(text("Totale"))
    assert desk.found() == []


def test_a_key_says_the_part_that_changed(desk):
    one = text("Totale: 3   Ora: 0:12")
    desk.fill(one)
    fields = desk.found()
    before = snapshot(fields)
    assert desk.module.command_kind(0x27, False, False, False) == "change"
    one.values["AXValue"] = "Totale: 3   Ora: 0:13"
    assert desk.module.consequence("change", before, snapshot(fields)) == "Ora: 0:13"


def test_a_clock_is_left_out(desk):
    clock = text("10:00")
    desk.fill(clock, text("Totale"))
    desk.found()
    desk.module.command_kind(0x27, False, False, False)
    for n in range(3):
        desk.clock += 2
        clock.values["AXValue"] = f"10:0{n + 1}"
        desk.module.watch(0)
    assert texts(desk.module.fields(7)) == ["Totale"]


def test_a_window_that_has_changed_inside_is_searched_again(desk):
    old = text("Prima")
    desk.fill(old)
    assert texts(desk.found()) == ["Prima"]
    old.values.clear()   # gone
    desk.window.children = [text("Dopo")]
    desk.module.command_kind(0x27, False, False, False)
    desk.clock += watch.SEARCH_AGAIN + 1
    desk.module.watch(0)   # notices it, and searches
    desk.module.watch(0)
    assert texts(desk.module.fields(7)) == ["Dopo"]


def test_a_program_that_hangs_stops_the_reading(desk):
    desk.fill(text("uno"), text("due"))
    fields = desk.found()
    desk.hangs = True
    assert fields[0].source.read() is None and fields[0].source.stalled


def many(desk):
    desk.fill(*[text(f"Voce {n}") for n in range(24)])
    fields = desk.found()
    assert len(fields) == 24
    return fields


def test_a_slow_program_holds_the_reader_only_for_a_moment(desk):
    """Each text within its own limit: 24 of them held the reader for 3 seconds after a key."""
    fields = many(desk)
    desk.each, began = 0.12, desk.clock
    snapshot(fields)
    assert desk.clock - began <= 0.5
    began = desk.clock   # each round has its time
    assert texts(fields)[:2] == ["Voce 0", "Voce 1"] and desk.clock - began <= 0.5


def test_a_slow_program_holds_the_reader_only_for_a_moment_while_no_key_is_pressed(desk):
    many(desk)
    desk.clock += 10
    desk.each, began = 0.12, desk.clock
    desk.module.watch(0)
    assert desk.clock - began <= 0.5


def after_a_key(stable, fields):
    """What the reader does after a key (reader.py, _consequence), in real time: (the settled values or None, the
    seconds spent reading)."""
    began = time.perf_counter()
    settler, spent = Settler(stable, began), 0.0
    while True:
        start = time.perf_counter()
        now = {**stable, **snapshot(fields)}
        spent += time.perf_counter() - start
        result = settler.step(now, time.perf_counter())
        if result is not None:
            return result or None, spent
        time.sleep(0.05)


@pytest.mark.parametrize("busy", [0.2, 0.4])
def test_a_program_busy_for_a_moment_after_each_key_says_all_its_changes(desk, busy):
    one = text("0")
    desk.fill(one, text("fermo"))
    fields = desk.found()
    stable, said = snapshot(fields), []
    for n in range(1, 5):
        desk.module.command_kind(0x27, False, False, False)
        one.values["AXValue"] = str(n)
        desk.busy_until = time.perf_counter() + busy
        after, _spent = after_a_key(stable, fields)
        said += [desk.module.consequence("change", stable, after)] if after else ["nothing"]
        stable = after or stable
        desk.clock += 0.8
    assert said == ["1", "2", "3", "4"]


def test_a_program_that_hangs_holds_the_reader_once(desk):
    """While the question that has had no answer still waits, no other is asked."""
    fields = many(desk)
    stable = snapshot(fields)
    desk.busy_until = time.perf_counter() + 2 * SETTLE_MAX + 0.3
    spent = after_a_key(stable, fields)[1] + after_a_key(stable, fields)[1]
    assert spent < 2 * watch.READ_WAIT
    time.sleep(max(0.0, desk.busy_until - time.perf_counter()) + 0.1)
    assert len(texts(fields)) == 24   # as soon as it answers


def test_a_question_that_never_began_does_not_stop_the_readings_for_ever(desk, monkeypatch):
    fields = many(desk)
    with monkeypatch.context() as m:
        m.setattr(watch.events, "_ask", lambda fn, default, *a: default)   # too many threads held by the program
        assert texts(fields) == []
    desk.clock += watch.HUNG_FOR
    assert len(texts(fields)) == 24


def test_a_text_not_read_before_the_key_is_not_said_as_new(desk):
    fields = many(desk)
    desk.each = 0.12
    before = snapshot(fields)
    desk.each = 0.0
    desk.window.children[0].values["AXValue"] = "Voce nuova"
    desk.module.command_kind(0x27, False, False, False)
    assert len(before) < 24
    assert desk.module.consequence("change", before, {**before, **snapshot(fields)}) == "Voce nuova"


def test_a_window_that_has_not_answered_is_searched_again(desk):
    desk.fill(text("Totale"))
    desk.hangs = True
    assert desk.found() == []
    desk.hangs = False
    desk.clock += watch.SEARCH_AGAIN + 1
    assert texts(desk.found()) == ["Totale"]


def test_a_window_too_slow_to_give_a_field_is_searched_again(desk):
    desk.fill(Node("AXGroup"), Node("AXGroup"), Node("AXGroup"), text("Totale"))
    desk.each = 0.6
    assert desk.found() == []
    desk.each = 0.0
    desk.clock += watch.SEARCH_AGAIN + 1
    assert texts(desk.found()) == ["Totale"]


def test_a_window_that_never_answers_is_searched_less_and_less(desk):
    desk.fill(text("Totale"))
    desk.hangs, searched = True, 0
    desk.module.fields(7)
    for _n in range(300):
        desk.asked = 0
        desk.module.watch(0)
        searched += desk.asked > 0
        desk.clock += 1
    assert 3 <= searched <= 8


def test_a_window_without_fields_is_searched_once(desk):
    desk.fill(Node("AXGroup"))
    desk.found()
    desk.asked = 0
    desk.clock += 1000
    assert desk.found() == [] and desk.asked == 0


# --- followed elements --------------------------------------------------------------------------------------

def test_an_element_with_an_identifier_is_followed_by_it(desk):
    total = text("3", AXIdentifier="total")
    desk.fill(Node("AXGroup", [Node("AXButton", AXIdentifier="total"), total]))
    assert desk.module.toggle_follow({"id_auto": "total", "tipo": TEXT, "nome": "Totale"}, 7) == "Seguo Totale"
    assert json.loads(desk.file.read_text(encoding="utf-8")) == {
        "radio": [{"id": "total", "tipo": TEXT, "nome": "Totale"}]}
    desk.reader._last_element = {"tipo": BUTTON}
    assert texts(desk.module.fields(7)) == ["3"]   # the button with the same identifier is another kind
    assert desk.module.command_kind(0x27, False, False, False) == "change"
    assert desk.module.report(1) == "3"


def test_a_followed_element_is_looked_for_as_soon_as_the_window_is_in_front(desk, monkeypatch):
    desk.fill(text("3", AXIdentifier="total"))
    desk.module.toggle_follow({"id_auto": "total", "tipo": TEXT, "nome": "Totale"}, 7)
    jobs = []
    monkeypatch.setattr(watch, "_in_background", jobs.append)
    desk.module.fields(7)
    assert len(jobs) == 1   # before the first key and the first Grillo+P
    jobs[0]()
    assert desk.module.report(1) == "3"


def test_without_an_identifier_its_place_in_the_window_counts(desk):
    here = desk.here = text("3")
    desk.fill(Node("AXGroup"), Node("AXGroup", [text("altro"), here]))
    card = {"id_auto": "", "tipo": TEXT, "nome": "Totale"}
    assert desk.module.toggle_follow(card, 7) == "Seguo Totale"
    (item,) = json.loads(desk.file.read_text(encoding="utf-8"))["radio"]
    assert item["id"] == "/AXGroup:1/AXStaticText:1"
    assert texts(desk.module.fields(7)) == ["3"]
    here.values["AXValue"] = "4"
    desk.window.values["AXSize"] = (800, 600)
    assert desk.module.report(1) == "4"
    assert desk.module.toggle_follow(card, 7) == "Non seguo più Totale"


def test_a_followed_element_that_is_not_there_is_looked_for_less_and_less(desk, monkeypatch):
    """Every key could search the whole window again: 42,000 questions in half a minute of writing."""
    desk.fill(text("altro"))
    desk.module.toggle_follow({"id_auto": "total", "tipo": TEXT, "nome": "Totale"}, 7)
    searches, find = [], watch.find
    monkeypatch.setattr(watch, "find", lambda *a: searches.append(desk.clock) or find(*a))
    fields = desk.module.fields(7)
    for _n in range(150):
        desk.clock += 0.2
        snapshot(fields)
    assert 2 <= len(searches) <= 5
    desk.window.children.append(text("3", AXIdentifier="total"))
    desk.clock += 60
    snapshot(fields)
    assert texts(fields) == ["3"]


def test_a_followed_element_that_comes_back_is_found_soon_after_the_focus_moves(desk):
    desk.fill(text("altro"))
    desk.module.toggle_follow({"id_auto": "total", "tipo": TEXT, "nome": "Totale"}, 7)
    desk.reader._last_element = {"tipo": EDIT, "rid": 1}
    fields = desk.module.fields(7)
    for _n in range(120):
        desk.clock += 1
        snapshot(fields)
    desk.window.children.append(text("3", AXIdentifier="total"))
    desk.reader._last_element = {"tipo": BUTTON, "rid": 2}
    for _n in range(3):
        desk.clock += 1
        snapshot(fields)
    assert texts(fields) == ["3"]


def test_moving_in_a_list_does_not_look_for_an_absent_element_at_every_move(desk, monkeypatch):
    """Half a minute in a list asked 21,000 questions, four times those with the focus still."""
    def searches(move):
        desk.fill(text("altro"))
        desk.clock += 1000
        out = []
        monkeypatch.setattr(watch, "find", lambda *a: out.append(desk.clock))
        source = watch._Followed(desk.module, 7, {"id": "total", "tipo": TEXT})
        for n in range(600):
            desk.clock += 0.2
            desk.reader._last_element = {"tipo": BUTTON, "rid": n if move else 1}
            source.raw()
        return len(out)
    still = searches(False)
    assert still < searches(True) <= 2 * still


def test_grillo_p_looks_for_the_followed_element_at_once(desk):
    desk.fill(text("altro"))
    desk.module.toggle_follow({"id_auto": "total", "tipo": TEXT, "nome": "Totale"}, 7)
    desk.module.fields(7)
    desk.window.children.append(text("3", AXIdentifier="total"))
    assert desk.module.report(1) == "3"


def test_the_place_in_a_list_of_thousands_costs_little(desk):
    rows = [Node("AXRow") for _n in range(20_000)]
    desk.fill(Node("AXTable", rows))
    desk.asked = 0
    assert watch.path_of(rows[-1]) == "" and desk.asked < 1000   # too many to know it by its place
    assert watch.path_of(rows[3]) == "/AXTable:0/AXRow:3"
    assert watch.find(7, "/AXTable:0/AXRow:19999", None) is None and desk.asked < 2000
    assert watch.find(7, "/AXTable:0/AXRow:3", None) is rows[3]


def test_the_place_is_no_longer_looked_for_when_nobody_waits(desk):
    rows = [Node("AXRow") for _n in range(400)]
    desk.fill(Node("AXTable", rows))
    desk.each, began = 0.05, desk.clock
    desk.here = rows[-1]
    assert desk.module.toggle_follow({"tipo": TEXT, "nome": "x"}, 7) == "Questo elemento non si può seguire"
    assert desk.clock - began <= 2


def test_an_element_out_of_the_window_cannot_be_followed(desk):
    desk.here = text("3")
    desk.fill()
    assert desk.module.toggle_follow({"tipo": TEXT, "nome": "x"}, 7) == "Questo elemento non si può seguire"


def test_the_password_is_never_followed(desk):
    desk.here = Node("AXTextField", AXSubrole="AXSecureTextField", AXValue="segreto", AXIdentifier="pw")
    desk.fill(desk.here)
    desk.module.toggle_follow({"id_auto": "pw", "tipo": EDIT, "nome": "Password"}, 7)
    assert desk.module.fields(7)[0].source.read() is None


def test_it_is_the_default_module_on_the_mac():
    r = Registry.stock(None, window_name=lambda h: "radio")
    assert isinstance(r.default, watch.MacWatchModule) and r.default.name == "predefinito"
