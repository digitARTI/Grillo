# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del lettore che non resta mai fermo: eventi di Windows letti fuori dal callback, lavori lunghi in
sottofondo, nucleo che passa dalla coda, guardia del gancio della tastiera, battito verso il supervisore.
Servono Windows; altrove si saltano."""

import queue
import sys
import threading
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


# --- eventi classici di Windows ----------------------------------------------------------------

@pytest.fixture
def eventi():
    return pytest.importorskip("grillo.eventi")


def _segnali(eventi, posti=10):
    s = eventi.Segnali.__new__(eventi.Segnali)  # senza i thread: si prova solo il callback
    s._coda, s._persi = queue.Queue(posti), 0
    s.su_menu = s.su_scelta = s.vuole_scelta = None
    s.detti = []
    s.su_segnale = lambda tipo, t: s.detti.append(tipo)
    return s


def test_il_mouse_che_si_muove_non_arriva_nemmeno_in_coda(eventi):
    s = _segnali(eventi)
    s.evento(eventi._POSIZIONE, 1, 0, 0)       # 0: la finestra; -9 sarebbe il puntatore del mouse
    s.evento(eventi._POSIZIONE, 1, -9, 0)
    assert s._coda.empty()
    s.evento(eventi._POSIZIONE, 1, eventi._CURSORE_TESTO, 0)
    assert s._coda.qsize() == 1


def test_con_chi_legge_fermo_il_callback_non_si_blocca(eventi):
    s = _segnali(eventi, posti=2)
    inizio = time.perf_counter()
    for _ in range(50):
        s.evento(eventi._FOCUS, 1, 0, 0)
    assert time.perf_counter() - inizio < 0.5 and s._coda.qsize() == 2 and s._persi == 48


def test_gli_eventi_letti_dicono_focus_cursore_e_cambio(eventi):
    s = _segnali(eventi)
    for tipo, oggetto in ((eventi._FOCUS, 0), (eventi._POSIZIONE, eventi._CURSORE_TESTO), (0x800E, 0),
                          (eventi._SELEZIONE_TESTO, 0)):
        s._uno(tipo, 0, oggetto, 0, time.perf_counter())
    assert s.detti == ["focus", "cursore", "cambio", "cursore"]


def test_si_agganciano_solo_gli_eventi_che_servono(eventi):
    presi = {t for a, b in eventi.GANCI for t in range(a, b + 1)}
    utili = ({eventi._PRIMO_PIANO, eventi._FOCUS, eventi._POSIZIONE, eventi._SELEZIONE_TESTO} | eventi._CAMBI
             | {eventi.IA2_CURSORE, eventi.IA2_SELEZIONE_TESTO})
    assert presi == utili


def test_il_cursore_di_iaccessible2_vale_come_quello_classico(eventi):
    # LibreOffice non manda gli eventi classici del cursore: solo quelli di IAccessible2.
    s = _segnali(eventi)
    for tipo in (eventi.IA2_CURSORE, eventi.IA2_SELEZIONE_TESTO):
        s._uno(tipo, 0, -4, -1124, time.perf_counter())
    assert s.detti == ["cursore", "cursore"]


def test_si_ricorda_l_ultimo_focus_classico(eventi, monkeypatch):
    monkeypatch.setattr(eventi, "ultimo_focus_classico", None)
    s = _segnali(eventi)
    s.evento(eventi._FOCUS, 7, -4, -1124)
    s.evento(eventi._SELEZIONE, 8, -4, 3)            # non è un focus: non cambia
    assert eventi.ultimo_focus_classico[:3] == (7, -4, -1124)


def test_il_testo_di_un_area_viva_senza_nome_e_quello_che_contiene(eventi):
    figli = [SimpleNamespace(CachedName=n) for n in ("Nuovo", " messaggio ", "Nuovo", "")]
    dentro = SimpleNamespace(Length=len(figli), GetElement=lambda i: figli[i])
    vuota = SimpleNamespace(CachedName="", FindAllBuildCache=lambda scope, cond, cache: dentro)
    assert eventi._testo_di(vuota, None, None) == "Nuovo messaggio"
    assert eventi._testo_di(SimpleNamespace(CachedName=" Salvato "), None, None) == "Salvato"


# --- lavori lunghi del lettore in sottofondo -----------------------------------------------------

@pytest.fixture
def finto(lettore_finto, monkeypatch):
    modulo = pytest.importorskip("grillo.lettore")
    l = lettore_finto
    l._q, l._richiesta, l._gen_finestra, l._cerca, l._scrivo = queue.Queue(), 0, 0, "", "cerca"
    l._trovati, l._trovato = [], 0
    l.tasti = SimpleNamespace(cattura=None)
    l.voce.origine = None
    monkeypatch.setattr(modulo, "user32", SimpleNamespace(GetForegroundWindow=lambda: 42))
    monkeypatch.setattr(modulo, "_titolo", lambda hwnd: "Documenti")
    return modulo, l


def _prossimo(l, attesa=5.0):
    ev = l._q.get(timeout=attesa)
    getattr(l, "_" + ev[0])(*ev[1:])
    return ev


def test_leggere_tutta_la_finestra_non_ferma_il_lettore(finto, monkeypatch):
    modulo, l = finto

    def lenta(hwnd):
        time.sleep(0.3)  # una cartella con migliaia di file
        return [{"nome": f"file {i}", "tipo": 50007} for i in range(5)]

    monkeypatch.setattr(modulo.eventi, "discendenti", lenta)
    monkeypatch.setattr(modulo, "frase", lambda d: d["nome"])
    inizio = time.perf_counter()
    modulo.Lettore.leggi_finestra(l)
    assert time.perf_counter() - inizio < 0.2       # il thread del lettore è già libero
    assert l.voce.detto == ["Documenti"]
    assert _prossimo(l)[0] == "finestra_letta"
    assert l.voce.detto == ["Documenti"] + [f"file {i}" for i in range(5)]


def test_una_finestra_letta_dopo_un_altra_richiesta_non_si_dice(finto, monkeypatch):
    modulo, l = finto
    monkeypatch.setattr(modulo.eventi, "discendenti", lambda hwnd: [{"nome": "vecchio", "tipo": 50000}] * 3)
    monkeypatch.setattr(modulo, "frase", lambda d: d["nome"])
    modulo.Lettore.leggi_finestra(l)
    l._richiesta += 1                                # intanto l'utente ha chiesto altro
    _prossimo(l)
    assert l.voce.detto == ["Documenti"]


def test_la_ricerca_si_fa_in_sottofondo_e_poi_si_dice(finto, monkeypatch):
    modulo, l = finto
    trovato = object()

    def cerca(hwnd, testo):
        time.sleep(0.3)
        return [trovato] if testo == "salva" else []

    monkeypatch.setattr(modulo.eventi, "cerca", cerca)
    monkeypatch.setattr(modulo.eventi, "descrivi", lambda el: {"nome": "Salva"})
    monkeypatch.setattr(modulo, "frase", lambda d: d["nome"])
    l._cerca = "salva"
    inizio = time.perf_counter()
    modulo.Lettore._cattura(l, 0x0D, "", time.perf_counter())
    assert time.perf_counter() - inizio < 0.2
    _prossimo(l)
    assert l._nav is trovato and l.voce.detto[-1] == "Salva, 1 di 1"
    l._cerca = "niente"
    modulo.Lettore._cattura(l, 0x0D, "", time.perf_counter())
    _prossimo(l)
    assert l.voce.detto[-1] == "Nessun elemento con niente"


# --- il nucleo passa dalla coda del lettore ---------------------------------------------------------

@pytest.fixture
def nucleo():
    modulo = pytest.importorskip("grillo.nucleo")
    chiusi = []
    l = SimpleNamespace(_q=queue.Queue(), chiudendo=threading.Event(), voce=SimpleNamespace(),
                        chiudi=lambda da_fuori=False: chiusi.append(da_fuori))
    n = modulo.Nucleo.__new__(modulo.Nucleo)
    n.l = l
    return modulo, n, chiusi


def test_le_impostazioni_cambiate_vanno_nel_thread_del_lettore(nucleo):
    modulo, n, chiusi = nucleo
    n._messaggio({"t": "impostazioni_cambiate", "chiavi": ["tastiera.eco_parole"]}, b"")
    assert n.l._q.get_nowait() == ("impostazioni_cambiate", {"tastiera.eco_parole"})


def test_esci_passa_dalla_coda_e_non_chiude_due_volte(nucleo):
    modulo, n, chiusi = nucleo
    threading.Timer(0.05, n.l.chiudendo.set).start()  # il thread del lettore prende «esci»
    n._messaggio({"t": "esci"}, b"")
    assert n.l._q.get_nowait() == ("esci",) and chiusi == []


def test_esci_chiude_da_fuori_se_il_lettore_e_fermo(nucleo, monkeypatch):
    modulo, n, chiusi = nucleo
    monkeypatch.setattr(modulo, "ESCI_ENTRO", 0.05)
    n._messaggio({"t": "esci"}, b"")
    assert chiusi == [True]


def test_il_lettore_applica_le_impostazioni_cambiate(lettore_finto, impostazioni_tmp):
    impostazioni_tmp.imposta("tastiera.eco_parole", not lettore_finto.eco_parole)
    lettore_finto._impostazioni_cambiate({"tastiera.eco_parole"})
    assert lettore_finto.eco_parole == impostazioni_tmp.valore("tastiera.eco_parole")


def test_chiudere_due_volte_non_rifa_niente(lettore_finto):
    lettore_finto.chiudendo = threading.Event()
    lettore_finto.chiudendo.set()
    lettore_finto.chiudi(da_fuori=True)  # senza ricevitori né tasti: se ci arrivasse, solleverebbe
    assert lettore_finto.voce.detto == []


# --- la guardia del gancio della tastiera ------------------------------------------------------------

@pytest.fixture
def tasti_mod():
    return pytest.importorskip("grillo.tasti")


def _tasti_finti(tasti_mod):
    t = tasti_mod.Tasti.__new__(tasti_mod.Tasti)
    t.ok, t.visti, t._rimesso_a = True, 0, 0.0
    return t


def test_il_gancio_e_staccato_se_la_tastiera_manda_tasti_che_non_vede(tasti_mod):
    t, adesso = _tasti_finti(tasti_mod), 1000.0
    assert t.staccato(4, 0, adesso)                 # due tasti dalla tastiera, nessuno al gancio
    assert not t.staccato(4, 4, adesso)             # il gancio li ha visti
    assert not t.staccato(2, 0, adesso)             # un tasto solo, magari a cavallo di due controlli
    assert not t.staccato(0, 0, adesso)             # nessuno scrive
    t._rimesso_a = adesso - 2                       # appena rimesso: si aspetta
    assert not t.staccato(4, 0, adesso)


def _guardia(guardia, tasti_mod, rimessi):
    g = guardia.Guardia.__new__(guardia.Guardia)
    g.grezzi = 0
    g._conti = guardia.collections.deque(maxlen=3)
    t = _tasti_finti(tasti_mod)
    t.rimetti = lambda: rimessi.append(1)
    g.tasti = t
    return g, t


def _secondo(g, t, grezzi, visti):
    """Un secondo di tastiera: tanti eventi dal raw input e tanti visti dal gancio, poi il controllo."""
    g.grezzi += grezzi
    t.visti += visti
    return g.controlla()


def test_la_guardia_rimette_il_gancio_mentre_si_scrive_e_una_volta_sola(tasti_mod, monkeypatch):
    guardia = pytest.importorskip("grillo.guardia_tasti")
    monkeypatch.setattr(guardia, "primo_piano_normale", lambda: True)
    rimessi = []
    g, t = _guardia(guardia, tasti_mod, rimessi)
    for _ in range(5):
        assert not _secondo(g, t, 6, 6)             # si scrive, e il gancio sente tutto
    _secondo(g, t, 6, 0)                            # Windows lo stacca: si continua a scrivere
    assert _secondo(g, t, 6, 0) and rimessi == [1]  # dopo due secondi, mentre si scrive ancora
    for _ in range(30):
        _secondo(g, t, 0, 0)                        # nessuno scrive più: niente da rimettere
    assert rimessi == [1]


def test_la_guardia_non_rimette_il_gancio_con_un_amministratore_davanti(tasti_mod, monkeypatch):
    guardia = pytest.importorskip("grillo.guardia_tasti")
    monkeypatch.setattr(guardia, "primo_piano_normale", lambda: False)
    rimessi = []
    g, t = _guardia(guardia, tasti_mod, rimessi)
    for _ in range(5):
        _secondo(g, t, 6, 0)
    assert rimessi == []


def test_il_primo_piano_si_controlla_senza_errori():
    guardia = pytest.importorskip("grillo.guardia_tasti")
    assert guardia.primo_piano_normale() in (True, False)


def test_il_gancio_si_rimette_davvero(tasti_mod, impostazioni_tmp):
    t = tasti_mod.Tasti(lambda vk, ch: None, lambda *a: None)
    try:
        assert t.pronto.wait(5)
        if not t.ok:
            pytest.skip("senza una scrivania Windows non dà il gancio della tastiera")
        prima = t._h
        t.rimetti()
        fine = time.monotonic() + 5
        while t._h == prima and time.monotonic() < fine:
            time.sleep(0.02)
        assert t._h and t._h != prima and t._da_dire
    finally:
        t.chiudi()


# --- il battito verso il supervisore -------------------------------------------------------------------

@pytest.fixture
def supervisore(monkeypatch):
    modulo = pytest.importorskip("grillo.supervisore")
    s = modulo.Supervisore.__new__(modulo.Supervisore)
    s.esci = threading.Event()
    s._giro_a = time.monotonic()
    uccisi = []
    f = modulo.Figlio("nucleo")
    f.processo = SimpleNamespace(poll=lambda: None, kill=lambda: uccisi.append(1))
    s.figli = {"nucleo": f}
    return modulo, s, f, uccisi


def test_il_battito_si_segna(supervisore):
    modulo, s, f, uccisi = supervisore
    s._messaggio("nucleo", {"t": "vivo"}, b"")
    assert time.monotonic() - f.battito < 1


def test_il_lettore_fermo_si_ferma_per_riavviarlo(supervisore):
    modulo, s, f, uccisi = supervisore
    f.battito = time.monotonic() - modulo.BLOCCATO - 1
    s._guarda()
    assert uccisi == [1] and f.battito == 0.0
    s._guarda()                                     # niente battiti dal nuovo: niente da controllare
    assert uccisi == [1]


def test_il_lettore_che_batte_resta(supervisore):
    modulo, s, f, uccisi = supervisore
    f.battito = time.monotonic() - 1
    s._guarda()
    assert uccisi == []


def test_dopo_la_sospensione_del_pc_il_lettore_non_si_ferma(supervisore):
    modulo, s, f, uccisi = supervisore
    f.battito = time.monotonic() - 3600             # un'ora di sospensione: battiti vecchi per tutti
    s._giro_a = time.monotonic() - 3600
    s._guarda()
    assert uccisi == [] and time.monotonic() - f.battito < 1



def test_il_cursore_di_iaccessible2_di_un_app_dietro_non_conta(eventi, monkeypatch):
    # Chrome o Firefox in secondo piano mandano 0x11B anche loro: non devono far leggere l'app davanti.
    s = _segnali(eventi)
    monkeypatch.setattr(eventi, "_nella_finestra_davanti", lambda hwnd: hwnd == 1)
    s.evento(eventi.IA2_CURSORE, 2, -4, 5)
    assert s._coda.empty()
    s.evento(eventi.IA2_CURSORE, 1, -4, 5)
    assert s._coda.qsize() == 1
