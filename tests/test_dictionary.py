# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del dizionario di pronuncia: l'elenco integrato di parole inglesi e quello dell'utente, che vince."""

import json
import re
import time

from grillo import dictionary as d
from grillo import settings

INT = [{"written": "download", "spoken": "daunlod", "match_case": False},
       {"written": "update", "spoken": "apdeit", "match_case": False},
       {"written": "browser", "spoken": "brauser", "match_case": False}]


def test_built_ins_rewrite():
    assert d.Pronunciation([], INT)("Il download è finito") == "Il daunlod è finito"


def test_user_wins():
    user = [{"written": "Download", "spoken": "scarico", "match_case": False}]
    assert d.Pronunciation(user, INT)("download e update") == "scarico e apdeit"


def test_user_cancels_with_equal_spoken():
    user = [{"written": "update", "spoken": "update", "match_case": False}]
    assert d.Pronunciation(user, INT)("un update") == "un update"


def test_does_not_look_at_capitals():
    assert d.Pronunciation([], INT)("DOWNLOAD Download") == "daunlod daunlod"


def test_only_whole_words():
    assert d.Pronunciation([], INT)("downloads updated") == "downloads updated"


def test_apostrophe_and_punctuation():
    assert d.Pronunciation([], INT)("l'update. (browser)") == "l'apdeit. (brauser)"


def test_given_voices_without_built_ins_do_not_read_the_file():
    # chi passa solo le voci (come tools/prova_unica.py) non riceve l'elenco integrato
    assert d.Pronunciation([])("download") == "download"


def test_broken_built_in_file(tmp_path):
    f = tmp_path / "rotto.json"
    f.write_text("{non json", encoding="utf-8")
    assert d.read_built_in(f) == []
    assert d.read_built_in(tmp_path / "manca.json") == []


def test_switch_turns_off(tmp_path, monkeypatch):
    f = tmp_path / "integrato.json"
    f.write_text('[{"written": "download", "spoken": "daunlod"}]', encoding="utf-8")
    monkeypatch.setattr(d, "BUILT_IN", f)
    monkeypatch.setattr(d, "file", lambda: tmp_path / "dizionario.json")
    monkeypatch.setattr(settings, "read", lambda key: True)
    assert d.Pronunciation()("download") == "daunlod"
    monkeypatch.setattr(settings, "read", lambda key: False)
    assert d.Pronunciation()("download") == "download"


def test_declared_setting():
    # dallo schema, non dal file dell'utente: la prova non dipende dal PC su cui gira
    assert settings._schema()["reader.english_words"].default is True


# --- l'elenco integrato vero ---------------------------------------------------------------------

# Parole che esistono anche in italiano: non devono mai entrare nell'elenco.
ITALIAN = {"come", "sale", "fine", "more", "pace", "dove", "cane", "mare", "male", "case", "due", "sole",
            "note", "base", "pure", "rate", "ago", "pane", "dare", "fare", "care", "cave", "rose", "lame",
            "nove", "date", "mine", "pile", "code", "tale", "tende", "estate", "camera", "piano", "data",
            "video", "radio", "menu", "audio", "in", "a", "i", "o", "e", "no", "me", "re", "su",
            "mobile", "remote", "mute", "core", "paste", "mode", "quote", "state", "macro", "volume",
            "gemini", "beta", "drone", "invite", "serie", "are", "idea", "per", "pin", "bar",
            # si dicono all'italiana o alla francese: «site in via Roma», «il water», «uno stage», «Rossi junior»
            "site", "water", "stage", "junior"}


def test_rich_enough_list():
    assert len(d.read_built_in()) >= 500


def test_well_formed_voices():
    raw = json.loads(d.BUILT_IN.read_text(encoding="utf-8"))
    written = [v["written"].casefold() for v in raw]
    assert len(written) == len(set(written)), "doppioni"
    for v in raw:
        assert set(v) <= {"written", "spoken", "match_case"}
        assert len(v["written"]) >= 2 and v["written"] == v["written"].strip().lower()
        assert v["spoken"].strip() and v["spoken"] != v["written"]
        assert re.fullmatch(r"[a-zàèéìòù' -]+", v["spoken"]), v


def test_no_italian_word():
    assert not {v["written"].casefold() for v in d.read_built_in()} & ITALIAN


def test_does_not_make_itself_heard():
    p = d.Pronunciation([], d.read_built_in())
    phrase = "Apri il browser, scarica il file dal link e fai il download dell'update. " * 3
    begin = time.perf_counter()
    for _ in range(100):
        p(phrase)
    assert (time.perf_counter() - begin) / 100 < 0.002  # 2 ms su una frase di 200 caratteri


def test_rewriting_twice_changes_nothing():
    # con «la voce del lettore» la risposta dell'assistente passa dal dizionario due volte
    p = d.Pronunciation([], d.read_built_in())
    changed_ones = {v["written"]: p(p(v["written"])) for v in d.read_built_in() if p(p(v["written"])) != v["spoken"]}
    assert not changed_ones


def test_rewriting_before_or_after_the_split_into_sentences_is_the_same():
    # la voce dell'assistente prepara le frasi in anticipo: devono essere le stesse che poi dirà
    p = d.Pronunciation([], d.read_built_in())
    text = "Apri il browser e scarica il file. Poi fai l'update: serve il Wi-Fi! Chiudi Word, e basta."
    split = lambda t: [x for x in re.split(r"(?<=[.!?;:])\s+", t) if x.strip()]  # noqa: E731  come tts._sentences
    assert split(p(text)) == [p(x) for x in split(text)]


def test_in_written_texts_the_built_ins_are_silent():
    # in un campo o in un documento si deve sentire quello che c'è scritto
    p = d.Pronunciation([], INT)
    assert p("Il download è finito", integrate=False) == "Il download è finito"
    assert p("Il download è finito") == "Il daunlod è finito"


def test_in_written_texts_the_user_dictionary_counts():
    user = [{"written": "ACME", "spoken": "a ci emme e", "match_case": True},
              {"written": "browser", "spoken": "navigatore", "match_case": False}]
    p = d.Pronunciation(user, INT)
    assert p("ACME: download dal browser", integrate=False) == "a ci emme e: download dal navigatore"
    assert p("ACME: download dal browser") == "a ci emme e: daunlod dal navigatore"


def test_in_written_texts_without_a_user_dictionary_nothing_changes():
    assert d.Pronunciation([], INT)("Update e browser", integrate=False) == "Update e browser"
