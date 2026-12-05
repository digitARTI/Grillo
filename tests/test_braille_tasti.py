# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della mappa dei tasti della barra e della scrittura dalla tastiera braille (braille_tasti.py)."""

import json

from grillo import braille_tasti as bt
from grillo.braille_traduci import indietro_8_punti, tabella_8_punti

COMANDI = {"leggi_da_qui", "menu", "leggi_focus"}


def test_la_mappa_di_base_e_come_quella_di_nvda():
    m = bt.mappa(None, COMANDI)
    assert m["punto1+spazio"] == "tasti:su" and m["punto1+punto5+spazio"] == "tasti:esc"
    assert m[bt.chiave(["spazio", "punto3", "punto4"])] == "tasti:win"
    assert m["punto7"] == "tasti:backspace" and m["avanti"] == "barra:avanti"
    assert m["punto1+punto2+punto3+punto4+punto5+punto6+spazio"] == "comando:leggi_da_qui"


def test_un_comando_che_non_c_e_non_entra_nella_mappa():
    assert "punto1+punto3+punto4+punto5+spazio" not in bt.mappa(None, {"leggi_da_qui"})


def test_le_scelte_dell_utente_aggiungono_sostituiscono_e_tolgono(tmp_path):
    f = tmp_path / "braille_tasti.json"
    f.write_text(json.dumps({"spazio+punto1+punto4": "comando:leggi_focus", "punto8": None,
                             "avanti": "tasti:paggiu", "punto2+spazio": "tasti:boh", "punto5+spazio": "comando:x",
                             "punto6+spazio": "volare"}), encoding="utf-8")
    m = bt.mappa(f, COMANDI)
    assert m["punto1+punto4+spazio"] == "comando:leggi_focus"
    assert "punto8" not in m and m["avanti"] == "tasti:paggiu"
    assert "punto2+spazio" not in m and "punto5+spazio" not in m and m["punto6+spazio"] == "tasti:destra"


def test_un_file_rotto_lascia_la_mappa_di_base(tmp_path):
    f = tmp_path / "braille_tasti.json"
    f.write_text("[1, 2", encoding="utf-8")
    assert bt.mappa(f, COMANDI) == bt.mappa(None, COMANDI)


def test_combinazioni_e_punti():
    assert bt.combinazione("maiusc+tab") == [(0x10, False), (0x09, False)]
    assert bt.combinazione("win+d") == [(0x5B, True), (ord("D"), False)]
    assert bt.combinazione("ctrl+boh") is None
    assert bt.solo_punti({"punto1", "punto2"}) and not bt.solo_punti({"punto1", "spazio"}) and not bt.solo_punti(set())
    assert bt.punti({"punto1", "punto7"}) == 0x41


def _celle(testo):
    return tabella_8_punti(testo)[0]


def test_scrivere_lettera_per_lettera_con_la_tabella_a_8_punti():
    s = bt.Scrittura(indietro_8_punti)
    assert [s.cella(c) for c in _celle("Ciao")] == [(0, "C"), (0, "i"), (0, "a"), (0, "o")]
    assert s.cancella() == (1, "")    # punto 7: via l'ultima lettera
    s.fine()
    assert s.cancella() == (1, "")    # fuori da una parola: un Backspace


def test_un_segno_che_cambia_la_cella_dopo_si_corregge():
    # Come il segno di maiuscola a 6 punti: da solo non scrive niente, con la lettera dopo diventa «C».
    def indietro(celle):
        out, maiuscola = "", False
        for c in celle:
            if c == 0x28:
                maiuscola = True
                continue
            ch = {0x09: "c", 0x01: "a"}.get(c, "?")
            out += ch.upper() if maiuscola else ch
            maiuscola = False
        return out

    s = bt.Scrittura(indietro)
    assert s.cella(0x28) == (0, "")
    assert s.cella(0x09) == (0, "C")
    assert s.cella(0x01) == (0, "a")
    assert s.cancella() == (1, "")
    assert s.cancella() == (1, "")    # via la C: resta il segno, che da solo non scrive
    assert s.cancella() == (0, "")
