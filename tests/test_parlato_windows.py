# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della memoria dei pezzi sintetizzati con Piper: serve Windows, perché parlato.py carica eventi.py.

Si lanciano su Windows (python -m pytest tests/test_parlato_windows.py); altrove si saltano.
"""

import collections
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def parlato():
    return pytest.importorskip("grillo.parlato")


class PiperFinto:
    """Un «suono» per pezzo, lungo quanto il testo; conta quante volte sintetizza."""

    def __init__(self):
        self.sintetizzati = []

    def synthesize(self, testo, syn_config=None):
        import numpy as np

        self.sintetizzati.append(testo)
        pcm = np.full(220 * len(testo), 1000, np.int16)
        return [SimpleNamespace(audio_int16_bytes=pcm.tobytes(), sample_rate=22050)]


@pytest.fixture
def voce(parlato):
    V = parlato.Voce
    v = SimpleNamespace(velocita=0, _cache={}, _recenti=collections.OrderedDict(), _piper_cfg=lambda **k: None,
                        _da_preparare=[])
    v._ricorda = lambda *a: V._ricorda(v, *a)
    v._pezzo = lambda *a, **k: V._pezzo(v, *a, **k)
    v.sintesi = lambda piper, testo: list(V._sintesi_piper(v, piper, testo, 22050))
    v.prepara_una = lambda piper: V._prepara_una(v, piper, 22050)
    return v


def test_tornando_su_un_elemento_i_pezzi_non_si_sintetizzano_di_nuovo(voce):
    piper = PiperFinto()
    prima = voce.sintesi(piper, "Invia, pulsante")
    dopo = voce.sintesi(piper, "Invia, pulsante")
    assert piper.sintetizzati == ["Invia,", "pulsante"]  # il pezzo tiene la virgola: cambia l'intonazione
    assert [len(p) for p in dopo] == [len(p) for p in prima] == [len(prima[0]), len(prima[1])]


def test_un_pezzo_lungo_non_si_ricorda(voce, parlato):
    piper = PiperFinto()
    riga = "x" * (parlato._PEZZO_CORTO + 1)
    voce.sintesi(piper, riga)
    voce.sintesi(piper, riga)
    assert piper.sintetizzati == [riga, riga]


def test_la_memoria_dimentica_il_pezzo_usato_meno_di_recente(voce, parlato, monkeypatch):
    monkeypatch.setattr(parlato, "_RICORDA", 2)
    piper = PiperFinto()
    for testo in ("uno", "due", "uno", "tre"):  # «uno» riusato: si dimentica «due»
        voce.sintesi(piper, testo)
    voce.sintesi(piper, "uno")
    voce.sintesi(piper, "due")
    assert piper.sintetizzati == ["uno", "due", "tre", "due"]


def test_le_frasi_preparate_restano_e_valgono_come_pezzi(voce, parlato, monkeypatch):
    monkeypatch.setattr(parlato, "_RICORDA", 1)
    piper = PiperFinto()
    voce._da_preparare = ["casella di controllo"]
    voce.prepara_una(piper)
    for testo in ("a", "b", "c"):
        voce.sintesi(piper, testo)
    voce.sintesi(piper, "Ricordami, casella di controllo")
    assert piper.sintetizzati == ["casella di controllo", "a", "b", "c", "Ricordami,"]


def test_un_ruolo_a_meta_frase_vale_solo_preparato_con_la_virgola(voce):
    piper = PiperFinto()
    voce._da_preparare = ["casella di controllo", "casella di controllo,"]
    voce.prepara_una(piper)
    voce.prepara_una(piper)
    voce.sintesi(piper, "Ricordami, casella di controllo, non selezionata")
    assert piper.sintetizzati[2:] == ["Ricordami,", "non selezionata"]


def test_cambiata_la_velocita_le_frasi_preparate_prima_si_lasciano(voce):
    piper = PiperFinto()
    voce._da_preparare = ["spazio", "virgola"]
    voce.prepara_una(piper)
    voce.velocita = 3
    voce.prepara_una(piper)
    assert [k[:2] for k in voce._cache] == [("spazio", 3)]


def _uscita(parlato):
    import threading

    import numpy as np

    V = parlato.Voce
    v = SimpleNamespace(_lock=threading.Lock(), _audio=np.zeros(0, np.int16), _attesa=None, _segni=[],
                        _ass=collections.deque(), _detti=None, misure=[], fasi=[], _uscita=0.0, _gen=0)
    v.suona = lambda n: V._suona(v, np.zeros((n, 1), np.int16), n)
    v.taci = lambda: V.taci_lettura(v)
    return v, np


def test_al_via_si_chiama_quando_la_frase_comincia_a_suonare_non_prima(parlato):
    v, np = _uscita(parlato)
    partite = []
    v._audio = np.ones(100, np.int16)                       # la frase prima, ancora da suonare
    v._segni = [[0, lambda: partite.append("prima")], [100, lambda: partite.append("seconda")]]
    v._audio = np.concatenate((v._audio, np.ones(50, np.int16)))
    v.suona(60)
    assert partite == ["prima"]
    v.suona(39)
    assert partite == ["prima"]                              # mancava ancora un campione
    v.suona(10)
    assert partite == ["prima", "seconda"] and v._segni == []


def test_zittita_la_lettura_le_frasi_in_coda_non_partono_piu(parlato):
    v, np = _uscita(parlato)
    partite = []
    v._audio = np.ones(100, np.int16)
    v._segni = [[50, lambda: partite.append("x")]]
    v.taci()
    v.suona(200)
    assert partite == [] and v._segni == []


# --- quali voci prova il lettore, e in che ordine ------------------------------------------------

class GettoneFinto:
    def __init__(self, nome, lingua="410", produttore="Microsoft"):
        self.nome, self.attributi = nome, {"Language": lingua, "Vendor": produttore}

    def GetDescription(self):
        return self.nome

    def GetAttribute(self, a):
        return self.attributi[a]


def com_finto(per_categoria):
    """com.Dispatch("SAPI.SpObjectTokenCategory") con le voci date per categoria (0 OneCore, 1 e 2 SAPI5)."""
    class Categoria:
        def SetId(self, cat, _):
            self.n = parlato_mod().__dict__["_VOCI"].index(cat)

        def EnumerateTokens(self):
            return per_categoria.get(self.n, [])
    return SimpleNamespace(Dispatch=lambda _nome: Categoria())


def parlato_mod():
    import grillo.parlato as p
    return p


def test_il_lettore_prova_prima_la_scelta_poi_le_italiane_poi_le_altre(parlato, monkeypatch):
    cosimo, elsa_d, zira = GettoneFinto("Cosimo"), GettoneFinto("Elsa Desktop"), GettoneFinto("Zira", "409")
    rotta = GettoneFinto("Rotta SAPI5", produttore="Altri")
    valori = {"lettore.motore": "sapi5_altre", "lettore.voce_sapi5_altre": "Rotta"}
    monkeypatch.setattr(parlato, "leggi", lambda k: valori.get(k, ""))
    monkeypatch.setattr(parlato.voci, "migra", lambda *_: [])
    monkeypatch.setattr(parlato.voci, "elenco", lambda: [])
    v = parlato.Voce.__new__(parlato.Voce)
    candidati = v._scegli(com_finto({0: [cosimo], 1: [zira, elsa_d], 2: [rotta]}))
    assert [(t.nome, f) for t, f in candidati] == [("Rotta SAPI5", "sapi5_altre"), ("Cosimo", "onecore"),
                                                    ("Elsa Desktop", "sapi5"), ("Zira", "sapi5")]


def test_un_motore_senza_voci_ripiega_su_onecore(parlato, monkeypatch):
    monkeypatch.setattr(parlato, "leggi", lambda k: {"lettore.motore": "sapi5_altre"}.get(k, ""))
    monkeypatch.setattr(parlato.voci, "migra", lambda *_: [])
    monkeypatch.setattr(parlato.voci, "elenco", lambda: [])
    v = parlato.Voce.__new__(parlato.Voce)
    candidati = v._scegli(com_finto({0: [GettoneFinto("Cosimo")], 1: [GettoneFinto("Elsa Desktop")]}))
    assert [f for _, f in candidati] == ["onecore", "sapi5"]
