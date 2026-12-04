# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del dizionario di pronuncia: l'elenco integrato di parole inglesi e quello dell'utente, che vince."""

import json
import re
import time

from grillo import dizionario as d
from grillo import impostazioni

INT = [{"scritto": "download", "detto": "daunlod", "maiuscole": False},
       {"scritto": "update", "detto": "apdeit", "maiuscole": False},
       {"scritto": "browser", "detto": "brauser", "maiuscole": False}]


def test_integrate_riscrivono():
    assert d.Pronuncia([], INT)("Il download è finito") == "Il daunlod è finito"


def test_utente_vince():
    utente = [{"scritto": "Download", "detto": "scarico", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("download e update") == "scarico e apdeit"


def test_utente_annulla_con_detto_uguale():
    utente = [{"scritto": "update", "detto": "update", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("un update") == "un update"


def test_non_guarda_le_maiuscole():
    assert d.Pronuncia([], INT)("DOWNLOAD Download") == "daunlod daunlod"


def test_solo_parole_intere():
    assert d.Pronuncia([], INT)("downloads updated") == "downloads updated"


def test_apostrofo_e_punteggiatura():
    assert d.Pronuncia([], INT)("l'update. (browser)") == "l'apdeit. (brauser)"


def test_voci_date_senza_integrate_non_leggono_il_file():
    # chi passa solo le voci (come tools/prova_unica.py) non riceve l'elenco integrato
    assert d.Pronuncia([])("download") == "download"


def test_file_integrato_rotto(tmp_path):
    f = tmp_path / "rotto.json"
    f.write_text("{non json", encoding="utf-8")
    assert d.leggi_integrate(f) == []
    assert d.leggi_integrate(tmp_path / "manca.json") == []


def test_interruttore_spegne(tmp_path, monkeypatch):
    f = tmp_path / "integrato.json"
    f.write_text('[{"scritto": "download", "detto": "daunlod"}]', encoding="utf-8")
    monkeypatch.setattr(d, "INTEGRATO", f)
    monkeypatch.setattr(d, "file", lambda: tmp_path / "dizionario.json")
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: True)
    assert d.Pronuncia()("download") == "daunlod"
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: False)
    assert d.Pronuncia()("download") == "download"


def test_impostazione_dichiarata():
    # dallo schema, non dal file dell'utente: la prova non dipende dal PC su cui gira
    assert impostazioni._schema()["lettore.parole_inglesi"].predefinito is True


# --- l'elenco integrato vero ---------------------------------------------------------------------

# Parole che esistono anche in italiano: non devono mai entrare nell'elenco.
ITALIANE = {"come", "sale", "fine", "more", "pace", "dove", "cane", "mare", "male", "case", "due", "sole",
            "note", "base", "pure", "rate", "ago", "pane", "dare", "fare", "care", "cave", "rose", "lame",
            "nove", "date", "mine", "pile", "code", "tale", "tende", "estate", "camera", "piano", "data",
            "video", "radio", "menu", "audio", "in", "a", "i", "o", "e", "no", "me", "re", "su",
            "mobile", "remote", "mute", "core", "paste", "mode", "quote", "state", "macro", "volume",
            "gemini", "beta", "drone", "invite", "serie", "are", "idea", "per", "pin", "bar",
            # si dicono all'italiana o alla francese: «site in via Roma», «il water», «uno stage», «Rossi junior»
            "site", "water", "stage", "junior"}


def test_elenco_abbastanza_ricco():
    assert len(d.leggi_integrate()) >= 500


def test_voci_ben_formate():
    grezze = json.loads(d.INTEGRATO.read_text(encoding="utf-8"))
    scritti = [v["scritto"].casefold() for v in grezze]
    assert len(scritti) == len(set(scritti)), "doppioni"
    for v in grezze:
        assert set(v) <= {"scritto", "detto", "maiuscole"}
        assert len(v["scritto"]) >= 2 and v["scritto"] == v["scritto"].strip().lower()
        assert v["detto"].strip() and v["detto"] != v["scritto"]
        assert re.fullmatch(r"[a-zàèéìòù' -]+", v["detto"]), v


def test_nessuna_parola_italiana():
    assert not {v["scritto"].casefold() for v in d.leggi_integrate()} & ITALIANE


def test_non_si_fa_sentire():
    p = d.Pronuncia([], d.leggi_integrate())
    frase = "Apri il browser, scarica il file dal link e fai il download dell'update. " * 3
    inizio = time.perf_counter()
    for _ in range(100):
        p(frase)
    assert (time.perf_counter() - inizio) / 100 < 0.002  # 2 ms su una frase di 200 caratteri


def test_riscrivere_due_volte_non_cambia_niente():
    # con «la voce del lettore» la risposta dell'assistente passa dal dizionario due volte
    p = d.Pronuncia([], d.leggi_integrate())
    cambiate = {v["scritto"]: p(p(v["scritto"])) for v in d.leggi_integrate() if p(p(v["scritto"])) != v["detto"]}
    assert not cambiate


def test_riscrivere_prima_o_dopo_la_divisione_in_frasi_e_lo_stesso():
    # la voce dell'assistente prepara le frasi in anticipo: devono essere le stesse che poi dirà
    p = d.Pronuncia([], d.leggi_integrate())
    testo = "Apri il browser e scarica il file. Poi fai l'update: serve il Wi-Fi! Chiudi Word, e basta."
    dividi = lambda t: [x for x in re.split(r"(?<=[.!?;:])\s+", t) if x.strip()]  # noqa: E731  come tts._sentences
    assert dividi(p(testo)) == [p(x) for x in dividi(testo)]


def test_nei_testi_scritti_le_integrate_tacciono():
    # in un campo o in un documento si deve sentire quello che c'è scritto
    p = d.Pronuncia([], INT)
    assert p("Il download è finito", integrate=False) == "Il download è finito"
    assert p("Il download è finito") == "Il daunlod è finito"


def test_nei_testi_scritti_il_dizionario_dell_utente_vale():
    utente = [{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True},
              {"scritto": "browser", "detto": "navigatore", "maiuscole": False}]
    p = d.Pronuncia(utente, INT)
    assert p("ACME: download dal browser", integrate=False) == "a ci emme e: download dal navigatore"
    assert p("ACME: download dal browser") == "a ci emme e: daunlod dal navigatore"


def test_nei_testi_scritti_senza_dizionario_utente_non_cambia_niente():
    assert d.Pronuncia([], INT)("Update e browser", integrate=False) == "Update e browser"
