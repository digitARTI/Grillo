# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei comandi: argomenti e spiegazioni della finestra «Comandi da tastiera», comandi con Alt e tasti del
rotore. comandi importa tasti, che carica user32, quindi serve Windows.

Si lanciano su Windows (python -m pytest tests/test_comandi_windows.py); altrove si saltano.
"""

import sys
from functools import reduce
from pathlib import Path
from types import SimpleNamespace

import pytest

from grillo.i18n import _ as tr

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def c():
    return pytest.importorskip("grillo.comandi")


def test_chiave_senza_alt_e_a_tre(c):
    assert c.chiave(False, False, 0x27) == (False, False, 0x27)
    assert c.chiave(False, False, 0x27, True) == (False, False, 0x27, True)


def _piu(*parti):
    """I nomi uniti da «plus» nella lingua di Grillo, come comandi._piu."""
    return reduce(lambda a, b: tr("{first} plus {second}").format(first=a, second=b), parti)


def test_nome_con_alt(c, language):
    assert c.nome_tasto((False, False, 0x27, True)) == _piu(tr("Alt"), tr("right arrow"))
    assert c.nome_tasto((True, True, 0x4B, True)) == _piu(tr("Control"), tr("Shift"), tr("Alt"), "K")
    if language == "it":  # ancora: il catalogo italiano
        assert c.nome_tasto((False, False, 0x27, True)) == "Alt più freccia destra"
        assert c.nome_tasto((True, True, 0x4B, True)) == "Control più Maiuscolo più Alt più K"
    else:
        assert c.nome_tasto((False, False, 0x27, True)) == "Alt plus right arrow"


def test_tasti_del_rotore(c):
    assert c.COMANDI[(False, False, 0x27, True)][0] == "rotore_destra"
    assert c.COMANDI[(False, False, 0x25, True)][0] == "rotore_sinistra"
    assert c.COMANDI[(False, False, 0x26, True)][0] == "rotore_su"
    assert c.COMANDI[(False, False, 0x28, True)][0] == "rotore_giu"
    assert c.COMANDI[(False, True, 0x54)][0] == "modalita_touchpad"


def test_tasti_json_vecchi_e_nuovi(c, tmp_path):
    f = tmp_path / "tasti.json"
    f.write_text('{"leggi_titolo": [true, false, 84], "rotore_destra": [false, true, 39, true]}', encoding="utf-8")
    assert c.personalizzati(f) == {"leggi_titolo": (True, False, 84), "rotore_destra": (False, True, 39, True)}
    c.salva_personalizzati({"rotore_destra": (False, True, 39, True)}, f)
    assert c.personalizzati(f) == {"rotore_destra": (False, True, 39, True)}


def test_il_lettore_ha_i_metodi_del_rotore():
    lettore = pytest.importorskip("grillo.lettore")
    for m in ("rotore_destra", "rotore_sinistra", "rotore_su", "rotore_giu", "modalita_touchpad"):
        assert callable(getattr(lettore.Lettore, m))



# --- finestra «Comandi da tastiera» ---------------------------------------------------------------

def test_ogni_comando_ha_un_argomento(c, language):
    nei_rami = [m for _, metodi in c.CATEGORIE for m in metodi]
    assert sorted(nei_rami) == sorted(c.principali())  # tutti, una volta sola


def test_argomenti_con_nome_e_non_vuoti(c, language):
    nomi = [nome for nome, _ in c.CATEGORIE]
    assert len(nomi) == len(set(nomi)) and all(nome and metodi for nome, metodi in c.CATEGORIE)


def test_ogni_comando_ha_una_spiegazione(c, language):
    assert set(c.SPIEGAZIONI) == set(c.principali())
    for metodo, testo in c.SPIEGAZIONI.items():
        assert testo.strip() and testo.endswith("."), metodo
        assert "{" not in testo, metodo  # nessun segnaposto rimasto


# --- la finestra e la documentazione dicono le stesse cose -------------------------------------------

DOC = Path(__file__).resolve().parent.parent / "docs" / "lettore.md"


def test_ogni_comando_della_finestra_e_nella_documentazione(c):
    """docs/lettore.md ha un punto per ogni comando, con il tasto scritto come nella finestra («più» diventa «+»)
    e sotto il titolo del suo argomento: chi aggiunge un comando lo deve aggiungere anche lì."""
    testo = DOC.read_text(encoding="utf-8")
    detti = {m: d for m, d, _ in c.COMANDI.values() if d}
    mancano = []
    for argomento, metodi in c.CATEGORIE:
        assert f"**{argomento}**" in testo, argomento
        sezione = testo.split(f"**{argomento}**", 1)[1].split("\n\n**", 1)[0]
        mancano += [f"{argomento}: {detti[m]}" for m in metodi
                    if f"- **{detti[m].replace(' più ', ' + ')}**:" not in sezione]
    assert not mancano, mancano


def test_i_tasti_senza_grillo_sono_nella_documentazione(c):
    testo = DOC.read_text(encoding="utf-8")
    mancano = []
    for argomento, _, elenco, _ in c.SENZA_GRILLO:
        assert f"**{argomento}**" in testo, argomento
        sezione = testo.split(f"**{argomento}**", 1)[1].split("\n\n**", 1)[0]
        mancano += [f"{argomento}: {tasti}" for tasti, _ in elenco if f"- **{tasti}**: " not in sezione]
    assert not mancano, mancano


def test_ogni_ramo_senza_grillo_ha_voci(c, language):
    assert [r[0] for r in c.SENZA_GRILLO][0] == tr("Web pages, without the Grillo key")
    if language == "it":  # ancora: il catalogo italiano
        assert [r[0] for r in c.SENZA_GRILLO][0].startswith("Pagine web")
    for argomento, dove, elenco, _ in c.SENZA_GRILLO:
        assert argomento and dove.endswith(".") and elenco, argomento
        assert all(tasti and cosa for tasti, cosa in elenco), argomento


def test_argomento_di(c, language):
    assert c.argomento_di("leggi_titolo") == tr("Reading")
    assert c.argomento_di("rotore_giu") == tr("Rotor")
    assert c.argomento_di("non_esiste") is None

# --- Alt tenuto dopo un comando -------------------------------------------------------------------

GRILLO, ALT, DESTRA, FINTO = 0x2D, 0x12, 0x27, 0x10


@pytest.fixture
def tasti(monkeypatch):
    modulo = pytest.importorskip("grillo.tasti")
    mandati = []
    monkeypatch.setattr(modulo, "user32", SimpleNamespace(
        keybd_event=lambda vk, scan, flags, extra: mandati.append((vk, flags))))
    t = modulo.Tasti.__new__(modulo.Tasti)  # senza hook: si chiama _tasto a mano
    comandi = []
    t.su_tasto = lambda vk, ch: None
    t.su_comando = lambda *a: comandi.append(a)
    t.su_rapido, t.rapidi, t.anche_finti, t.cattura, t.su_rilascio, t.su_esc = None, None, False, None, None, None
    t.grillo, t.nome_grillo = modulo.TASTI_GRILLO["ins"]
    t._giu, t._grillo, t._usato, t._mangiati, t._ultimo_colpo, t._lascia = set(), 0, False, set(), (0, 0.0), 0

    def premi(vk, giu, flags=0):
        return t._tasto(giu, SimpleNamespace(vk=vk, flags=flags, scan=0))
    return t, premi, comandi, mandati


def test_comando_con_alt_manda_subito_il_tasto_neutro(tasti):
    # Mentre il tasto del comando si mangia (Alt ancora giù): l'applicazione vede Alt giù, il tasto neutro,
    # poi Alt su, e non apre la barra dei menu. Al rilascio di Alt non si manda più niente: dal hook
    # arriverebbe dopo Alt su, troppo tardi.
    t, premi, comandi, mandati = tasti
    assert premi(GRILLO, True) and not premi(ALT, True)        # Grillo mangiato, Alt passa
    assert premi(DESTRA, True)
    assert comandi == [(False, False, DESTRA, True)]
    assert mandati == [(0xFF, 0), (0xFF, 2)]
    assert premi(DESTRA, True)                                  # ripetuto: niente di nuovo
    assert premi(DESTRA, False)
    assert not premi(ALT, False)                                # Alt su passa e basta
    assert mandati == [(0xFF, 0), (0xFF, 2)]
    premi(GRILLO, False)


def test_comando_senza_alt_non_manda_il_tasto_neutro(tasti):
    t, premi, comandi, mandati = tasti
    premi(GRILLO, True)
    assert premi(DESTRA, True) and premi(DESTRA, False)
    assert comandi == [(False, False, DESTRA, False)] and mandati == []


def test_alt_senza_comando_non_manda_niente(tasti):
    t, premi, comandi, mandati = tasti
    premi(ALT, True)
    premi(ALT, False)
    assert mandati == [] and comandi == []


def test_alt_su_finto_passa(tasti):
    t, premi, comandi, mandati = tasti
    premi(GRILLO, True)
    premi(ALT, True)
    premi(DESTRA, True)
    assert not premi(ALT, False, FINTO)                         # l'Alt su che manda il lettore: passa e basta
    assert ALT in t._giu                                        # l'utente tiene ancora Alt
    assert not premi(ALT, False)
    assert mandati == [(0xFF, 0), (0xFF, 2)]


def test_con_anche_finti_il_tasto_neutro_non_e_un_comando(tasti):
    # Nei banchi di prova (anche_finti) il tasto neutro mandato dal hook ripassa dal hook: non è un comando.
    t, premi, comandi, mandati = tasti
    t.anche_finti = True
    premi(GRILLO, True)
    premi(ALT, True)
    premi(DESTRA, True)
    assert not premi(0xFF, True, FINTO) and not premi(0xFF, False, FINTO)
    assert comandi == [(False, False, DESTRA, True)]
    assert 0xFF not in t._giu and 0xFF not in t._mangiati


# --- in ogni lingua --------------------------------------------------------------------------------------

def test_le_tabelle_si_fanno_nella_lingua_di_grillo(c, language):
    assert c.nome_tasto(None) == tr("no key")
    assert c.principali()["leggi_ocr"] == (False, True, 0x42)
    assert c.COMANDI[(False, True, 0x42)] == ("leggi_ocr", tr("Shift plus B"),
                                              tr("the text in the window, read from the pixels"))
    assert c.CATEGORIE[0][0] == tr("Reading")
    assert c.SENZA_GRILLO[0][0] == tr("Web pages, without the Grillo key")
    if language == "en":
        assert c.COMANDI[(False, True, 0x42)] == ("leggi_ocr", "Shift plus B",
                                                  "the text in the window, read from the pixels")
        assert c.nome_tasto(None) == "no key"


def test_gli_argomenti_citati_nelle_spiegazioni_esistono(c, language):
    titoli = {r[0] for r in c.SENZA_GRILLO}
    virgolette = ("«{}»" if language == "it" else '"{}"')
    for metodo in ("revisione", "modalita_touchpad"):
        assert any(virgolette.format(t) in c.SPIEGAZIONI[metodo] for t in titoli), metodo
