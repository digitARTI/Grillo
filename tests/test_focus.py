# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della scelta tra il focus chiesto a Windows e quello dell'ultimo evento (girano ovunque)."""

from grillo import focus as f

PANE = {"tipo": 50033, "nome": "", "classe": "Microsoft.UI.Content.DesktopChildSiteBridge"}
BUTTON = {"tipo": 50000, "nome": "Nuova chat"}


def test_a_panel_without_a_name_is_empty():
    assert f.empty(PANE) and f.empty(None) and f.empty({})
    assert not f.empty(BUTTON) and not f.empty({"tipo": 50033, "nome": "Barra laterale"})


def test_empty_panel_and_good_event_in_the_same_window_the_event_counts():
    assert f.event_is_better(PANE, BUTTON, 100, 100)


def test_if_windows_answers_well_the_answer_counts():
    assert not f.event_is_better(BUTTON, {"tipo": 50004, "nome": "Scrivi"}, 100, 100)


def test_event_from_another_window_does_not_count():
    assert not f.event_is_better(PANE, BUTTON, 100, 200)
    assert not f.event_is_better(PANE, BUTTON, 0, 0)


def test_without_an_event_or_with_an_empty_event_the_answer_stays():
    assert not f.event_is_better(PANE, None, 100, 100)
    assert not f.event_is_better(PANE, dict(PANE), 100, 100)


# --- elementi di passaggio: mentre una finestra si apre o si chiude il focus tocca cose che non restano ---

def test_a_window_or_a_panel_are_pass_through():
    assert f.is_passing({"tipo": 50032, "nome": "Opzioni", "abilitato": True})
    assert f.is_passing({"tipo": 50033, "nome": "", "abilitato": True})


def test_an_unavailable_element_is_pass_through():
    # la voce dell'elenco dietro una finestra di dialogo appena aperta: la finestra di sotto è bloccata
    assert f.is_passing({"tipo": 50007, "nome": "due.txt", "abilitato": False})


def test_an_unavailable_menu_item_is_said_at_once():
    assert not f.is_passing({"tipo": 50011, "nome": "Incolla", "abilitato": False})
    assert not f.is_passing({"menu": True, "tipo": 50011, "nome": "Incolla", "abilitato": False})


def test_a_normal_control_is_not_pass_through():
    assert not f.is_passing({"tipo": 50000, "nome": "OK", "abilitato": True})
    assert not f.is_passing({"tipo": 50004, "nome": "Nome file:", "abilitato": None})
    assert not f.is_passing(None)


def test_the_whole_desktop_never_has_the_focus():
    assert f.root({"tipo": 50033, "nome": "Desktop 1", "classe": "#32769"})
    assert not f.root({"tipo": 50008, "nome": "Desktop", "classe": "SysListView32"})
    assert not f.root(None)


# --- elenchi aperti: il focus resta sulla casella o sul pulsante, la voce sta solo nell'evento ---

COMBO_BOX = {"tipo": 50003, "nome": "Mostra la notifica di cambio media"}
ITEM = {"tipo": 50007, "nome": "Sempre"}


def test_the_voice_of_an_open_list_counts_more_than_the_checkbox_that_opens_it():
    # VLC (Qt 5): con la tendina aperta Windows risponde con la casella, l'evento porta la voce
    assert f.item_of_open_list(COMBO_BOX, ITEM)
    # l'intestazione di colonna di Esplora file, che apre un menu di filtri
    assert f.item_of_open_list({"tipo": 50031, "nome": "Nome"}, {"tipo": 50011, "nome": "0 – 9"})


def test_only_voices_and_only_from_who_opens_a_list():
    assert not f.item_of_open_list(COMBO_BOX, {"tipo": 50000, "nome": "OK"})
    assert not f.item_of_open_list({"tipo": 50004, "nome": "Cerca"}, ITEM)
    assert not f.item_of_open_list(COMBO_BOX, {"tipo": 50007, "nome": ""})
    assert not f.item_of_open_list(None, ITEM) and not f.item_of_open_list(COMBO_BOX, None)


def test_the_menu_bar_also_opens_a_list():
    # i menu di Qt 5 (VLC): Windows risponde con la barra dei menu, senza nome; la voce sta nell'evento
    assert f.item_of_open_list({"tipo": 50010, "nome": ""}, {"tipo": 50011, "nome": "Apri file... Ctrl+O"})


def test_back_to_who_opens_the_list():
    # tra una voce e l'altra di una tendina aperta Windows risponde per un attimo con la casella
    voice = {"tipo": 50007, "nome": "Sempre", "elenco_aperto": True}
    assert f.is_returning(voice, COMBO_BOX)
    assert not f.is_returning({"tipo": 50007, "nome": "Sempre"}, COMBO_BOX)       # una voce d'elenco qualsiasi
    assert not f.is_returning(voice, {"tipo": 50000, "nome": "OK"}) and not f.is_returning(None, COMBO_BOX)


# --- lo stesso elemento che si sposta sullo schermo non è un elemento nuovo ---

def test_same_identifier_same_element_even_if_it_moved():
    a = {"tipo": 50000, "nome": "Modalità aereo", "rid": (42, 7, 1), "rect": (10, 10, 50, 20)}
    assert f.same_element(a, {**a, "rect": (10, 40, 50, 20)})


def test_two_buttons_with_the_same_name_are_not_the_same_element():
    a = {"tipo": 50000, "nome": "Elimina", "rid": (42, 7, 1)}
    assert not f.same_element(a, {**a, "rid": (42, 7, 2)})
    assert not f.same_element({**a, "rid": None}, {**a, "rid": None})   # senza identificativo non si sa
    assert not f.same_element(a, {**a, "nome": "Modifica"}) and not f.same_element(a, None)


# --- la «scelta» degli eventi classici: un suggerimento sotto un campo, la scheda di una finestra ---

def test_a_voice_chosen_while_in_a_field_is_a_suggestion():
    # la ricerca di Impostazioni: freccia giù, il focus resta nel campo, la voce scelta sta nell'evento
    assert f.what_is_the_choice(34, 50004) == "voce"
    assert f.what_is_the_choice(34, 50003) == "voce"


def test_a_voice_chosen_outside_a_field_is_already_said_by_the_focus():
    assert f.what_is_the_choice(34, 50007) is None and f.what_is_the_choice(34, None) is None


def test_the_chosen_tab_is_always_said():
    # Ctrl+Tab in una finestra a schede: il focus va al primo controllo, la scheda sta nell'evento
    assert f.what_is_the_choice(37, 50002) == "scheda" and f.what_is_the_choice(37, None) == "scheda"


def test_other_roles_do_not_matter():
    assert f.what_is_the_choice(12, 50004) is None and f.what_is_the_choice(None, 50004) is None


def test_a_menu_item_in_focus_counts_whatever_windows_answers():
    # i menu di Chrome: Windows risponde con l'elemento della pagina, la voce del menu sta nell'evento
    assert f.item_of_open_list({"tipo": 50019, "nome": "Scheda uno"}, {"tipo": 50011, "nome": "Indietro"})
    assert f.item_of_open_list({"tipo": 50030, "nome": "pagina"}, {"tipo": 50011, "nome": "Nuova scheda"})
    # se Windows risponde già con una voce di menu, vale la sua risposta
    assert not f.item_of_open_list({"tipo": 50011, "nome": "File"}, {"tipo": 50011, "nome": "Apri"})


# --- la finestra al posto dell'elemento (LibreOffice): vale l'evento, se porta qualcosa di più preciso ---

def test_if_windows_answers_with_the_window_the_event_element_counts():
    window = {"tipo": 50032, "nome": "Senza nome 1 — LibreOffice Writer"}
    assert f.inside_window(window, {"tipo": 50025, "nome": ""})       # il paragrafo di Writer, senza nome
    assert f.inside_window(window, {"tipo": 50000, "nome": "OK"})


def test_an_event_bringing_another_window_or_a_panel_says_no_more():
    window = {"tipo": 50032, "nome": "VLC"}
    assert not f.inside_window(window, {"tipo": 50032, "nome": "VLC"})
    assert not f.inside_window(window, {"tipo": 50033, "nome": ""})
    assert not f.inside_window(window, None)
    assert not f.inside_window({"tipo": 50000, "nome": "OK"}, {"tipo": 50025, "nome": ""})


def test_an_element_without_a_name_can_take_the_classic_text():
    # il paragrafo di LibreOffice Writer: per UI Automation non ha nome né valore, il testo sta nel
    # «valore» dell'accessibilità classica
    assert f.wants_classic_text({"tipo": 50025, "nome": "", "ha_valore": False})
    assert not f.wants_classic_text({"tipo": 50025, "nome": "Tela", "ha_valore": False})
    assert not f.wants_classic_text({"tipo": 50004, "nome": "", "ha_valore": True})
    assert not f.wants_classic_text({"tipo": 50000, "nome": ""})


# --- il titolo della scrivania: Windows la chiama «Program Manager» ---

def test_the_desktop_is_called_desktop():
    assert f.title_to_say("Program Manager", "Progman") == "Desktop"
    assert f.title_to_say("", "WorkerW") == "Desktop"


def test_the_other_windows_keep_their_title():
    assert f.title_to_say("Senza nome - Blocco note", "Notepad") == "Senza nome - Blocco note"
    assert f.title_to_say("Program Manager", "Notepad") == "Program Manager"   # un documento che si chiama così
    assert f.title_to_say("", "") == ""
