# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica del braille (braille.py): regioni, finestra, cursore, messaggi, instradamento.

Logica pura: girano ovunque. Il traduttore è quello di prova (un carattere, una cella), così le
celle si leggono come testo; il display è finto (display_finto in conftest.py).
"""

import pytest

from grillo.braille import Braille


@pytest.fixture
def display(display_finto):
    return display_finto


@pytest.fixture
def b(display):
    return Braille(display)


def test_un_elemento_si_mostra_con_ruolo_e_stati_abbreviati(b, display):
    b.elemento([("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "selezionata")])
    assert display.riga == "Ricordami csl ⣏⣿⣹"
    assert display.cursore is None


def test_quello_che_non_ha_un_abbreviazione_resta_intero(b, display):
    b.elemento([("nome", "Volume"), ("ruolo", "dispositivo di scorrimento"), ("stato", "40")])
    assert display.riga == "Volume dispositivo di scorrimento 40"[:20].rstrip()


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


def test_la_selezione_si_segna_e_resta_cambiando_tabella(display_finto):
    b = Braille(display_finto, evidenzia=str.upper)
    b.testo("ciao mondo", 7, selezione=(5, 8))
    assert display_finto.riga == "ciao MONdo"
    b.cambia_traduttore(lambda t: (list(t), list(range(len(t))), list(range(len(t)))))
    assert display_finto.riga == "ciao MONdo"


def test_le_celle_vere_selezionate_prendono_i_punti_7_e_8(display_finto):
    from grillo.braille import punti_7_8

    assert punti_7_8(0x01) == 0xC1 and punti_7_8("a") == "a"


def test_la_lettura_continua_mostra_la_frase_dall_inizio_senza_cursore(b, display):
    b.lettura("Prima frase del documento.")
    assert display.riga == "Prima frase del docu" and display.cursore is None
    assert not b.con_cursore()


def test_un_messaggio_senza_durata_resta_finche_lo_si_chiude(b, display):
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    b.messaggio("Conferma? s/n", 0.0, durata=0)
    assert b.scadenza() is None
    b.tempo(1000.0)
    assert display.riga == "Conferma? s/n"
    b.chiudi_messaggio()
    assert display.riga == "Invia pls"


def test_il_carattere_sotto_una_cella(b, display):
    b.testo("uno due tre quattro cinque sei sette otto", 30)
    assert b.carattere_alla_cella(0) == "c" == "uno due tre quattro cinque sei sette otto"[20]
    assert b.carattere_alla_cella(25) is None


def test_una_domanda_resta_anche_se_arriva_un_avviso_e_un_instradamento_non_la_chiude(b, display):
    b.elemento([("nome", "Invia"), ("ruolo", "pulsante")])
    b.messaggio("Confermi? s/n", 0.0, durata=0)
    b.messaggio("Nuova email", 1.0)
    assert display.riga == "Confermi? s/n"
    assert b.instrada(0) is None and display.riga == "Confermi? s/n"
    b.chiudi_messaggio()
    b.messaggio("Nuova email", 2.0)
    assert display.riga == "Nuova email"


def test_una_risposta_che_arriva_a_pezzi_non_sposta_chi_sta_leggendo(b, display):
    b.lettura("La prima frase della risposta è lunga")
    b.avanti()
    letta = display.riga
    b.lettura("La prima frase della risposta è lunga. E poi la seconda.", continua=True)
    assert display.riga.startswith(letta) and display.riga != letta   # stessa finestra, con il testo arrivato
    b.lettura("Un'altra cosa", continua=True)          # non prosegue: si riparte dall'inizio
    assert display.riga == "Un'altra cosa"


def test_ogni_cosa_nuova_sulla_barra_fa_salire_la_versione(b):
    v = b.versione
    b.elemento([("nome", "Invia")])
    b.testo("ciao", 0)
    b.lettura("frase")
    b.messaggio("avviso", 0.0)                          # gli avvisi no: stanno sopra
    assert b.versione == v + 3


def test_grassetto_e_selezione_hanno_tutti_e_due_i_punti_7_e_8(display_finto):
    b = Braille(display_finto, evidenzia=str.upper)
    b.testo("uno due tre", 0, selezione=(8, 11), formati=[(0, 3)])
    assert display_finto.riga == "UNO due TRE"


class _DueRighe:
    """Una barra di 2 righe da 10 celle."""
    celle, righe = 20, 2

    def __init__(self):
        self.scritte = []

    def scrivi(self, celle, cursore):
        assert len(celle) == 20
        self.scritte.append(("".join(celle), cursore))

    def riga(self, n):
        return self.scritte[-1][0][n * 10:(n + 1) * 10].rstrip()


def test_su_piu_righe_le_parole_non_si_spezzano():
    d = _DueRighe()
    b = Braille(d)
    b.lettura("buongiorno a tutti voi")          # «tutti» non ci sta nella prima riga: va sotto
    assert d.riga(0) == "buongiorno"
    assert d.riga(1) == "a tutti"
    b.avanti()
    assert d.riga(0) == "voi"


def test_su_piu_righe_cursore_e_instradamento_restano_sul_carattere_giusto():
    d = _DueRighe()
    b = Braille(d)
    riga = "ciao a tutti quanti"                 # righe: «ciao a » + 3 vuote, poi «tutti »...
    b.testo(riga, riga.index("tutti") + 1)
    assert d.riga(0) == "ciao a" and d.riga(1) == "tutti"
    assert d.scritte[-1][1] == 11                # la «u» di «tutti», seconda cella della seconda riga
    assert b.instrada(11) == riga.index("tutti") + 1
    assert b.instrada(8) == riga.index("tutti")  # una cella vuota in fondo alla riga porta alla parola dopo


def test_una_barra_a_piu_righe_che_si_collega_rifa_l_a_capo():
    b = Braille(None)
    b.lettura("buongiorno a tutti voi")
    d = _DueRighe()
    b.collega(d)
    assert d.riga(1) == "a tutti"


def test_uno_spazio_selezionato_che_va_a_capo_non_segna_la_parola_dopo():
    d = _DueRighe()
    b = Braille(d, evidenzia=str.upper)
    b.testo("buongiorno a tutti", 0, selezione=(10, 11))   # solo lo spazio dopo «buongiorno», saltato a capo
    assert d.riga(0) == "buongiorno" and d.riga(1) == "a tutti"
