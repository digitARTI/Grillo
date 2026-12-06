# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the braille logic (braille.py): regions, window, cursor, messages, routing.

Pure logic: they run everywhere. The translator is the test one (one character, one cell), so
the cells read as text; the display is fake (fake_display in conftest.py).
"""

import pytest

from grillo.braille import Braille


@pytest.fixture
def display(fake_display):
    return fake_display


@pytest.fixture
def b(display):
    return Braille(display)


def test_an_element_is_shown_with_role_and_abbreviated_states(b, display):
    b.element([("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "selezionata")])
    assert display.line == "Ricordami csl ⣏⣿⣹"
    assert display.cursor is None


def test_what_has_no_abbreviation_stays_whole(b, display):
    b.element([("nome", "Volume"), ("ruolo", "dispositivo di scorrimento"), ("stato", "40")])
    assert display.line == "Volume dispositivo di scorrimento 40"[:20].rstrip()


def test_without_a_display_nothing_happens():
    b = Braille(None)
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    b.text("ciao", 2)
    b.message("ok", 0.0)
    assert b.forward() is False and b.route(0) is None


def test_a_line_of_text_shows_the_cursor_in_its_cell(b, display):
    b.text("ciao mondo", 5)
    assert display.line == "ciao mondo"
    assert display.cursor == 5


def test_the_cursor_beyond_the_window_moves_the_window_that_contains_it(b, display):
    line = "uno due tre quattro cinque sei sette otto"
    b.text(line, 30)
    assert display.line == line[20:40].rstrip()
    assert display.cursor == 10


def test_the_cursor_at_the_end_of_the_line_has_an_empty_cell(b, display):
    b.text("ciao", 4)
    assert display.cursor == 4


def test_forward_and_back_scroll_one_window_and_say_when_it_ends(b, display):
    b.element([("nome", "a" * 30), ("ruolo", "pulsante")])
    assert display.line == "a" * 20
    assert b.forward() is True
    assert display.line == "a" * 10 + " pls"
    assert b.forward() is False  # nothing more: the line does not change
    assert display.line == "a" * 10 + " pls"
    assert b.back() is True
    assert display.line == "a" * 20
    assert b.back() is False


def test_a_message_covers_the_line_and_then_expires(b, display):
    b.text("ciao", 1)
    b.message("Salvato", 10.0)
    assert display.line == "Salvato" and display.cursor is None
    assert b.deadline() == pytest.approx(10.0 + b.message_duration)
    b.timestamp(10.0 + b.message_duration - 0.1)
    assert display.line == "Salvato"
    b.timestamp(10.0 + b.message_duration)
    assert display.line == "ciao" and display.cursor == 1
    assert b.deadline() is None


def test_what_arrives_during_a_message_is_shown_when_the_message_ends(b, display):
    b.message("Salvato", 0.0)
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    assert display.line == "Salvato"
    b.timestamp(b.message_duration)
    assert display.line == "Invia pls"


def test_a_routing_key_on_a_message_closes_it(b, display):
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    b.message("Salvato", 0.0)
    assert b.route(0) is None
    assert display.line == "Invia pls"


def test_routing_in_the_text_says_which_character_to_bring_the_cursor_to(b, display):
    b.text("uno due tre quattro cinque sei sette otto", 30)  # window from cell 20
    assert b.route(3) == 23
    assert b.route(19) == 39
    assert b.route(25) is None  # outside the window


def test_routing_after_the_end_of_the_text_goes_to_the_end(b, display):
    b.text("ciao", 0)
    assert b.route(4) == 4
    assert b.route(10) is None


def test_on_an_element_routing_does_not_bring_a_cursor(b, display):
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    assert b.route(1) is None


def test_the_translator_can_change_the_number_of_cells_and_the_maps_stay_right(display):
    def double(text):  # every character becomes two cells, like a capital sign
        cells, from_text, to_text = [], [], []
        for i, c in enumerate(text):
            from_text.append(len(cells))
            cells += [c, c]
            to_text += [i, i]
        return cells, from_text, to_text

    b = Braille(display, translate=double)
    b.text("abcdefghijklmn", 12)  # character 12 is at cell 24: second window
    assert display.line == "kkllmmnn"
    assert display.cursor == 4
    assert b.route(5) == 12


def test_a_bar_that_connects_shows_what_is_there_at_once(fake_display):
    b = Braille(None)
    line = "uno due tre quattro cinque sei sette otto"
    b.text(line, 30)
    b.connect(fake_display)  # the window is rebuilt on the bar's cells
    assert fake_display.line == line[20:40].rstrip() and fake_display.cursor == 10
    b.connect(None)
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    assert len(fake_display.written_ones) == 1  # detached: nothing is written anymore


def test_changing_table_retranslates_what_is_there(b, display):
    b.text("ciao", 2)
    b.change_translator(lambda t: ([c.upper() for c in t], list(range(len(t))), list(range(len(t)))))
    assert display.line == "CIAO" and display.cursor == 2
    assert b.with_cursor() and not b.has_message()


def test_the_selection_is_marked_and_stays_when_changing_table(fake_display):
    b = Braille(fake_display, highlight=str.upper)
    b.text("ciao mondo", 7, selection=(5, 8))
    assert fake_display.line == "ciao MONdo"
    b.change_translator(lambda t: (list(t), list(range(len(t))), list(range(len(t)))))
    assert fake_display.line == "ciao MONdo"


def test_the_real_selected_cells_take_dots_7_and_8(fake_display):
    from grillo.braille import dots_7_8

    assert dots_7_8(0x01) == 0xC1 and dots_7_8("a") == "a"


def test_continuous_reading_shows_the_sentence_from_the_start_without_a_cursor(b, display):
    b.reading("Prima frase del documento.")
    assert display.line == "Prima frase del docu" and display.cursor is None
    assert not b.with_cursor()


def test_a_message_without_duration_stays_until_closed(b, display):
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    b.message("Conferma? s/n", 0.0, duration=0)
    assert b.deadline() is None
    b.timestamp(1000.0)
    assert display.line == "Conferma? s/n"
    b.close_message()
    assert display.line == "Invia pls"


def test_the_character_under_a_cell(b, display):
    b.text("uno due tre quattro cinque sei sette otto", 30)
    assert b.char_at_cell(0) == "c" == "uno due tre quattro cinque sei sette otto"[20]
    assert b.char_at_cell(25) is None


def test_a_question_stays_even_if_a_notice_arrives_and_a_routing_key_does_not_close_it(b, display):
    b.element([("nome", "Invia"), ("ruolo", "pulsante")])
    b.message("Confermi? s/n", 0.0, duration=0)
    b.message("Nuova email", 1.0)
    assert display.line == "Confermi? s/n"
    assert b.route(0) is None and display.line == "Confermi? s/n"
    b.close_message()
    b.message("Nuova email", 2.0)
    assert display.line == "Nuova email"


def test_an_answer_that_arrives_in_pieces_does_not_move_who_is_reading(b, display):
    b.reading("La prima frase della risposta è lunga")
    b.forward()
    was_read = display.line
    b.reading("La prima frase della risposta è lunga. E poi la seconda.", resume=True)
    assert display.line.startswith(was_read) and display.line != was_read   # same window, with the text that arrived
    b.reading("Un'altra cosa", resume=True)          # does not continue: it starts over from the beginning
    assert display.line == "Un'altra cosa"


def test_every_new_thing_on_the_bar_raises_the_version(b):
    v = b.version
    b.element([("nome", "Invia")])
    b.text("ciao", 0)
    b.reading("frase")
    b.message("avviso", 0.0)                          # notices do not: they sit above
    assert b.version == v + 3


def test_bold_and_selection_both_have_dots_7_and_8(fake_display):
    b = Braille(fake_display, highlight=str.upper)
    b.text("uno due tre", 0, selection=(8, 11), formats=[(0, 3)])
    assert fake_display.line == "UNO due TRE"


class _TwoLines:
    """A bar of 2 lines of 10 cells."""
    cells, lines = 20, 2

    def __init__(self):
        self.written_ones = []

    def write(self, cells, cursor):
        assert len(cells) == 20
        self.written_ones.append(("".join(cells), cursor))

    def line(self, n):
        return self.written_ones[-1][0][n * 10:(n + 1) * 10].rstrip()


def test_on_multiple_lines_the_words_are_not_split():
    d = _TwoLines()
    b = Braille(d)
    b.reading("buongiorno a tutti voi")          # "tutti" does not fit in the first line: it goes below
    assert d.line(0) == "buongiorno"
    assert d.line(1) == "a tutti"
    b.forward()
    assert d.line(0) == "voi"


def test_on_multiple_lines_cursor_and_routing_stay_on_the_right_character():
    d = _TwoLines()
    b = Braille(d)
    line = "ciao a tutti quanti"                 # lines: "ciao a " + 3 blanks, then "tutti "...
    b.text(line, line.index("tutti") + 1)
    assert d.line(0) == "ciao a" and d.line(1) == "tutti"
    assert d.written_ones[-1][1] == 11                # the "u" of "tutti", second cell of the second line
    assert b.route(11) == line.index("tutti") + 1
    assert b.route(8) == line.index("tutti")  # an empty cell at the end of the line leads to the next word


def test_a_multi_line_bar_that_connects_redoes_the_newline():
    b = Braille(None)
    b.reading("buongiorno a tutti voi")
    d = _TwoLines()
    b.connect(d)
    assert d.line(1) == "a tutti"


def test_a_selected_space_that_wraps_does_not_mark_the_word_after():
    d = _TwoLines()
    b = Braille(d, highlight=str.upper)
    b.text("buongiorno a tutti", 0, selection=(10, 11))   # only the space after "buongiorno", wrapped to the next line
    assert d.line(0) == "buongiorno" and d.line(1) == "a tutti"
