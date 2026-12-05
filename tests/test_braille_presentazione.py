# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della presentazione degli elementi sulla barra (braille_presentazione.py, braille.json)."""

import json

from grillo.braille_presentazione import Presentazione, valida

CASELLA = [("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "non selezionata")]
VOCE = [("nome", "Documenti"), ("stato", "non selezionato"), ("posizione", "3 di 7")]
LINK = [("nome", "Home"), ("ruolo", "collegamento")]


def test_di_base_nome_ruolo_e_stato_abbreviati_e_la_posizione_corta():
    p = Presentazione()
    assert p.testo(CASELLA) == "Ricordami csl ⣏⠀⣹"
    assert p.testo(VOCE) == "Documenti nsel 3/7"
    assert p.testo([("nome", "Volume"), ("ruolo", "dispositivo"), ("stato", "40")]) == "Volume dispositivo 40"


def test_l_utente_sceglie_l_ordine_e_toglie_i_pezzi():
    p = Presentazione({"ordine": ["ruolo", "nome"]})
    assert p.testo(CASELLA) == "csl Ricordami"
    assert p.testo(VOCE) == "Documenti"


def test_un_ruolo_o_uno_stato_vuoto_non_si_mostra_e_gli_altri_restano_quelli_di_base():
    p = Presentazione({"ruoli": {"collegamento": ""}, "stati": {"non selezionata": "no"}})
    assert p.testo(LINK) == "Home"
    assert p.testo(CASELLA) == "Ricordami csl no"
    assert p.testo([("nome", "Invia"), ("ruolo", "pulsante")]) == "Invia pls"


def test_un_ordine_per_ruolo_anche_per_gli_elementi_di_cui_non_si_dice_il_ruolo():
    p = Presentazione({"per_ruolo": {"collegamento": {"ordine": ["ruolo", "nome"]},
                                     "voce di elenco": {"ordine": ["nome", "posizione"]}}})
    assert p.testo(LINK) == "lnk Home"
    assert p.testo(VOCE, tipo="voce di elenco") == "Documenti 3/7"
    assert p.testo(VOCE) == "Documenti nsel 3/7"


def test_le_regole_di_un_programma_valgono_solo_li():
    p = Presentazione({"app": {"excel": {"ordine": ["nome"]}}})
    assert p.servono_app()
    assert p.testo(CASELLA, app="EXCEL") == "Ricordami"
    assert p.testo(CASELLA, app="winword") == "Ricordami csl ⣏⠀⣹"
    assert not Presentazione().servono_app()


def test_un_file_scritto_male_vale_per_quello_che_si_capisce_e_dice_il_resto():
    regole, avvisi = valida({"ordine": ["nome", "colore"], "ruoli": {"pulsante": 3, "menu": "m"},
                             "boh": 1, "app": {"Excel.EXE": {"ordine": "nome"}}})
    assert regole["ordine"] == ["nome"]
    assert regole["ruoli"] == {"menu": "m"}
    assert regole["app"] == {"excel": {}}
    assert any("colore" in a for a in avvisi) and any("boh" in a for a in avvisi)
    assert any("app.Excel.EXE" in a for a in avvisi)


def test_si_legge_dal_file_e_un_file_rotto_lascia_la_presentazione_di_base(tmp_path):
    f = tmp_path / "braille.json"
    f.write_text(json.dumps({"ordine": ["nome"]}), encoding="utf-8")
    assert Presentazione.da_file(f).testo(CASELLA) == "Ricordami"
    f.write_text("{ non è json", encoding="utf-8")
    assert Presentazione.da_file(f).testo(CASELLA) == "Ricordami csl ⣏⠀⣹"
    assert Presentazione.da_file(tmp_path / "manca.json").testo(LINK) == "Home lnk"
    assert Presentazione.da_file(None).testo(LINK) == "Home lnk"


def test_il_titolo_della_finestra_nuova_va_in_fondo():
    p = Presentazione()
    assert p.testo([("nome", "Invia"), ("ruolo", "pulsante"), ("contesto", "Posta - Outlook")]) == \
        "Invia pls Posta - Outlook"
    assert p.testo([("intestazione", "Prezzo"), ("nome", "12,50")]) == "Prezzo 12,50"
