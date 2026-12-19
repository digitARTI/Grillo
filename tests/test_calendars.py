# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The calendars of Windows that said nothing or half: the month calendar of Windows Forms (its chosen day asked to the
control), the part of a date picker the arrows are on, the days of the taskbar calendar with their weekday and month,
the field of the WPF DatePicker named after it, and Grillo+B that read every day of a WPF calendar twice. Only the
logic: the calls to Windows are tried live (tools/bench_dates.py). They run on macOS too."""

import datetime
import struct
from types import SimpleNamespace

import pytest

from grillo import date_picker as dp
from grillo import dates, focus, month_calendar as mc
from grillo.i18n import _

WHEN = datetime.datetime(2026, 3, 5, 9, 5, 7)   # a Thursday; the day and the minutes are both 5


def _systemtime(day: datetime.date) -> bytes:
    return struct.pack("<8H", day.year, day.month, (day.weekday() + 1) % 7, day.day, 0, 0, 0, 0)


# --- the words of a date ---------------------------------------------------------------------------------------

def test_a_date_given_as_numbers_is_said_with_its_weekday():
    assert dates.said_date(datetime.date(2026, 3, 5), "it") == "giovedì 5 marzo 2026"
    assert dates.said_date(datetime.date(2026, 4, 1), "it") == "mercoledì primo aprile 2026"
    assert dates.said_date(datetime.date(2026, 3, 5), "en") == "Thursday March 5, 2026"
    assert dates.said_date(datetime.date(2026, 3, 5), "it", weekday=False) == "5 marzo 2026"


def test_two_days_are_a_range_one_day_is_itself():
    one, other = datetime.date(2026, 3, 5), datetime.date(2026, 3, 7)
    assert dates.said_range(one, one, "it") == "giovedì 5 marzo 2026"
    assert dates.said_range(one, other, "it") == "da giovedì 5 marzo 2026 a sabato 7 marzo 2026"


def test_the_words_of_a_date_stay_as_they_are_before_the_voice():
    said = dates.said_date(datetime.date(2026, 3, 5), "it")
    assert dates.normalize(said, "it") == said


# --- the month calendar of Windows Forms -----------------------------------------------------------------------

@pytest.mark.parametrize("name, yes", [("SysMonthCal32", True), ("WindowsForms10.SysMonthCal32.app.0.888c19_r10_ad1", True),
                                       ("SysDateTimePick32", False), ("", False), (None, False)])
def test_the_month_calendar_is_known_by_its_class(name, yes):
    assert mc.is_month_calendar(name) is yes


def test_the_chosen_day_is_read_from_the_answer_of_the_control():
    day = datetime.date(2026, 3, 5)
    assert mc.day_of(_systemtime(day)) == day
    assert mc.chosen_from(_systemtime(day), several=False) == (day, day)
    later = datetime.date(2026, 3, 8)
    assert mc.chosen_from(_systemtime(day) + _systemtime(later), several=True) == (day, later)
    assert mc.said(mc.chosen_from(_systemtime(day) + _systemtime(day), several=True), "it") == "giovedì 5 marzo 2026"


def test_an_answer_that_is_not_a_date_gives_nothing():
    assert mc.day_of(b"\0" * 16) is None
    assert mc.day_of(b"\1\2") is None
    assert mc.chosen_from(b"", several=False) is None
    assert mc.said(None) == ""
    # the last day before the first: only the first counts
    first, before = datetime.date(2026, 3, 5), datetime.date(2026, 3, 1)
    assert mc.chosen_from(_systemtime(first) + _systemtime(before), several=True) == (first, first)


def test_the_calendar_becomes_a_calendar_with_its_chosen_day(monkeypatch):
    events = pytest.importorskip("grillo.events")
    monkeypatch.setattr(mc, "chosen", lambda hwnd: (datetime.date(2026, 3, 5),) * 2)
    d = {"nome": "", "tipo": 50033, "classe": "WindowsForms10.SysMonthCal32.app.0.1", "hwnd": 7, "ha_valore": False}
    events._dates(None, d)
    assert (d["tipo"], d["ha_valore"], d["valore"]) == (50001, True, mc.said((datetime.date(2026, 3, 5),) * 2))
    # one that already says something (the drop-down of a date picker) is left alone
    named = {"nome": "giovedì 5 marzo 2026", "tipo": 50033, "classe": "SysMonthCal32", "hwnd": 7}
    events._dates(None, named)
    assert named["tipo"] == 50033 and "valore" not in named


def test_a_calendar_that_does_not_answer_stays_as_it_was(monkeypatch):
    events = pytest.importorskip("grillo.events")
    monkeypatch.setattr(mc, "chosen", lambda hwnd: None)
    d = {"nome": "", "tipo": 50033, "classe": "SysMonthCal32", "hwnd": 7}
    events._dates(None, d)
    assert d == {"nome": "", "tipo": 50033, "classe": "SysMonthCal32", "hwnd": 7}


def test_the_chosen_day_is_said_after_the_role_and_when_it_changes():
    rt = pytest.importorskip("grillo.reader_text")
    d = {"nome": "", "tipo": 50001, "ha_valore": True, "valore": "giovedì 5 marzo 2026"}
    assert rt.phrase(d) == f"{_('calendar')}, giovedì 5 marzo 2026"
    moved = dict(d, valore="venerdì 6 marzo 2026")
    assert [s for s in rt.states(moved) if s not in rt.states(d)] == ["venerdì 6 marzo 2026"]


# --- the part of a date picker -----------------------------------------------------------------------------------

def test_the_date_picker_is_known_by_its_class():
    assert dp.is_date_picker("WindowsForms10.SysDateTimePick32.app.0.888c19_r10_ad1")
    assert dp.is_date_picker("SysDateTimePick32")
    assert not dp.is_date_picker("SysMonthCal32") and not dp.is_date_picker(None)


def test_the_pieces_of_the_shown_date():
    assert dp.pieces("05/03/2026") == [(0, 2, "05"), (3, 5, "03"), (6, 10, "2026")]
    assert [p for _s, _e, p in dp.pieces("giovedì 5 marzo 2026")] == ["giovedì", "5", "marzo", "2026"]


@pytest.mark.parametrize("text, expected", [
    ("05/03/2026", [dp.DAY, dp.MONTH, dp.YEAR]),
    ("03/05/2026", [dp.MONTH, dp.DAY, dp.YEAR]),                      # month first (English)
    ("giovedì 5 marzo 2026", [dp.WEEKDAY, dp.DAY, dp.MONTH, dp.YEAR]),
    ("Thursday, March 5, 2026", [dp.WEEKDAY, dp.MONTH, dp.DAY, dp.YEAR]),
    ("gio 05 mar 2026", [dp.WEEKDAY, dp.DAY, dp.MONTH, dp.YEAR]),
    ("09:05:07", [dp.HOUR, dp.MINUTE, dp.SECOND]),
    ("05/03/26 09:05", [dp.DAY, dp.MONTH, dp.YEAR, dp.HOUR, dp.MINUTE]),  # the first 05 the day, the second the minutes
    ("9:05:07 AM", [dp.HOUR, dp.MINUTE, dp.SECOND, dp.AM_PM]),
])
def test_what_each_piece_is_comes_from_the_date_of_the_picker(text, expected):
    assert dp.kinds(text, WHEN) == expected


def test_a_piece_that_is_nothing_known_has_no_kind():
    assert dp.kinds("xyz 77", WHEN) == ["", ""]


def test_how_a_part_is_said(language):
    assert dp.part_said(dp.DAY, "05", WHEN) == _("day {day}").format(day=5)
    assert dp.part_said(dp.YEAR, "2026", WHEN) == _("year {year}").format(year=2026)
    assert dp.part_said(dp.YEAR, "26", WHEN) == _("year {year}").format(year="26")
    assert dp.part_said(dp.HOUR, "09", WHEN) == _("hour {hour}").format(hour=9)
    assert dp.part_said(dp.MINUTE, "05", WHEN) == _("minutes {minute}").format(minute=5)
    assert dp.part_said(dp.SECOND, "07", WHEN) == _("seconds {second}").format(second=7)
    assert dp.part_said("", "xyz", WHEN) == "xyz"
    if language == "it":
        assert dp.part_said(dp.MONTH, "03", WHEN) == "marzo"
        assert dp.part_said(dp.WEEKDAY, "gio", WHEN) == "giovedì"
        assert dp.part_said(dp.DAY, "05", WHEN) == "giorno 5"
        assert dp.part_said(dp.YEAR, "2026", WHEN) == "anno 2026"


def test_the_piece_under_the_colour_of_the_selection():
    spans = [(4, 16), (20, 32), (36, 60)]        # "05", "03", "2026" where they are in the picture
    assert dp.under_highlight((2, 15), spans) == 0
    assert dp.under_highlight((19, 30), spans) == 1
    assert dp.under_highlight((34, 58), spans) == 2
    assert dp.under_highlight((200, 210), spans) is None


def test_the_measured_pieces_are_stretched_to_the_text_on_the_screen():
    # measured with a font a third wider than the picker's own
    assert dp.placed([(0, 15), (21, 36), (42, 72)], (4, 51)) == [(4, 14), (18, 28), (32, 52)]
    assert dp.placed([], (4, 51)) == []


def test_pieces_drawn_apart_are_the_groups_of_columns():
    # the long date of a picker: "giovedì   5   marzo   2026", the month chosen
    seen = list("..iiiiiiii....ii....hhhhhh....iiii" + "." * 40 + "ii")
    seen = ["" if c == "." else c for c in seen]
    text = dp.text_columns(seen)
    assert text == (2, 33)
    assert dp.blocks(seen, text) == [(2, 9), (14, 15), (20, 25), (30, 33)]
    measured = [(0, 34), (37, 43), (46, 74), (77, 101)]
    assert dp.under_highlight(dp.highlight_columns(seen), dp.where(seen, text, measured)) == 2
    # drawn together ("05/03/2026"): one group, so the measure counts
    together = ["", dp.INK, dp.INK, dp.INK, dp.HIGHLIGHT, dp.HIGHLIGHT, dp.INK, dp.INK, dp.INK]
    assert dp.where(together, (1, 8), [(0, 3), (4, 6), (7, 9)]) == dp.placed([(0, 3), (4, 6), (7, 9)], (1, 8))


def _picture(rows: list[str]) -> tuple[bytes, int, int]:
    """A picture from rows of letters: w white (the background), b blue (the selection), k black (the text)."""
    colour = {"w": b"\xff\xff\xff\x00", "b": bytes((0xD7, 0x78, 0x00, 0)), "k": b"\x00\x00\x00\x00"}
    return b"".join(colour[c] for row in rows for c in row), len(rows[0]), len(rows)


BLUE, WHITE = 0x00D77800, 0x00FFFFFF   # Windows gives 0x00BBGGRR; the picture is blue, green, red


def test_the_columns_of_the_selection_and_of_the_text():
    picture = _picture(["wkkwbbbbw" + "w" * 32 + "kk",
                        "wkkwbwwbw" + "w" * 32 + "kk"])
    seen = dp.columns(*picture, BLUE, WHITE)
    assert seen[:9] == ["", dp.INK, dp.INK, "", dp.HIGHLIGHT, dp.HIGHLIGHT, dp.HIGHLIGHT, dp.HIGHLIGHT, ""]
    assert dp.highlight_columns(seen) == (4, 7)
    assert dp.text_columns(seen) == (1, 7)     # the black at the far right is the button, after GAP empty columns
    empty = dp.columns(*_picture(["wwww"]), BLUE, WHITE)
    assert dp.highlight_columns(empty) is None and dp.text_columns(empty) is None


def test_the_picker_gets_its_part(monkeypatch):
    events = pytest.importorskip("grillo.events")
    monkeypatch.setattr(dp, "part", lambda hwnd, text: "marzo")
    d = {"nome": "05/03/2026", "tipo": 50033, "classe": "WindowsForms10.SysDateTimePick32.app.0.1", "hwnd": 7}
    events._dates(None, d)
    assert d["parte"] == "marzo" and d["nome"] == "05/03/2026"


@pytest.fixture
def picker(fake_reader, monkeypatch):
    """The reader on a date picker; now.focus: what the program answers after the key."""
    reader = pytest.importorskip("grillo.reader")
    l = fake_reader
    first = {"nome": "05/03/2026", "tipo": 50033, "classe": "SysDateTimePick32", "rect": (0, 0, 300, 20), "hwnd": 3,
             "pid": 9, "parte": "giorno 5"}
    now = SimpleNamespace(focus=dict(first))
    monkeypatch.setattr(reader, "_foreground", lambda: 3)
    monkeypatch.setattr(l, "_focus_now", lambda: dict(now.focus))
    monkeypatch.setattr(l, "_focus_module", lambda d: None)
    monkeypatch.setattr(l.module, "on_focus", lambda d, window: False)
    monkeypatch.setattr(reader.menu, "opened", lambda class_name=None: False)

    def key(vk, after):
        l._last_element, l._vk, now.focus = dict(first), vk, dict(first, **after)
        l.voice.spoken.clear()
        l._look_again()
        return l.voice.spoken
    return l, key


def test_right_in_a_date_picker_says_the_part_reached(picker):
    l, key = picker
    assert key(0x27, {"parte": "marzo"}) == ["marzo"]
    assert l._last_element["parte"] == "marzo"
    assert key(0x25, {"parte": "anno 2026"}) == ["anno 2026"]


def test_the_year_shown_whole_while_the_arrows_are_on_it_is_not_a_new_date(picker):
    _l, key = picker
    assert key(0x27, {"nome": "05/03/2026 09:05", "parte": "anno 2026"}) == ["anno 2026"]


def test_another_picker_is_not_a_part(picker):
    _l, key = picker
    assert key(0x27, {"hwnd": 4, "parte": "marzo"}) != ["marzo"]


def test_a_part_that_does_not_change_says_nothing(picker):
    _l, key = picker
    assert key(0x27, {}) == []                       # the last part: Right stays there
    assert key(0x27, {"parte": ""}) == []            # the part could not be found


def test_other_keys_do_not_say_the_part(picker):
    _l, key = picker
    assert key(0x09, {"parte": "marzo"}) == []       # Tab inside the same picker (a ticked box)


# --- the days of the taskbar calendar -----------------------------------------------------------------------------

def test_a_day_of_the_taskbar_calendar_has_its_weekday_and_month():
    assert focus.calendar_day("19", "sabato", "dicembre 2026") == "sabato 19 dicembre 2026"
    assert focus.calendar_day("19", "", "dicembre 2026") == "19 dicembre 2026"
    assert focus.calendar_day("19", "", "") == "19"
    assert focus.calendar_day("dicembre", "sabato", "2026") == "dicembre"   # not a day: as it is


def test_the_day_gets_the_headers_of_its_column_and_row(monkeypatch):
    events = pytest.importorskip("grillo.events")
    monkeypatch.setattr(events, "_headers", lambda el: ("domenica", "dicembre 2026"))
    d = {"nome": "20", "tipo": 50029, "classe": "CalendarViewDayItem"}
    events._dates(None, d)
    assert d["nome"] == "domenica 20 dicembre 2026"


# --- the WPF DatePicker -----------------------------------------------------------------------------------------

def test_the_field_of_a_wpf_date_picker_has_the_name_of_the_picker():
    field = {"nome": "", "tipo": 50004, "id_auto": "PART_TextBox", "rect": (47, 96, 432, 18)}
    picker = {"nome": "Data di consegna", "tipo": 50025, "classe": "DatePicker", "rect": (44, 93, 464, 24)}
    assert focus.container_name(field, picker) == "Data di consegna"
    assert focus.container_name(dict(field, id_auto="Other"), picker) == ""   # another field: not its name
    assert focus.container_name(field, dict(picker, nome="")) == ""


def test_a_text_that_only_shows_the_name_of_what_holds_it_is_not_read_again():
    button = {"nome": "lunedì 30 marzo 2026", "tipo": 50000, "rect": (203, 293, 21, 15)}
    number = {"nome": "30", "tipo": 50020, "rect": (208, 294, 11, 13)}
    assert focus.shows_name_of(number, button)
    assert not focus.shows_name_of(dict(number, nome="3"), button)                 # not a whole word of the name
    assert not focus.shows_name_of(dict(number, rect=(300, 294, 11, 13)), button)  # elsewhere: its own text
    assert not focus.shows_name_of(dict(number, tipo=50000), button)              # not a text
    label = {"nome": "Data di consegna", "tipo": 50020, "rect": (44, 67, 464, 26)}
    marked = {"nome": "_Data di consegna", "tipo": 50020, "rect": (49, 72, 92, 16)}
    assert focus.shows_name_of(marked, label)
    assert not focus.shows_name_of(number, None)


def test_grillo_b_reads_every_day_of_a_wpf_calendar_once(monkeypatch):
    reader = pytest.importorskip("grillo.reader")
    found = [
        {"nome": "Calendario", "tipo": 50001, "rect": (44, 161, 464, 168)},
        {"nome": "marzo 2026", "tipo": 50000, "rect": (246, 167, 60, 27)},
        {"nome": "marzo 2026", "tipo": 50020, "rect": (247, 171, 58, 14)},
        {"nome": "lu", "tipo": 50020, "rect": (209, 199, 10, 11)},
        {"nome": "lunedì 30 marzo 2026", "tipo": 50000, "rect": (203, 293, 21, 15)},
        {"nome": "30", "tipo": 50020, "rect": (208, 294, 11, 13)},
        {"nome": "martedì 31 marzo 2026", "tipo": 50000, "rect": (224, 293, 21, 15)},
        {"nome": "31", "tipo": 50020, "rect": (229, 294, 11, 13)},
    ]
    monkeypatch.setattr(reader.events, "descendants", lambda window: [dict(d) for d in found])
    button = _("button")
    assert reader._window_phrases(1) == [f"Calendario, {_('calendar')}", f"marzo 2026, {button}", "lu",
                                         f"lunedì 30 marzo 2026, {button}", f"martedì 31 marzo 2026, {button}"]


def test_grillo_b_reads_the_field_of_a_wpf_date_picker_with_its_name_and_date(monkeypatch):
    reader = pytest.importorskip("grillo.reader")
    found = [
        {"nome": "Data di consegna", "tipo": 50020, "rect": (44, 67, 464, 26)},
        {"nome": "_Data di consegna", "tipo": 50020, "rect": (49, 72, 92, 16)},
        {"nome": "Data di consegna", "tipo": 50025, "classe": "DatePicker", "rect": (44, 93, 464, 24)},
        {"nome": "Mostra calendario", "tipo": 50000, "rect": (482, 96, 20, 18)},
        {"nome": "", "tipo": 50004, "id_auto": "PART_TextBox", "rect": (47, 96, 432, 18), "ha_valore": True,
         "valore": "05/03/2026"},
        {"nome": "<Inserire testo qui>", "tipo": 50020, "rect": (48, 97, 430, 16)},
        {"nome": "", "tipo": 50004, "rect": (44, 143, 464, 18), "ha_valore": True, "valore": "x"},  # no name: skipped
    ]
    monkeypatch.setattr(reader.events, "descendants", lambda window: [dict(d) for d in found])
    assert reader._window_phrases(1) == ["Data di consegna", f"Mostra calendario, {_('button')}",
                                         f"Data di consegna, {_('edit')}, 05/03/2026"]
