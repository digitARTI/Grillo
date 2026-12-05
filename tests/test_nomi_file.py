# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della lettura dei nomi di file: spezzati in parole, con date, sigle ed estensioni dette bene."""

import pytest

from grillo import dizionario as d
from grillo.nomi_file import normalizza as n


@pytest.mark.parametrize("scritto, detto", [
    ("relazione.pdf", "relazione punto pi di effe"),
    ("Bilancio.XLSX", "Bilancio punto ics elle esse ics"),
    ("fattura.xml.p7m", "fattura punto ics emme elle punto pi sette emme"),
    ("archivio.tar.gz", "archivio punto tar punto gi zeta"),
    ("foto.jpg.exe", "foto punto gei peg punto e ics e"),
])
def test_estensioni(scritto, detto):
    assert n(scritto) == detto


@pytest.mark.parametrize("scritto, detto", [
    ("relazioneFinale_bozza.docx", "relazione Finale bozza punto doc ics"),
    ("nota-spese_marzo.txt", "nota spese marzo punto ti ics ti"),
    ("foto3_mare.png", "foto 3 mare punto pi enne gi"),
    ("HTMLParser_vecchio.py", "acca ti emme elle Parser vecchio punto pai"),
    ("__init__.py", "init punto pai"),
])
def test_parole_spezzate(scritto, detto):
    assert n(scritto) == detto


@pytest.mark.parametrize("scritto, detto", [
    ("IMG_20240312_154502.jpg", "i emme gi 12 marzo 2024 ore 15 e 45 e 2 punto gei peg"),
    ("verbale 2024-03-01.docx", "verbale 1 marzo 2024 punto doc ics"),
    ("scansione_05-11-2023.pdf", "scansione 5 novembre 2023 punto pi di effe"),
    ("codice_20241399.txt", "codice 2 0 2 4 1 3 9 9 punto ti ics ti"),  # non è una data
    ("ordine_00123.csv", "ordine 0 0 1 2 3 punto ci esse vu"),
    ("pagina_12.pdf", "pagina 12 punto pi di effe"),
])
def test_numeri_e_date(scritto, detto):
    assert n(scritto) == detto


@pytest.mark.parametrize("scritto, detto", [
    ("progetto_v2.zip", "progetto versione 2 punto zip"),
    ("setup_v1.0.3.exe", "setup versione 1 punto 0 punto 3 punto e ics e"),
])
def test_versioni(scritto, detto):
    assert n(scritto) == detto


@pytest.mark.parametrize("scritto, detto", [
    ("CV_ROSSI.pdf", "ci vu ROSSI punto pi di effe"),
    ("DSC_0042.JPG", "di esse ci 0 0 4 2 punto gei peg"),
    ("bkp_db.sql", "bi cappa pi di bi punto esse cu elle"),
    ("IVA_2024.xlsx", "IVA 2024 punto ics elle esse ics"),
])
def test_sigle(scritto, detto):
    assert n(scritto) == detto


@pytest.mark.parametrize("testo", [
    "Il download è finito.",
    "Costa 3.50 euro, vedi www.esempio.com",
    "YouTube e WhatsApp",            # CamelCase da solo non basta: i marchi restano interi
    "Fine. Inizio",
    "versione 2.0",
    "app",
])
def test_il_testo_normale_non_cambia(testo):
    assert n(testo) == testo


def test_data_da_sola():
    assert n("Screenshot 2024-11-03 alle 10.15.22.png") == \
        "Screenshot 3 novembre 2024 alle 10 15 22 punto pi enne gi"
    assert n("codice 2024-13-45") == "codice 2024-13-45"  # non è una data


def test_nel_mezzo_di_una_frase():
    assert n("Apri relazione.pdf, poi IMG_0001.png.") == \
        "Apri relazione punto pi di effe, poi i emme gi 0 0 0 1 punto pi enne gi."


def test_dentro_il_dizionario():
    integrate = [{"scritto": "backup", "detto": "becàp", "maiuscole": False}]
    p = d.Pronuncia([], integrate)
    assert p("backup_marzo.zip") == "becàp marzo punto zip"


def test_il_testo_scritto_resta_com_e():
    # nel testo di un campo o di un documento si sente quello che c'è scritto
    assert d.Pronuncia([], [])("relazione.pdf", integrate=False) == "relazione.pdf"


DETTI = {
    "it": [("IMG_20240312_154502.jpg", "i emme gi 12 marzo 2024 ore 15 e 45 e 2 punto gei peg"),
           ("relazione_v1.0.3.pdf", "relazione versione 1 punto 0 punto 3 punto pi di effe"),
           ("Screenshot 2024-03-12.png", "Screenshot 12 marzo 2024 punto pi enne gi"),
           ("foto_99-99-2024.jpg", "foto 99 99 2024 punto gei peg")],
    "en": [("IMG_20240312_154502.jpg", "eye em gee March 12, 2024 at 15:45:02 dot jay peg"),
           ("report_v1.0.3.pdf", "report version 1 dot 0 dot 3 dot P D F"),
           ("Screenshot 2024-03-12.png", "Screenshot March 12, 2024 dot P N G"),
           ("foto_31-02-2024.jpg", "foto 31 0 2 2024 dot jay peg")],
}


def test_in_ogni_lingua(language):
    """Senza dire la lingua, i nomi si dicono in quella di Grillo (i18n)."""
    for scritto, detto in DETTI[language]:
        assert n(scritto) == detto
        assert n(scritto, language) == detto  # e dicendola è lo stesso
