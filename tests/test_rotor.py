# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the rotor logic: which modes apply in which context and how it turns."""

from grillo.i18n import _
from grillo.rotor import MODES, Rotor


def test_on_the_web_you_start_from_the_headings_and_go_round_in_a_ring():
    r = Rotor()
    r.context("web")
    assert r.chosen().key == "titoli"
    assert r.run(-1).key == "eco_parole"
    assert r.run(+1).key == "titoli"


def test_elsewhere_only_settings():
    r = Rotor()
    r.context("altro")
    assert [m.key for m in r.valid()] == ["velocita", "volume", "eco_caratteri", "eco_parole"]


def test_the_mode_is_remembered_per_context():
    r = Rotor()
    r.context("web")
    r.run(+1)  # links
    r.context("testo")
    assert r.chosen().key == "caratteri"
    r.context("web")
    assert r.chosen().key == "collegamenti"


def test_chosen_setting_stays_when_changing_context():
    r = Rotor()
    r.context("web")
    while r.chosen().key != "volume":
        r.run(+1)
    r.context("testo")
    assert r.chosen().key == "volume"


def test_invalid_mode_in_the_new_context_goes_to_the_first_valid_and_the_old_one_is_remembered():
    r = Rotor()
    r.context("web")
    assert r.chosen().key == "titoli"
    r.context("altro")
    assert r.chosen().key == "velocita"
    r.context("web")
    assert r.chosen().key == "titoli"


def test_order_and_names_of_the_modes(language):
    assert [m.key for m in MODES] == [
        "titoli", "collegamenti", "campi", "pulsanti", "riferimenti",
        "caratteri", "parole", "righe",
        "velocita", "volume", "eco_caratteri", "eco_parole",
    ]
    assert [m.name for m in MODES][4] == _("Landmarks")
    assert [m.name for m in MODES][-1] == _("Word echo")
    if language == "it":  # anchor: the Italian names of always
        assert [m.name for m in MODES][4] == "Punti di riferimento"
        assert [m.name for m in MODES][-1] == "Eco delle parole"
        assert [m.name for m in MODES][0] == "Titoli"
    else:
        assert [m.name for m in MODES][4] == "Landmarks" and [m.name for m in MODES][0] == "Headings"


def test_context_never_set_is_other():
    r = Rotor()
    assert [m.key for m in r.valid()] == ["velocita", "volume", "eco_caratteri", "eco_parole"]
    assert r.run(+1).key == "volume"


def test_rotor_web_has_characters_and_words():
    r = Rotor()
    r.context("web")
    keys = [m.key for m in r.valid()]
    assert keys[:7] == ["titoli", "collegamenti", "campi", "pulsanti", "riferimenti", "caratteri", "parole"]
    assert "righe" not in keys


def test_a_visit_to_the_text_does_not_change_the_page_mode():
    r = Rotor()
    r.context("web")
    assert r.chosen().key == "titoli"
    r.context("testo")
    assert r.chosen().key == "caratteri"
    r.context("web")
    assert r.chosen().key == "titoli"


def test_the_text_mode_does_not_carry_into_the_page():
    r = Rotor()
    r.context("testo")
    r.run(+1)
    assert r.chosen().key == "parole"
    r.context("web")
    assert r.chosen().key == "titoli"
    r.context("testo")
    assert r.chosen().key == "parole"
