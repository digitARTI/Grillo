# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della base IAccessible2 con un oggetto di testo finto (grillo/ia2.py). Servono Windows."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class FintoTesto:
    """Quanto basta di IAccessibleText per un paragrafo «Seconda parola qui» con il cursore su «c»."""

    def __init__(self, testo="Seconda parola qui", cursore=2, selezioni=()):
        self.t, self.caretOffset, self.sel = testo, cursore, list(selezioni)
        self.nCharacters = len(testo)

    @property
    def nSelections(self):
        return len(self.sel)

    def selection(self, i):
        return self.sel[i]

    def text(self, a, b):
        return self.t[a:b]

    def textAtOffset(self, off, confine):
        if confine == 0:
            return off, off + 1, self.t[off:off + 1]
        if confine == 1:
            inizio = self.t.rfind(" ", 0, off) + 1
            fine = self.t.find(" ", off)
            fine = len(self.t) if fine < 0 else fine
            return inizio, fine, self.t[inizio:fine]
        if confine == 4:
            return 0, len(self.t), self.t
        raise ValueError(confine)


class Rotto:
    def __getattr__(self, nome):
        raise OSError("oggetto sparito")


@pytest.fixture
def ia2(monkeypatch):
    from grillo import ia2

    monkeypatch.setattr(ia2, "_testo", lambda oggetto: oggetto)  # il finto è già il suo IAccessibleText
    return ia2


def test_carattere_parola_e_riga_al_cursore(ia2):
    t = FintoTesto()
    assert ia2.testo_al_cursore(t, 0) == "c"
    assert ia2.testo_al_cursore(t, 2) == "Seconda"
    assert ia2.testo_al_cursore(t, 3) == "Seconda parola qui"


def test_riga_e_posizione_del_cursore(ia2):
    assert ia2.riga_e_posizione(FintoTesto()) == ("Seconda parola qui", 2)


def test_selezione(ia2):
    assert ia2.selezione(FintoTesto(selezioni=[(8, 14)])) == "parola"
    assert ia2.selezione(FintoTesto()) == ""


def test_il_cursore_c_e_solo_con_un_offset_valido(ia2):
    assert ia2.ha_il_cursore(FintoTesto()) and not ia2.ha_il_cursore(FintoTesto(cursore=-1))


def test_un_oggetto_che_solleva_non_ferma_niente(ia2):
    rotto = Rotto()
    assert ia2.testo_al_cursore(rotto, 0) is None and ia2.riga_e_posizione(rotto) is None
    assert ia2.selezione(rotto) == "" and ia2.ha_il_cursore(rotto) is False


def test_senza_libreria_di_libreoffice_non_c_e_ia2(ia2, monkeypatch):
    monkeypatch.setattr(ia2, "_CARTELLE", [r"C:\\non\\esiste"])
    monkeypatch.setattr(ia2, "_tipi", [])
    assert ia2.tipi() is None and ia2.da_evento(1, -4, 0) is None


def test_la_selezione_fatta_all_indietro_si_legge_lo_stesso(ia2):
    # Maiuscolo+Inizio: LibreOffice dà gli estremi dalla fine all'inizio.
    assert ia2.selezione(FintoTesto(testo="Prima riga del documento", selezioni=[(24, 0)])) == "Prima riga del documento"



def test_in_fondo_al_testo_il_carattere_e_vuoto(ia2):
    # LibreOffice può sollevare chiedendo il carattere dopo l'ultimo: il lettore dirà «fine».
    class Fondo(FintoTesto):
        def textAtOffset(self, off, confine):
            if off >= self.nCharacters:
                raise ValueError("oltre la fine")
            return super().textAtOffset(off, confine)

    assert ia2.testo_al_cursore(Fondo(testo="abc", cursore=3), 0) == ""
