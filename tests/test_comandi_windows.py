# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei comandi con Alt e dei tasti del rotore: comandi importa tasti, che carica user32, quindi serve Windows.

Si lanciano su Windows (python -m pytest tests/test_comandi_windows.py); altrove si saltano.
"""

import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def c():
    return pytest.importorskip("grillo.comandi")


def test_chiave_senza_alt_e_a_tre(c):
    assert c.chiave(False, False, 0x27) == (False, False, 0x27)
    assert c.chiave(False, False, 0x27, True) == (False, False, 0x27, True)


def test_nome_con_alt(c):
    assert c.nome_tasto((False, False, 0x27, True)) == "Alt più freccia destra"
    assert c.nome_tasto((True, True, 0x4B, True)) == "Control più Maiuscolo più Alt più K"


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
    t._alt_dato = False

    def premi(vk, giu, flags=0):
        return t._tasto(giu, SimpleNamespace(vk=vk, flags=flags, scan=0))
    return t, premi, comandi, mandati


def test_alt_lasciato_dopo_un_comando_e_annullato(tasti):
    t, premi, comandi, mandati = tasti
    assert premi(GRILLO, True) and not premi(ALT, True)        # Grillo mangiato, Alt passa
    assert premi(DESTRA, True) and premi(DESTRA, False)
    assert comandi == [(False, False, DESTRA, True)]
    assert mandati == []
    assert not premi(ALT, False)                                # Alt su passa, ma prima il tasto neutro
    assert mandati == [(0xFF, 0), (0xFF, 2)]
    premi(GRILLO, False)


def test_alt_senza_comando_non_manda_niente(tasti):
    t, premi, comandi, mandati = tasti
    premi(ALT, True)
    premi(ALT, False)
    assert mandati == [] and comandi == []


def test_alt_su_finto_non_rompe_e_non_annulla(tasti):
    t, premi, comandi, mandati = tasti
    premi(GRILLO, True)
    premi(ALT, True)
    premi(DESTRA, True)
    assert not premi(ALT, False, FINTO)                         # l'Alt su che manda il lettore: passa e basta
    assert mandati == []
    assert not premi(ALT, False)                                # quello vero annulla una volta sola
    assert mandati == [(0xFF, 0), (0xFF, 2)]
    premi(ALT, True)
    premi(ALT, False)
    assert len(mandati) == 2
