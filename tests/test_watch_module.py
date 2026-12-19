# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/app_modules/watch.py: which fields are watched, what is said of a change, when it is said, the fields
that change by themselves, the followed elements (runs anywhere: Windows is replaced by fakes)."""

import json
import sys
from types import SimpleNamespace

import pytest

from grillo import i18n
from grillo.app_modules import Module, Registry, watch
from grillo.app_modules.watch import (ES_PASSWORD, Followed, WatchModule, as_is, changed_parts, chosen, parts,
                                      says_nothing)
from grillo.consequences import Field, snapshot

WINDOW, PANE, BUTTON, EDIT = 50032, 50033, 50000, 50004


@pytest.fixture(autouse=True)
def language_it():
    i18n.set_language("it")
    yield


class FakeText:
    """A found field: its text can be changed between readings."""

    def __init__(self, module, key, text):
        self.module, self.key, self.text, self.stalled = module, key, text, False

    def read(self):
        return None if self.module.is_restless(self.key) else self.text

    def raw(self):
        return self.text


def module(texts=(), pinned=(), focus=None, tmp_path=None):
    """A WatchModule with found fields of the given texts (keys w0, w1...) and followed ones (f0...)."""
    m = WatchModule(SimpleNamespace(_last_element=focus), followed=Followed(tmp_path / "f.json" if tmp_path else None))
    m._auto = []
    for n, t in enumerate(texts):
        key = f"w{n}"
        m._auto.append(Field(key, "", FakeText(m, key, t), as_is))
    m._pinned = [Field(f"f{n}", "", FakeText(m, f"f{n}", t), as_is) for n, t in enumerate(pinned)]
    m._window = 5
    return m


# --- pieces of text ------------------------------------------------------------------------------------------

def test_parts_split_on_wide_spaces_bars_and_lines():
    assert parts(" Totale: 0'23.01   Attuale: 0'02.24   (9%)") == ["Totale: 0'23.01", "Attuale: 0'02.24", "(9%)"]
    assert parts("MPEG 1.0 | ID3v1: No\r\nok") == ["MPEG 1.0", "ID3v1: No", "ok"]
    assert parts("   ") == []


def test_only_the_changed_pieces_are_said():
    old = " Totale: 0'23.01   Attuale: 0'02.24   (9%)"
    new = " Totale: 0'23.01   Attuale: 0'03.26   (14%)"
    assert changed_parts(old, new) == "Attuale: 0'03.26, (14%)"


def test_a_text_without_pieces_is_said_whole():
    assert changed_parts("Riga 3", "Riga 4") == "Riga 4"
    assert changed_parts("", "Pronto") == "Pronto"


def test_with_a_different_number_of_pieces_the_new_ones_are_said():
    assert changed_parts("A  B", "A  C  D") == "C, D"
    assert changed_parts("A  B  C", "A  B") == "A B"   # nothing new: the whole text


# --- which fields ------------------------------------------------------------------------------------------

def test_edits_and_short_labels_are_chosen_not_passwords():
    children = [(1, "Edit", 0x800, "Totale"), (2, "Edit", ES_PASSWORD, "segreto"), (3, "Static", 0, "Pronto"),
                (4, "Static", 0, ""), (5, "Static", 0x3, "icona"), (6, "Static", 0, "x" * 300),
                (7, "Edit", 0, "")]
    assert chosen(children) == [1, 3, 7]


def test_at_most_max_fields():
    children = [(n, "Static", 0, "t") for n in range(100)]
    assert len(chosen(children)) == watch.MAX_FIELDS


def test_a_focus_that_says_nothing():
    assert says_nothing({"tipo": WINDOW}) and says_nothing({"tipo": PANE}) and says_nothing({"tipo": None})
    assert not says_nothing({"tipo": BUTTON}) and not says_nothing(None) and not says_nothing({})
    assert not says_nothing({"tipo": WINDOW, "password": True})


# --- when it speaks ------------------------------------------------------------------------------------------

def test_a_key_on_a_silent_focus_watches_the_found_fields():
    m = module(["A"], focus={"tipo": WINDOW})
    assert m.command_kind(0x27, False, False, False) == "change"


def test_no_key_kind_where_the_focus_speaks_or_one_writes():
    assert module(["A"], focus={"tipo": BUTTON}).command_kind(0x27, False, False, False) is None
    assert module(["A"], focus={"tipo": EDIT}).command_kind(0x41, False, False, False) is None
    assert module([], focus={"tipo": WINDOW}).command_kind(0x27, False, False, False) is None


def test_tab_escape_and_alt_are_not_followed():
    m = module(["A"], focus={"tipo": WINDOW})
    assert m.command_kind(0x09, False, False, False) is None
    assert m.command_kind(0x1B, False, False, False) is None
    assert m.command_kind(0x46, False, False, True) is None


def test_followed_elements_count_also_when_the_focus_speaks():
    m = module(["A"], pinned=["P"], focus={"tipo": BUTTON})
    assert m.command_kind(0x27, False, False, False) == "change"
    before = snapshot(m._auto + m._pinned)
    m._auto[0].source.text, m._pinned[0].source.text = "B", "Q"
    after = snapshot(m._auto + m._pinned)
    assert m.consequence("change", before, after) == "Q"   # the found field is not said: the focus speaks


def test_the_changes_are_said_in_order():
    m = module(["Pos  1", "Sel  0", "Fermo"], focus={"tipo": WINDOW})
    m.command_kind(0x27, False, False, False)
    before = snapshot(m._auto)
    m._auto[0].source.text, m._auto[2].source.text = "Pos  2", "In riproduzione"
    assert m.consequence("change", before, snapshot(m._auto)) == "2. In riproduzione"


# --- fields that change by themselves ------------------------------------------------------------------------

def test_a_field_that_changes_without_keys_is_left_out(monkeypatch):
    m = module(["Pos  1", "Livello 3"], focus={"tipo": WINDOW})
    monkeypatch.setattr(watch, "_foreground", lambda: 5)
    clock = [100.0]
    monkeypatch.setattr(watch.time, "monotonic", lambda: clock[0])
    m.command_kind(0x27, False, False, False)
    clock[0] += 0.5
    assert m.watch(0) == [] and m._idle is None   # too soon after the key
    clock[0] += 2
    m.watch(0)
    m._auto[1].source.text = "Livello 7"
    clock[0] += 1
    m.watch(0)
    assert m.restless == {"w1"}
    m.command_kind(0x27, False, False, False)
    before = snapshot(m._auto)
    m._auto[0].source.text, m._auto[1].source.text = "Pos  2", "Livello 1"
    assert m.consequence("change", before, snapshot(m._auto)) == "2"


def test_a_field_that_stops_moving_is_said_again(monkeypatch):
    """Something played: its time moved with no key. Once it stops, the arrows say it again."""
    m = module(["Pos  1"], focus={"tipo": WINDOW})
    monkeypatch.setattr(watch, "_foreground", lambda: 5)
    clock = [100.0]
    monkeypatch.setattr(watch.time, "monotonic", lambda: clock[0])
    for n in range(2, 6):   # playing: it moves every second
        clock[0] += 1
        m._auto[0].source.text = f"Pos  {n}"
        m.watch(0)
    assert m.restless == {"w0"}
    clock[0] += watch.RESTLESS_FOR
    m.watch(0)
    assert m.restless == set()
    m.command_kind(0x24, False, False, False)
    before = snapshot(m._auto)
    m._auto[0].source.text = "Pos  0"
    assert m.consequence("change", before, snapshot(m._auto)) == "0"


def test_the_same_text_is_said_once():
    m = module(["Sel  1"], pinned=["Sel  1"], focus={"tipo": WINDOW})
    m.command_kind(0x42, False, False, False)
    before = snapshot(m._auto + m._pinned)
    m._auto[0].source.text = m._pinned[0].source.text = "Sel  2"
    assert m.consequence("change", before, snapshot(m._auto + m._pinned)) == "2"


def test_another_window_in_front_is_not_watched(monkeypatch):
    m = module(["A"], focus={"tipo": WINDOW})
    monkeypatch.setattr(watch, "_foreground", lambda: 99)
    monkeypatch.setattr(watch.time, "monotonic", lambda: 1000.0)
    m.watch(0)
    assert m._idle is None


# --- followed elements ---------------------------------------------------------------------------------------

def test_follow_and_stop(tmp_path, monkeypatch):
    monkeypatch.setattr("grillo.app_modules.programs.for_window", lambda w: "radio")
    m = module(tmp_path=tmp_path)
    d = {"id_auto": "161", "tipo": EDIT, "nome": "Posizione"}
    assert m.toggle_follow(d, 1) == "Seguo Posizione"
    saved = json.loads((tmp_path / "f.json").read_text(encoding="utf-8"))
    assert saved == {"radio": [{"id": "161", "tipo": EDIT, "nome": "Posizione"}]}
    assert Followed(tmp_path / "f.json").of("radio") == [{"id": "161", "tipo": EDIT, "nome": "Posizione"}]
    assert m.toggle_follow(d, 1) == "Non seguo più Posizione"
    assert json.loads((tmp_path / "f.json").read_text(encoding="utf-8")) == {}


def test_an_element_without_automation_id_cannot_be_followed(tmp_path, monkeypatch):
    monkeypatch.setattr("grillo.app_modules.programs.for_window", lambda w: "radio")
    assert module(tmp_path=tmp_path).toggle_follow({"nome": "grafico"}, 1) == "Questo elemento non si può seguire"


def test_a_broken_file_is_ignored(tmp_path):
    f = tmp_path / "f.json"
    f.write_text("{not json", encoding="utf-8")
    assert Followed(f).of("radio") == []
    f.write_text(json.dumps({"radio": [{"id": ""}, "x", {"id": "7"}], "other": "no"}), encoding="utf-8")
    assert Followed(f).of("radio") == [{"id": "7"}] and Followed(f).of("other") == []


def test_grillo_p_reads_the_followed_elements():
    assert module(pinned=["Totale 3", "", "Pronto"]).report(1) == "Totale 3. Pronto"
    assert module(["A"]).report(1) is None


# --- the registry --------------------------------------------------------------------------------------------

def test_name_is_the_default_one():
    assert WatchModule(None).name == Module.name


@pytest.mark.skipif(sys.platform != "win32", reason="the stock modules are built only on Windows")
def test_default_on_windows_and_not_for_programs_with_a_module():
    r = Registry.stock(None, window_name=lambda h: "radio")
    assert isinstance(r.default, WatchModule)
    assert r.for_device({"classe": "x"}, 1) is r.default
    r = Registry.stock(None, window_name=lambda h: "mp3directcut")
    assert r.for_device({"classe": "x"}, 1).name == "mp3directcut"
