# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della traduzione di riserva e della logica pura del driver HID (braille_traduci, braille_hid).

Girano ovunque: la parte di Windows (hid.dll, liblouis.dll) si prova in test_braille_barra_windows.py.
"""

from grillo import braille_hid as h
from grillo.braille_traduci import SCONOSCIUTO, scegli, tabella_8_punti


def test_la_tabella_di_riserva_e_il_braille_informatico_italiano_a_8_punti():
    celle, da, a = tabella_8_punti("aA1 ?")
    assert celle == [0x01, 0x41, 0x21, 0x00, 0x22]   # a: 1; A: 1-7; 1: 1-6; spazio; ?: 2-6
    assert da == a == [0, 1, 2, 3, 4]


def test_la_tabella_di_riserva_lascia_passare_i_caratteri_braille_e_segna_quelli_che_non_conosce():
    celle, _, _ = tabella_8_punti("⣿⠁\U0001F600")
    assert celle == [0xFF, 0x01, SCONOSCIUTO]


def test_senza_liblouis_si_usa_la_tabella_di_riserva(tmp_path):
    traduci, descrizione = scegli("it-it-comp8", tmp_path)  # cartella senza DLL
    assert traduci is tabella_8_punti and "riserva" in descrizione
    assert scegli("grillo8")[0] is tabella_8_punti


def _cap(pagina, uso, indice, quanti=1, collezione=1, uso_collezione=h.RIGA):
    return {"pagina": pagina, "uso_min": uso, "uso_max": uso + quanti - 1 if quanti > 1 else uso,
            "indice_min": indice, "indice_max": indice + quanti - 1, "collezione": collezione,
            "uso_collezione": uso_collezione}


def test_i_pulsanti_del_descrittore_hanno_un_nome_e_i_tasti_di_instradamento_una_cella():
    caps = [
        _cap(h.PAGINA, 0x201, 10, quanti=8),                                   # punti 1-8
        _cap(h.PAGINA, 0x21A, 20, quanti=2),                                   # indietro, avanti
        _cap(h.PAGINA, h.TASTO_INSTRADAMENTO, 30, quanti=1, collezione=5,
             uso_collezione=h.INSTRADAMENTO_1),
        _cap(h.PAGINA, h.TASTO_INSTRADAMENTO, 31, quanti=1, collezione=5,
             uso_collezione=h.INSTRADAMENTO_1),
        _cap(0x09, 0x01, 40),                                                  # un pulsante fuori standard
    ]
    p = h.pulsanti(caps)
    assert p[10].nome == "punto1" and p[17].nome == "punto8"
    assert p[20].nome == "indietro" and p[21].nome == "avanti"
    # Windows dà le capacità in ordine inverso: la prima cella è quella che viene per ultima nell'elenco.
    assert {p[30].cella, p[31].cella} == {0, 1} and p[31].cella == 0
    assert p[40].nome == "9:1"


def test_i_tasti_di_instradamento_in_un_intervallo_sono_celle_in_fila():
    p = h.pulsanti([_cap(h.PAGINA, 0x100, 50, quanti=40, collezione=3, uso_collezione=h.INSTRADAMENTO_1)])
    assert [p[50 + i].cella for i in range(40)] == list(range(40))


def test_un_gesto_parte_al_primo_rilascio_e_contiene_tutta_la_combinazione():
    sig = {1: h.Pulsante("spazio"), 2: h.Pulsante("punto1"), 3: h.Pulsante(None, 7)}
    a = h.Accordi()
    assert a.rapporto(frozenset({1}), sig) is None
    assert a.rapporto(frozenset({1, 2}), sig) is None
    g = a.rapporto(frozenset({1}), sig)   # si lascia punto1
    assert g == h.Gesto(frozenset({"spazio", "punto1"}))
    assert str(g) == "punto1+spazio"
    assert a.rapporto(frozenset(), sig) is None   # il resto della stessa combinazione non conta
    assert a.rapporto(frozenset({3}), sig) is None
    assert a.rapporto(frozenset(), sig) == h.Gesto(frozenset(), (7,))


def test_il_cursore_sono_i_punti_7_e_8_della_sua_cella_quando_e_acceso():
    assert h.con_cursore([0x01, 0x02], 1, True) == [0x01, 0xC2]
    assert h.con_cursore([0x01, 0x02], 1, False) == [0x01, 0x02]
    assert h.con_cursore([0x01, 0x02], None, True) == [0x01, 0x02]
    assert h.con_cursore([0x01, 0x02], 5, True) == [0x01, 0x02]


def test_le_strutture_di_hid_dll_hanno_le_dimensioni_di_hidpi_h():
    import ctypes

    assert ctypes.sizeof(h.HIDP_BUTTON_CAPS) == 72
    assert ctypes.sizeof(h.HIDP_VALUE_CAPS) == 72
    assert ctypes.sizeof(h.HIDP_DATA) == 8
    assert ctypes.sizeof(h.HIDP_CAPS) == 64


def test_le_celle_di_una_barra_a_piu_righe_vanno_riga_per_riga_nei_loro_rapporti():
    righe = [(1, 10, h.CELLA_8, 4), (1, 11, h.CELLA_8, 4), (2, 12, h.CELLA_8, 4)]
    assert h.per_rapporto(righe, list(range(1, 11))) == [
        (1, [(10, h.CELLA_8, [1, 2, 3, 4]), (11, h.CELLA_8, [5, 6, 7, 8])]),
        (2, [(12, h.CELLA_8, [9, 10, 0, 0])]),                 # quello che manca resta vuoto
    ]
    assert h.per_rapporto([(0, 1, h.CELLA_6, 3)], [7, 7, 7, 7]) == [(0, [(1, h.CELLA_6, [7, 7, 7])])]


def test_su_una_barra_a_piu_righe_le_celle_dei_tasti_di_instradamento_continuano_da_una_riga_all_altra():
    caps = [_cap(h.PAGINA, h.TASTO_INSTRADAMENTO, 200, quanti=32, collezione=9, uso_collezione=h.INSTRADAMENTO_1),
            _cap(h.PAGINA, h.TASTO_INSTRADAMENTO, 100, quanti=32, collezione=8, uso_collezione=h.INSTRADAMENTO_1)]
    p = h.pulsanti(caps)   # Windows le dà al contrario: la riga 1 (collezione 8) è l'ultima dell'elenco
    assert p[100].cella == 0 and p[131].cella == 31
    assert p[200].cella == 32 and p[231].cella == 63


def test_l_indirizzo_bluetooth_di_una_porta_in_uscita_e_niente_per_quelle_in_ingresso():
    from grillo import braille_io

    uscita = r"BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&0002\7&1D2A3B4C&0&0007800C1234_C00000000"
    ingresso = r"BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&0000\7&1D2A&0&000000000000_00000000"
    assert braille_io.indirizzo_bluetooth(uscita) == "0007800C1234"
    assert braille_io.indirizzo_bluetooth(ingresso) is None
    assert braille_io.indirizzo_bluetooth(r"USB\VID_0403&PID_6001\A1") is None


def test_i_nomi_bluetooth_scelgono_il_driver_giusto():
    from grillo import braille_io, braille_produttori

    moduli = braille_produttori.driver()
    for nome, famiglia in (("Esys 40", "Eurobraille"), ("Actilino AL123", "Help Tech"), ("VarioUltra 20", "Baum"),
                           ("Brailliant B 40", "HumanWare Brailliant"), ("Cuffie", None)):
        t = braille_io.Trovato("seriale", 0, 0, "COM3", nome)
        t.bluetooth = True
        assert [m.NOME for m in braille_produttori.per(t, moduli)] == ([famiglia] if famiglia else [])
