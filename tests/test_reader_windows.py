# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of how the Reader says an element (phrase and states): Windows is required, because reader.py loads it.

Run them on Windows (python -m pytest tests/test_reader_windows.py); elsewhere they are skipped.
"""

import sys
import time
from types import SimpleNamespace

import pytest

from grillo import reader_text
from grillo.i18n import _, pgettext

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def reader():
    return pytest.importorskip("grillo.reader")


def pos(position, amount):
    """"1 di 22" in Italian, "1 of 22" in English: how the Reader says the position."""
    return _("{position} of {total}").format(position=position, total=amount)


def locked(key):
    """The text said when IT policies pin a setting, with its label in Grillo's language."""
    from grillo import settings

    label = settings.SCHEMA[key].label_text()
    return _("{label}: set by the IT policies").format(label=label)


def test_a_switch_is_called_switch_and_is_on_or_off(language, reader):
    d = {"nome": "Ancoraggio finestre", "tipo": 50000, "classe": "ToggleSwitch", "ha_spunta": True, "spunta": 1}
    assert reader.phrase(d) == f"Ancoraggio finestre, {_('switch')}, {pgettext("switch", "on")}"
    assert reader.phrase({**d, "spunta": 0}) == f"Ancoraggio finestre, {_('switch')}, {pgettext("switch", "off")}"
    if language == "it":  # anchor: the Italian catalog
        assert reader.phrase(d) == "Ancoraggio finestre, interruttore, attivato"


def test_the_parts_of_an_element_are_those_of_the_sentence_with_their_field(language, reader):
    d = {"nome": "Mostra file nascosti", "tipo": 50024, "ha_spunta": True, "spunta": 1, "posizione": 1, "quanti": 22}
    assert reader_text.parts(d) == [("nome", "Mostra file nascosti"), ("stato", pgettext("item with a check box", "checked")), ("posizione", pos(1, 22))]
    d = {"nome": "Ricordami", "tipo": 50002, "ha_spunta": True, "spunta": 0}
    assert reader_text.parts(d) == [("nome", "Ricordami"), ("ruolo", _("check box")), ("stato", _("not checked"))]
    assert reader.phrase(d) == f"Ricordami, {_('check box')}, {_('not checked')}"
    if language == "it":  # anchor: the Italian catalog
        assert reader.phrase(d) == "Ricordami, casella di controllo, non selezionata"


def test_a_row_of_a_classic_list_says_its_other_columns_after_the_name(reader):
    # Disk Management: the volume, then layout, type, file system, status, capacity, free space.
    d = {"nome": "(C:)", "tipo": 50007, "ha_selezione": True, "selezionato": True,
         "colonne": ["Semplice", "Di base", "NTFS", "237,81 GB", "28 %"]}
    assert reader_text.parts(d)[:3] == [("nome", "(C:)"), ("nome", "Semplice"), ("nome", "Di base")]
    assert reader.phrase(d) == "(C:), Semplice, Di base, NTFS, 237,81 GB, 28 %"


def test_an_element_without_name_or_role_has_the_type_as_role(language, reader):
    assert reader_text.parts({"tipo": 50025, "tipo_locale": "riquadro"}) == [("ruolo", "riquadro")]
    assert reader.phrase({"tipo": 50025}) == _("element")


def test_writing_in_a_field_the_bar_follows_the_line(fake_reader, fake_display):
    from grillo.braille import Braille

    l = fake_reader
    l.braille = Braille(fake_display)
    l._last_element, l._line, l._word = {"tipo": 50004}, ("cia", 3), ""
    l._key(0x4F, "o", 0.0)
    assert fake_display.line == "ciao" and fake_display.cursor == 4
    l._key(0x08, "", 0.1)  # Backspace of a letter just typed
    assert fake_display.line == "cia" and fake_display.cursor == 3


def test_in_a_password_the_bar_does_not_show_the_line(fake_reader, fake_display):
    from grillo.braille import Braille

    l = fake_reader
    l.braille = Braille(fake_display)
    l._last_element, l._line, l._word = {"tipo": 50004, "password": True}, ("segreto", 7), ""
    assert l._line_to_braille() is False
    assert fake_display.written_ones == []


def test_a_two_state_button_stays_pressed_or_not_pressed(language, reader):
    d = {"nome": "Grassetto", "tipo": 50000, "classe": "Button", "ha_spunta": True, "spunta": 1}
    assert reader.phrase(d) == f"Grassetto, {_('button')}, {_('pressed')}"


def test_a_tree_item_with_a_check_is_checked_not_pressed(language, reader):
    d = {"nome": "Mostra file nascosti", "tipo": 50024, "ha_spunta": True, "spunta": 1, "posizione": 1, "quanti": 22}
    assert reader.phrase(d) == f"Mostra file nascosti, {pgettext("item with a check box", "checked")}, {pos(1, 22)}"
    assert reader.states({**d, "spunta": 0}) == [pgettext("item with a check box", "not checked")]
    if language == "it":  # anchor: the Italian catalog
        assert reader.phrase(d) == "Mostra file nascosti, spuntato, 1 di 22"


def test_a_menu_item_that_opens_is_a_submenu_and_does_not_change_state_when_opening(language, reader):
    d = {"nome": "File", "tipo": 50011, "ha_espansione": True, "espansione": 0, "posizione": 1, "quanti": 6}
    assert reader.phrase(d) == f"File, {_('submenu')}, {pos(1, 6)}"
    assert reader.states({**d, "espansione": 1}) == reader.states(d)


def test_a_menu_item_without_a_submenu_says_nothing_more(reader):
    assert reader.phrase({"nome": "Trova", "tipo": 50011, "ha_espansione": True, "espansione": 3}) == "Trova"


def test_a_combo_box_says_the_chosen_voice(language, reader):
    d = {"nome": "Mostra schede", "tipo": 50003, "ha_espansione": True, "espansione": 0, "ha_valore": True,
         "valore": "3 schede più recenti"}
    assert reader.phrase(d) == \
        f"Mostra schede, {_('combo box')}, {_('collapsed')}, 3 schede più recenti"


def test_a_slider_with_only_the_text_of_its_value_says_it(language, reader):
    # REAPER, OSARA's FX parameters (P): the trackbar has no number (RangeValue), only the text "-0.1 dB".
    d = {"nome": "Value:", "tipo": 50015, "ha_valore": True, "valore": "-0.1 dB"}
    assert reader.states(d) == ["-0.1 dB"]
    assert reader.phrase(d) == f"Value:, {_('slider')}, -0.1 dB"
    # The text says more than the number (a unit, "center"): when there are both, the text.
    assert reader.states({**d, "ha_intervallo": True, "intervallo": 42.0}) == ["-0.1 dB"]
    assert reader.states({"nome": "Volume", "tipo": 50015, "ha_intervallo": True, "intervallo": 40.0}) == ["40"]
    assert reader.states({"nome": "Copie", "tipo": 50016, "ha_valore": True, "valore": "3"}) == ["3"]


def test_a_table_cell_says_its_content_after_the_name(reader):
    # WinForms DataGridView: the name is the place ("Nome Riga 0"), the content is only in the value.
    d = {"nome": "Nome Riga 0", "tipo": 50029, "ha_valore": True, "valore": "Mario"}
    assert reader.phrase(d) == "Nome Riga 0, Mario"
    assert reader.states({**d, "valore": "Nome Riga 0"}) == []      # a value equal to the name: once is enough
    assert reader.states({**d, "valore": ""}) == []


def test_an_option_button_only_says_whether_it_is_selected(language, reader):
    # Firefox exposes both the tick and the selection of radio buttons: once is enough
    d = {"nome": "Rosso", "tipo": 50013, "ha_spunta": True, "spunta": 0, "ha_selezione": True, "selezionato": False}
    assert reader.states(d) == [_("not selected")]
    assert reader.states({"nome": "Rosso", "tipo": 50013, "ha_spunta": True, "spunta": 1}) == [_("selected")]


def test_a_voice_that_loses_the_selection_to_an_arrow_is_not_announced(language, reader):
    not_selected, not_checked, ticked = _("not selected"), _("not checked"), pgettext("item with a check box", "checked")
    assert reader.changes({"tipo": 50007}, [not_selected], arrow=True) == []
    assert reader.changes({"tipo": 50007}, [not_selected], arrow=False) == [not_selected]
    assert reader.changes({"tipo": 50002}, [not_checked], arrow=True) == [not_checked]
    assert reader.changes({"tipo": 50007}, [ticked], arrow=True) == [ticked]


# --- the whole fake Reader: what it says when the focus changes (see also test_menu_windows.py) ---

OK = {"nome": "OK", "tipo": 50000, "rect": (10, 10, 60, 20), "hwnd": 5, "pid": 1, "abilitato": True}
WINDOW = {"nome": "Opzioni", "tipo": 50032, "rect": (0, 0, 400, 300), "hwnd": 4, "pid": 1, "abilitato": True}
FIELD = {"nome": "Cerca", "tipo": 50004, "rect": (0, 0, 100, 20), "hwnd": 6, "pid": 1, "ha_valore": True, "valore": "mouse"}


class FakeVoice:
    def __init__(self):
        self.spoken_texts = []

    def say(self, text, interrupt=True, since=None, force=False, generation=None, written=False):
        self.spoken_texts.append(text)


@pytest.fixture
def fake(reader, monkeypatch):
    L = reader.Reader
    f = SimpleNamespace(voice=FakeVoice(), web=SimpleNamespace(on_focus=lambda d, fin: False), _last_element=None,
                        _last_at=0.0, _key_at=0.0, _verify=0.0, _nav=None, _line=None, _deferred=None,
                        _tab=None, _spoken_choice=None, _mute_since=0.0, _stalled=0, _late_since=(0, 0.0), _vk=0, _read=None, _col_focus=None,
                        _consequence_said=False,
                        _announced={}, _fields_window=0, _protected=0,
                        _window=reader.user32.GetForegroundWindow())
    f._focus = lambda d, t: L._focus(f, d, t)
    f._focus_now = lambda: L._focus_now(f)
    f._without_focus = lambda: L._without_focus(f)
    f.braille = reader.braille.Braille(None)
    f._line_to_braille = lambda: L._line_to_braille(f)
    f._element_to_braille = lambda d, **k: L._element_to_braille(f, d, **k)
    f._typing, f._header = SimpleNamespace(end=lambda: None), ""
    f._formats_of = lambda *a, **k: None
    f.java = SimpleNamespace(focus_now=lambda hwnd: None, menu_open=lambda: False, ready_since=0.0)
    from grillo.app_modules import Registry

    f.app_modules = Registry.stock(f, window_name=lambda hwnd: "")
    f.module = f.app_modules.default
    f._focus_module = lambda d: L._focus_module(f, d)
    f._spun_value = lambda d: L._spun_value(f, d)
    f._moved_part = lambda d: L._moved_part(f, d)
    f._value_changing = lambda unit: L._value_changing(f, unit)
    f._single_line_value = lambda d: L._single_line_value(f, d)
    f.answer = dict(OK)
    monkeypatch.setattr(reader.events, "focus_now", lambda: f.answer and dict(f.answer))
    monkeypatch.setattr(reader.events, "line_and_position", lambda: None)
    monkeypatch.setattr(reader.events, "text_at_cursor", lambda unit: None)
    monkeypatch.setattr(reader.menu, "opened", lambda class_name=None: False)
    return L, f


def test_a_pass_through_window_is_not_said_if_the_element_arrives_right_after(fake):
    L, f = fake
    f.answer = dict(WINDOW)
    L._look_again(f)
    assert f.voice.spoken_texts == [] and f._verify > 0     # it will look again
    f.answer = dict(OK)
    L._look_again(f)
    assert f.voice.spoken_texts == ["OK, pulsante"]


def test_a_window_on_which_the_focus_stays_is_said(fake, reader, monkeypatch):
    L, f = fake
    f.answer = dict(WINDOW)
    L._look_again(f)
    monkeypatch.setattr(reader, "PASSING_DELAY", 0.0)
    L._look_again(f)
    assert f.voice.spoken_texts == ["Opzioni, finestra"]


def test_the_whole_desktop_is_never_said_but_tried_again(fake, reader, monkeypatch):
    L, f = fake
    f.answer = {"nome": "Desktop 1", "tipo": 50033, "classe": "#32769", "rect": (0, 0, 1920, 1080), "hwnd": 9, "pid": 4}
    L._look_again(f)
    assert f.voice.spoken_texts == [] and f._verify > 0
    monkeypatch.setattr(reader, "NO_ANSWER", 0.0)
    f._verify = 0.0
    L._look_again(f)
    assert f.voice.spoken_texts == [] and f._verify == 0.0   # after a while it stops retrying


def test_if_the_application_does_not_answer_it_retries(fake):
    L, f = fake
    f.answer = None
    L._look_again(f)
    assert f.voice.spoken_texts == [] and f._verify > 0
    f.answer = dict(OK)
    L._look_again(f)
    assert f.voice.spoken_texts == ["OK, pulsante"] and f._mute_since == 0.0


def test_after_ctrl_tab_it_says_which_tab_you_ended_up_on(fake):
    L, f = fake
    now = time.perf_counter()
    f._last_element, f._key_at = dict(WINDOW), now
    L._choice(f, "Cartelle", 37, now)
    L._look_again(f)
    assert f.voice.spoken_texts == ["scheda Cartelle. OK, pulsante"]
    f.answer = {**OK, "nome": "Annulla"}
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == "Annulla, pulsante"     # once only


def test_the_text_of_a_grillo_page_is_said_by_the_focus_that_follows(fake):
    # The wizard says the new page, and right after the focus arrives there: said separately, the
    # focus (which interrupts) silenced it and only the window title and the button were left.
    L, f = fake
    L._speak_with_focus(f, "Benvenuto in Grillo. Grillo legge lo schermo.")
    assert f.voice.spoken_texts == []
    L._look_again(f)
    assert f.voice.spoken_texts == ["Benvenuto in Grillo. Grillo legge lo schermo. OK, pulsante"]
    assert f._col_focus is None
    L._look_again(f)
    assert len(f.voice.spoken_texts) == 1                        # once only


def test_the_label_of_the_page_taking_focus_does_not_repeat_the_title(fake):
    L, f = fake
    f.answer = {"nome": "Il tasto Grillo", "tipo": 50020, "rect": (0, 0, 300, 40), "hwnd": 5, "pid": 1}
    L._speak_with_focus(f, "Il tasto Grillo. Tenuto premuto dà i comandi.")
    L._look_again(f)
    assert f.voice.spoken_texts == ["Il tasto Grillo. Tenuto premuto dà i comandi."]


def test_the_text_of_a_page_without_a_new_focus_is_said_by_itself(fake):
    L, f = fake
    L._speak_with_focus(f, "Il microfono.")
    L._without_focus(f)
    assert f.voice.spoken_texts == ["Il microfono."] and f._col_focus is None


def test_a_suggestion_chosen_under_a_field_is_said_if_the_focus_stays_in_the_field(fake):
    L, f = fake
    now = time.perf_counter()
    f._last_element, f._key_at, f._read = dict(FIELD), now, (3, now)
    L._choice(f, "Dimensione puntatore mouse", 34, now)
    assert f._read is None                              # the field's line is not read
    L._suggestion(f)
    assert f.voice.spoken_texts == ["Dimensione puntatore mouse"] and f._spoken_choice is None


def test_a_chosen_voice_that_also_takes_the_focus_is_said_by_the_focus(fake):
    L, f = fake
    now = time.perf_counter()
    f._last_element, f._key_at = dict(FIELD), now
    L._choice(f, "due.txt", 34, now)
    f.answer = {"nome": "due.txt", "tipo": 50007, "rect": (0, 0, 10, 10), "hwnd": 7, "pid": 1, "posizione": 2, "quanti": 4}
    L._look_again(f)
    assert f.voice.spoken_texts == ["due.txt, 2 di 4"] and f._spoken_choice is None


def test_the_same_element_that_moves_after_a_long_time_is_not_repeated(fake):
    L, f = fake
    airplane = {"nome": "Modalità aereo", "tipo": 50000, "rect": (10, 10, 50, 20), "hwnd": 8, "pid": 2, "rid": (42, 8, 3)}
    L._focus(f, dict(airplane), time.perf_counter() - 5)
    L._focus(f, dict(airplane, rect=(10, 90, 50, 20)), time.perf_counter())
    assert f.voice.spoken_texts == ["Modalità aereo, pulsante"]


def test_the_same_paragraph_changed_by_writing_is_not_reread(fake):
    L, f = fake
    par = {"nome": "seconda riga", "tipo": 50025, "rect": (0, 0, 300, 20), "hwnd": 3, "pid": 9, "rid": (42, 3, 7),
           "paragrafo": True}
    f.answer = dict(par)
    L._look_again(f)
    f.answer = {**par, "nome": "seconda rig"}
    L._look_again(f)
    assert f.voice.spoken_texts == ["seconda riga"]
    f.answer = {**par, "nome": "terza riga", "rid": (42, 3, 8), "rect": (0, 20, 300, 20)}
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == "terza riga"             # another paragraph: it is read


def test_a_slider_moved_with_the_arrows_says_its_new_value(fake):
    # REAPER, ReaComp, P, Threshold: each arrow changes only the text of the trackbar's value.
    L, f = fake
    slider = {"nome": "Value:", "tipo": 50015, "classe": "msctls_trackbar32", "rect": (0, 0, 200, 20), "hwnd": 3,
              "pid": 9, "ha_valore": True, "valore": "+0.0 dB"}
    f.answer = dict(slider)
    L._look_again(f)
    f._vk = 0x28
    f.answer = {**slider, "valore": "-0.1 dB"}
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == "-0.1 dB"


def test_a_number_field_changed_with_up_and_down_says_its_new_value(fake):
    # WinForms NumericUpDown and DomainUpDown: the focus is in the field, the arrows change its whole value.
    L, f = fake
    field = {"nome": "Copie", "tipo": 50004, "rect": (0, 0, 80, 20), "hwnd": 3, "pid": 9, "ha_valore": True,
             "valore": "5"}
    f._say_suggestion = lambda d: False            # no suggestion list under the field
    f.answer = dict(field)
    L._look_again(f)
    f._vk = 0x26
    f.answer = {**field, "valore": "6"}
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == "6"
    f.answer = {**field, "valore": "6"}           # up in a field that does not change (a multiline text): nothing
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == "6" and len(f.voice.spoken_texts) == 2
    f._vk = 0x41                                   # a letter typed changes the value too: that is the echo's job
    f.answer = {**field, "valore": "6a"}
    L._look_again(f)
    assert len(f.voice.spoken_texts) == 2
    f._vk = 0x28
    f.answer = {**field, "valore": "", "password": True}
    L._look_again(f)
    assert len(f.voice.spoken_texts) == 2         # never a password's value


# --- Java programs: Windows gives the frame, the bridge gives the element (java.py) ---

FRAME = {"nome": "audit-grillo swing", "tipo": 50032, "classe": "SunAwtFrame", "rect": (0, 0, 400, 500), "hwnd": 77,
           "pid": 5, "abilitato": True}
JAVA_CHECKBOX = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
                "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}


def test_of_a_java_window_the_element_given_by_the_bridge_is_spoken(language, fake):
    L, f = fake
    f.answer = dict(FRAME)
    asked = []
    checkbox = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
               "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}
    f.java.focus_now = lambda hwnd: asked.append(hwnd) or dict(checkbox)
    L._look_again(f)
    phrase = ", ".join(["Accetto la prova", _("check box"), _("not checked")])
    assert asked == [77] and f.voice.spoken_texts == [phrase]
    if language == "it":  # anchor
        assert f.voice.spoken_texts == ["Accetto la prova, casella di controllo, non selezionata"]
    checkbox["spunta"] = 1
    L._look_again(f)
    assert f.voice.spoken_texts[-1] == _("checked")            # the state that changes after Space
    if language == "it":  # anchor
        assert f.voice.spoken_texts[-1] == "selezionata"


def test_if_the_bridge_does_not_answer_the_frame_stays_and_it_retries_as_soon_as_it_starts(fake, reader, monkeypatch):
    L, f = fake
    f.answer = dict(FRAME)
    f.java.ready_since = time.perf_counter()
    assert L._focus_now(f)["tipo"] == 50032 and f._verify > 0
    f.java.ready_since, f._verify = 0.0, 0.0
    assert L._focus_now(f)["tipo"] == 50032 and f._verify == 0.0   # bridge off: no insisting


def test_with_a_java_menu_open_it_does_not_go_back_to_the_previous_focus(fake):
    L, f = fake
    voice = {"java": True, "menu_java": True, "nome": "Apri", "tipo": 50011, "di_menu": [], "hwnd": 0, "pid": 0,
            "rect": (0, 0, 80, 20), "abilitato": True, "posizione": 2, "quanti": 4}
    L._menu_java(f, dict(voice), time.perf_counter())
    f.java.menu_open = lambda: True
    f.answer = dict(FRAME)
    L._look_again(f)
    assert f.voice.spoken_texts == ["Apri, 2 di 4"]


def test_with_a_java_menu_open_the_bridge_answering_the_previous_element_is_not_heard(language, fake):
    # The bridge really answers: for Java the focus stays on the earlier box, but the menu is open.
    L, f = fake
    voice = {"java": True, "menu_java": True, "nome": "Apri", "tipo": 50011, "di_menu": [], "classe": "Java",
            "hwnd": 77, "pid": 0, "rect": (0, 0, 80, 20), "abilitato": True, "posizione": 2, "quanti": 4}
    L._menu_java(f, dict(voice), time.perf_counter())
    f.java.menu_open = lambda: True
    f.java.focus_now = lambda hwnd: {**JAVA_CHECKBOX, "classe": "Java"}
    f.answer = dict(FRAME)
    L._look_again(f)
    assert f.voice.spoken_texts == ["Apri, " + pos(2, 4)]
    if language == "it":  # anchor
        assert f.voice.spoken_texts == ["Apri, 2 di 4"]


def test_the_phases_of_a_sentence_add_up_to_the_whole_delay():
    from grillo.speech import STAGES, phases

    stages = {"segnale": 1.004, "lavoro": 1.006, "richiesta": 1.018, "presa": 1.019, "sintetizzata": 1.089}
    f = phases(1.0, stages, 1.099, 0.012)
    assert tuple(f) == STAGES
    assert f["evento"] == pytest.approx(4) and f["descrizione"] == pytest.approx(12) and f["sintesi"] == pytest.approx(70)
    assert sum(f.values()) == pytest.approx((1.099 - 1.0 + 0.012) * 1000)


def test_without_a_windows_event_the_time_goes_to_the_next_phase():
    from grillo.speech import phases

    f = phases(1.0, {"lavoro": 1.002, "richiesta": 1.003, "presa": 1.003, "sintetizzata": 1.033}, 1.040, 0.0)
    assert f["evento"] is None and f["lettore"] == pytest.approx(2)
    assert sum(v for v in f.values() if v is not None) == pytest.approx(40)


@pytest.fixture
def arrow(fake, monkeypatch, reader):
    """The fake Reader right after down arrow in a field: the cursor event arrives."""
    L, f = fake
    f._last_element, f._vk, f._lines = dict(FIELD), 0x28, None
    f._more_lines = lambda when: L._more_lines(f, when)
    f.java = SimpleNamespace(text_at_cursor=lambda unit: None)
    monkeypatch.setattr(reader.events, "text_at_cursor", lambda unit: "Seconda riga qui")
    return L, f


def test_in_a_wrapping_field_the_line_is_read_at_once(arrow, monkeypatch, reader):
    L, f = arrow
    asked = []
    monkeypatch.setattr(reader.events, "more_lines", lambda: asked.append(1) or True)
    now = time.perf_counter()
    f._read = (reader.events.LINE, now)
    L._cursor(f, now)
    assert f.voice.spoken_texts == ["Seconda riga qui"] and f._read is None


def test_in_a_one_line_field_the_voice_of_the_suggestions_is_waited_for(arrow, monkeypatch, reader):
    L, f = arrow
    asked = []
    monkeypatch.setattr(reader.events, "more_lines", lambda: asked.append(1) or False)
    now = time.perf_counter()
    f._read = (reader.events.LINE, now)
    L._cursor(f, now)
    L._cursor(f, now)  # a second cursor event for the same key: the text is not requested again
    assert f.voice.spoken_texts == [] and f._read is not None and len(asked) == 1


@pytest.mark.parametrize("mac, said", [(True, ["Aosta"]), (False, ["Seconda riga qui"])])
def test_on_the_mac_the_field_of_a_page_with_suggestions_is_a_combo_box(arrow, monkeypatch, reader, mac, said):
    # Safari says the chosen option without moving the focus to it; on Windows the browsers move it.
    L, f = arrow
    monkeypatch.setattr(reader.platform, "MAC", mac)
    monkeypatch.setattr(reader.events, "more_lines", lambda: False)
    f._last_element = {"tipo": 50003}
    f._say_suggestion = lambda d: f.voice.say("Aosta") or True
    f._read = (reader.events.LINE, 0.0)
    L._cursor(f, 1.0)
    assert f.voice.spoken_texts == said


def test_in_a_one_line_field_a_value_changing_with_the_arrows_is_left_to_the_value(arrow, monkeypatch, reader):
    # Java spin boxes: the caret moves while the text is replaced ("" between "Medio" and "Alto"). The line read
    # then was "empty", or the number twice with _spun_value: the new value is said by _spun_value, once.
    L, f = arrow
    monkeypatch.setattr(reader.events, "more_lines", lambda: False)
    f._say_suggestion = lambda d: False
    f._read = (reader.events.LINE, 0.0)          # long ago: the wait for the suggestions is over
    L._cursor(f, 1.0)
    assert f.voice.spoken_texts == [] and f._read is None and f._verify > 0   # it looks again: the value is said there
    monkeypatch.setattr(reader.events, "text_at_cursor", lambda unit: "mouse")   # the same value: the line as before
    f._read, f._verify = (reader.events.LINE, 0.0), 0.0
    L._cursor(f, 1.0)
    assert f.voice.spoken_texts == ["mouse"]


# --- speed, volume and echo are saved (the fixtures are in conftest.py) ---

def test_speed_is_saved(language, fake_reader, settings_tmp):
    fake_reader.faster()
    assert settings_tmp.value("reader.rate") == 4  # default 3
    assert fake_reader.voice.speed == 4
    assert fake_reader.voice.spoken[-1] == _("Rate {value}").format(value=4)


def test_the_saved_speed_stays_in_the_file(fake_reader, settings_tmp):
    fake_reader.slower()
    settings_tmp.reload()
    assert settings_tmp.value("reader.rate") == 2


def test_speed_does_not_exceed_the_limits(fake_reader, settings_tmp):
    for __ in range(20):
        fake_reader.faster()
    assert settings_tmp.value("reader.rate") == 10
    assert fake_reader.speed_of(+1) == 10


def test_volume_does_not_go_below_10(language, fake_reader, settings_tmp):
    for __ in range(20):
        fake_reader.quieter()
    assert settings_tmp.value("reader.volume") == 10
    assert fake_reader.voice.volume == 10
    assert fake_reader.voice.spoken[-1] == _("Volume {value}").format(value=10)


def test_volume_goes_up_in_steps_of_10(fake_reader, settings_tmp):
    fake_reader.volume_of(-30)
    assert fake_reader.volume_of(+10) == 80
    assert settings_tmp.value("reader.volume") == 80


def test_echo_is_saved_and_can_be_forced(language, fake_reader, settings_tmp):
    fake_reader.change_character_echo()
    assert fake_reader.character_echo is False
    assert settings_tmp.value("keyboard.echo_characters") is False
    assert fake_reader.voice.spoken[-1] == _("Character echo off")
    assert fake_reader.eco("parole") is False
    assert settings_tmp.value("keyboard.echo_words") is False
    assert fake_reader.eco("parole", True) is True
    assert fake_reader.word_echo is True
    assert fake_reader.voice.spoken[-1] != _("Word echo on")  # eco() does not speak: the commands do


def test_key_echo_says_the_same_sentence_as_before(language, fake_reader):
    fake_reader.change_word_echo()
    fake_reader.change_word_echo()
    assert fake_reader.voice.spoken == [_("Word echo off"), _("Word echo on")]
    if language == "it":  # anchor: the Italian catalog
        assert fake_reader.voice.spoken == ["Eco delle parole spento", "Eco delle parole attivo"]


def test_blocked_setting_does_not_change_and_says_so(language, fake_reader, policies_lock_speed):
    fake_reader.faster()
    assert fake_reader.voice.spoken == [locked("reader.rate")]
    if language == "it":  # anchor: the Italian catalog
        assert fake_reader.voice.spoken == ["Velocità: la fissano i criteri dell'IT"]
    assert fake_reader.voice.speed == 3
    assert fake_reader.change_setting("reader.rate", 7) is None
    assert fake_reader.speed_of(+1) is None
    assert fake_reader.voice.speed == 3


def test_without_a_user_file_it_applies_without_saving(fake_reader, settings_tmp):
    settings_tmp.user_file = None
    assert fake_reader.change_setting("reader.rate", 5) == 5
    assert fake_reader.voice.speed == 5


def test_the_ui_is_told_of_the_change(fake_reader):
    fake_reader.channel = SimpleNamespace(send=fake_reader.sent.append)
    fake_reader.louder()
    assert fake_reader.sent == [{"t": "impostazioni_cambiate", "a": "interfaccia", "chiavi": ["reader.volume"]},
                                {"t": "impostazioni_cambiate", "a": "supervisore", "chiavi": ["reader.volume"]}]


def test_blocked_volume_and_echo_return_none(language, fake_reader, settings_tmp, tmp_path):
    import json
    (tmp_path / "policies.json").write_text(json.dumps({"locked": {"reader.volume": 50, "keyboard.echo_words": True}}),
                                           encoding="utf-8")
    settings_tmp.reload()
    assert fake_reader.volume_of(-10) is None
    assert fake_reader.eco("parole", False) is None
    fake_reader.quieter()
    fake_reader.change_word_echo()
    assert len(fake_reader.voice.spoken) == 4
    pending_queue = _("{label}: set by the IT policies").format(label="X").split("X", 1)[1]
    assert all(d.endswith(pending_queue) for d in fake_reader.voice.spoken)  # and nothing else


def test_the_core_applies_like_the_keys(fake_reader):
    fake_reader.apply_setting("reader.rate", 7)
    fake_reader.apply_setting("reader.volume", 40)
    fake_reader.apply_setting("keyboard.echo_words", False)
    assert (fake_reader.voice.speed, fake_reader.voice.volume, fake_reader.word_echo) == (7, 40, False)


# --- the keyboard rotor (Grillo+Alt+arrows) ---

@pytest.fixture
def in_front(reader, monkeypatch):
    """The foreground window is 7."""
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: 7)


@pytest.fixture
def keys_sent(reader, monkeypatch):
    """The keys the Reader sends with keybd_event: (vk, flag); the scan codes in sent_scan."""
    sent = []
    sent_scan = {}

    def send(vk, scan, flag, extra):
        sent.append((vk, flag))
        sent_scan[vk] = scan

    monkeypatch.setattr(reader.user32, "keybd_event", send)
    monkeypatch.setattr(reader, "_scan_mandati", sent_scan, raising=False)
    return sent


@pytest.fixture
def alt_held(fake_reader):
    """The user holds left Alt (Grillo+Alt+arrow): the hook sees it down."""
    fake_reader.keys = SimpleNamespace(_down={0xA4})


def test_web_context_text_other(fake_reader, in_front):
    from grillo.app_modules.web import WebModule

    l = fake_reader
    assert l.rotor_context() == "altro"
    l._last_element = {"tipo": 50004}
    assert l.rotor_context() == "testo"
    l._last_element = {"tipo": 50020, "paragrafo": True}  # a LibreOffice paragraph
    assert l.rotor_context() == "testo"
    l._last_element = {"tipo": 50000}
    l.module = WebModule(l)  # the focus has moved into the browser page
    l.web.index, l.web.inside = SimpleNamespace(hwnd=7), True
    assert l.rotor_context() == "web"
    l.web.typing = True
    assert l.rotor_context() == "testo"
    l.web.index.hwnd = 8  # the page belongs to another window
    assert l.rotor_context() == "altro"


def test_in_the_address_bar_it_is_not_the_page(fake_reader, in_front):
    l = fake_reader
    l.web.index, l.web.inside = SimpleNamespace(hwnd=7), False  # the focus is outside the page
    l._last_element = {"tipo": 50004}                                   # in the address bar
    assert l.rotor_context() == "testo"
    l._last_element = {"tipo": 50000}                                   # on a browser button
    assert l.rotor_context() == "altro"
    l.web.typing = True                                        # left over from before: it does not count
    assert l.rotor_context() == "altro"


def test_turn_says_name_and_value(language, fake_reader):
    fake_reader.rotor.context("altro")
    fake_reader.rotor_right()          # from speed to volume
    assert fake_reader.voice.spoken[-1] == f"{_('Volume')}, 100"


def test_turning_backwards_says_the_echo(language, fake_reader):
    fake_reader.rotor_left()        # from speed to the last: word echo
    assert fake_reader.voice.spoken[-1] == f"{_('Word echo')}, {_('on')}"


def test_turning_on_a_mode_that_is_not_a_setting_only_the_name_is_said(language, fake_reader, in_front):
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.rotor_right()          # from characters to words
    assert fake_reader.voice.spoken == [_("Words")]


def test_up_down_on_the_speed_saves(language, fake_reader, settings_tmp):
    fake_reader.rotor_down()             # on the speed mode: down = slower
    assert settings_tmp.value("reader.rate") == 2
    fake_reader.rotor_up()
    fake_reader.rotor_up()
    assert settings_tmp.value("reader.rate") == 4
    assert fake_reader.voice.spoken == [_("Rate {value}").format(value=v) for v in (2, 3, 4)]


def test_up_down_on_the_volume(language, fake_reader, settings_tmp):
    fake_reader.rotor_right()
    fake_reader.rotor_down()
    assert settings_tmp.value("reader.volume") == 90
    assert fake_reader.voice.spoken[-1] == _("Volume {value}").format(value=90)


def test_up_and_down_on_the_echo_change_it(language, fake_reader, settings_tmp):
    fake_reader.rotor_right()
    fake_reader.rotor_right()          # character echo
    fake_reader.rotor_up()
    assert settings_tmp.value("keyboard.echo_characters") is False
    fake_reader.rotor_down()
    assert settings_tmp.value("keyboard.echo_characters") is True
    assert fake_reader.voice.spoken[-2:] == [_("Character echo off"), _("Character echo on")]


def test_blocked_setting_the_rotor_adds_nothing(language, fake_reader, policies_lock_speed):
    fake_reader.rotor_up()
    assert fake_reader.voice.spoken == [locked("reader.rate")]


def test_the_disc_knows_where_the_rotor_is(language, fake_reader):
    fake_reader.channel = SimpleNamespace(send=fake_reader.sent.append)
    fake_reader.rotor_right()
    modes = [_("Rate"), _("Volume"), _("Character echo"), _("Word echo")]
    assert fake_reader.sent == [{"t": "rotore", "a": "interfaccia", "modi": modes, "scelto": 1, "valore": "100"}]
    fake_reader.rotor_down()
    assert fake_reader.sent[-1] == {"t": "rotore", "a": "interfaccia", "modi": modes, "scelto": 1, "valore": "90"}


def test_in_the_page_up_and_down_go_to_the_chosen_type(language, fake_reader, in_front):
    from grillo.app_modules.web import WebModule
    from grillo.keys import VK

    asked = []
    fake_reader.web = SimpleNamespace(index=SimpleNamespace(hwnd=7), typing=False, inside=True,
                                        from_rotor=lambda vk, back, t: asked.append((vk, back)))
    fake_reader.module = WebModule(fake_reader)  # the focus is in the browser page
    fake_reader.rotor_down()             # headings, forward
    fake_reader.rotor_right()          # links
    fake_reader.rotor_up()              # links, backward
    assert asked == [(VK["h"], False), (VK["k"], True)]
    assert fake_reader.voice.spoken == [_("Links")]  # what it finds is said by the page


def test_the_disc_also_shows_when_moving_in_the_page_and_in_the_text(language, fake_reader, in_front, keys_sent,
                                                                     alt_held):
    from grillo.app_modules.web import WebModule

    l = fake_reader
    l.channel = SimpleNamespace(send=l.sent.append)
    l.web = SimpleNamespace(index=SimpleNamespace(hwnd=7), typing=False, inside=True,
                            from_rotor=lambda vk, back, t: None)
    l.module = WebModule(l)                # the focus is in the browser page
    l.rotor_down()                         # headings, forward
    assert l.sent[-1]["t"] == "rotore" and l.sent[-1]["valore"] == ""
    assert l.sent[-1]["modi"][l.sent[-1]["scelto"]] == _("Headings")
    l.web.inside = False
    l._last_element = {"tipo": 50004}
    del l.sent[:]
    l.rotor_down()                         # characters, forward
    assert len(l.sent) == 1 and l.sent[0]["modi"][l.sent[0]["scelto"]] == _("Characters")


def test_characters_sends_the_arrow_and_asks_for_reading(fake_reader, keys_sent, reader, in_front, alt_held):
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.rotor_down()             # characters: forward
    # First a neutral key and Alt up (the user still holds Alt), then the right arrow (extended key).
    assert keys_sent == [(0xFF, 0), (0xFF, 2), (0x12, 2), (0x27, 1), (0x27, 3)]
    assert fake_reader._read[0] == reader.events.CHARACTER
    assert fake_reader.voice.spoken == []  # the character is read by _cursor
    # With the scan code, like real keys (those that are no key at all: 0).
    assert reader._scan_mandati == {0xFF: 0, 0x12: 0x38, 0x27: 0x4D}


def test_without_held_alt_only_the_arrow_goes(fake_reader, keys_sent, in_front):
    # From the touchpad gestures Alt is not down: no Alt up and no neutral key.
    fake_reader.keys = SimpleNamespace(_down=set())
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.rotor_down()
    assert keys_sent == [(0x27, 1), (0x27, 3)]


def test_in_a_libreoffice_paragraph_like_the_real_arrow(fake_reader, keys_sent, in_front, alt_held):
    fake_reader._last_element = {"tipo": 50020, "paragrafo": True}
    fake_reader.rotor_down()             # characters: the arrow goes, but it is not read at the cursor (_key does that)
    assert keys_sent[3:] == [(0x27, 1), (0x27, 3)]
    assert fake_reader._read is None and fake_reader._vk == 0x27


def test_words_and_lines_send_ctrl_arrow_and_up_arrow(fake_reader, keys_sent, reader, in_front, alt_held):
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.rotor_right()          # words
    del keys_sent[:]
    fake_reader.rotor_up()
    assert keys_sent[3:] == [(0x11, 0), (0x25, 1), (0x25, 3), (0x11, 2)]
    assert fake_reader._read[0] == reader.events.WORD
    fake_reader.rotor_right()          # lines
    del keys_sent[:]
    fake_reader.rotor_up()
    assert keys_sent[3:] == [(0x26, 1), (0x26, 3)] and fake_reader._vk == 0x26
    assert fake_reader._read[0] == reader.events.LINE


# --- the interface disc knows when the touchpad is on ---

class _FakeTouchpad:
    def __init__(self, on_fingers, on_crash=None):
        self.active = False

    def turn_on(self):
        self.active = True

    def turn_off(self):
        self.active = False


@pytest.fixture
def reader_with_channel(fake_reader, reader, monkeypatch):
    monkeypatch.setattr(reader.touchpad, "available", lambda: None)
    monkeypatch.setattr(reader.touchpad, "Touchpad", _FakeTouchpad)
    l = fake_reader
    l.touchpad, l._gestures = None, None
    l.keys = SimpleNamespace(on_esc=None, close=lambda: None, _down=set())
    l.voice.sound = lambda name: None
    l.channel = SimpleNamespace(send=l.sent.append)
    return l


def test_the_touchpad_on_and_off_is_known_by_the_ui(reader_with_channel):
    l = reader_with_channel
    l.touchpad_mode()
    assert l.sent == [{"t": "touchpad", "a": "interfaccia", "attivo": True}]
    l.touchpad_mode()
    assert l.sent[1:] == [{"t": "touchpad", "a": "interfaccia", "attivo": False}]


def test_the_touchpad_off_by_esc_or_by_closing_is_known_by_the_ui(reader_with_channel):
    l = reader_with_channel
    l.touchpad_mode()
    l._exit_touchpad(l.touchpad)             # Esc or the thread crashed
    l.touchpad_mode()
    l._turn_off_touchpad()                     # the Reader closing
    assert [m["attivo"] for m in l.sent] == [True, False, True, False]


def test_without_a_channel_the_touchpad_sends_nothing(reader_with_channel):
    l = reader_with_channel
    l.channel = None
    l.touchpad_mode()
    l.touchpad_mode()
    assert l.sent == []


# --- UI Automation notifications that ask for MostRecent ---------------------------------------------

@pytest.fixture
def notices(fake_reader, reader, monkeypatch):
    l = fake_reader
    l._announced, l._spoken_by_apps = {}, {}
    l.voice.calls = []
    l.voice.say = lambda text, interrupt=True, **kw: l.voice.calls.append((text, interrupt))
    monkeypatch.setattr(reader, "front_processes", lambda: {5})
    return l


def test_a_most_recent_notification_interrupts(notices):
    notices._notification("bar 1 beat 2", 5, "", 1.0, interrupt=True)
    assert notices.voice.calls[-1] == ("bar 1 beat 2", True)


def test_an_ordinary_notification_waits_its_turn(notices):
    notices._notification("Copied", 5, "", 1.0)
    assert notices.voice.calls[-1] == ("Copied", False)


def test_the_job_for_an_interrupting_notification_interrupts(notices, reader):
    assert reader._JOBS["notifica_subito"] == "_notification_now"
    assert "notifica_subito" in reader._FROM_EVENT
    notices._notification_now("bar 1 beat 3", 5, "", 1.0)
    assert notices.voice.calls[-1] == ("bar 1 beat 3", True)


def _clock(monkeypatch, reader):
    now = [10.0]
    monkeypatch.setattr(reader.time, "perf_counter", lambda: now[0])
    return now


def test_the_same_app_notice_after_a_second_is_said_again(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._notification("1 Drums", 5, "", 10.0)
    now[0] = 11.0
    notices._notification("1 Drums", 5, "", 11.0)
    assert [c[0] for c in notices.voice.calls] == ["1 Drums", "1 Drums"]


def test_the_same_live_region_within_two_seconds_is_said_once(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._announcement("3 results", 5, 10.0)   # a live region of a page, or an alert: the announcement route
    now[0] = 11.0
    notices._announcement("3 results", 5, 11.0)
    assert [c[0] for c in notices.voice.calls] == ["3 results"]


def test_the_same_app_notice_by_two_routes_is_said_once(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._announcement("1 Drums", 5, 10.0)
    now[0] = 10.1
    notices._announcement("1 Drums", 5, 10.1)
    assert [c[0] for c in notices.voice.calls] == ["1 Drums"]


def test_a_windows_notice_still_waits_two_seconds(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._announcement("Battery low", 0, 10.0)
    now[0] = 11.0
    notices._announcement("Battery low", 0, 11.0)
    assert [c[0] for c in notices.voice.calls] == ["Battery low"]


def test_the_same_notice_by_notification_then_announcement_is_said_once(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._notification("Copied", 5, "", 10.0)
    now[0] = 11.0
    notices._announcement("Copied", 5, 11.0)
    assert [c[0] for c in notices.voice.calls] == ["Copied"]


def test_what_grillo_said_with_the_focus_is_not_repeated_by_the_app(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._speak_with_focus("Welcome")
    now[0] = 11.0
    notices._announcement("Welcome", 5, 11.0)
    assert [c[0] for c in notices.voice.calls if c[0] == "Welcome"] == []


def test_an_app_notification_repeated_after_035_seconds_is_said_twice(notices, reader, monkeypatch):
    now = _clock(monkeypatch, reader)
    notices._notification("1 Drums", 5, "", 10.0)
    now[0] = 10.35
    notices._notification("1 Drums", 5, "", 10.35)
    assert [c[0] for c in notices.voice.calls] == ["1 Drums", "1 Drums"]


# --- no echo of one-letter shortcuts in REAPER ---------------------------------------------------------

@pytest.fixture
def echo(fake_reader):
    from grillo.app_modules.reaper import ReaperModule

    l = fake_reader
    l.character_echo = True
    l.voice.calls = []
    l.voice.say = lambda text, interrupt=True, **kw: l.voice.calls.append((text, interrupt))
    l.module = ReaperModule(l)
    return l


def test_in_reaper_a_letter_outside_a_field_is_not_echoed(echo):
    echo._last_element = {"tipo": 50033, "nome": "Track 1"}
    echo._key(0x53, "s", 1.0)
    assert echo.voice.calls == []


def test_in_a_field_of_reaper_the_echo_stays(echo):
    echo._last_element = {"tipo": 50004, "nome": "Name"}
    echo._key(0x53, "s", 1.0)
    assert [c[0] for c in echo.voice.calls] == ["s"]


def test_with_the_default_module_a_letter_outside_a_field_is_echoed(echo):
    from grillo.app_modules import Module

    echo.module = Module(echo)
    echo._last_element = {"tipo": 50033, "nome": "Track 1"}
    echo._key(0x53, "s", 1.0)
    assert [c[0] for c in echo.voice.calls] == ["s"]


# --- the consequences of a declared command (consequences.py) -------------------------------------------

class _Texts:
    """A field's source that gives these texts in turn, then keeps giving the last one."""

    def __init__(self, *texts):
        self.texts, self.reads = list(texts), 0

    def read(self):
        self.reads += 1
        return self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]


def _cutter(l, fields):
    from grillo.app_modules import Module
    from grillo.consequences import generic_phrase

    class Cutter(Module):
        def fields(self, window):
            return fields

        def command_kind(self, vk, ctrl, shift, alt):
            return {0x58: "cut", 0x49: "split"}.get(vk) if ctrl else None

        def confirms(self, kind):
            return kind == "split"

        def consequence(self, kind, before, after):
            if kind == "split":
                return f"Split at {after['position'].raw}"
            return " ".join(p for p in ("Cut", generic_phrase(fields, before, after)) if p)

    return Cutter(l)


@pytest.fixture
def cons(fake_reader, reader, monkeypatch):
    from grillo.consequences import Field, hms_value

    l = fake_reader
    l.voice.calls = []
    l.voice.say = lambda text, interrupt=True, since=None, **kw: l.voice.calls.append((text, interrupt, since))
    l.messages = []
    l.braille.message = lambda text, now, duration=None: l.messages.append(text)
    l.now = _clock(monkeypatch, reader)
    l.source = _Texts("0:01")
    l._fields = [Field("position", "cursor", l.source, hms_value)]
    l.module = _cutter(l, l._fields)
    l._stable = {"position": hms_value("0:01")}

    def settle():
        """Runs the queued consequence jobs, then each later reading when its time comes."""
        while not l._q.empty():
            job = l._q.get_nowait()
            getattr(l, reader._JOBS[job[0]])(*job[1:])
        while l._settle_next:
            l.now[0] = l._settle_next[0]
            l._consequence(*l._settle_next[1:])

    l.settle = settle
    return l


def test_after_a_declared_key_the_change_is_said_once(cons, reader):
    from grillo.consequences import say_time

    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:02", "0:02"]
    cons._key(0x58, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [(f"Cut cursor {say_time(2)}", False, 5.0)]


def test_a_confirmed_command_that_changes_nothing_is_said_after_a_while(cons, reader):
    said_at = []
    cons.voice.say = lambda text, interrupt=True, since=None, **kw: said_at.append((text, cons.now[0]))
    cons.now[0] = 5.0
    cons._key(0x49, "", 5.0, ctrl=True)   # split: the fields stay as they were
    cons.settle()
    assert said_at == [("Split at 0:01", pytest.approx(5.0 + reader.CONFIRM_AFTER))]
    assert cons.messages == ["Split at 0:01"] and cons._settle_next is None


def test_a_change_after_the_confirmation_is_taken_in_silently(cons, reader):
    from grillo.consequences import hms_value

    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:01", "0:01", "0:01", "0:01", "0:01", "0:03", "0:03"]   # a slow undo: 0.3 s
    cons._key(0x49, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [("Split at 0:01", False, 5.0)] and cons.messages == ["Split at 0:01"]
    assert cons._stable == {"position": hms_value("0:03")} and cons._settle_next is None


def test_a_command_not_confirmed_that_changes_nothing_is_silent(cons):
    cons.now[0] = 5.0
    cons._key(0x58, "", 5.0, ctrl=True)   # cut with nothing selected: nothing moves
    cons.settle()
    assert cons.voice.calls == [] and cons._settle_next is None


def test_a_confirmed_command_that_changes_the_fields_settles_as_usual(cons):
    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:02", "0:02"]
    cons._key(0x49, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [("Split at 0:02", False, 5.0)]


def test_a_key_during_playback_is_said_though_the_position_keeps_moving(cons):
    from grillo.consequences import Field, hms_value

    selection = _Texts("0:00", "0:00", "0:09", "0:09")
    cons._fields.append(Field("selection", "selection", selection, hms_value))
    cons._stable["selection"] = hms_value("0:00")
    cons.module.moving = lambda snap: {"position"}
    cons.module.consequence = lambda kind, before, after: f"Selected to {after['selection'].raw}"
    cons.source.texts = [f"0:{n:02d}" for n in range(2, 40)]
    cons.now[0] = 5.0
    cons._key(0x58, "", 5.0, ctrl=True)
    cons.settle()
    assert [c[0] for c in cons.voice.calls] == ["Selected to 0:09"]


def test_a_new_key_cancels_the_pending_consequence(cons, reader):
    from grillo.consequences import hms_value

    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:02", "0:02"]
    cons._key(0x58, "", 5.0, ctrl=True)
    job = cons._q.get_nowait()
    getattr(cons, reader._JOBS[job[0]])(*job[1:])   # the first reading, still the value before
    cons.now[0] = 5.03
    cons._key(0x74, "", 5.03)                          # F5, before the values settle
    cons.settle()
    assert [c for c in cons.voice.calls if "Cut" in c[0]] == []
    assert cons._stable == {"position": hms_value("0:02")}


def test_an_undeclared_key_only_refreshes_the_stable_snapshot(cons):
    from grillo.consequences import hms_value

    cons.now[0] = 5.0
    cons.source.texts = ["0:05", "0:05"]
    cons._key(0x74, "", 5.0)
    cons.settle()
    assert cons.voice.calls == [] and cons._stable == {"position": hms_value("0:05")}


def test_an_undeclared_key_that_changes_nothing_reads_the_fields_for_a_short_while(cons, reader):
    cons.now[0] = 5.0
    reads = cons.source.reads
    cons._key(0x41, "a", 5.0)   # typing in a field of the program: nothing watched moves
    cons.settle()
    assert cons.source.reads - reads <= 4 and cons._settle_next is None and cons._settler is None
    assert cons.now[0] == pytest.approx(5.0 + reader.CONFIRM_AFTER)


def test_an_undeclared_key_that_moves_a_field_late_is_not_said_by_the_next_command(cons):
    from grillo.consequences import Field, hms_value

    end = _Texts("0:00", "0:00", "0:10", "0:10")   # Ctrl+A: the program moves the end after the first reading
    cons._fields.append(Field("end", "end", end, hms_value))
    cons._stable["end"] = hms_value("0:00")
    cons.now[0] = 5.0
    cons._key(0x41, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [] and cons._stable["end"] == hms_value("0:10")
    cons.now[0] = 7.0
    cons._key(0x58, "", 7.0, ctrl=True)   # a declared command that moves nothing
    cons.settle()
    assert cons.voice.calls == []


def test_a_field_unreadable_for_one_reading_is_not_reported_as_changed(cons):
    from grillo.consequences import Field, hms_value, say_time

    end = _Texts(None, None, "0:10")
    cons._fields.append(Field("end", "end", end, hms_value))
    cons._stable["end"] = hms_value("0:10")
    cons.now[0] = 5.0
    cons.source.texts = ["0:05", "0:05"]
    cons._key(0x74, "", 5.0)        # the end field misses two readings while the cursor moves
    cons.settle()
    assert cons._stable == {"position": hms_value("0:05"), "end": hms_value("0:10")}
    cons.now[0] = 6.0
    cons.source.texts = ["0:05", "0:06", "0:06"]
    cons._key(0x58, "", 6.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [(f"Cut cursor {say_time(6)}", False, 6.0)]


def test_a_bare_modifier_starts_no_wait(cons):
    for vk in (0x11, 0xA2, 0x10, 0x12, 0x5B):
        cons._key(vk, "", 5.0)
    assert cons._q.empty() and cons._settle_next is None and cons.source.reads == 0


def test_without_fields_no_consequence(cons):
    cons._fields = []
    cons._key(0x58, "", 5.0, ctrl=True)
    cons._key(0x74, "", 5.1)
    assert cons._q.empty() and cons._settle_next is None and cons.source.reads == 0


def test_a_value_already_in_the_last_sentence_is_not_repeated(cons):
    from grillo.consequences import Field, hms_value, say_time

    end = _Texts("0:10", "0:10", "0:15", "0:15")
    cons._fields.append(Field("end", "end", end, hms_value))
    cons._stable["end"] = hms_value("0:10")
    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "1:23.4", "1:23.4"]
    cons._key(0x58, "", 5.0, ctrl=True)
    cons._note_spoken(f"Audio track, {say_time(83.4)}")   # what the focus said after the key
    cons.settle()
    assert cons.voice.calls == [(f"Cut end {say_time(15)}", False, 5.0)]
    # Only the value already said changed: nothing is left to say.
    cons.voice.calls.clear()
    cons.now[0] = 6.0
    cons.source.texts = ["1:23.4", "2:00", "2:00"]
    cons._key(0x58, "", 6.0, ctrl=True)
    cons._note_spoken(f"Audio track, {say_time(120)}")
    cons.settle()
    assert cons.voice.calls == []


def test_what_was_said_before_the_key_does_not_count(cons):
    from grillo.consequences import say_time

    cons._note_spoken(f"Audio track, {say_time(2)}")   # said before the key: old
    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:02", "0:02"]
    cons._key(0x58, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.voice.calls == [(f"Cut cursor {say_time(2)}", False, 5.0)]


def test_the_consequence_goes_to_braille_too(cons):
    from grillo.consequences import say_time

    cons.now[0] = 5.0
    cons.source.texts = ["0:01", "0:02", "0:02"]
    cons._key(0x58, "", 5.0, ctrl=True)
    cons.settle()
    assert cons.messages == [f"Cut cursor {say_time(2)}"]


def test_entering_a_module_with_fields_takes_the_stable_snapshot(cons, reader, monkeypatch):
    from grillo.app_modules import Module
    from grillo.consequences import hms_value

    cutter, other = cons.module, Module(cons)
    cons.module, cons._fields, cons._stable = other, [], {}
    cons.source.texts = ["0:07"]
    monkeypatch.setattr(cons.app_modules, "for_device", lambda d, window: cutter)
    cons._focus_module({"nome": "Track 1"})
    assert cons.module is cutter and cons._stable == {"position": hms_value("0:07")}
    reads = cons.source.reads
    cons._focus_module({"nome": "Track 2"})    # same module, same window: nothing is read again
    assert cons.source.reads == reads
    monkeypatch.setattr(cons.app_modules, "for_device", lambda d, window: other)
    cons._focus_module({"nome": "Desktop"})
    assert cons._fields == [] and cons._stable == {}


def test_the_key_job_carries_alt(fake_reader, reader):
    l = fake_reader
    l.voice.silence = lambda: None
    l.keys = SimpleNamespace(_down={0x12})
    l._on_key(0x58, "x")
    job = l._q.get_nowait()
    assert job[0] == "tasto" and job[-1] is True


# --- a field read with UI Automation (events.UiaField) ----------------------------------------------------

class _Element:
    CurrentControlType = 50020

    def __init__(self, value="", name="", fails=False):
        self.value, self.name, self.fails = value, name, fails
        self.CachedName = name

    def GetCurrentPropertyValue(self, pid):
        if self.fails:
            raise OSError("element not available")
        assert pid == 30045
        return self.value

    @property
    def CurrentName(self):
        if self.fails:
            raise OSError("element not available")
        return self.name


class _Found:
    def __init__(self, elements):
        self.elements, self.Length = elements, len(elements)

    def GetElement(self, i):
        return self.elements[i]


class _Uia:
    def __init__(self, by_id=None, all_ones=()):
        self.by_id, self.all_ones, self.searches = by_id or {}, list(all_ones), 0

    def CreatePropertyCondition(self, pid, value):
        return (pid, value)

    def CreateTrueCondition(self):
        return None

    def ElementFromHandle(self, hwnd):
        uia = self

        class Root:
            def FindFirst(self, scope, condition):
                uia.searches += 1
                return uia.by_id.get(condition[1])

            def FindAllBuildCache(self, scope, condition, request):
                uia.searches += 1
                return _Found([e for e in uia.all_ones
                               if condition is None or getattr(e, "kind", None) == condition[1]])

        return Root()


def test_a_field_is_found_by_automation_id_and_kept(reader, monkeypatch):
    uia = _Uia(by_id={"pos": _Element(value="00 h 00 m 01.000 s")})
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), (), None)
    assert f.read() == "00 h 00 m 01.000 s"
    uia.by_id["pos"].value = "00 h 00 m 02.000 s"
    assert f.read() == "00 h 00 m 02.000 s" and uia.searches == 1


def test_a_field_is_found_by_the_start_of_its_name_and_type(reader, monkeypatch):
    other, wanted = _Element(name="Selection Start"), _Element(name="Audio Position 0:01")
    other.kind = wanted.kind = 50004
    unrelated = _Element(name="Audio Position menu")
    unrelated.kind = 50011
    uia = _Uia(all_ones=[unrelated, other, wanted])
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("missing",), ("Audio Position",), 50004)
    assert f.read() == "Audio Position 0:01"   # no value: the name


def test_a_field_that_stops_answering_is_looked_for_again(reader, monkeypatch):
    first = _Element(value="1")
    uia = _Uia(by_id={"pos": first})
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), (), None)
    assert f.read() == "1"
    first.fails = True
    uia.by_id["pos"] = _Element(value="2")
    assert f.read() == "2" and uia.searches == 2


def test_a_missing_field_is_not_looked_for_again_before_a_second(reader, monkeypatch):
    now = [10.0]
    monkeypatch.setattr(reader.events.time, "perf_counter", lambda: now[0])
    uia = _Uia()
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), (), None)
    assert f.read() is None and uia.searches == 1
    now[0] = 10.5
    assert f.read() is None and uia.searches == 1
    now[0] = 11.1
    uia.by_id["pos"] = _Element(value="3")
    assert f.read() == "3" and uia.searches == 2


def test_a_field_never_raises(reader, monkeypatch):
    def broken():
        raise OSError("no UI Automation")

    monkeypatch.setattr(reader.events, "uia", broken)
    f = reader.events.UiaField(1, ("pos",), ("Audio Position",), None)
    assert f.read() is None
    monkeypatch.setattr(reader.events, "uia", lambda: _Uia())
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), ("Audio Position",), None)
    assert f.read() is None   # nothing found


def test_a_field_read_by_name_first_asks_one_question(reader, monkeypatch):
    asked = []

    class Named(_Element):
        def GetCurrentPropertyValue(self, pid):
            asked.append(pid)
            return super().GetCurrentPropertyValue(pid)

    uia = _Uia(by_id={"pos": Named(name="Start 00 h 00 m 01.000 s")})
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), (), None, name_first=True)
    assert f.read() == "Start 00 h 00 m 01.000 s" and asked == []
    g = reader.events.UiaField(1, ("pos",), (), None)   # the default: the Value first, then the name
    assert g.read() == "Start 00 h 00 m 01.000 s" and asked == [30045]


def test_a_field_that_times_out_is_marked_stalled(reader, monkeypatch):
    import _ctypes

    class Hung(_Element):
        @property
        def CurrentName(self):
            raise _ctypes.COMError(reader.events.UIA_E_TIMEOUT, "timeout", (None,) * 5)

    uia = _Uia(by_id={"pos": Hung(), "ok": _Element(value="1")})
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    hung = reader.events.UiaField(1, ("pos",), (), None, name_first=True)
    assert hung.read() is None and hung.stalled
    ok = reader.events.UiaField(1, ("ok",), (), None)
    assert ok.read() == "1" and not ok.stalled


def test_a_field_that_fails_after_the_question_wait_is_marked_stalled(reader, monkeypatch):
    now = [10.0]
    monkeypatch.setattr(reader.events.time, "perf_counter", lambda: now[0])

    class Slow(_Element):
        @property
        def CurrentName(self):
            now[0] += reader.events.QUESTION_WAIT / 1000
            raise OSError("no answer")

    uia = _Uia(by_id={"pos": Slow()})
    monkeypatch.setattr(reader.events, "uia", lambda: uia)
    monkeypatch.setattr(reader.events, "cache", lambda: None)
    f = reader.events.UiaField(1, ("pos",), (), None, name_first=True)
    assert f.read() is None and f.stalled


def test_a_slow_window_reading_says_it_is_still_reading(fake_reader, language):
    from grillo.i18n import _

    fake_reader._open_request = 4
    fake_reader._slow_reading(4, 1.0)
    assert fake_reader.voice.spoken[-1] == _("Reading the window")


def test_a_window_reading_already_arrived_or_superseded_says_nothing_more(fake_reader):
    fake_reader._open_request = 4
    fake_reader._window_done = 4
    fake_reader._slow_reading(4, 1.0)
    fake_reader._window_done = 0
    fake_reader._slow_reading(3, 1.0)  # an older request: something else was asked since
    assert fake_reader.voice.spoken == []


def test_an_empty_list_says_it_is_empty(reader, language):
    from grillo.i18n import _

    d = {"nome": "", "tipo": 50008, "vuoto": True}
    assert _("empty") in reader.phrase(d)
    if language == "it":
        assert reader.phrase(d) == "elenco, vuoto"
    assert _("empty") not in reader.phrase({"nome": "", "tipo": 50008})


def test_the_win_x_menu_has_a_name(reader, language):
    from grillo.i18n import _

    d = {"nome": "", "tipo": 50033, "classe": "LauncherTipWnd", "tipo_locale": "pannello"}
    assert reader.phrase(d) == _("Win+X menu")
    if language == "it":
        assert reader.phrase(d) == "Menu Win+X"


SEARCH_BOX = {"nome": "Casella di ricerca", "tipo": 50004, "classe": "RichEditBox", "ha_valore": True,
              "valore": "calcolatrice", "hwnd": 5, "pid": 7, "rect": (0, 0, 100, 20)}


def test_the_arrows_in_a_search_box_say_the_selected_result(fake_reader, monkeypatch):
    from grillo import events

    result = {"nome": "Calcolatrice, App", "tipo": 50007, "hwnd": 5, "pid": 7, "rect": (0, 30, 100, 50)}
    monkeypatch.setattr(events, "suggestion", lambda: result)
    fake_reader._last_element = dict(SEARCH_BOX)
    assert fake_reader._say_suggestion(dict(SEARCH_BOX, valore="calcolatrice ip"))
    assert fake_reader.voice.spoken == [fake_reader_phrase(result)]
    assert fake_reader._say_suggestion(dict(SEARCH_BOX))  # the same result: not repeated
    assert len(fake_reader.voice.spoken) == 1


def test_a_field_without_results_is_left_to_the_usual_reading(fake_reader, monkeypatch):
    from grillo import events

    monkeypatch.setattr(events, "suggestion", lambda: None)
    assert not fake_reader._say_suggestion(dict(SEARCH_BOX))
    assert fake_reader.voice.spoken == []


def fake_reader_phrase(d):
    from grillo import reader

    return reader.phrase(d)


def test_after_the_wait_the_search_result_is_said_in_place_of_the_line(fake_reader, monkeypatch):
    from grillo import events, reader

    result = {"nome": "Calcolatrice, App", "tipo": 50007, "hwnd": 5, "pid": 7, "rect": (0, 30, 100, 50)}
    monkeypatch.setattr(events, "suggestion", lambda: result)
    monkeypatch.setattr(events, "more_lines", lambda: False)
    fake_reader._last_element = dict(SEARCH_BOX)
    fake_reader._vk = 0x28
    fake_reader._read = (events.LINE, 0.0)  # long ago: the wait for a classic choice is over
    fake_reader._cursor(1.0)
    assert fake_reader.voice.spoken == [reader.phrase(result)]
    assert fake_reader._read is None
