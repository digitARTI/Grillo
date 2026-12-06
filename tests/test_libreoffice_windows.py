# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del modulo LibreOffice (grillo/moduli/libreoffice.py) con un oggetto IAccessible2 finto: Writer al
cursore, il contenuto delle celle di Calc, su e giù tra paragrafi. Servono Windows; altrove si saltano."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

PARAGRAFO, CELLA = 1054, 29  # ruoli IA2


class OggettoFinto:
    """Un oggetto IA2 con il suo testo (il finto è anche il suo IAccessibleText)."""

    def __init__(self, ruolo=PARAGRAFO, nome="", valore=None, testo="Seconda parola qui", cursore=2, sel=()):
        self.ruolo, self.nome, self.valore = ruolo, nome, valore
        self.t, self.caretOffset, self.sel = testo, cursore, list(sel)
        self.nCharacters = len(testo)

    def role(self):
        return self.ruolo

    def accName(self, figlio):
        return self.nome

    def accValue(self, figlio):
        return self.valore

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
        return 0, len(self.t), self.t


@pytest.fixture
def lo(lettore_finto, monkeypatch):
    """Il lettore con il modulo LibreOffice; `lo.oggetto` è quello che IA2 darebbe per il focus attuale."""
    from grillo import ia2
    from grillo.moduli.libreoffice import ModuloLibreOffice

    monkeypatch.setattr(ia2, "_testo", lambda o: o)
    l = lettore_finto
    m = ModuloLibreOffice(l)
    l.modulo = m
    stato = SimpleNamespace(oggetto=OggettoFinto())
    monkeypatch.setattr(m, "_oggetto", lambda finestra=None: stato.oggetto)
    l._parola, l._riga, l._leggi, l._formati, l._vk, l._tasto_a, l._verifica = "", None, None, None, 0, 0.0, 0.0
    from grillo import eventi

    monkeypatch.setattr(eventi, "ultimo_focus_classico", (5, -4, -1124, time.perf_counter()))
    return l, m, stato


def _paragrafo_nuovo():
    """Il focus classico passa a un altro paragrafo (dopo il tasto)."""
    from grillo import eventi

    eventi.ultimo_focus_classico = (5, -4, -919, time.perf_counter())


def test_il_programma_di_libreoffice_sceglie_il_modulo(moduli_registro):
    assert moduli_registro("soffice.bin").per({"classe": ""}, 1).nome == "libreoffice"
    assert moduli_registro("notepad").per({"classe": ""}, 1).nome == "predefinito"


@pytest.fixture
def moduli_registro():
    from grillo import moduli

    return lambda programma: moduli.Registro.di_serie(SimpleNamespace(java=None, web=None), nome_finestra=lambda h: programma)


def test_nel_paragrafo_si_legge_al_cursore(lo):
    l, m, stato = lo
    d = {"tipo": 50025, "nome": "Seconda parola qui", "paragrafo": True}
    assert m.legge_al_cursore(d) and m.segue_cursore_barra(d)
    assert m.testo_al_cursore(d, 0) == "c" and m.testo_al_cursore(d, 2) == "Seconda"
    assert m.testo_al_cursore(d, 3) == "Seconda parola qui"
    assert m.riga_e_posizione(d) == ("Seconda parola qui", 2)


def test_la_selezione_viene_da_ia2(lo):
    l, m, stato = lo
    stato.oggetto = OggettoFinto(sel=[(8, 14)])
    assert m.selezione({"paragrafo": True}) == "parola"


def test_un_paragrafo_senza_cursore_lascia_fare_al_predefinito(lo, monkeypatch):
    # Il paragrafo di prima, dopo freccia giù, non ha più il cursore: decide il predefinito (UI Automation, che
    # in LibreOffice non dà niente). Il predefinito qui è finto, per non dipendere da che cosa c'è sullo
    # schermo del PC che fa le prove (su GitHub è la sua console).
    from grillo import eventi

    l, m, stato = lo
    stato.oggetto = OggettoFinto(cursore=-1)
    monkeypatch.setattr(eventi, "testo_al_cursore", lambda unita: None)
    assert m.testo_al_cursore({"paragrafo": True}, 3) is None
    monkeypatch.setattr(eventi, "testo_al_cursore", lambda unita: "da UI Automation")
    assert m.testo_al_cursore({"paragrafo": True}, 3) == "da UI Automation"


def test_la_cella_dice_il_suo_contenuto(lo):
    l, m, stato = lo
    stato.oggetto = OggettoFinto(ruolo=CELLA, nome="A1", valore="42")
    d = m.focus_ora({"nome": "A1", "tipo": 50025}, 1)
    assert d["cella"] and d["valore"] == "42"
    from grillo.lettore import frase

    assert frase(d) == "A1, 42"
    stato.oggetto = OggettoFinto(ruolo=CELLA, nome="A3", valore="")
    assert frase(m.focus_ora({"nome": "A3", "tipo": 50025}, 1)) == "A3, vuota"


def test_una_cella_che_non_e_quella_del_focus_non_cambia(lo):
    l, m, stato = lo
    stato.oggetto = OggettoFinto(ruolo=CELLA, nome="B7", valore="99")   # la riga di inserimento, un dialogo
    d = m.focus_ora({"nome": "A1", "tipo": 50025}, 1)
    assert "cella" not in d and "valore" not in d


def test_il_paragrafo_vuoto_si_dice_vuoto(lo):
    l, m, stato = lo
    stato.oggetto = OggettoFinto(testo="", cursore=0)
    d = m.focus_ora({"nome": "", "tipo": 50025}, 1)
    assert d["nome"] == "vuoto" and d["paragrafo"]


def test_freccia_giu_al_paragrafo_dopo_dice_la_riga_non_il_paragrafo(lo):
    l, m, stato = lo
    m.tasto(0x28, 3)
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is True
    assert l._leggi and l._leggi[0] == 3                       # la riga, letta dal cursore
    l._leggi = None
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False   # una volta per tasto
    assert l._leggi is None


def test_con_tab_il_paragrafo_si_dice(lo):
    l, m, stato = lo
    m.tasto(0x09, None)
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False


def test_molto_dopo_la_freccia_il_paragrafo_si_dice(lo, monkeypatch):
    l, m, stato = lo
    m.tasto(0x28, 3)
    m._tasto = (0x28, 3, time.perf_counter() - 1.0)
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False


def test_senza_ia2_tutto_come_il_predefinito(lo, monkeypatch):
    l, m, stato = lo
    stato.oggetto = None
    from grillo import eventi

    d = {"tipo": 50025, "nome": "A1"}
    assert m.focus_ora(dict(d), 1) == d
    monkeypatch.setattr(eventi, "testo_al_cursore", lambda unita: "da UI Automation")   # non lo schermo vero
    assert m.testo_al_cursore({"tipo": 50004}, 0) == "da UI Automation"


def test_l_oggetto_di_un_altra_finestra_non_vale(lettore_finto, monkeypatch):
    # Un dialogo o un'altra app: la finestra dell'evento non è dentro quella in primo piano.
    import ctypes

    from grillo import eventi, ia2
    from grillo.moduli.libreoffice import ModuloLibreOffice

    chiesti = []
    monkeypatch.setattr(ia2, "da_evento", lambda *a: chiesti.append(a) or object())
    monkeypatch.setattr(eventi, "ultimo_focus_classico", (123456789, -4, -1124, time.perf_counter()))
    m = ModuloLibreOffice(lettore_finto)
    assert m._oggetto(ctypes.windll.user32.GetDesktopWindow()) is None and chiesti == []



# --- dalla revisione finale ---------------------------------------------------------------------------

def test_senza_ia2_su_e_giu_e_le_frecce_fanno_come_prima(lo):
    # LibreOffice in un'altra cartella, o IA2 che non risponde: il paragrafo si dice intero, come prima.
    l, m, stato = lo
    stato.oggetto = None
    m.tasto(0x28, 3)
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False
    assert not m.legge_al_cursore({"paragrafo": True}) and not m.segue_cursore_barra({"paragrafo": True})


def test_se_la_riga_del_paragrafo_nuovo_e_gia_stata_letta_non_si_ridice(lo):
    l, m, stato = lo
    m.tasto(0x28, 3)
    _paragrafo_nuovo()
    assert m.testo_al_cursore({"paragrafo": True}, 3) == "Seconda parola qui"   # _cursore è passato dopo il focus
    l._leggi = None
    # Il paragrafo intero non si dice (vero), e la riga, già detta, non si chiede di nuovo.
    assert m.su_focus({"paragrafo": True, "nome": "Seconda parola qui"}, 1) is True and l._leggi is None


def test_maiuscolo_giu_oltre_il_paragrafo_dice_la_selezione(lo):
    l, m, stato = lo
    m.tasto(0x28, -1)                                            # -1: la selezione (lettore._SELEZIONE)
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is True
    assert l._leggi[0] == -1


def test_destra_in_fondo_al_paragrafo_dice_il_carattere_non_il_paragrafo(lo):
    l, m, stato = lo
    m.tasto(0x27, 0)                                             # 0: il carattere
    _paragrafo_nuovo()
    assert m.su_focus({"paragrafo": True, "nome": "Seconda parola qui"}, 1) is True
    assert l._leggi[0] == 0


def test_se_il_focus_non_cambia_paragrafo_non_si_rilegge(lo):
    # Maiuscolo+Inizio: LibreOffice manda anche «selezione cambiata» sullo stesso paragrafo, e il lettore
    # riguarda il focus. Non è un paragrafo nuovo: la selezione, già detta, non si ridice.
    l, m, stato = lo
    m.tasto(0x24, -1)                                    # l'evento di focus resta quello di prima
    assert m.su_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False and l._leggi is None
