# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della scelta tra il focus chiesto a Windows e quello dell'ultimo evento (girano ovunque)."""

from grillo import fuoco as f

PANNELLO = {"tipo": 50033, "nome": "", "classe": "Microsoft.UI.Content.DesktopChildSiteBridge"}
PULSANTE = {"tipo": 50000, "nome": "Nuova chat"}


def test_un_pannello_senza_nome_e_vuoto():
    assert f.vuoto(PANNELLO) and f.vuoto(None) and f.vuoto({})
    assert not f.vuoto(PULSANTE) and not f.vuoto({"tipo": 50033, "nome": "Barra laterale"})


def test_pannello_vuoto_e_evento_buono_nella_stessa_finestra_vale_l_evento():
    assert f.meglio_l_evento(PANNELLO, PULSANTE, 100, 100)


def test_se_windows_risponde_bene_vale_la_risposta():
    assert not f.meglio_l_evento(PULSANTE, {"tipo": 50004, "nome": "Scrivi"}, 100, 100)


def test_evento_di_un_altra_finestra_non_vale():
    assert not f.meglio_l_evento(PANNELLO, PULSANTE, 100, 200)
    assert not f.meglio_l_evento(PANNELLO, PULSANTE, 0, 0)


def test_senza_evento_o_con_evento_vuoto_resta_la_risposta():
    assert not f.meglio_l_evento(PANNELLO, None, 100, 100)
    assert not f.meglio_l_evento(PANNELLO, dict(PANNELLO), 100, 100)


# --- elementi di passaggio: mentre una finestra si apre o si chiude il focus tocca cose che non restano ---

def test_una_finestra_o_un_pannello_sono_di_passaggio():
    assert f.di_passaggio({"tipo": 50032, "nome": "Opzioni", "abilitato": True})
    assert f.di_passaggio({"tipo": 50033, "nome": "", "abilitato": True})


def test_un_elemento_non_disponibile_e_di_passaggio():
    # la voce dell'elenco dietro una finestra di dialogo appena aperta: la finestra di sotto è bloccata
    assert f.di_passaggio({"tipo": 50007, "nome": "due.txt", "abilitato": False})


def test_una_voce_di_menu_non_disponibile_si_dice_subito():
    assert not f.di_passaggio({"tipo": 50011, "nome": "Incolla", "abilitato": False})
    assert not f.di_passaggio({"menu": True, "tipo": 50011, "nome": "Incolla", "abilitato": False})


def test_un_controllo_normale_non_e_di_passaggio():
    assert not f.di_passaggio({"tipo": 50000, "nome": "OK", "abilitato": True})
    assert not f.di_passaggio({"tipo": 50004, "nome": "Nome file:", "abilitato": None})
    assert not f.di_passaggio(None)


def test_la_scrivania_intera_non_ha_mai_il_focus():
    assert f.radice({"tipo": 50033, "nome": "Desktop 1", "classe": "#32769"})
    assert not f.radice({"tipo": 50008, "nome": "Desktop", "classe": "SysListView32"})
    assert not f.radice(None)


# --- elenchi aperti: il focus resta sulla casella o sul pulsante, la voce sta solo nell'evento ---

COMBINATA = {"tipo": 50003, "nome": "Mostra la notifica di cambio media"}
VOCE = {"tipo": 50007, "nome": "Sempre"}


def test_la_voce_di_un_elenco_aperto_vale_piu_della_casella_che_lo_apre():
    # VLC (Qt 5): con la tendina aperta Windows risponde con la casella, l'evento porta la voce
    assert f.voce_di_un_elenco_aperto(COMBINATA, VOCE)
    # l'intestazione di colonna di Esplora file, che apre un menu di filtri
    assert f.voce_di_un_elenco_aperto({"tipo": 50031, "nome": "Nome"}, {"tipo": 50011, "nome": "0 – 9"})


def test_solo_voci_e_solo_da_chi_apre_un_elenco():
    assert not f.voce_di_un_elenco_aperto(COMBINATA, {"tipo": 50000, "nome": "OK"})
    assert not f.voce_di_un_elenco_aperto({"tipo": 50004, "nome": "Cerca"}, VOCE)
    assert not f.voce_di_un_elenco_aperto(COMBINATA, {"tipo": 50007, "nome": ""})
    assert not f.voce_di_un_elenco_aperto(None, VOCE) and not f.voce_di_un_elenco_aperto(COMBINATA, None)


def test_anche_la_barra_dei_menu_apre_un_elenco():
    # i menu di Qt 5 (VLC): Windows risponde con la barra dei menu, senza nome; la voce sta nell'evento
    assert f.voce_di_un_elenco_aperto({"tipo": 50010, "nome": ""}, {"tipo": 50011, "nome": "Apri file... Ctrl+O"})


def test_torna_a_chi_apre_l_elenco():
    # tra una voce e l'altra di una tendina aperta Windows risponde per un attimo con la casella
    voce = {"tipo": 50007, "nome": "Sempre", "elenco_aperto": True}
    assert f.di_ritorno(voce, COMBINATA)
    assert not f.di_ritorno({"tipo": 50007, "nome": "Sempre"}, COMBINATA)       # una voce d'elenco qualsiasi
    assert not f.di_ritorno(voce, {"tipo": 50000, "nome": "OK"}) and not f.di_ritorno(None, COMBINATA)


# --- lo stesso elemento che si sposta sullo schermo non è un elemento nuovo ---

def test_stesso_identificativo_stesso_elemento_anche_se_si_e_spostato():
    a = {"tipo": 50000, "nome": "Modalità aereo", "rid": (42, 7, 1), "rect": (10, 10, 50, 20)}
    assert f.stesso_elemento(a, {**a, "rect": (10, 40, 50, 20)})


def test_due_pulsanti_con_lo_stesso_nome_non_sono_lo_stesso_elemento():
    a = {"tipo": 50000, "nome": "Elimina", "rid": (42, 7, 1)}
    assert not f.stesso_elemento(a, {**a, "rid": (42, 7, 2)})
    assert not f.stesso_elemento({**a, "rid": None}, {**a, "rid": None})   # senza identificativo non si sa
    assert not f.stesso_elemento(a, {**a, "nome": "Modifica"}) and not f.stesso_elemento(a, None)


# --- la «scelta» degli eventi classici: un suggerimento sotto un campo, la scheda di una finestra ---

def test_una_voce_scelta_mentre_si_e_in_un_campo_e_un_suggerimento():
    # la ricerca di Impostazioni: freccia giù, il focus resta nel campo, la voce scelta sta nell'evento
    assert f.cosa_e_la_scelta(34, 50004) == "voce"
    assert f.cosa_e_la_scelta(34, 50003) == "voce"


def test_una_voce_scelta_fuori_da_un_campo_la_dice_gia_il_focus():
    assert f.cosa_e_la_scelta(34, 50007) is None and f.cosa_e_la_scelta(34, None) is None


def test_la_scheda_scelta_si_dice_sempre():
    # Ctrl+Tab in una finestra a schede: il focus va al primo controllo, la scheda sta nell'evento
    assert f.cosa_e_la_scelta(37, 50002) == "scheda" and f.cosa_e_la_scelta(37, None) == "scheda"


def test_altri_ruoli_non_interessano():
    assert f.cosa_e_la_scelta(12, 50004) is None and f.cosa_e_la_scelta(None, 50004) is None


def test_una_voce_di_menu_a_fuoco_vale_qualunque_cosa_risponda_windows():
    # i menu di Chrome: Windows risponde con l'elemento della pagina, la voce del menu sta nell'evento
    assert f.voce_di_un_elenco_aperto({"tipo": 50019, "nome": "Scheda uno"}, {"tipo": 50011, "nome": "Indietro"})
    assert f.voce_di_un_elenco_aperto({"tipo": 50030, "nome": "pagina"}, {"tipo": 50011, "nome": "Nuova scheda"})
    # se Windows risponde già con una voce di menu, vale la sua risposta
    assert not f.voce_di_un_elenco_aperto({"tipo": 50011, "nome": "File"}, {"tipo": 50011, "nome": "Apri"})


# --- la finestra al posto dell'elemento (LibreOffice): vale l'evento, se porta qualcosa di più preciso ---

def test_se_windows_risponde_con_la_finestra_vale_l_elemento_dell_evento():
    finestra = {"tipo": 50032, "nome": "Senza nome 1 — LibreOffice Writer"}
    assert f.dentro_la_finestra(finestra, {"tipo": 50025, "nome": ""})       # il paragrafo di Writer, senza nome
    assert f.dentro_la_finestra(finestra, {"tipo": 50000, "nome": "OK"})


def test_un_evento_che_porta_un_altra_finestra_o_un_pannello_non_dice_di_piu():
    finestra = {"tipo": 50032, "nome": "VLC"}
    assert not f.dentro_la_finestra(finestra, {"tipo": 50032, "nome": "VLC"})
    assert not f.dentro_la_finestra(finestra, {"tipo": 50033, "nome": ""})
    assert not f.dentro_la_finestra(finestra, None)
    assert not f.dentro_la_finestra({"tipo": 50000, "nome": "OK"}, {"tipo": 50025, "nome": ""})


def test_un_elemento_senza_nome_puo_prendere_il_testo_classico():
    # il paragrafo di LibreOffice Writer: per UI Automation non ha nome né valore, il testo sta nel
    # «valore» dell'accessibilità classica
    assert f.vuole_testo_classico({"tipo": 50025, "nome": "", "ha_valore": False})
    assert not f.vuole_testo_classico({"tipo": 50025, "nome": "Tela", "ha_valore": False})
    assert not f.vuole_testo_classico({"tipo": 50004, "nome": "", "ha_valore": True})
    assert not f.vuole_testo_classico({"tipo": 50000, "nome": ""})


# --- il titolo della scrivania: Windows la chiama «Program Manager» ---

def test_la_scrivania_si_chiama_desktop():
    assert f.titolo_da_dire("Program Manager", "Progman") == "Desktop"
    assert f.titolo_da_dire("", "WorkerW") == "Desktop"


def test_le_altre_finestre_tengono_il_loro_titolo():
    assert f.titolo_da_dire("Senza nome - Blocco note", "Notepad") == "Senza nome - Blocco note"
    assert f.titolo_da_dire("Program Manager", "Notepad") == "Program Manager"   # un documento che si chiama così
    assert f.titolo_da_dire("", "") == ""
