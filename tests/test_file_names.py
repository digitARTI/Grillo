# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of reading file names: split into words, with dates, acronyms and extensions said properly."""

import pytest

from grillo import dictionary as d
from grillo.file_names import normalize as n


@pytest.mark.parametrize("written, spoken", [
    ("relazione.pdf", "relazione punto pi di effe"),
    ("Bilancio.XLSX", "Bilancio punto ics elle esse ics"),
    ("fattura.xml.p7m", "fattura punto ics emme elle punto pi sette emme"),
    ("archivio.tar.gz", "archivio punto tar punto gi zeta"),
    ("foto.jpg.exe", "foto punto gei peg punto e ics e"),
])
def test_extensions(written, spoken):
    assert n(written) == spoken


@pytest.mark.parametrize("written, spoken", [
    ("relazioneFinale_bozza.docx", "relazione Finale bozza punto doc ics"),
    ("nota-spese_marzo.txt", "nota spese marzo punto ti ics ti"),
    ("foto3_mare.png", "foto 3 mare punto pi enne gi"),
    ("HTMLParser_vecchio.py", "acca ti emme elle Parser vecchio punto pai"),
    ("__init__.py", "init punto pai"),
])
def test_split_words(written, spoken):
    assert n(written) == spoken


@pytest.mark.parametrize("written, spoken", [
    ("IMG_20240312_154502.jpg", "i emme gi 12 marzo 2024 ore 15 e 45 e 2 punto gei peg"),
    ("verbale 2024-03-01.docx", "verbale 1 marzo 2024 punto doc ics"),
    ("scansione_05-11-2023.pdf", "scansione 5 novembre 2023 punto pi di effe"),
    ("codice_20241399.txt", "codice 2 0 2 4 1 3 9 9 punto ti ics ti"),  # not a date
    ("ordine_00123.csv", "ordine 0 0 1 2 3 punto ci esse vu"),
    ("pagina_12.pdf", "pagina 12 punto pi di effe"),
])
def test_numbers_and_dates(written, spoken):
    assert n(written) == spoken


@pytest.mark.parametrize("written, spoken", [
    ("progetto_v2.zip", "progetto versione 2 punto zip"),
    ("setup_v1.0.3.exe", "setup versione 1 punto 0 punto 3 punto e ics e"),
])
def test_versions(written, spoken):
    assert n(written) == spoken


@pytest.mark.parametrize("written, spoken", [
    ("CV_ROSSI.pdf", "ci vu ROSSI punto pi di effe"),
    ("DSC_0042.JPG", "di esse ci 0 0 4 2 punto gei peg"),
    ("bkp_db.sql", "bi cappa pi di bi punto esse cu elle"),
    ("IVA_2024.xlsx", "IVA 2024 punto ics elle esse ics"),
    # A name all in capitals made of words: the short words are words, not acronyms; what has no vowels is spelled.
    ("HKEY_CLASSES_ROOT", "HKEY CLASSES ROOT"),
    ("HKEY_CURRENT_USER", "HKEY CURRENT USER"),
    ("MAX_FILE_SIZE.txt", "MAX FILE SIZE punto ti ics ti"),
    ("ABC_DEF.pdf", "a bi ci di e effe punto pi di effe"),
])
def test_acronyms(written, spoken):
    assert n(written) == spoken


@pytest.mark.parametrize("text", [
    "Il download è finito.",
    "Costa 3.50 euro, vedi www.esempio.com",
    "YouTube e WhatsApp",            # CamelCase alone is not enough: the brands stay whole
    "Fine. Inizio",
    "versione 2.0",
    "app",
])
def test_the_normal_text_does_not_change(text):
    assert n(text) == text


def test_date_alone():
    assert n("Screenshot 2024-11-03 alle 10.15.22.png") == \
        "Screenshot 3 novembre 2024 alle 10 15 22 punto pi enne gi"
    assert n("codice 2024-13-45") == "codice 2024-13-45"  # not a date


def test_in_the_middle_of_a_sentence():
    assert n("Apri relazione.pdf, poi IMG_0001.png.") == \
        "Apri relazione punto pi di effe, poi i emme gi 0 0 0 1 punto pi enne gi."


def test_inside_the_dictionary():
    integrate = [{"written": "backup", "spoken": "becàp", "match_case": False}]
    p = d.Pronunciation([], integrate)
    assert p("backup_marzo.zip") == "becàp marzo punto zip"


def test_the_written_text_stays_as_it_is():
    # in the text of a field or a document you hear what is written
    assert d.Pronunciation([], [])("relazione.pdf", integrate=False) == "relazione.pdf"


SPOKEN = {
    "it": [("IMG_20240312_154502.jpg", "i emme gi 12 marzo 2024 ore 15 e 45 e 2 punto gei peg"),
           ("relazione_v1.0.3.pdf", "relazione versione 1 punto 0 punto 3 punto pi di effe"),
           ("Screenshot 2024-03-12.png", "Screenshot 12 marzo 2024 punto pi enne gi"),
           ("foto_99-99-2024.jpg", "foto 99 99 2024 punto gei peg")],
    "en": [("IMG_20240312_154502.jpg", "eye em gee March 12, 2024 at 15:45:02 dot jay peg"),
           ("report_v1.0.3.pdf", "report version 1 dot 0 dot 3 dot P D F"),
           ("Screenshot 2024-03-12.png", "Screenshot March 12, 2024 dot P N G"),
           ("foto_31-02-2024.jpg", "foto 31 zero two 2024 dot jay peg")],
}


def test_in_every_language(language):
    """Without saying the language, names are said in Grillo's (i18n)."""
    for written, spoken in SPOKEN[language]:
        assert n(written) == spoken
        assert n(written, language) == spoken  # and when it is given the result is the same


@pytest.mark.parametrize("written, said", [
    ("intervista_10_02_26.mp3", "intervista 10 febbraio 26 punto emme pi tre"),
    ("10-02-26.mp3", "10 febbraio 26 punto emme pi tre"),
    ("10.02.26.mp3", "10 febbraio 26 punto emme pi tre"),
    ("06_11_26, 00.34", "6 novembre 26, 00.34"),
    ("31_02_26.mp3", "31 zero due 26 punto emme pi tre"),        # not a date
    ("02_canzone.mp3", "zero due canzone punto emme pi tre"),    # a track
    ("2026-10-03 alle 21.01.16.jpeg", "3 ottobre 2026 alle 21 zero uno 16 punto gei peg"),   # a time
    ("2026-10-03 at 21.01.16.jpeg", "3 ottobre 2026 at 21 zero uno 16 punto gei peg"),
    ("1_10_02_26.zip", "1 10 zero due 26 punto zip"),            # four numbers: who knows
])
def test_short_dates_and_leading_zeros_in_names(written, said):
    assert n(written, "it") == said
