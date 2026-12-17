# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of how elements are presented on the bar (braille_presentation.py, braille.json)."""

import json

from grillo.braille_presentation import Presentation, validate
from grillo.i18n import _, pgettext

CHECKBOX = [("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "non selezionata")]
ITEM = [("nome", "Documenti"), ("stato", "non selezionato"), ("posizione", "3 di 7")]
LINK = [("nome", "Home"), ("ruolo", "collegamento")]


def test_basic_name_role_and_state_abbreviated_and_short_position():
    p = Presentation()
    assert p.text(CHECKBOX) == "Ricordami csl ⣏⠀⣹"
    assert p.text(ITEM) == "Documenti nsel 3/7"
    assert p.text([("nome", "Volume"), ("ruolo", "dispositivo"), ("stato", "40")]) == "Volume dispositivo 40"


def test_the_user_chooses_the_order_and_removes_the_parts():
    p = Presentation({"ordine": ["ruolo", "nome"]})
    assert p.text(CHECKBOX) == "csl Ricordami"
    assert p.text(ITEM) == "Documenti"


def test_an_empty_role_or_state_is_not_shown_and_the_others_stay_the_base_ones():
    p = Presentation({"ruoli": {"collegamento": ""}, "stati": {"non selezionata": "no"}})
    assert p.text(LINK) == "Home"
    assert p.text(CHECKBOX) == "Ricordami csl no"
    assert p.text([("nome", "Invia"), ("ruolo", "pulsante")]) == "Invia pls"


def test_an_order_by_role_also_for_elements_whose_role_is_not_said():
    p = Presentation({"per_ruolo": {"collegamento": {"ordine": ["ruolo", "nome"]},
                                     "voce di elenco": {"ordine": ["nome", "posizione"]}}})
    assert p.text(LINK) == "lnk Home"
    assert p.text(ITEM, kind="voce di elenco") == "Documenti 3/7"
    assert p.text(ITEM) == "Documenti nsel 3/7"


def test_the_rules_of_a_program_apply_only_there():
    p = Presentation({"app": {"excel": {"ordine": ["nome"]}}})
    assert p.need_app()
    assert p.text(CHECKBOX, app="EXCEL") == "Ricordami"
    assert p.text(CHECKBOX, app="winword") == "Ricordami csl ⣏⠀⣹"
    assert not Presentation().need_app()


def test_a_badly_written_file_counts_for_what_is_understood_and_says_the_rest():
    rules, warnings = validate({"ordine": ["nome", "colore"], "ruoli": {"pulsante": 3, "menu": "m"},
                             "boh": 1, "app": {"Excel.EXE": {"ordine": "nome"}}})
    assert rules["order"] == ["name"]
    assert rules["roles"] == {"menu": "m"}
    assert rules["app"] == {"excel": {}}
    assert any("colore" in a for a in warnings) and any("boh" in a for a in warnings)
    assert any("app.Excel.EXE" in a for a in warnings)


def test_english_and_italian_names_give_the_same_rules():
    """braille.json written by hand for 0.1.x keeps working (decision 4): Italian sections, parts, roles and
    states mean the English ones."""
    italian = {"ordine": ["ruolo", "nome", "stato"], "ruoli": {"pulsante": "pl", "elemento": "el"},
               "stati": {"non selezionata": "no", "spuntato": "v"},
               "per_ruolo": {"collegamento": {"ordine": ["ruolo", "nome"]}},
               "app": {"excel": {"ordine": ["nome"], "stati": {"selezionata": "si"}}}}
    english = {"order": ["role", "name", "state"], "roles": {"button": "pl", "element": "el"},
               "states": {"not checked": "no", "ticked": "v"},
               "per_role": {"link": {"order": ["role", "name"]}},
               "app": {"excel": {"order": ["name"], "states": {"checked": "si"}}}}
    assert validate(italian) == validate(english) and not validate(italian)[1]
    p, q = Presentation(italian), Presentation(english)
    for parts in (CHECKBOX, ITEM, LINK, [("nome", "Invia"), ("ruolo", "pulsante")]):
        assert p.text(parts) == q.text(parts) and p.text(parts, app="excel") == q.text(parts, app="excel")
    assert p.text(CHECKBOX) == "csl Ricordami no" and p.text(LINK) == "lnk Home"
    # Both names in one file: the English one wins.
    assert validate({"ordine": ["nome"], "order": ["role"], "ruoli": {"pulsante": "a"},
                     "roles": {"button": "b"}})[0] == {"order": ["role"], "roles": {"button": "b"}}


def test_it_reads_from_the_file_and_a_broken_file_leaves_the_base_presentation(tmp_path):
    f = tmp_path / "braille.json"
    f.write_text(json.dumps({"ordine": ["nome"]}), encoding="utf-8")
    assert Presentation.from_file(f).text(CHECKBOX) == "Ricordami"
    f.write_text("{ non è json", encoding="utf-8")
    assert Presentation.from_file(f).text(CHECKBOX) == "Ricordami csl ⣏⠀⣹"
    assert Presentation.from_file(tmp_path / "manca.json").text(LINK) == "Home lnk"
    assert Presentation.from_file(None).text(LINK) == "Home lnk"


def test_the_new_window_title_goes_at_the_end():
    p = Presentation()
    assert p.text([("nome", "Invia"), ("ruolo", "pulsante"), ("contesto", "Posta - Outlook")]) == \
        "Invia pls Posta - Outlook"
    assert p.text([("intestazione", "Prezzo"), ("nome", "12,50")]) == "Prezzo 12,50"


def test_the_same_element_is_abbreviated_in_the_grillo_language(language):
    # The parts are what the Reader says in the chosen language; the internal id is the same.
    checkbox = [("nome", "Ricordami"), ("ruolo", _("check box")), ("stato", _("not checked"))]
    wait = {"it": "Ricordami csl ⣏⠀⣹", "en": "Ricordami chk ( )"}[language]
    assert Presentation().text(checkbox) == wait
    if language == "it":  # anchor: the Italian spoken forms of always are the ids
        assert (_("check box"), _("not checked")) == ("casella di controllo", "non selezionata")
    else:
        assert Presentation().text([("nome", "Send"), ("ruolo", _("button"))]) == "Send btn"
        assert Presentation().text([("nome", "Home"), ("ruolo", _("link")), ("stato", _("expanded"))]) == "Home lnk +"
        assert Presentation().text([("nome", "Docs"), ("stato", _("not selected")),
                                      ("posizione", _("{position} of {total}").format(position=3, total=7))]) \
            == "Docs nsel 3/7"
        assert Presentation().text([("nome", "Volume"), ("ruolo", _("slider")), ("stato", "40")]) == "Volume sld 40"
        assert Presentation().text([("nome", "x"), ("ruolo", _("radio button")), ("stato", _("checked"))]) \
            == "x rbtn (x)"


def test_the_position_is_abbreviated_in_every_language(language):
    position = _("{position} of {total}").format(position=3, total=7)
    assert Presentation().text([("nome", "Docs"), ("posizione", position)]) == "Docs 3/7"


def test_every_role_and_state_has_its_abbreviation_in_every_language_and_in_italian_the_id_is_the_spoken(language):
    from grillo import braille_presentation as bp

    assert set(bp.ABBREVIATED_ROLES[language]) == set(bp._spoken_roles())
    assert set(bp.ABBREVIATED_STATES[language]) == set(bp._spoken_states())
    if language == "it":
        # In Italian the spoken form is the id of 0.1.x, which braille.json still accepts: it leads to the same id.
        assert all(bp.ROLE_ALIASES.get(t, t) == i for i, t in bp._spoken_roles().items())
        assert all(bp.STATE_ALIASES.get(t, t) == i for i, t in bp._spoken_states().items())
    else:
        # In English the spoken form is the id, or leads to it (a spin button was a "spin box" in braille.json).
        assert all(bp.ROLE_ALIASES.get(t, t) == i for i, t in bp._spoken_roles().items())
        spoken_texts = list(bp._spoken_roles().values())
        assert len(spoken_texts) == len(set(spoken_texts))


def test_the_user_rules_apply_by_id_or_by_text_spoken_in_the_grillo_language(language):
    by_id = Presentation({"ruoli": {"pulsante": "b"}, "stati": {"non selezionata": "no"}})
    by_said = Presentation({"ruoli": {_("button"): "bt"}, "per_ruolo": {_("link"): {"ordine": ["ruolo", "nome"]}}})
    box = [("nome", "A"), ("ruolo", _("check box")), ("stato", _("not checked"))]
    assert by_id.text([("nome", "Send"), ("ruolo", _("button"))]) == "Send b"
    assert by_id.text(box) == ("A csl no" if language == "it" else "A chk no")
    assert by_said.text([("nome", "Send"), ("ruolo", _("button"))]) == "Send bt"
    assert by_said.text([("nome", "Home"), ("ruolo", _("link"))]) == "lnk Home"


def test_a_rule_by_id_counts_even_if_two_ids_are_said_the_same(language):
    """In English "checked" is both a checkbox's and a ticked menu item's: the id rule holds."""
    p = Presentation({"stati": {"spuntato": "X"}})
    ticked = pgettext("item with a check box", "checked")
    assert p.text([("nome", "Docs"), ("stato", ticked)]) == "Docs X"
    assert Presentation().text([("nome", "Docs"), ("stato", ticked)]) == ("Docs ⣏⣿⣹" if language == "it" else "Docs (x)")
