# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of reading dates and times: every written form becomes words, and a date and its time are heard apart."""

import datetime
import itertools

import pytest

from grillo import dictionary as d
from grillo.dates import normalize as n
from grillo.speech import piper_pieces

MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def giorno(day: int) -> str:
    return "primo" if day == 1 else str(day)


# --- every numeric form, generated ---------------------------------------------------------------------------

_DAYS = [datetime.date(2024, 1, 1), datetime.date(2024, 3, 5), datetime.date(2026, 12, 18), datetime.date(2024, 2, 29),
         datetime.date(2025, 10, 31), datetime.date(2009, 9, 9)]


def _numeric(day: datetime.date, sep: str, pad: bool, long_year: bool, order: str) -> str:
    dd = f"{day.day:02d}" if pad else str(day.day)
    mm = f"{day.month:02d}" if pad else str(day.month)
    yy = str(day.year) if long_year else f"{day.year % 100:02d}"
    return sep.join((dd, mm, yy) if order == "dmy" else (mm, dd, yy))


@pytest.mark.parametrize("day, sep, pad, long_year",
                         list(itertools.product(_DAYS, "/.-", (True, False), (True, False))))
def test_every_numeric_date_it(day, sep, pad, long_year):
    written = _numeric(day, sep, pad, long_year, "dmy")
    year = str(day.year) if long_year else f"{day.year % 100:02d}"
    expected = f"{giorno(day.day)} {MESI[day.month - 1]} {year}"
    if sep == "." and not long_year and not pad and (day.day < 10 or day.month < 10):
        expected = written  # 5.3.24 can be a version: it stays
    assert n(written, "it") == expected
    assert n(f"Scadenza: {written}.", "it") == f"Scadenza: {expected}."


@pytest.mark.parametrize("day, sep, pad, long_year",
                         list(itertools.product(_DAYS, "/-", (True, False), (True, False))))
def test_every_numeric_date_en(day, sep, pad, long_year):
    written = _numeric(day, sep, pad, long_year, "mdy")
    year = str(day.year) if long_year else f"{day.year % 100:02d}"
    assert n(written, "en") == f"{MONTHS[day.month - 1]} {day.day}, {year}"


@pytest.mark.parametrize("day", _DAYS)
@pytest.mark.parametrize("sep", "-/")
def test_year_first(day, sep):
    written = f"{day.year}{sep}{day.month:02d}{sep}{day.day:02d}"
    assert n(written, "it") == f"{giorno(day.day)} {MESI[day.month - 1]} {day.year}"
    assert n(written, "en") == f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


@pytest.mark.parametrize("hour, minute", [(0, 0), (0, 5), (9, 5), (10, 30), (12, 0), (23, 59)])
@pytest.mark.parametrize("sep", [" ", ", ", " - ", " alle ", " ore ", " h "])
def test_date_and_time_are_apart(hour, minute, sep):
    written = f"18/12/2026{sep}{hour:02d}:{minute:02d}"
    time = f"{hour} in punto" if minute == 0 else f"{hour} e {minute}"
    said = n(written, "it")
    assert said == f"18 dicembre 2026, ore {time}"
    # the comma makes two pieces for Piper: a pause between the date and the time
    assert [p for p, _ in piper_pieces(said)] == ["18 dicembre 2026,", f"ore {time}"]


# --- the forms written by hand, one by one --------------------------------------------------------------------

@pytest.mark.parametrize("written, said", [
    # two digits, the complaint of the users
    ("03/04/24", "3 aprile 24"),
    ("01/01/00", "primo gennaio 00"),
    ("31/12/99", "31 dicembre 99"),
    ("12.03.24", "12 marzo 24"),
    ("29/02/24", "29 febbraio 24"),
    # with a weekday, whole or short, with or without a comma
    ("lun 18/12/2026", "lunedì 18 dicembre 2026"),
    ("Lun, 18/12/2026", "lunedì 18 dicembre 2026"),
    ("gio 1 gen", "giovedì primo gennaio"),
    ("mar 12 mar 2024", "martedì 12 marzo 2024"),
    ("mercoledì 18/12", "mercoledì 18 dicembre"),
    ("lun 18/12", "lunedì 18 dicembre"),
    # the month in words, short or whole
    ("18 dic 2026", "18 dicembre 2026"),
    ("18 dic. 2026", "18 dicembre 2026"),
    ("18-dic-2026", "18 dicembre 2026"),
    ("18 DIC 2026", "18 dicembre 2026"),
    ("18 dic '26", "18 dicembre 26"),
    ("1° gennaio", "primo gennaio"),
    ("1º gennaio 2027", "primo gennaio 2027"),
    ("1 gennaio", "primo gennaio"),
    ("12 sett. 2024", "12 settembre 2024"),
    ("il 12 mar.", "il 12 marzo"),
    # two numbers
    ("il 05/06", "il 5 giugno"),
    ("dal 12 al 15/03", "dal 12 al 15 marzo"),
    ("03/2024", "marzo 2024"),
    ("12/2026", "dicembre 2026"),
    # ranges
    ("12/03/24-15/03/24", "da 12 marzo 24 a 15 marzo 24"),
    ("12/03/2024 – 15/03/2024", "da 12 marzo 2024 a 15 marzo 2024"),
    # in a sentence
    ("Modificato il 18/12/2026 alle 10:30 da Mario", "Modificato il 18 dicembre 2026, ore 10 e 30 da Mario"),
    ("(18/12/2026)", "(18 dicembre 2026)"),
    ("Data: 18/12/2026; ora: 10:30", "Data: 18 dicembre 2026; ora: 10 e 30"),
])
def test_dates_it(written, said):
    assert n(written, "it") == said


@pytest.mark.parametrize("written, said", [
    ("10:30", "10 e 30"),
    ("09:05", "9 e 5"),
    ("00:00", "0 in punto"),
    ("0:00", "0 in punto"),
    ("12:00", "12 in punto"),
    ("23:59", "23 e 59"),
    ("24:00", "24 in punto"),
    ("10:30:15", "10 e 30 e 15 secondi"),
    ("ore 9:05:07", "ore 9 e 5 e 7 secondi"),
    ("10:00:00", "10 e 0 e 0 secondi"),
    ("10h30", "10 e 30"),
    ("h 10:30", "ore 10 e 30"),
    ("h 10.30", "ore 10 e 30"),
    ("ore 10.30", "ore 10 e 30"),
    ("alle 9.05", "alle 9 e 5"),
    ("Sono le 10.30", "Sono le 10 e 30"),
    ("entro le 18.00", "entro le 18 in punto"),
    ("10:30 PM", "22 e 30"),
    ("10:30 AM", "10 e 30"),
    ("12:00 a.m.", "0 in punto"),
    ("12:15 pm", "12 e 15"),
    ("10:00-12:00", "da 10 in punto a 12 in punto"),
    ("10:00 – 12:30", "da 10 in punto a 12 e 30"),
    ("dalle 10:00-12:00", "dalle 10 in punto alle 12 in punto"),
    ("05/03/2026-12/03/2026, dalle 10:00-12:30", "da 5 marzo 2026 a 12 marzo 2026, ore 10 in punto alle 12 e 30"),
    ("18/12/2026 10:00-12:00", "18 dicembre 2026, ore 10 in punto alle 12 in punto"),
    ("10:00-12:00-14:00", "da 10 in punto a 12 in punto-14 in punto"),
    ("2024-03-12T15:45:02", "12 marzo 2024, ore 15 e 45 e 2 secondi"),
    ("2024-03-12 15:45", "12 marzo 2024, ore 15 e 45"),
    ("18/12/26 10.30", "18 dicembre 26, ore 10 e 30"),
    ("18/12/2026 10:30:15", "18 dicembre 2026, ore 10 e 30 e 15 secondi"),
    ("lun 18 dic 2026 10:30", "lunedì 18 dicembre 2026, ore 10 e 30"),
    ("18 dic 10:30", "18 dicembre, ore 10 e 30"),
])
def test_times_it(written, said):
    assert n(written, "it") == said


@pytest.mark.parametrize("written", [
    "1/2", "3/4", "10/10", "12/12", "16:9", "2:1", "1.2.3", "3.12.10", "10.0.19045", "192.168.1.1", "1.10.24",
    "versione 1.10.24", "0.2.17", "32/13/24", "29/02/23", "31/04/2024", "13/13/13", "00/00/00", "costa 10.30 euro",
    "10.30", "25:00", "10:60", "10:30:61", "13:00 PM", "vince 2 set a 1", "Mar Rosso", "il 2 mar", "12-13",
    "tel. 02-12-345", "ISBN 978-88-04", "1/2/3", "123/45/67", "a12/03/24", "12/03/24b", "12/03/24/5",
    "2024-13-01", "2024-02-30", "pagina 12/300", "45:30", "(UTC+01:00) Roma", "UTC-05:00", "GMT+10:30", "±01:00",
])
def test_not_dates(written):
    assert n(written, "it") == written


@pytest.mark.parametrize("written, said", [
    # No "02" of a date reaches the voice: some Windows voices say it "zero febbraio"
    ("1/02", "primo febbraio"),
    ("9/02", "9 febbraio"),
    ("dal 9/02 al 15/02", "dal 9 febbraio al 15 febbraio"),
    ("1.02.26", "primo febbraio 26"),
    ("10 02 2026", "10 febbraio 2026"),
    ("10 / 02 / 2026", "10 febbraio 2026"),
    ("10/ 02/ 2026", "10 febbraio 2026"),
    ("10 - 02 - 2026", "10 febbraio 2026"),
    ("10\u201302\u20132026", "10 febbraio 2026"),
    ("10\u201102\u20112026 10:30", "10 febbraio 2026, ore 10 e 30"),
    # and these are not dates
    ("333 10 02 2026", "333 10 02 2026"),
    ("10 02 2026 45", "10 02 2026 45"),
    ("30 02 2026", "30 02 2026"),
    ("1/2", "1/2"),
    ("2/01/05/7", "2/01/05/7"),
])
def test_every_way_to_write_february_it(written, said):
    assert n(written, "it") == said


@pytest.mark.parametrize("written, said", [
    ("12/03/24", "December 3, 24"),
    ("03/04/2024 14:00", "March 4, 2024, at 14:00"),
    ("Dec 18, 2026", "December 18, 2026"),
    ("Dec. 18", "December 18"),
    ("December 1st, 2026", "December 1, 2026"),
    ("Mon, Dec 18 2026 10:30 AM", "Monday December 18, 2026, at 10:30 AM"),
    ("18 Dec 2026", "December 18, 2026"),
    ("10:30 PM", "10:30 PM"),
    ("at 9.30", "at 9:30"),
    ("9.30", "9.30"),
    ("10:00-12:00", "10:00 to 12:00"),
    ("2024-03-12T15:45:02", "March 12, 2024, at 15:45:02"),
])
def test_dates_en(written, said):
    assert n(written, "en") == said


@pytest.mark.parametrize("written, said", [
    # File Explorer, the Details column and the Properties: invisible marks of the text direction between the numbers
    ("\u200e05/\u200e03/\u200e2026 \u200f\u200e09:05", "5 marzo 2026, ore 9 e 5"),
    ("Ultima modifica, campo di testo, \u200evenerdì \u200e18 \u200edicembre \u200e2026, \u200f\u200e23:05:41, sola lettura",
     "Ultima modifica, campo di testo, venerdì 18 dicembre 2026, ore 23 e 5 e 41 secondi, sola lettura"),
    # Settings > Date and time: the time first
    ("23:07 , venerdì 18 dicembre 2026", "23 e 7 , venerdì 18 dicembre 2026"),
    ("L'ora legale inizia il giorno domenica 28 marzo 2027 alle 02:00.",
     "L'ora legale inizia il giorno domenica 28 marzo 2027, ore 2 in punto."),
    ("Ultima sincronizzazione dell'ora riuscita: 18/12/2026 14:59:47",
     "Ultima sincronizzazione dell'ora riuscita: 18 dicembre 2026, ore 14 e 59 e 47 secondi"),
])
def test_what_windows_writes(written, said):
    assert n(written, "it") == said


def test_text_without_dates_stays_the_same_object():
    text = "Nessuna data qui"
    assert n(text, "it") is text


def test_pronunciation_says_dates_also_in_a_document():
    p = d.Pronunciation(voices=[], integrate=[])
    assert p("Scade il 03/04/24", integrate=False) == "Scade il 3 aprile 24"
    assert p("Scade il 03/04/24") == "Scade il 3 aprile 24"


def test_file_names_keep_their_dates():
    p = d.Pronunciation(voices=[], integrate=[])
    assert "12 marzo 2024" in p("IMG_20240312_154502.jpg")


@pytest.mark.parametrize("value, said", [("05", "5"), ("00", "0"), ("2026", "2026"), ("marzo", "marzo"), ("3", "3"),
                                         ("-0.1 dB", "-0.1 dB")])
def test_the_parts_of_a_date_field_are_numbers(value, said):
    """Edge: the day of a date field is a spin box worth "05", which a voice said "zero five"."""
    from grillo.reader_text import states
    assert states({"nome": "Giorno", "tipo": 50016, "ha_valore": True, "valore": value}) == [said]


def test_the_date_of_the_date_and_time_applet_is_said():
    """timedate.cpl: the date is an Edit that UI Automation calls a read-only document; it was said without its value."""
    from grillo.reader_text import states
    d = {"nome": "Data:", "tipo": 50030, "classe": "Edit", "ha_valore": True, "sola_lettura": True,
         "valore": "\u200evenerdì \u200e18 \u200edicembre \u200e2026"}
    assert states(d)[0] == "\u200evenerdì \u200e18 \u200edicembre \u200e2026"
    assert states(dict(d, sola_lettura=False)) == []                      # Notepad: its text is not said
    assert states(dict(d, valore="riga uno\nriga due"))[:1] != ["riga uno riga due"]  # a text of several lines
