# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the choice between the focus asked of Windows and the one from the last event (they run everywhere)."""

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


# --- transient elements: while a window opens or closes the focus touches things that do not stay ---

def test_a_window_or_a_panel_are_pass_through():
    assert f.is_passing({"tipo": 50032, "nome": "Opzioni", "abilitato": True})
    assert f.is_passing({"tipo": 50033, "nome": "", "abilitato": True})


def test_an_unavailable_element_is_pass_through():
    # the list item behind a dialog just opened: the window below is blocked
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


# --- open lists: the focus stays on the box or the button, the item is only in the event ---

COMBO_BOX = {"tipo": 50003, "nome": "Mostra la notifica di cambio media"}
ITEM = {"tipo": 50007, "nome": "Sempre"}


def test_the_voice_of_an_open_list_counts_more_than_the_checkbox_that_opens_it():
    # VLC (Qt 5): with the dropdown open Windows answers with the box, the event carries the item
    assert f.item_of_open_list(COMBO_BOX, ITEM)
    # the column header of File Explorer, which opens a filter menu
    assert f.item_of_open_list({"tipo": 50031, "nome": "Nome"}, {"tipo": 50011, "nome": "0 – 9"})


def test_only_voices_and_only_from_who_opens_a_list():
    assert not f.item_of_open_list(COMBO_BOX, {"tipo": 50000, "nome": "OK"})
    assert not f.item_of_open_list({"tipo": 50004, "nome": "Cerca"}, ITEM)
    assert not f.item_of_open_list(COMBO_BOX, {"tipo": 50007, "nome": ""})
    assert not f.item_of_open_list(None, ITEM) and not f.item_of_open_list(COMBO_BOX, None)


def test_the_menu_bar_also_opens_a_list():
    # Qt 5 menus (VLC): Windows answers with the menu bar, with no name; the item is in the event
    assert f.item_of_open_list({"tipo": 50010, "nome": ""}, {"tipo": 50011, "nome": "Apri file... Ctrl+O"})


def test_back_to_who_opens_the_list():
    # between one item and the next of an open dropdown Windows answers for a moment with the box
    voice = {"tipo": 50007, "nome": "Sempre", "elenco_aperto": True}
    assert f.is_returning(voice, COMBO_BOX)
    assert not f.is_returning({"tipo": 50007, "nome": "Sempre"}, COMBO_BOX)       # any list item
    assert not f.is_returning(voice, {"tipo": 50000, "nome": "OK"}) and not f.is_returning(None, COMBO_BOX)


# --- the same element moving on the screen is not a new element ---

def test_same_identifier_same_element_even_if_it_moved():
    a = {"tipo": 50000, "nome": "Modalità aereo", "rid": (42, 7, 1), "rect": (10, 10, 50, 20)}
    assert f.same_element(a, {**a, "rect": (10, 40, 50, 20)})


def test_two_buttons_with_the_same_name_are_not_the_same_element():
    a = {"tipo": 50000, "nome": "Elimina", "rid": (42, 7, 1)}
    assert not f.same_element(a, {**a, "rid": (42, 7, 2)})
    assert not f.same_element({**a, "rid": None}, {**a, "rid": None})   # without an identifier there is no telling
    assert not f.same_element(a, {**a, "nome": "Modifica"}) and not f.same_element(a, None)


# --- the "choice" of classic events: a suggestion under a field, a window's tab ---

def test_a_voice_chosen_while_in_a_field_is_a_suggestion():
    # Settings search: down arrow, the focus stays in the field, the chosen item is in the event
    assert f.what_is_the_choice(34, 50004) == "voce"
    assert f.what_is_the_choice(34, 50003) == "voce"


def test_a_voice_chosen_outside_a_field_is_already_said_by_the_focus():
    assert f.what_is_the_choice(34, 50007) is None and f.what_is_the_choice(34, None) is None


def test_the_chosen_tab_is_always_said():
    # Ctrl+Tab in a tabbed window: the focus goes to the first control, the tab is in the event
    assert f.what_is_the_choice(37, 50002) == "scheda" and f.what_is_the_choice(37, None) == "scheda"


def test_other_roles_do_not_matter():
    assert f.what_is_the_choice(12, 50004) is None and f.what_is_the_choice(None, 50004) is None


def test_a_menu_item_in_focus_counts_whatever_windows_answers():
    # Chrome menus: Windows answers with the page element, the menu item is in the event
    assert f.item_of_open_list({"tipo": 50019, "nome": "Scheda uno"}, {"tipo": 50011, "nome": "Indietro"})
    assert f.item_of_open_list({"tipo": 50030, "nome": "pagina"}, {"tipo": 50011, "nome": "Nuova scheda"})
    # if Windows already answers with a menu item, its answer holds
    assert not f.item_of_open_list({"tipo": 50011, "nome": "File"}, {"tipo": 50011, "nome": "Apri"})


# --- the window in place of the element (LibreOffice): the event holds, if it carries something more precise ---

def test_if_windows_answers_with_the_window_the_event_element_counts():
    window = {"tipo": 50032, "nome": "Senza nome 1 — LibreOffice Writer"}
    assert f.inside_window(window, {"tipo": 50025, "nome": ""})       # the Writer paragraph, with no name
    assert f.inside_window(window, {"tipo": 50000, "nome": "OK"})


def test_an_event_bringing_another_window_or_a_panel_says_no_more():
    window = {"tipo": 50032, "nome": "VLC"}
    assert not f.inside_window(window, {"tipo": 50032, "nome": "VLC"})
    assert not f.inside_window(window, {"tipo": 50033, "nome": ""})
    assert not f.inside_window(window, None)
    assert not f.inside_window({"tipo": 50000, "nome": "OK"}, {"tipo": 50025, "nome": ""})


def test_an_element_without_a_name_can_take_the_classic_text():
    # the LibreOffice Writer paragraph: for UI Automation it has no name or value, the text is in the
    # "value" of classic accessibility
    assert f.wants_classic_text({"tipo": 50025, "nome": "", "ha_valore": False})
    assert not f.wants_classic_text({"tipo": 50025, "nome": "Tela", "ha_valore": False})
    assert not f.wants_classic_text({"tipo": 50004, "nome": "", "ha_valore": True})
    assert not f.wants_classic_text({"tipo": 50000, "nome": ""})


# --- the desktop title: Windows calls it "Program Manager" ---

def test_the_desktop_is_called_desktop():
    assert f.title_to_say("Program Manager", "Progman") == "Desktop"
    assert f.title_to_say("", "WorkerW") == "Desktop"


def test_the_other_windows_keep_their_title():
    assert f.title_to_say("Senza nome - Blocco note", "Notepad") == "Senza nome - Blocco note"
    assert f.title_to_say("Program Manager", "Notepad") == "Program Manager"   # a document with that name
    assert f.title_to_say("", "") == ""


# --- the other columns of a row of a classic list (Disk Management, Services) -----------------------

def _cell(name, kind=50020):
    return {"tipo": kind, "nome": name}


def test_the_columns_of_a_row_are_its_cells_after_the_name():
    cells = [_cell("(C:)"), _cell("Semplice"), _cell("Di base"), _cell("NTFS"), _cell("237,81 GB"), _cell("28 %")]
    assert f.columns("(C:)", cells) == ["Semplice", "Di base", "NTFS", "237,81 GB", "28 %"]


def test_empty_columns_are_skipped_and_the_first_can_be_a_field():
    # Services: the name column is an edit, then texts; an empty status is not said.
    cells = [_cell("Accesso rete", 50004), _cell("Mantiene un canale"), _cell(""), _cell("Manuale")]
    assert f.columns("Accesso rete", cells) == ["Mantiene un canale", "Manuale"]


def test_a_first_cell_different_from_the_name_is_said_too():
    assert f.columns("Riga", [_cell("Altro"), _cell("Valore")]) == ["Altro", "Valore"]


def test_a_row_with_other_children_has_no_columns():
    # An icon or a button among the children: not a row of plain cells, nothing is added.
    assert f.columns("4K", [{"tipo": 50006, "nome": ""}, _cell("4K", 50004)]) == []
    assert f.columns("x", []) == []
    assert f.columns("x", [_cell("x")]) == []


def test_the_direction_marks_of_dates_are_removed():
    # Programs and Features writes its dates with invisible left-to-right marks around the numbers.
    date = "\u200e12/\u200e12/\u200e2026"
    assert f.columns("Audacity", [_cell("Audacity", 50004), _cell(date)]) == ["12/12/2026"]


def test_a_glued_name_gets_a_comma_after_its_heading():
    # Windows Security: heading and state glued in the tile's name; the heading is an element inside.
    name = "Protezione da virus e minacceAzione consigliata."
    texts = ["", "Protezione da virus e minacce", "Configurare OneDrive per le opzioni di ripristino file."]
    assert f.glued(name)
    assert f.split_heading(name, texts) == "Protezione da virus e minacce, Azione consigliata."


def test_a_name_is_split_only_after_the_whole_text_of_an_element_inside():
    # A brand name glued on purpose: the elements inside carry the whole name, never a piece of it.
    assert f.split_heading("TeraCopy", ["TeraCopy", "Copia file"]) == "TeraCopy"
    assert f.split_heading("OneDrive", []) == "OneDrive"
    # The heading must be followed at once by the uppercase letter.
    assert f.split_heading("Opzioni famigliaNessuna", ["Opzioni"]) == "Opzioni famigliaNessuna"
    assert not f.glued("Protezione account")


def test_an_unnamed_element_takes_the_name_of_the_group_it_fills():
    button = {"nome": "", "tipo": 50000, "rect": (1842, 38, 40, 40)}
    group = {"nome": "Cerca", "tipo": 50026, "rect": (1842, 38, 40, 40)}
    assert f.container_name(button, group) == "Cerca"
    assert f.container_name(button, dict(group, rect=(0, 0, 400, 40))) == ""   # a bigger group: not its name
    assert f.container_name(button, dict(group, tipo=50033)) == ""            # a pane, not a group
    assert f.container_name(dict(button, nome="Chiudi"), group) == ""         # it has its own
    assert f.container_name(button, None) == ""


def test_a_name_loses_the_direction_marks_and_extra_spaces():
    # Apps and features: «Audacity 3.7.9 91,0 MB 12/12/2026» with a mark before each number of the date.
    name = "Audacity 3.7.9  91,0 MB \u200e12/\u200e12/\u200e2026"
    assert f.plain(name) == "Audacity 3.7.9 91,0 MB 12/12/2026"
    assert f.plain(None) == ""


def test_a_long_cell_is_cut_and_spaces_are_joined():
    long = "parola " * 100
    (only,) = f.columns("x", [_cell("x"), _cell(long)])
    assert len(only) <= f.CELL_MAX and "  " not in only


# --- a check box without a name takes the label to its right (TeraCopy's options) ---

BOX = (320, 549, 334, 563)


def test_the_label_to_the_right_on_the_same_line_is_the_name():
    labels = [("File & cartelle", (300, 520, 400, 535)), ("Dati", (340, 548, 380, 564)), ("Attributi", (500, 548, 560, 564))]
    assert f.label_beside(BOX, labels) == "Dati"


def test_a_label_far_away_or_on_another_line_is_not_taken():
    assert f.label_beside(BOX, [("Attributi", (500, 548, 560, 564))]) == ""
    assert f.label_beside(BOX, [("Sopra", (340, 520, 380, 536))]) == ""
    assert f.label_beside(BOX, [("A sinistra", (250, 548, 318, 564))]) == ""
    assert f.label_beside(BOX, []) == ""


def test_the_accelerator_ampersand_is_dropped_and_empty_labels_skipped():
    assert f.label_beside(BOX, [("", (338, 548, 360, 564)), ("&Verifica", (345, 548, 400, 564))]) == "Verifica"


# --- a list item drawn by its program: the text read from the pixels ---

def test_an_item_read_with_ocr_drops_an_icon_read_as_symbols():
    assert f.item_text(["6)", "TeraCopy", "TeraCopy copy *{list} {target}"]) == "TeraCopy TeraCopy copy *{list} {target}"
    assert f.item_text(["Explorer", "Use Explorer to paste files"]) == "Explorer Use Explorer to paste files"


def test_a_short_item_alone_stays():
    assert f.item_text(["12"]) == "12"
    assert f.item_text(["", "  "]) == ""
    assert len(f.item_text(["parola " * 100])) <= f.OCR_ITEM_MAX


# --- the question of a Windows dialog (focus.dialog_question) ------------------------------------------------------

def _text(name, top, left=20):
    return {"tipo": 50020, "nome": name, "rect": (left, top, 200, 16)}


SAVE_CHANGES = [_text("Vuoi salvare le modifiche a Senza titolo?", 40), _text("Notepad", 5),
                {"tipo": 50000, "nome": "Salva", "rect": (20, 120, 80, 24)},
                {"tipo": 50000, "nome": "Non salvare", "rect": (110, 120, 80, 24)}]


def test_a_message_box_says_its_message_and_not_its_buttons():
    assert f.dialog_question(SAVE_CHANGES, 120) == ["Notepad", "Vuoi salvare le modifiche a Senza titolo?"]


def test_only_the_texts_above_the_focus_unless_the_focus_is_on_the_dialog():
    below = SAVE_CHANGES + [_text("Non chiedere più", 160)]
    assert "Non chiedere più" not in f.dialog_question(below, 120)
    assert "Non chiedere più" in f.dialog_question(below, None)


def test_the_labels_of_the_fields_are_not_said():
    texts = [_text("Trova:", 10), _text("Nome file", 40),
             {"tipo": 50004, "nome": "Nome file", "rect": (90, 40, 200, 20)}, _text("Cerca nel testo", 70)]
    assert f.dialog_question(texts, 200) == ["Cerca nel testo"]


CARET_BROWSING = [{"tipo": 50026, "nome": "", "rect": (10, 30, 600, 80)},
                  {"tipo": 50026, "nome": "Premendo il tasto F7 è possibile attivare la Navigazione nel testo. Attivare?",
                   "rect": (60, 40, 530, 50)},
                  {"tipo": 50002, "nome": "Non chiedere nuovamente.", "rect": (60, 100, 200, 16)},
                  {"tipo": 50000, "nome": "Sì", "rect": (440, 130, 75, 24)}, {"tipo": 50026, "nome": "Sì",
                                                                             "rect": (440, 130, 75, 24)},
                  {"tipo": 50000, "nome": "No", "rect": (525, 130, 75, 24)}, {"tipo": 50026, "nome": "No",
                                                                             "rect": (525, 130, 75, 24)}]


def test_a_gecko_dialog_says_the_question_written_in_a_group():
    question = CARET_BROWSING[1]["nome"]
    assert f.dialog_question(CARET_BROWSING, 130, groups=True) == [question]
    assert f.dialog_question(CARET_BROWSING, None, groups=True) == [question]  # not the names of its buttons
    assert f.dialog_question(CARET_BROWSING, 130) == []  # elsewhere a group is a pane, not a text


def test_at_most_four_texts_each_once_and_without_empty_ones():
    many = [_text(f"Riga {i}", 10 * i) for i in range(1, 8)] + [_text("Riga 1", 90), _text("  ", 95)]
    assert f.dialog_question(many, None) == ["Riga 1", "Riga 2", "Riga 3", "Riga 4"]
