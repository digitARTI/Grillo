# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le voci Piper del catalogo che mancano sul PC: catalogo, scaricamento controllato, Grillo più U.
Niente rete: i file «scaricati» sono finti, serviti da una funzione al posto di quella vera."""

import copy
import hashlib
import io
import pathlib
import threading

import pytest

from grillo import aggiorna, updater, download_voices as S, model_urls as U

ROOT = pathlib.Path(__file__).resolve().parent.parent


def fake_voice(name="it_IT-prova-medium", onnx=b"modello" * 100, json_=b'{"x": 1}') -> tuple[dict, dict]:
    """Una voce del catalogo con i suoi file veri (piccoli): (voce, {url: contenuto})."""
    voice = {"nome": name, "etichetta": "Prova", "repo": "rhasspy/piper-voices", "onnx": f"x/{name}.onnx",
            "json": f"x/{name}.onnx.json",
            "sha256": {"onnx": hashlib.sha256(onnx).hexdigest(), "json": hashlib.sha256(json_).hexdigest()},
            "dimensione": {"onnx": len(onnx), "json": len(json_)}}
    return voice, {S.url(voice, "onnx"): onnx, S.url(voice, "json"): json_}


def serve(file: dict):
    asked = []

    def open_(address):
        asked.append(address)
        return io.BytesIO(file[address])
    open_.asked = asked
    return open_


def put(voice: dict, where: pathlib.Path) -> None:
    """La voce «c'è»: file della dimensione giusta (vuoti dentro, non serve altro)."""
    where.mkdir(parents=True, exist_ok=True)
    for key, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
        with open(where / (voice["nome"] + ext), "wb") as f:
            f.truncate(voice["dimensione"][key])


# --- il catalogo ---------------------------------------------------------------------------------

def test_the_catalog_matches_sha256_models():
    entries = {r.split()[1]: r.split()[0] for r in (ROOT / "modelli.sha256").read_text(encoding="utf-8").splitlines() if r.strip()}
    for voice in U.PIPER_VOICES:
        assert entries[f"piper/{voice['nome']}.onnx"] == voice["sha256"]["onnx"]
        assert entries[f"piper/{voice['nome']}.onnx.json"] == voice["sha256"]["json"]
        assert voice["repo"] in U.PIPER_REVISIONS and all(n > 1000 for n in voice["dimensione"].values())


def test_the_voices_package_downloads_at_the_same_revision():
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    import download_models

    for repo, rev in U.PIPER_REVISIONS.items():
        assert download_models.REVISIONS[repo] == rev


def test_the_allowed_addresses_are_only_hugging_face_over_https():
    assert S._allowed(S.url(U.PIPER_VOICES[1], "onnx")) and S.url(U.PIPER_VOICES[1], "onnx").startswith("https://huggingface.co/")
    assert S._allowed("https://us.aws.cdn.hf.co/xet-bridge-us/abc")
    assert not S._allowed("http://huggingface.co/x") and not S._allowed("https://huggingface.co.esempio.it/x")
    assert not S._allowed("https://esempio.it/hf.co")


def test_the_names_are_spoken_well():
    voices = [{"etichetta": e} for e in ("Paola", "Serena", "Ugo")]
    assert S.names(voices[:1]) == "Paola" and S.names(voices[1:]) == "Serena e Ugo" and S.names(voices) == "Paola, Serena e Ugo"


def test_a_voice_is_missing_with_a_single_file_or_of_the_wrong_size(tmp_path):
    paola, serena, ugo = U.PIPER_VOICES
    put(paola, tmp_path)
    put(serena, tmp_path)
    (tmp_path / (serena["nome"] + ".onnx.json")).unlink()
    (tmp_path / (ugo["nome"] + ".onnx")).write_bytes(b"corto")
    (tmp_path / (ugo["nome"] + ".onnx.json")).write_bytes(b"{}")
    assert [v["nome"] for v in S.missing_ones(tmp_path)] == [serena["nome"], ugo["nome"]]


# --- lo scaricamento -----------------------------------------------------------------------------

def test_a_right_voice_is_downloaded_and_then_not_downloaded_again(tmp_path):
    voice, file = fake_voice()
    open_, steps = serve(file), []
    S.download(voice, tmp_path, steps.append, open_=open_)
    assert (tmp_path / (voice["nome"] + ".onnx")).read_bytes() == file[S.url(voice, "onnx")]
    assert S.present(voice, tmp_path) and steps[-1] == 1.0 and not list(tmp_path.glob("*.parte"))
    S.download(voice, tmp_path, open_=open_)
    assert len(open_.asked) == 2


@pytest.mark.parametrize("fault", ["sha", "corto", "lungo"])
def test_a_voice_that_does_not_match_is_discarded_whole(tmp_path, fault):
    voice, file = fake_voice()
    u = S.url(voice, "json")
    file[u] = {"sha": b'{"y": 1}', "corto": b"{", "lungo": file[u] + b" " * 10}[fault]
    with pytest.raises(S.VoiceError, match="non supera il controllo"):
        S.download(voice, tmp_path, open_=serve(file))
    assert list(tmp_path.iterdir()) == []  # né il .json né l'.onnx già controllato


def test_the_network_that_falls_is_said_well(tmp_path):
    voice, _ = fake_voice()

    def open_(_):
        raise OSError("rete giù")
    with pytest.raises(S.VoiceError, match="controlla la connessione"):
        S.download(voice, tmp_path, open_=open_)


def test_can_be_interrupted(tmp_path):
    voice, file = fake_voice()
    with pytest.raises(S.VoiceError, match="interrotto"):
        S.download(voice, tmp_path, stopped=lambda: True, open_=serve(file))
    assert list(tmp_path.iterdir()) == []


def test_a_redirect_outside_hugging_face_stops():
    import urllib.request

    req = urllib.request.Request("https://huggingface.co/x")
    with pytest.raises(S.VoiceError):
        S._AllowedOnly().redirect_request(req, None, 302, "", {}, "https://esempio.it/voce.onnx")
    assert S._AllowedOnly().redirect_request(req, None, 307, "", {}, "https://huggingface.co/api/resolve-cache/x") is not None


# --- Grillo più U ---------------------------------------------------------------------------------

@pytest.fixture
def catalog(monkeypatch):
    """Un catalogo di due voci finte, con i loro file."""
    a, action = fake_voice("it_IT-anna-medium")
    b, fb = fake_voice("it_IT-bruno-medium", onnx=b"altro" * 50)
    a["etichetta"], b["etichetta"] = "Anna", "Bruno"
    monkeypatch.setattr(S, "PIPER_VOICES", (a, b))
    return (a, b), {**action, **fb}


def new(tmp_path, monkeypatch, file, mode="chiedi", r=None, outcome="ok"):
    def check(*_a, **_k):
        aggiorna.last_outcome = outcome
        return r
    monkeypatch.setattr(aggiorna, "check", check)
    spoken_texts = []
    g = updater.Updater(spoken_texts.append, lambda: False, lambda: None, threading.Event(), lambda: True,
                                  tmp_path / "radice", version="0.2.0", base=2, mode=lambda: mode,
                                  voices_folder=tmp_path / "piper", open_item=serve(file))
    return g, spoken_texts


def test_the_missing_voices_are_announced_once(tmp_path, monkeypatch, catalog):
    (a, b), file = catalog
    put(a, tmp_path / "piper")
    g, spoken_texts = new(tmp_path, monkeypatch, file)
    g.check_and_announce()
    g.check_and_announce()
    assert spoken_texts == ["È disponibile la voce Bruno. Tasto Grillo più U per scaricarla."]
    g, spoken_texts = new(tmp_path, monkeypatch, file, mode="avvisa")
    g.check_and_announce()
    assert spoken_texts == ["È disponibile la voce Bruno."]


def test_with_updates_off_nothing_is_announced_and_nothing_is_downloaded(tmp_path, monkeypatch, catalog):
    _, file = catalog
    g, spoken_texts = new(tmp_path, monkeypatch, file, mode="spento")
    g.check_and_announce()
    g.request()
    assert spoken_texts == ["Gli aggiornamenti sono spenti nelle impostazioni di Grillo."] and not g.open_item.asked


def test_if_there_is_new_code_that_is_announced(tmp_path, monkeypatch, catalog):
    _, file = catalog
    r = aggiorna.Available.__new__(aggiorna.Available)
    object.__setattr__(r, "version", "0.3.0")
    g, spoken_texts = new(tmp_path, monkeypatch, file, r=r)
    g.check_and_announce()
    assert len(spoken_texts) == 1 and "Grillo 0.3.0" in spoken_texts[0]


def test_grillo_plus_u_downloads_the_missing_voices(tmp_path, monkeypatch, catalog):
    (a, b), file = catalog
    g, spoken_texts = new(tmp_path, monkeypatch, file)
    g.request()
    assert S.missing_ones(tmp_path / "piper") == []
    assert spoken_texts[0].startswith("Grillo è aggiornato. Scarico le voci Anna e Bruno")
    assert spoken_texts[-1].startswith("Voci pronte: Anna e Bruno.")
    g.request()
    assert spoken_texts[-1] == "Grillo è già aggiornato, versione 0.2.0."


def test_grillo_plus_u_with_a_wrong_voice_says_so(tmp_path, monkeypatch, catalog):
    (a, b), file = catalog
    file = dict(file)
    file[S.url(b, "onnx")] = b"rovinato"
    g, spoken_texts = new(tmp_path, monkeypatch, file)
    g.request()
    assert spoken_texts[-1] == "La voce Bruno scaricata non supera il controllo: la scarto."
    assert [v["nome"] for v in S.missing_ones(tmp_path / "piper")] == [b["nome"]]  # Anna resta


def test_without_network_voices_are_not_downloaded(tmp_path, monkeypatch, catalog):
    _, file = catalog
    g, spoken_texts = new(tmp_path, monkeypatch, file, outcome="errore")
    g.request()
    assert spoken_texts == ["Non riesco a controllare gli aggiornamenti adesso. Riprova più tardi."] and not g.open_item.asked


def test_tts_does_not_download_anything_by_itself():
    code = (ROOT / "grillo" / "tts.py").read_text(encoding="utf-8")
    assert "PIPER_URL" not in code and "piper-voices" not in code


def test_the_real_catalog_does_not_change_between_tests():
    assert copy.deepcopy(U.PIPER_VOICES) == U.PIPER_VOICES and len(U.PIPER_VOICES) == 3
