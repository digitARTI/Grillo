# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica del rotore: quali modi valgono in quale contesto e come si gira."""

from grillo.i18n import _
from grillo.rotore import MODI, Rotore


def test_nel_web_si_parte_dai_titoli_e_si_gira_ad_anello():
    r = Rotore()
    r.contesto("web")
    assert r.scelto().chiave == "titoli"
    assert r.gira(-1).chiave == "eco_parole"
    assert r.gira(+1).chiave == "titoli"


def test_altrove_solo_impostazioni():
    r = Rotore()
    r.contesto("altro")
    assert [m.chiave for m in r.validi()] == ["velocita", "volume", "eco_caratteri", "eco_parole"]


def test_il_modo_si_ricorda_per_contesto():
    r = Rotore()
    r.contesto("web")
    r.gira(+1)  # collegamenti
    r.contesto("testo")
    assert r.scelto().chiave == "caratteri"
    r.contesto("web")
    assert r.scelto().chiave == "collegamenti"


def test_impostazione_scelta_resta_cambiando_contesto():
    r = Rotore()
    r.contesto("web")
    while r.scelto().chiave != "volume":
        r.gira(+1)
    r.contesto("testo")
    assert r.scelto().chiave == "volume"


def test_modo_non_valido_nel_nuovo_contesto_passa_al_primo_valido_e_si_ricorda_il_vecchio():
    r = Rotore()
    r.contesto("web")
    assert r.scelto().chiave == "titoli"
    r.contesto("altro")
    assert r.scelto().chiave == "velocita"
    r.contesto("web")
    assert r.scelto().chiave == "titoli"


def test_ordine_e_nomi_dei_modi(language):
    assert [m.chiave for m in MODI] == [
        "titoli", "collegamenti", "campi", "pulsanti", "riferimenti",
        "caratteri", "parole", "righe",
        "velocita", "volume", "eco_caratteri", "eco_parole",
    ]
    assert [m.nome for m in MODI][4] == _("Landmarks")
    assert [m.nome for m in MODI][-1] == _("Word echo")
    if language == "it":  # ancora: i nomi italiani di sempre
        assert [m.nome for m in MODI][4] == "Punti di riferimento"
        assert [m.nome for m in MODI][-1] == "Eco delle parole"
        assert [m.nome for m in MODI][0] == "Titoli"
    else:
        assert [m.nome for m in MODI][4] == "Landmarks" and [m.nome for m in MODI][0] == "Headings"


def test_contesto_mai_impostato_vale_altro():
    r = Rotore()
    assert [m.chiave for m in r.validi()] == ["velocita", "volume", "eco_caratteri", "eco_parole"]
    assert r.gira(+1).chiave == "volume"
