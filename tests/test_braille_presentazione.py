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


def _in_lingua(lingua, parti, **kw):
    from grillo import i18n

    i18n.set_language(lingua)
    try:
        return Presentazione().testo(parti, **kw)
    finally:
        i18n.set_language("it")


def test_lo_stesso_elemento_si_abbrevia_nella_lingua_di_grillo():
    # Le parti sono quelle che il lettore dice nella lingua scelta; l'id interno è lo stesso.
    it = [("nome", "Ricordami"), ("ruolo", "casella di controllo"), ("stato", "non selezionata")]
    en = [("nome", "Remember me"), ("ruolo", "check box"), ("stato", "not checked")]
    assert _in_lingua("it", it) == "Ricordami csl ⣏⠀⣹"
    assert _in_lingua("en", en) == "Remember me chk ( )"
    assert _in_lingua("en", [("nome", "Send"), ("ruolo", "button")]) == "Send btn"
    assert _in_lingua("en", [("nome", "Home"), ("ruolo", "link"), ("stato", "expanded")]) == "Home lnk +"
    assert _in_lingua("en", [("nome", "Docs"), ("stato", "not selected"), ("posizione", "3 of 7")]) == "Docs nsel 3/7"
    assert _in_lingua("en", [("nome", "Volume"), ("ruolo", "slider"), ("stato", "40")]) == "Volume sld 40"
    assert _in_lingua("en", [("nome", "x"), ("ruolo", "radio button"), ("stato", "checked")]) == "x rbtn (x)"


def test_ogni_ruolo_e_stato_ha_la_sua_abbreviazione_in_ogni_lingua_e_in_italiano_l_id_e_il_detto():
    from grillo import braille_presentazione as bp, i18n

    for lingua in ("it", "en"):
        assert set(bp.RUOLI_ABBREVIATI[lingua]) == set(bp._ruoli_detti())
        assert set(bp.STATI_ABBREVIATI[lingua]) == set(bp._stati_detti())
    assert all(i == t for i, t in bp._ruoli_detti().items())   # italiano: l'id è il detto di sempre
    assert all(i == t for i, t in bp._stati_detti().items())
    i18n.set_language("en")
    try:
        detti = list(bp._ruoli_detti().values())
        assert len(detti) == len(set(detti))
    finally:
        i18n.set_language("it")


def test_le_regole_dell_utente_valgono_per_id_o_per_testo_detto_in_inglese():
    from grillo import i18n

    i18n.set_language("en")
    try:
        by_id = Presentazione({"ruoli": {"pulsante": "b"}, "stati": {"non selezionata": "no"}})
        by_said = Presentazione({"ruoli": {"button": "bt"}, "per_ruolo": {"link": {"ordine": ["ruolo", "nome"]}}})
        box = [("nome", "A"), ("ruolo", "check box"), ("stato", "not checked")]
        assert by_id.testo([("nome", "Send"), ("ruolo", "button")]) == "Send b"
        assert by_id.testo(box) == "A chk no"
        assert by_said.testo([("nome", "Send"), ("ruolo", "button")]) == "Send bt"
        assert by_said.testo([("nome", "Home"), ("ruolo", "link")]) == "lnk Home"
    finally:
        i18n.set_language("it")
