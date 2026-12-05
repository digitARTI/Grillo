# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dell'elenco delle voci di Windows: la logica pura gira ovunque, l'elenco vero solo su Windows."""

import sys

import pytest

from grillo import voci as v

ELSA = {"nome": "Microsoft Elsa - Italian (Italy)", "lingua": "410"}
ELSA_DESKTOP = {"nome": "Microsoft Elsa Desktop - Italian (Italy)", "lingua": "410"}
ZIRA = {"nome": "Microsoft Zira Desktop - English (United States)", "lingua": "409"}
ANNA = {"nome": "Anna - tedesco", "lingua": "407"}


def test_la_prima_scelta_e_la_predefinita():
    assert v.scelte([ZIRA, ELSA])[0] == ("", "Predefinita: la prima voce italiana")


def test_prima_le_italiane_poi_le_altre_in_ordine_alfabetico():
    nomi = [valore for valore, _ in v.scelte([ZIRA, ANNA, ELSA_DESKTOP, ELSA])[1:]]
    assert nomi == [ELSA["nome"], ELSA_DESKTOP["nome"], ANNA["nome"], ZIRA["nome"]]


def test_la_stessa_voce_in_due_posti_compare_una_volta():
    assert len(v.scelte([ZIRA, dict(ZIRA), ELSA])) == 3


def test_una_voce_scelta_che_non_c_e_piu_resta_in_elenco():
    s = v.scelte([ELSA], "Loquendo Paola")
    assert s[-1] == ("Loquendo Paola", "Loquendo Paola (non trovata)") and v.indice(s, "Loquendo Paola") == len(s) - 1


def test_l_indice_segue_il_valore_salvato_anche_se_e_un_pezzo_del_nome():
    s = v.scelte([ZIRA, ELSA_DESKTOP, ELSA], "zira")
    assert s[v.indice(s, "zira")][0] == ZIRA["nome"] and len(s) == 4
    assert v.indice(s, "") == 0


def test_trova_preferisce_il_nome_esatto_al_pezzo():
    nomi = [ELSA_DESKTOP["nome"], ELSA["nome"]]
    assert v.trova(nomi, "Microsoft Elsa - Italian (Italy)") == 1
    assert v.trova(nomi, "elsa") == 0 and v.trova(nomi, "") is None and v.trova(nomi, "paola") is None


# --- i motori: OneCore, SAPI5 di Microsoft, SAPI5 personalizzate -----------------------------------

ELSA_ONECORE = {**ELSA, "famiglia": "onecore"}
ELSA_SAPI = {**ELSA_DESKTOP, "famiglia": "sapi5"}
LOQUENDO = {"nome": "Loquendo Paola", "lingua": "410", "famiglia": "sapi5_altre"}


def test_la_famiglia_viene_dal_registro_e_dal_produttore():
    assert v.famiglia(0, "Microsoft") == "onecore"
    assert v.famiglia(1, "Microsoft") == "sapi5" and v.famiglia(2, " microsoft ") == "sapi5"
    assert v.famiglia(1, "Nuance") == "sapi5_altre" and v.famiglia(2, "") == "sapi5_altre"


def test_ogni_motore_elenca_solo_le_sue_voci():
    tutte = [ELSA_ONECORE, ELSA_SAPI, LOQUENDO]
    assert [n for n, _ in v.scelte(tutte, famiglia="onecore")[1:]] == [ELSA["nome"]]
    assert [n for n, _ in v.scelte(tutte, famiglia="sapi5")[1:]] == [ELSA_DESKTOP["nome"]]
    assert [n for n, _ in v.scelte(tutte, famiglia="sapi5_altre")[1:]] == ["Loquendo Paola"]
    assert len(v.scelte(tutte)) == 4  # senza famiglia: tutte, come prima


class FinteImpostazioni:
    def __init__(self, **utente):
        self.utente = dict(utente)

    def utente_grezzo(self, k):
        return self.utente.get(k)

    def chiavi_utente(self):
        return list(self.utente)

    def imposta(self, k, valore):
        self.utente[k] = valore

    def dimentica(self, k):
        self.utente.pop(k, None)


def test_la_voce_di_prima_va_nel_suo_motore():
    imp = FinteImpostazioni(**{"lettore.motore": "windows", "lettore.voce_windows": "Loquendo"})
    assert v.migra(imp, [ELSA_ONECORE, LOQUENDO]) == ["lettore.voce_sapi5_altre", "lettore.motore"]
    assert imp.utente == {"lettore.motore": "sapi5_altre", "lettore.voce_sapi5_altre": "Loquendo"}


def test_con_piper_la_voce_di_prima_resta_come_riserva_e_il_motore_non_cambia():
    imp = FinteImpostazioni(**{"lettore.motore": "piper", "lettore.voce_windows": "Elsa Desktop"})
    v.migra(imp, [ELSA_ONECORE, ELSA_SAPI])
    assert imp.utente == {"lettore.motore": "piper", "lettore.voce_sapi5": "Elsa Desktop"}


def test_una_voce_di_prima_che_non_c_e_piu_va_in_onecore():
    imp = FinteImpostazioni(**{"lettore.voce_windows": "Sparita"})
    assert v.migra(imp, [ELSA_ONECORE]) == ["lettore.voce_onecore"] and imp.utente == {"lettore.voce_onecore": "Sparita"}


def test_senza_voce_di_prima_la_migrazione_non_fa_niente():
    imp = FinteImpostazioni(**{"lettore.motore": "windows"})
    assert v.migra(imp, [ELSA_ONECORE]) == [] and imp.utente == {"lettore.motore": "windows"}  # ci pensa l'alias


def test_le_impostazioni_capiscono_i_motori_di_prima():
    from grillo import impostazioni as I

    motore, assistente = I.SCHEMA["lettore.motore"], I.SCHEMA["assistente.motore_voce"]
    assert motore.converti("windows")[0] == "onecore" and motore.converti("SAPI")[0] == "sapi5"
    assert motore.scelte == ("piper", "onecore", "sapi5", "sapi5_altre")
    assert assistente.converti("windows")[0] == "lettore" and "windows" not in assistente.scelte
    assert set(v.FAMIGLIE.values()) <= set(I.SCHEMA) and v.VECCHIA not in I.SCHEMA


@pytest.mark.skipif(sys.platform != "win32", reason="la finestra si importa solo su Windows")
def test_ogni_campo_che_dipende_da_un_motore_punta_a_una_scelta_che_esiste():
    pytest.importorskip("PySide6")  # la finestra è Qt: nelle prove di GitHub PySide6 non c'è
    from grillo import impostazioni as I
    from grillo.interfaccia.finestra_impostazioni import DIPENDE

    for chiave, (motore, valgono) in DIPENDE.items():
        assert chiave in I.SCHEMA and valgono <= set(I.SCHEMA[motore].scelte), chiave


@pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
def test_su_windows_c_e_almeno_una_voce_con_nome_e_lingua():
    elenco = v.elenco()
    assert elenco and all(e["nome"] and isinstance(e["lingua"], str) for e in elenco)
    assert len({e["nome"] for e in elenco}) == len(elenco)


# --- le voci Piper del pacchetto ---------------------------------------------------------------

def test_le_voci_piper_si_leggono_con_il_loro_nome():
    righe = v.scelte_piper(["it_IT-serena-medium", "it_IT-paola-medium"], "it_IT-paola-medium")
    assert righe == [("it_IT-paola-medium", "Paola"), ("it_IT-serena-medium", "Serena"),
                     ("it_IT-ugo-medium", "Ugo (da scaricare)")]
    assert v.indice_piper(righe, "it_IT-serena-medium") == 1


def test_una_voce_piper_messa_a_mano_resta_con_il_nome_del_file():
    righe = v.scelte_piper(["en_US-amy-low", "it_IT-ugo-medium"], "")
    assert righe[2:] == [("it_IT-ugo-medium", "Ugo"), ("en_US-amy-low", "en_US-amy-low")]


def test_per_il_lettore_la_prima_scelta_e_la_voce_dell_assistente():
    righe = v.scelte_piper(["it_IT-paola-medium"], "", vuota="Come la voce Piper dell'assistente")
    assert righe[0] == ("", "Come la voce Piper dell'assistente") and v.indice_piper(righe, "") == 0


def test_le_voci_del_catalogo_che_mancano_si_possono_scaricare():
    righe = v.scelte_piper(["it_IT-paola-medium"], "it_IT-ugo-medium")
    assert righe == [("it_IT-paola-medium", "Paola"), ("it_IT-serena-medium", "Serena (da scaricare)"),
                     ("it_IT-ugo-medium", "Ugo (da scaricare)")] and v.indice_piper(righe, "it_IT-ugo-medium") == 2


def test_una_voce_messa_a_mano_che_manca_resta_in_elenco():
    righe = v.scelte_piper(["it_IT-paola-medium"], "en_US-amy-low")
    assert righe[-1] == ("en_US-amy-low", "en_US-amy-low (non installata)")


def test_ogni_voce_del_pacchetto_ha_revisione_e_hash_fissati():
    import pathlib
    import re
    import sys

    radice = pathlib.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(radice / "tools"))
    import scarica_modelli
    from grillo import url_modelli

    lista = (radice / "modelli.sha256").read_text(encoding="utf-8")
    nomi = [voce["nome"] for voce in url_modelli.VOCI_PIPER]
    assert len(nomi) == len(set(nomi)) == 3 and nomi[0] == "it_IT-paola-medium"
    for voce in url_modelli.VOCI_PIPER:
        assert re.fullmatch(r"it_IT-[a-z]+-(x_low|medium)", voce["nome"]) and voce["etichetta"] and voce["licenza"]
        assert voce["repo"] in scarica_modelli.REVISIONI
        for ext in (".onnx", ".onnx.json"):
            assert f"  piper/{voce['nome']}{ext}\n" in lista


def test_nel_pacchetto_vanno_tutte_le_voci_del_catalogo_e_quelle_scelte():
    # Non solo la voce in uso: le impostazioni fanno scegliere Paola, Serena e Ugo, e devono esserci tutte.
    # Il pacchetto è uno per tutte le lingue: c'è anche la voce inglese predefinita.
    nomi = v.piper_del_pacchetto({"it_IT-paola-medium", ""})
    assert nomi == ["it_IT-paola-medium", "it_IT-serena-medium", "it_IT-ugo-medium", "en_US-ljspeech-medium"]
    assert v.piper_del_pacchetto({"en_US-amy-low"})[-1] == "en_US-amy-low" and len(v.piper_del_pacchetto({"en_US-amy-low"})) == 5


def test_il_pacchetto_usa_l_elenco_delle_voci():
    import pathlib

    codice = (pathlib.Path(__file__).resolve().parent.parent / "tools" / "crea_pacchetto.py").read_text(encoding="utf-8")
    assert "piper_del_pacchetto(" in codice
