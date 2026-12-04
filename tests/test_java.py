# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica pura dei programmi Java (girano ovunque: niente Windows, niente Java)."""

from grillo import java as j


def info(ruolo, nome="", stati="enabled,focusable,visible,showing", indice=0):
    return {"name": nome, "description": "", "role_en_US": ruolo, "states_en_US": stati, "indexInParent": indice,
            "x": 10, "y": 20, "width": 100, "height": 30}


def test_un_pulsante():
    d = j.descrizione(info("push button", "Apri  conferma"), hwnd=7)
    assert (d["nome"], d["tipo"], d["abilitato"], d["hwnd"]) == ("Apri conferma", 50000, True, 7)
    assert d["rect"] == (10, 20, 100, 30) and d["java"] is True


def test_una_casella_di_controllo_con_e_senza_spunta():
    d = j.descrizione(info("check box", "Accetto la prova", "enabled,focusable,visible,showing,checked"))
    assert (d["tipo"], d["ha_spunta"], d["spunta"]) == (50002, True, 1)
    assert j.descrizione(info("check box", "Accetto la prova"))["spunta"] == 0


def test_un_pulsante_di_opzione_e_selezionato_o_no():
    d = j.descrizione(info("radio button", "Rosso", "enabled,checked"))
    assert (d["tipo"], d["ha_selezione"], d["selezionato"]) == (50013, True, True)
    assert j.descrizione(info("radio button", "Verde"))["selezionato"] is False


def test_un_elemento_non_disponibile():
    assert j.descrizione(info("push button", "Salva", "focusable,visible"))["abilitato"] is False


def test_la_voce_scelta_in_un_elenco_arriva_come_etichetta_e_diventa_voce_con_la_posizione():
    d = j.descrizione(info("label", "secondo", indice=1), tipo=j.VOCE_D_ELENCO, quanti=3)
    assert (d["tipo"], d["posizione"], d["quanti"]) == (50007, 2, 3)


def test_un_ramo_dell_albero_dice_se_e_aperto():
    d = j.descrizione(info("label", "Ramo", "enabled,selected,expanded", 0), tipo=j.VOCE_D_ALBERO, quanti=2)
    assert (d["tipo"], d["ha_espansione"], d["espansione"]) == (50024, True, 1)
    assert j.descrizione(info("label", "Ramo", "enabled,collapsed"), tipo=j.VOCE_D_ALBERO)["espansione"] == 0


def test_le_voci_di_menu():
    d = j.descrizione(info("menu", "Recenti", indice=2), tipo=j.VOCE_DI_MENU, quanti=4)
    assert (d["tipo"], d["di_menu"], d["posizione"], d["quanti"]) == (50011, ["sottomenu"], 3, 4)
    assert d["menu_java"] is True and "ha_espansione" not in d
    spuntata = j.descrizione(info("check box", "Sola lettura", "enabled,checked"), tipo=j.VOCE_DI_MENU)
    assert spuntata["di_menu"] == ["spuntata"] and "ha_spunta" not in spuntata


def test_un_campo_di_testo_e_una_password():
    assert j.descrizione(info("text", "Nome"))["tipo"] == 50004
    d = j.descrizione(info("password text", "Password"))
    assert (d["tipo"], d["password"]) == (50004, True)


def test_un_ruolo_sconosciuto_non_rompe():
    d = j.descrizione(info("desktop icon", "Cestino"))
    assert d["tipo"] is None and d["tipo_locale"] == "desktop icon" and d["nome"] == "Cestino"


def test_la_scheda_scelta():
    d = j.descrizione(info("page tab", "Scheda due", "enabled,selected", 1), tipo=j.SCHEDA, quanti=2)
    assert (d["tipo"], d["selezionato"], d["posizione"], d["quanti"]) == (50019, True, 2, 2)


def test_dove_cercare_la_libreria_del_ponte():
    posti = j.dove_cercare(r"C:\Java\jdk-21\bin\javaw.exe", {"JAVA_HOME": r"C:\Java\jdk-17", "SystemRoot": r"C:\Windows"})
    assert [p.replace("/", "\\").lower() for p in posti] == [
        r"c:\java\jdk-21\bin\windowsaccessbridge-64.dll", r"c:\java\jdk-17\bin\windowsaccessbridge-64.dll",
        r"c:\windows\system32\windowsaccessbridge-64.dll"]
    assert len(j.dove_cercare(None, {})) == 1


def test_la_cornice_di_una_finestra_java():
    assert j.finestra_java({"tipo": 50032, "classe": "SunAwtFrame"}) and j.finestra_java({"classe": "SunAwtDialog"})
    assert not j.finestra_java({"classe": "Notepad"}) and not j.finestra_java(None)


def test_un_menu_aperto_non_e_spuntato():
    # di un menu aperto Java dice anche «checked»: non è una spunta
    d = j.descrizione(info("menu", "File", "enabled,selected,checked"), tipo=j.VOCE_DI_MENU, quanti=2)
    assert d["di_menu"] == ["sottomenu"]
    assert j.descrizione(info("radio button", "Grande", "enabled,checked"), tipo=j.VOCE_DI_MENU)["di_menu"] == ["spuntata"]


def test_quali_cambi_di_stato_valgono_come_un_focus():
    # le voci di menu semplici non mandano altro: diventano «scelte» o «a fuoco»
    assert j.scelta_adesso("enabled,focusable,visible,showing,selected") and j.scelta_adesso("focused")
    assert not j.scelta_adesso("enabled,visible") and not j.scelta_adesso("") and not j.scelta_adesso(None)
