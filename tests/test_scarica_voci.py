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

from grillo import aggiorna, aggiornatore, scarica_voci as S, url_modelli as U

RADICE = pathlib.Path(__file__).resolve().parent.parent


def finta_voce(nome="it_IT-prova-medium", onnx=b"modello" * 100, json_=b'{"x": 1}') -> tuple[dict, dict]:
    """Una voce del catalogo con i suoi file veri (piccoli): (voce, {url: contenuto})."""
    voce = {"nome": nome, "etichetta": "Prova", "repo": "rhasspy/piper-voices", "onnx": f"x/{nome}.onnx",
            "json": f"x/{nome}.onnx.json",
            "sha256": {"onnx": hashlib.sha256(onnx).hexdigest(), "json": hashlib.sha256(json_).hexdigest()},
            "dimensione": {"onnx": len(onnx), "json": len(json_)}}
    return voce, {S.url(voce, "onnx"): onnx, S.url(voce, "json"): json_}


def servi(file: dict):
    chieste = []

    def apri(indirizzo):
        chieste.append(indirizzo)
        return io.BytesIO(file[indirizzo])
    apri.chieste = chieste
    return apri


def metti(voce: dict, dove: pathlib.Path) -> None:
    """La voce «c'è»: file della dimensione giusta (vuoti dentro, non serve altro)."""
    dove.mkdir(parents=True, exist_ok=True)
    for chiave, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
        with open(dove / (voce["nome"] + ext), "wb") as f:
            f.truncate(voce["dimensione"][chiave])


# --- il catalogo ---------------------------------------------------------------------------------

def test_il_catalogo_combacia_con_modelli_sha256():
    lista = {r.split()[1]: r.split()[0] for r in (RADICE / "modelli.sha256").read_text(encoding="utf-8").splitlines() if r.strip()}
    for voce in U.VOCI_PIPER:
        assert lista[f"piper/{voce['nome']}.onnx"] == voce["sha256"]["onnx"]
        assert lista[f"piper/{voce['nome']}.onnx.json"] == voce["sha256"]["json"]
        assert voce["repo"] in U.REVISIONI_PIPER and all(n > 1000 for n in voce["dimensione"].values())


def test_il_pacchetto_scarica_le_voci_alla_stessa_revisione():
    import sys

    sys.path.insert(0, str(RADICE / "tools"))
    import scarica_modelli

    for repo, rev in U.REVISIONI_PIPER.items():
        assert scarica_modelli.REVISIONI[repo] == rev


def test_gli_indirizzi_ammessi_sono_solo_quelli_di_hugging_face_in_https():
    assert S._ammesso(S.url(U.VOCI_PIPER[1], "onnx")) and S.url(U.VOCI_PIPER[1], "onnx").startswith("https://huggingface.co/")
    assert S._ammesso("https://us.aws.cdn.hf.co/xet-bridge-us/abc")
    assert not S._ammesso("http://huggingface.co/x") and not S._ammesso("https://huggingface.co.esempio.it/x")
    assert not S._ammesso("https://esempio.it/hf.co")


def test_i_nomi_si_dicono_bene():
    voci = [{"etichetta": e} for e in ("Paola", "Serena", "Ugo")]
    assert S.nomi(voci[:1]) == "Paola" and S.nomi(voci[1:]) == "Serena e Ugo" and S.nomi(voci) == "Paola, Serena e Ugo"


def test_manca_una_voce_con_un_file_solo_o_della_dimensione_sbagliata(tmp_path):
    paola, serena, ugo = U.VOCI_PIPER
    metti(paola, tmp_path)
    metti(serena, tmp_path)
    (tmp_path / (serena["nome"] + ".onnx.json")).unlink()
    (tmp_path / (ugo["nome"] + ".onnx")).write_bytes(b"corto")
    (tmp_path / (ugo["nome"] + ".onnx.json")).write_bytes(b"{}")
    assert [v["nome"] for v in S.mancanti(tmp_path)] == [serena["nome"], ugo["nome"]]


# --- lo scaricamento -----------------------------------------------------------------------------

def test_una_voce_giusta_si_scarica_e_poi_non_si_riscarica(tmp_path):
    voce, file = finta_voce()
    apri, passi = servi(file), []
    S.scarica(voce, tmp_path, passi.append, apri=apri)
    assert (tmp_path / (voce["nome"] + ".onnx")).read_bytes() == file[S.url(voce, "onnx")]
    assert S.presente(voce, tmp_path) and passi[-1] == 1.0 and not list(tmp_path.glob("*.parte"))
    S.scarica(voce, tmp_path, apri=apri)
    assert len(apri.chieste) == 2


@pytest.mark.parametrize("guasto", ["sha", "corto", "lungo"])
def test_una_voce_che_non_combacia_si_scarta_tutta(tmp_path, guasto):
    voce, file = finta_voce()
    u = S.url(voce, "json")
    file[u] = {"sha": b'{"y": 1}', "corto": b"{", "lungo": file[u] + b" " * 10}[guasto]
    with pytest.raises(S.ErroreVoce, match="non supera il controllo"):
        S.scarica(voce, tmp_path, apri=servi(file))
    assert list(tmp_path.iterdir()) == []  # né il .json né l'.onnx già controllato


def test_la_rete_che_cade_si_dice_bene(tmp_path):
    voce, _ = finta_voce()

    def apri(_):
        raise OSError("rete giù")
    with pytest.raises(S.ErroreVoce, match="controlla la connessione"):
        S.scarica(voce, tmp_path, apri=apri)


def test_si_puo_interrompere(tmp_path):
    voce, file = finta_voce()
    with pytest.raises(S.ErroreVoce, match="interrotto"):
        S.scarica(voce, tmp_path, fermo=lambda: True, apri=servi(file))
    assert list(tmp_path.iterdir()) == []


def test_un_reindirizzamento_fuori_da_hugging_face_si_ferma():
    import urllib.request

    req = urllib.request.Request("https://huggingface.co/x")
    with pytest.raises(S.ErroreVoce):
        S._SoloAmmessi().redirect_request(req, None, 302, "", {}, "https://esempio.it/voce.onnx")
    assert S._SoloAmmessi().redirect_request(req, None, 307, "", {}, "https://huggingface.co/api/resolve-cache/x") is not None


# --- Grillo più U ---------------------------------------------------------------------------------

@pytest.fixture
def catalogo(monkeypatch):
    """Un catalogo di due voci finte, con i loro file."""
    a, fa = finta_voce("it_IT-anna-medium")
    b, fb = finta_voce("it_IT-bruno-medium", onnx=b"altro" * 50)
    a["etichetta"], b["etichetta"] = "Anna", "Bruno"
    monkeypatch.setattr(S, "VOCI_PIPER", (a, b))
    return (a, b), {**fa, **fb}


def nuovo(tmp_path, monkeypatch, file, modo="chiedi", r=None, esito="ok"):
    def controlla(*_a, **_k):
        aggiorna.ultimo_esito = esito
        return r
    monkeypatch.setattr(aggiorna, "controlla", controlla)
    detti = []
    g = aggiornatore.Aggiornatore(detti.append, lambda: False, lambda: None, threading.Event(), lambda: True,
                                  tmp_path / "radice", versione="0.2.0", base=2, modo=lambda: modo,
                                  cartella_voci=tmp_path / "piper", apri_voce=servi(file))
    return g, detti


def test_le_voci_che_mancano_si_annunciano_una_volta(tmp_path, monkeypatch, catalogo):
    (a, b), file = catalogo
    metti(a, tmp_path / "piper")
    g, detti = nuovo(tmp_path, monkeypatch, file)
    g.controlla_e_annuncia()
    g.controlla_e_annuncia()
    assert detti == ["È disponibile la voce Bruno. Tasto Grillo più U per scaricarla."]
    g, detti = nuovo(tmp_path, monkeypatch, file, modo="avvisa")
    g.controlla_e_annuncia()
    assert detti == ["È disponibile la voce Bruno."]


def test_con_gli_aggiornamenti_spenti_non_si_annuncia_e_non_si_scarica(tmp_path, monkeypatch, catalogo):
    _, file = catalogo
    g, detti = nuovo(tmp_path, monkeypatch, file, modo="spento")
    g.controlla_e_annuncia()
    g.richiesta()
    assert detti == ["Gli aggiornamenti sono spenti nelle impostazioni di Grillo."] and not g.apri_voce.chieste


def test_se_c_e_codice_nuovo_si_annuncia_quello(tmp_path, monkeypatch, catalogo):
    _, file = catalogo
    r = aggiorna.Disponibile.__new__(aggiorna.Disponibile)
    object.__setattr__(r, "versione", "0.3.0")
    g, detti = nuovo(tmp_path, monkeypatch, file, r=r)
    g.controlla_e_annuncia()
    assert len(detti) == 1 and "Grillo 0.3.0" in detti[0]


def test_grillo_piu_u_scarica_le_voci_che_mancano(tmp_path, monkeypatch, catalogo):
    (a, b), file = catalogo
    g, detti = nuovo(tmp_path, monkeypatch, file)
    g.richiesta()
    assert S.mancanti(tmp_path / "piper") == []
    assert detti[0].startswith("Grillo è aggiornato. Scarico le voci Anna e Bruno")
    assert detti[-1].startswith("Voci pronte: Anna e Bruno.")
    g.richiesta()
    assert detti[-1] == "Grillo è già aggiornato, versione 0.2.0."


def test_grillo_piu_u_con_una_voce_sbagliata_lo_dice(tmp_path, monkeypatch, catalogo):
    (a, b), file = catalogo
    file = dict(file)
    file[S.url(b, "onnx")] = b"rovinato"
    g, detti = nuovo(tmp_path, monkeypatch, file)
    g.richiesta()
    assert detti[-1] == "La voce Bruno scaricata non supera il controllo: la scarto."
    assert [v["nome"] for v in S.mancanti(tmp_path / "piper")] == [b["nome"]]  # Anna resta


def test_senza_rete_non_si_scaricano_voci(tmp_path, monkeypatch, catalogo):
    _, file = catalogo
    g, detti = nuovo(tmp_path, monkeypatch, file, esito="errore")
    g.richiesta()
    assert detti == ["Non riesco a controllare gli aggiornamenti adesso. Riprova più tardi."] and not g.apri_voce.chieste


def test_tts_non_scarica_piu_niente_da_solo():
    codice = (RADICE / "grillo" / "tts.py").read_text(encoding="utf-8")
    assert "PIPER_URL" not in codice and "piper-voices" not in codice


def test_il_catalogo_vero_non_cambia_tra_le_prove():
    assert copy.deepcopy(U.VOCI_PIPER) == U.VOCI_PIPER and len(U.VOCI_PIPER) == 3
