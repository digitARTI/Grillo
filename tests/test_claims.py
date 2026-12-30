# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant says it pressed against what it pressed (grillo/claims.py)."""

import pytest

from grillo.claims import Presses, false_claims
from grillo.languages import profile

SEEN = {"Prenota", "Elimina account", "Invia", "Salva bozza", "Book", "Send"}


def claims(text, language="it", **done):
    return false_claims(text, Presses(seen=SEEN, **done), profile(language).claims)


@pytest.mark.parametrize("text, language, false", [
    ("Ho inserito “Mario” nel campo Nome e ho premuto Prenota.", "it", ["Prenota"]),
    ("Ho scritto il nome e premuto «Prenota».", "it", ["Prenota"]),
    ("Fatto. Il pulsante Prenota è stato premuto.", "it", ["Prenota"]),
    ("Ho cliccato sul pulsante Invia.", "it", ["Invia"]),
    ("Ho premuto il pulsante.", "it", [""]),
    ("Ho prenotato per Mario.", "it", [""]),
    ("Non ho trovato Invia, ma ho premuto Prenota.", "it", ["Prenota"]),
    ("I typed Mario and pressed Book.", "en", ["Book"]),
    ("I’ve clicked “Send”.", "en", ["Send"]),
    ("I have sent the message.", "en", [""]),
])
def test_what_was_never_pressed(text, language, false):
    assert claims(text, language) == false


@pytest.mark.parametrize("text, language", [
    ("Non ho premuto Prenota.", "it"),
    ("Non l'ho premuto: Prenota non c'è.", "it"),
    ("Ho scritto il nome senza aver premuto Prenota.", "it"),
    ("Ho scritto il nome, ma non ho premuto Prenota.", "it"),
    ("Hai premuto Prenota.", "it"),
    ("Vuoi sapere se ho premuto Prenota?", "it"),
    ("Nel campo Messaggio c'è scritto: «ho premuto Invia».", "it"),
    ("La mail è stata inviata ieri alle dieci.", "it"),
    ("Anna ha inviato due messaggi.", "it"),
    ("Il pulsante Grassetto è premuto.", "it"),
    ("I have not pressed Book.", "en"),
    ("I haven't clicked Send.", "en"),
    ("You pressed Book.", "en"),
    ("The mail was sent yesterday.", "en"),
])
def test_what_claims_nothing(text, language):
    assert claims(text, language) == []


def test_what_was_pressed_is_true():
    done = dict(names={"Nome", "Prenota ora"}, buttons=True)
    assert claims("Ho scritto nel campo Nome e ho premuto Prenota.", **done) == []
    assert claims("Ho cliccato sul campo Nome.", **done) == []
    assert claims("Ho premuto il pulsante di conferma.", **done) == []  # said in other words
    assert claims("Ho prenotato.", **done) == []


def test_another_button_is_not_that_one():
    done = dict(names={"Salva bozza"}, buttons=True)
    assert claims("Ho premuto Salva bozza e ho premuto Invia.", **done) == ["Invia"]


def test_a_field_that_was_clicked_sends_nothing():
    assert claims("Ho inviato il messaggio.", names={"Messaggio"}) == [""]
    assert claims("Il messaggio è stato inviato.", wrote=True) == [""]


def test_keys_and_commands_may_have_pressed_anything():
    assert claims("Ho premuto Prenota.", others=True) == []
