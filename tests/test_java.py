# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica pura dei programmi Java (girano ovunque: niente Windows, niente Java)."""

from grillo import java as j


def info(role, name="", states="enabled,focusable,visible,showing", index=0):
    return {"name": name, "description": "", "role_en_US": role, "states_en_US": states, "indexInParent": index,
            "x": 10, "y": 20, "width": 100, "height": 30}


def test_a_button():
    d = j.description(info("push button", "Apri  conferma"), hwnd=7)
    assert (d["nome"], d["tipo"], d["abilitato"], d["hwnd"]) == ("Apri conferma", 50000, True, 7)
    assert d["rect"] == (10, 20, 100, 30) and d["java"] is True


def test_a_checkbox_with_and_without_a_check():
    d = j.description(info("check box", "Accetto la prova", "enabled,focusable,visible,showing,checked"))
    assert (d["tipo"], d["ha_spunta"], d["spunta"]) == (50002, True, 1)
    assert j.description(info("check box", "Accetto la prova"))["spunta"] == 0


def test_an_option_button_is_selected_or_not():
    d = j.description(info("radio button", "Rosso", "enabled,checked"))
    assert (d["tipo"], d["ha_selezione"], d["selezionato"]) == (50013, True, True)
    assert j.description(info("radio button", "Verde"))["selezionato"] is False


def test_an_unavailable_element():
    assert j.description(info("push button", "Salva", "focusable,visible"))["abilitato"] is False


def test_the_voice_chosen_in_a_list_arrives_as_a_label_and_becomes_a_voice_with_the_position():
    d = j.description(info("label", "secondo", index=1), kind=j.LIST_ENTRY, amount=3)
    assert (d["tipo"], d["posizione"], d["quanti"]) == (50007, 2, 3)


def test_a_tree_branch_says_whether_it_is_open():
    d = j.description(info("label", "Ramo", "enabled,selected,expanded", 0), kind=j.TREE_ITEM, amount=2)
    assert (d["tipo"], d["ha_espansione"], d["espansione"]) == (50024, True, 1)
    assert j.description(info("label", "Ramo", "enabled,collapsed"), kind=j.TREE_ITEM)["espansione"] == 0


def test_the_menu_items():
    d = j.description(info("menu", "Recenti", index=2), kind=j.MENU_ITEM, amount=4)
    assert (d["tipo"], d["di_menu"], d["posizione"], d["quanti"]) == (50011, ["sottomenu"], 3, 4)
    assert d["menu_java"] is True and "ha_espansione" not in d
    checked = j.description(info("check box", "Sola lettura", "enabled,checked"), kind=j.MENU_ITEM)
    assert checked["di_menu"] == ["spuntata"] and "ha_spunta" not in checked


def test_a_text_field_is_a_password():
    assert j.description(info("text", "Nome"))["tipo"] == 50004
    d = j.description(info("password text", "Password"))
    assert (d["tipo"], d["password"]) == (50004, True)


def test_an_unknown_role_does_not_break():
    d = j.description(info("desktop icon", "Cestino"))
    assert d["tipo"] is None and d["tipo_locale"] == "desktop icon" and d["nome"] == "Cestino"


def test_the_chosen_tab():
    d = j.description(info("page tab", "Scheda due", "enabled,selected", 1), kind=j.TAB, amount=2)
    assert (d["tipo"], d["selezionato"], d["posizione"], d["quanti"]) == (50019, True, 2, 2)


def test_where_to_find_the_bridge_library():
    places = j.where_to_look(r"C:\Java\jdk-21\bin\javaw.exe", {"JAVA_HOME": r"C:\Java\jdk-17", "SystemRoot": r"C:\Windows"})
    assert [p.replace("/", "\\").lower() for p in places] == [
        r"c:\java\jdk-21\bin\windowsaccessbridge-64.dll", r"c:\java\jdk-17\bin\windowsaccessbridge-64.dll",
        r"c:\windows\system32\windowsaccessbridge-64.dll"]
    assert len(j.where_to_look(None, {})) == 1


def test_the_frame_of_a_java_window():
    assert j.java_window({"tipo": 50032, "classe": "SunAwtFrame"}) and j.java_window({"classe": "SunAwtDialog"})
    assert not j.java_window({"classe": "Notepad"}) and not j.java_window(None)


def test_an_open_menu_is_not_checked():
    # di un menu aperto Java dice anche «checked»: non è una spunta
    d = j.description(info("menu", "File", "enabled,selected,checked"), kind=j.MENU_ITEM, amount=2)
    assert d["di_menu"] == ["sottomenu"]
    assert j.description(info("radio button", "Grande", "enabled,checked"), kind=j.MENU_ITEM)["di_menu"] == ["spuntata"]


def test_which_state_changes_count_as_a_focus():
    # le voci di menu semplici non mandano altro: diventano «scelte» o «a fuoco»
    assert j.choice_now("enabled,focusable,visible,showing,selected") and j.choice_now("focused")
    assert not j.choice_now("enabled,visible") and not j.choice_now("") and not j.choice_now(None)
