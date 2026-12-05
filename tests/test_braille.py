# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica del braille (braille.py): regioni, finestra, cursore, messaggi, instradamento.

Logica pura: girano ovunque. Il traduttore è quello di prova (un carattere, una cella), così le
celle si leggono come testo; il display è finto (display_finto in conftest.py).
"""

import pytest

from grillo.braille import Braille, abbrevia


@pytest.fixture
def display(display_finto):
    return display_finto


@pytest.fixture
def b(display):
    return Braille(display)


def test_un_elemento_si_mostra_con_ruolo_e_stati_abbreviati(b, display):
    b.elemento([("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "selezionata")])
    assert display.riga == "Ricordami csl (x)"
    assert display.cursore is None


def test_quello_che_non_ha_un_abbreviazione_resta_intero(b, display):
    b.elemento([("nome", "Volume"), ("ruolo", "dispositivo di scorrimento"), ("stato", "40")])
    assert display.riga == "Volume dispositivo di scorrimento 40"[:20].rstrip()


def test_abbrevia_conosce_ruoli_e_stati_ma_non_tocca_nomi_e_posizioni():
    assert abbrevia("ruolo", "pulsante") == "pls"
    assert abbrevia("stato", "non selezionata") == "( )"
    assert abbrevia("nome", "pulsante") == "pulsante"
    assert abbrevia("posizione", "3 di 7") == "3/7"


def test_senza_display_non_succede_niente():
    b = Braille(None)
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    b.testo("ciao", 2)
    b.messaggio("ok", 0.0)
    assert b.avanti() is False and b.instrada(0) is None


def test_una_riga_di_testo_mostra_il_cursore_nella_sua_cella(b, display):
    b.testo("ciao mondo", 5)
    assert display.riga == "ciao mondo"
    assert display.cursore == 5


def test_il_cursore_oltre_la_finestra_sposta_la_finestra_che_lo_contiene(b, display):
    riga = "uno due tre quattro cinque sei sette otto"
    b.testo(riga, 30)
    assert display.riga == riga[20:40].rstrip()
    assert display.cursore == 10


def test_il_cursore_in_fondo_alla_riga_ha_una_cella_vuota(b, display):
    b.testo("ciao", 4)
    assert display.cursore == 4


def test_avanti_e_indietro_scorrono_di_una_finestra_e_dicono_quando_finisce(b, display):
    b.elemento([("nome", "a" * 30), ("ruolo", "pulsante")])
    assert display.riga == "a" * 20
    assert b.avanti() is True
    assert display.riga == "a" * 10 + " pls"
    assert b.avanti() is False  # non c'è altro: la riga non cambia
    assert display.riga == "a" * 10 + " pls"
    assert b.indietro() is True
    assert display.riga == "a" * 20
    assert b.indietro() is False


def test_un_messaggio_copre_la_riga_e_poi_scade(b, display):
    b.testo("ciao", 1)
    b.messaggio("Salvato", 10.0)
    assert display.riga == "Salvato" and display.cursore is None
    assert b.scadenza() == pytest.approx(10.0 + b.durata_messaggi)
    b.tempo(10.0 + b.durata_messaggi - 0.1)
    assert display.riga == "Salvato"
    b.tempo(10.0 + b.durata_messaggi)
    assert display.riga == "ciao" and display.cursore == 1
    assert b.scadenza() is None


def test_quello_che_arriva_durante_un_messaggio_si_mostra_quando_il_messaggio_finisce(b, display):
    b.messaggio("Salvato", 0.0)
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    assert display.riga == "Salvato"
    b.tempo(b.durata_messaggi)
    assert display.riga == "Invia pls"


def test_un_tasto_di_instradamento_su_un_messaggio_lo_chiude(b, display):
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    b.messaggio("Salvato", 0.0)
    assert b.instrada(0) is None
    assert display.riga == "Invia pls"


def test_l_instradamento_nel_testo_dice_a_quale_carattere_portare_il_cursore(b, display):
    b.testo("uno due tre quattro cinque sei sette otto", 30)  # finestra dalla cella 20
    assert b.instrada(3) == 23
    assert b.instrada(19) == 39
    assert b.instrada(25) is None  # fuori dalla finestra


def test_l_instradamento_dopo_la_fine_del_testo_porta_in_fondo(b, display):
    b.testo("ciao", 0)
    assert b.instrada(4) == 4
    assert b.instrada(10) is None


def test_su_un_elemento_l_instradamento_non_porta_un_cursore(b, display):
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    assert b.instrada(1) is None


def test_il_traduttore_puo_cambiare_il_numero_di_celle_e_le_mappe_restano_giuste(display):
    def doppio(testo):  # ogni carattere diventa due celle, come un segno di maiuscola
        celle, da_testo, a_testo = [], [], []
        for i, c in enumerate(testo):
            da_testo.append(len(celle))
            celle += [c, c]
            a_testo += [i, i]
        return celle, da_testo, a_testo

    b = Braille(display, traduci=doppio)
    b.testo("abcdefghijklmn", 12)  # il carattere 12 è alla cella 24: seconda finestra
    assert display.riga == "kkllmmnn"
    assert display.cursore == 4
    assert b.instrada(5) == 12


def test_una_barra_che_si_collega_mostra_subito_quello_che_c_e(display_finto):
    b = Braille(None)
    riga = "uno due tre quattro cinque sei sette otto"
    b.testo(riga, 30)
    b.collega(display_finto)  # la finestra si rifà sulle celle della barra
    assert display_finto.riga == riga[20:40].rstrip() and display_finto.cursore == 10
    b.collega(None)
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    assert len(display_finto.scritte) == 1  # staccata: non si scrive più


def test_cambiando_tabella_si_ritraduce_quello_che_c_e(b, display):
    b.testo("ciao", 2)
    b.cambia_traduttore(lambda t: ([c.upper() for c in t], list(range(len(t))), list(range(len(t)))))
    assert display.riga == "CIAO" and display.cursore == 2
    assert b.con_cursore() and not b.ha_messaggio()
