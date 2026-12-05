# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della modalità touchpad: ripristino dei gesti di Windows, disponibilità, decodifica delle
dita e il collegamento col lettore. Senza hardware: user32 e SystemParametersInfo sono finti, e
nessun hook del mouse o Raw Input vero viene installato.

Si lanciano su Windows (python -m pytest tests/test_touchpad_windows.py); altrove si saltano.
"""

import ctypes
import json
import queue
import sys
import threading
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

GESTI = ("tapEnabled", "tapAndDragEnabled", "twoFingerTapEnabled", "panEnabled", "zoomEnabled")


@pytest.fixture
def tp(tmp_path, monkeypatch):
    """Il modulo touchpad con il file di ripristino in tmp_path."""
    modulo = pytest.importorskip("grillo.touchpad")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return modulo


class User32Finto:
    """SystemParametersInfoW con un touchpad finto, e quanto basta del thread (finestra, Raw Input,
    hook del mouse, coda dei messaggi) per farlo girare senza toccare niente di vero."""

    def __init__(self, modulo, presente=True, get_ok=True):
        self.stato = modulo.TOUCHPAD_PARAMETERS()
        self.stato.versionNumber = 1
        self.stato.touchpadPresent = int(presente)
        for n in GESTI:
            setattr(self.stato, n, 1)
        self.get_ok = get_ok
        self.set_ok = True
        self.hook_lento: threading.Event | None = None  # se c'è, SetWindowsHookExW aspetta che la si accenda
        self.quit_perso = False  # PostThreadMessageW che non arriva (coda del thread non ancora creata)
        self.set = []            # i valori dei gesti a ogni SET
        self.hook = None         # la funzione del hook del mouse, se installato
        self.hook_ok = True
        self.tolti = []          # hook tolti
        self.raw = []            # dwFlags di ogni RegisterRawInputDevices
        self.distrutte = []
        self.code: dict[int, queue.Queue] = {}  # la coda dei messaggi di ogni thread
        self._lock = threading.Lock()
        self.thread_hook = self.thread_raw = None  # in che thread si installa il hook, si registra Raw Input

    def coda(self, tid):
        with self._lock:
            return self.code.setdefault(tid, queue.Queue())

    def SystemParametersInfoW(self, azione, dim, ptr, fl):
        p = ptr._obj
        if azione == 0xAE:
            if not self.get_ok:
                return 0
            ctypes.memmove(ctypes.addressof(p), ctypes.addressof(self.stato), ctypes.sizeof(p))
            return 1
        if azione == 0xAF:
            if not self.set_ok:
                return 0
            ctypes.memmove(ctypes.addressof(self.stato), ctypes.addressof(p), ctypes.sizeof(p))
            self.set.append({n: getattr(p, n) for n in GESTI})
            return 1
        raise AssertionError(hex(azione))

    def gesti(self):
        return {n: getattr(self.stato, n) for n in GESTI}

    # il thread del touchpad
    def CreateWindowExW(self, *a):
        return 99

    def DestroyWindow(self, h):
        self.distrutte.append(h)
        return 1

    def RegisterRawInputDevices(self, arr, n, dim):
        self.raw.append(arr[0].dwFlags)
        self.thread_raw = self.thread_raw or threading.get_native_id()
        return 1

    def SetWindowsHookExW(self, quale, proc, hmod, tid):
        assert quale == 14  # WH_MOUSE_LL
        if self.hook_lento is not None:
            assert self.hook_lento.wait(10)
        if not self.hook_ok:
            return None
        self.hook, self.thread_hook = proc, threading.get_native_id()
        return 1234

    def UnhookWindowsHookEx(self, h):
        self.tolti.append(h)
        return 1

    def CallNextHookEx(self, h, code, wparam, lparam):
        return 0

    def GetMessageW(self, msg, h, a, b):
        cosa = self.coda(threading.get_native_id()).get(timeout=5)
        if cosa == "errore":
            raise RuntimeError("caduta finta")
        return 0  # WM_QUIT

    def DispatchMessageW(self, msg):
        return 0

    def PostThreadMessageW(self, tid, msg, w, l):
        if self.quit_perso:
            return 0
        self.coda(tid).put("quit")
        return 1

    def PeekMessageW(self, msg, h, a, b, togli):
        return 0


@pytest.fixture
def finto(tp, monkeypatch):
    u = User32Finto(tp)
    monkeypatch.setattr(tp, "user32", u)
    monkeypatch.setattr(tp, "kernel32", SimpleNamespace(GetModuleHandleW=lambda nome: 1))
    return u


def mouse(flags=0):
    """Un MSLLHOOKSTRUCT (pt, mouseData, flags, time, extra) e il suo indirizzo, come lo passa Windows."""
    from ctypes import wintypes

    class MSLL(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long), ("dati", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_void_p)]
    m = MSLL(0, 0, 0, flags, 0, None)
    mouse.vivi.append(m)
    return ctypes.addressof(m)


mouse.vivi = []


# --- il file di ripristino ---

def test_ripristino_dopo_una_caduta(tp, finto):
    tp._spegni_gesti()                      # quello che fa «accendi»: salva, poi spegne
    assert tp._file().exists()
    assert finto.gesti() == dict.fromkeys(GESTI, 0)
    finto.set.clear()
    # Grillo cade qui. Al prossimo avvio:
    assert tp.ripristina_se_serve() is True
    assert finto.set == [dict.fromkeys(GESTI, 1)]
    assert not tp._file().exists()


def test_il_ripristino_rimette_solo_i_gesti_salvati(tp, finto):
    finto.stato.zoomEnabled = 0             # spento già prima: resta spento
    finto.stato.cursorSpeed = 7
    tp._spegni_gesti()
    finto.stato.cursorSpeed = 12            # cambiato dall'utente nel frattempo: non si tocca
    tp.ripristina_se_serve()
    assert finto.gesti() == {**dict.fromkeys(GESTI, 1), "zoomEnabled": 0}
    assert finto.stato.cursorSpeed == 12


def test_niente_file_niente_ripristino(tp, finto):
    assert tp.ripristina_se_serve() is False
    assert finto.set == []


def test_un_file_rovinato_si_toglie(tp, finto):
    tp._file().parent.mkdir(parents=True, exist_ok=True)
    tp._file().write_text("{non è json", encoding="utf-8")
    assert tp.ripristina_se_serve() is False
    assert not tp._file().exists() and finto.set == []


def test_se_windows_non_risponde_il_file_resta(tp, finto):
    tp._spegni_gesti()
    finto.get_ok = False
    assert tp.ripristina_se_serve() is False
    assert tp._file().exists()               # si riprova al prossimo avvio


# --- disponibile ---

def test_disponibile_su_windows_10(language, tp, finto, monkeypatch):
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(build=19045))
    assert tp.disponibile() == _("Touchpad mode needs Windows 11")
    if language == "it":  # ancora
        assert tp.disponibile() == "La modalità touchpad vuole Windows 11"


def test_disponibile_senza_touchpad_di_precisione(language, tp, monkeypatch):
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(build=22631))
    frase = _("No precision touchpad: use the rotor from the keyboard")
    if language == "it":  # ancora
        assert frase == "Nessun touchpad di precisione: il rotore si usa da tastiera"
    monkeypatch.setattr(tp, "user32", User32Finto(tp, presente=False))
    assert tp.disponibile() == frase
    monkeypatch.setattr(tp, "user32", User32Finto(tp, get_ok=False))
    assert tp.disponibile() == frase
    monkeypatch.setattr(tp, "user32", User32Finto(tp))
    assert tp.disponibile() is None


def test_la_struttura_e_quella_di_windows(tp):
    assert ctypes.sizeof(tp.TOUCHPAD_PARAMETERS) == 44
    assert ctypes.sizeof(tp.HIDP_VALUE_CAPS) == 72
    assert ctypes.sizeof(tp.HIDP_CAPS) == 64


# --- la decodifica (parte pura: valori già estratti dal rapporto -> dita) ---

LIM = (0, 1000, 0, 500)   # x min, x max, y min, y max


def C(tp, id, punta, x, y, lim=LIM):
    return tp.Contatto(id, punta, x, y, lim)


def test_decodifica_un_rapporto_con_due_dita(tp):
    m = tp.Montaggio()
    assert m.rapporto(2, [C(tp, 0, True, 250, 100), C(tp, 1, True, 1000, 500)]) == {0: (0.25, 0.2), 1: (1.0, 1.0)}


def test_decodifica_i_limiti_logici_non_partono_da_zero(tp):
    m = tp.Montaggio()
    assert m.rapporto(1, [C(tp, 3, True, 150, 300, (100, 300, 200, 400))]) == {3: (0.25, 0.5)}
    # fuori dai limiti (succede ai bordi): si tiene dentro 0..1
    assert m.rapporto(1, [C(tp, 3, True, 50, 900, (100, 300, 200, 400))]) == {3: (0.0, 1.0)}


def test_decodifica_il_dito_sollevato_non_c_e_e_alla_fine_il_quadro_e_vuoto(tp):
    m = tp.Montaggio()
    assert m.rapporto(2, [C(tp, 0, True, 0, 0), C(tp, 1, False, 500, 250)]) == {0: (0.0, 0.0)}
    assert m.rapporto(1, [C(tp, 0, False, 0, 0)]) == {}


def test_decodifica_gli_spazi_oltre_il_conteggio_si_ignorano(tp):
    # un rapporto con cinque collezioni-dito ma un solo contatto: le altre hanno valori a caso
    m = tp.Montaggio()
    resto = [C(tp, 7, True, 900, 400) for _ in range(4)]
    assert m.rapporto(1, [C(tp, 2, True, 500, 250)] + resto) == {2: (0.5, 0.5)}


def test_decodifica_modo_ibrido_un_quadro_in_due_rapporti(tp):
    # cinque dita su un touchpad che ne manda due per rapporto: tre rapporti, il conteggio solo nel primo
    m = tp.Montaggio()
    assert m.rapporto(3, [C(tp, 0, True, 0, 0), C(tp, 1, True, 1000, 0)]) is None
    assert m.rapporto(0, [C(tp, 2, True, 0, 500), C(tp, 9, True, 1, 1)]) == {
        0: (0.0, 0.0), 1: (1.0, 0.0), 2: (0.0, 1.0)}


def test_decodifica_un_rapporto_di_continuazione_spaiato_si_butta(tp):
    m = tp.Montaggio()
    assert m.rapporto(0, [C(tp, 0, True, 0, 0)]) is None
    # e un quadro nuovo che arriva prima della fine di quello vecchio lo sostituisce
    assert m.rapporto(3, [C(tp, 0, True, 0, 0)]) is None
    assert m.rapporto(1, [C(tp, 5, True, 1000, 500)]) == {5: (1.0, 1.0)}


def test_decodifica_senza_conteggio_ogni_rapporto_e_un_quadro(tp):
    m = tp.Montaggio()
    assert m.rapporto(None, [C(tp, 0, True, 500, 0), C(tp, 1, False, 0, 0)]) == {0: (0.5, 0.0)}


def test_decodifica_un_contatto_senza_fiducia_non_e_un_dito(tp):
    m = tp.Montaggio()
    palmo = tp.Contatto(1, True, 500, 250, LIM, fiducia=False)
    assert m.rapporto(2, [C(tp, 0, True, 0, 0), palmo]) == {0: (0.0, 0.0)}


def test_decodifica_limiti_rovinati_non_dividono_per_zero(tp):
    m = tp.Montaggio()
    assert m.rapporto(1, [C(tp, 0, True, 5, 5, (10, 10, 0, 0))]) == {0: (0.0, 0.0)}


# --- accendi e spegni (thread con user32 finto) ---

def test_accendi_spegne_i_gesti_e_blocca_il_mouse_spegni_rimette(tp, finto):
    t = tp.Touchpad(lambda d, t: None)
    t.accendi()
    try:
        assert t.attivo
        assert finto.gesti() == dict.fromkeys(GESTI, 0) and tp._file().exists()
        assert finto.raw == [0x100]                            # RIDEV_INPUTSINK
        assert finto.hook(0, 0x0201, mouse()) == 1             # un clic: fermo
        assert finto.hook(0, 0x0201, mouse(flags=0x1)) == 0    # un clic mandato da un programma (Grillo): passa
    finally:
        t.spegni()
    assert not t.attivo
    assert finto.gesti() == dict.fromkeys(GESTI, 1) and not tp._file().exists()
    assert finto.tolti == [1234] and finto.raw[-1] == 0x1      # hook tolto, Raw Input via (RIDEV_REMOVE)
    assert finto.distrutte == [99]
    assert finto.hook(0, 0x0201, mouse()) == 0                 # e se Windows lo chiamasse ancora: passa


def test_spegni_due_volte_non_rompe(tp, finto):
    t = tp.Touchpad(lambda d, t: None)
    t.accendi()
    t.spegni()
    t.spegni()
    assert len(finto.set) == 2                                 # uno per spegnere, uno per rimettere


def test_se_il_hook_non_parte_tutto_torna_com_era(tp, finto):
    finto.hook_ok = False
    t = tp.Touchpad(lambda d, t: None)
    with pytest.raises(OSError):
        t.accendi()
    assert not t.attivo
    assert finto.gesti() == dict.fromkeys(GESTI, 1) and not tp._file().exists()
    assert finto.raw == [0x100, 0x1] and finto.distrutte == [99]


def test_thread_lento_e_quit_perso_il_mouse_non_resta_fermo(tp, finto, monkeypatch):
    monkeypatch.setattr(tp, "_ATTESA", 0.1)
    finto.hook_lento, finto.quit_perso = threading.Event(), True
    t = tp.Touchpad(lambda d, t: None)
    th = []
    vero_thread = threading.Thread

    def thread(*a, **k):
        th.append(vero_thread(*a, **k))
        return th[-1]

    monkeypatch.setattr(tp.threading, "Thread", thread)
    with pytest.raises(OSError):
        t.accendi()                                            # non ha aspettato il hook: già spento
    assert finto.gesti() == dict.fromkeys(GESTI, 1)
    finto.hook_lento.set()                                     # il hook arriva adesso, e il WM_QUIT è perso
    for x in th:                                               # il thread del touchpad e quello del hook
        x.join(5)
        assert not x.is_alive()
    assert not t.attivo and finto.tolti == [1234] and finto.raw == [0x100, 0x1]


def test_ripristino_vecchio_non_riuscito_la_modalita_non_parte(tp, finto):
    tp._spegni_gesti()                                         # Grillo cade: nel file i gesti veri (accesi)
    finto.set_ok = False                                       # e al riavvio il ripristino non riesce
    t = tp.Touchpad(lambda d, t: None)
    with pytest.raises(OSError):
        t.accendi()
    assert json.loads(tp._file().read_text(encoding="utf-8")) == dict.fromkeys(GESTI, True)
    assert finto.hook is None


def test_se_il_thread_cade_si_rimette_tutto_e_lo_si_dice(tp, finto):
    caduto = threading.Event()
    t = tp.Touchpad(lambda d, t: None, su_caduta=caduto.set)
    t.accendi()
    topo = t._thread_topo
    finto.coda(t._thread.native_id).put("errore")
    assert caduto.wait(5)
    topo.join(5)
    assert not topo.is_alive()
    assert not t.attivo
    assert finto.gesti() == dict.fromkeys(GESTI, 1) and not tp._file().exists()
    assert finto.tolti == [1234]
    t.spegni()                                                 # dopo la caduta: niente di doppio
    assert len(finto.set) == 2


def test_il_hook_del_mouse_ha_un_thread_suo(tp, finto):
    # Il thread del hook fa solo GetMessage: la decodifica (Raw Input) sta nell'altro e non lo rallenta.
    t = tp.Touchpad(lambda d, t: None)
    t.accendi()
    touchpad, topo = t._thread, t._thread_topo
    try:
        assert finto.thread_raw == touchpad.native_id
        assert finto.thread_hook == topo.native_id != touchpad.native_id
    finally:
        t.spegni()
    assert not touchpad.is_alive() and not topo.is_alive()
    assert finto.tolti == [1234] and finto.raw[-1] == 0x1


def test_se_il_thread_del_hook_cade_si_spegne_tutto(tp, finto):
    caduto = threading.Event()
    t = tp.Touchpad(lambda d, t: None, su_caduta=caduto.set)
    t.accendi()
    touchpad, topo = t._thread, t._thread_topo
    finto.coda(topo.native_id).put("errore")
    assert caduto.wait(5)
    touchpad.join(5)
    assert not t.attivo and not touchpad.is_alive() and not topo.is_alive()
    assert finto.tolti == [1234] and finto.raw[-1] == 0x1 and finto.distrutte == [99]
    assert finto.gesti() == dict.fromkeys(GESTI, 1) and not tp._file().exists()
    t.spegni()
    assert len(finto.set) == 2


# --- il lettore ---

class TouchpadFinto:
    def __init__(self, su_dita, su_caduta=None):
        self.su_dita, self.su_caduta = su_dita, su_caduta
        self.attivo = False
        self.spento = 0

    def accendi(self):
        self.attivo = True

    def spegni(self):
        self.attivo = False
        self.spento += 1


@pytest.fixture
def lettore_tp(lettore_finto, monkeypatch):
    lettore = pytest.importorskip("grillo.lettore")
    monkeypatch.setattr(lettore.touchpad, "disponibile", lambda: None)
    monkeypatch.setattr(lettore.touchpad, "Touchpad", TouchpadFinto)
    l = lettore_finto
    l.touchpad, l._gesti = None, None
    l.tasti = SimpleNamespace(su_esc=None, chiudi=lambda: None, _giu=set())
    l.comandi = lettore.comandi.attivi({})
    l.voce.suono = lambda nome: l.voce.detto.append(f"[{nome}]")
    l.voce.taci = lambda: l.voce.detto.append("[taci]")
    l._q = queue.Queue()
    return l


def _svuota(l):
    while not l._q.empty():
        ev = l._q.get_nowait()
        getattr(l, "_" + ev[0])(*ev[1:])


def test_la_modalita_touchpad_entra_ed_esce_con_lo_stesso_tasto(language, lettore_tp):
    l = lettore_tp
    l.modalita_touchpad()
    assert l.touchpad.attivo and l.tasti.su_esc is not None
    assert l.voce.detto[0] == _("Rotor on the touchpad, the mouse is frozen too. Esc to leave")
    if language == "it":  # ancora
        assert l.voce.detto[0] == "Rotore sul touchpad, anche il mouse è fermo. Esc per uscire"
    tp = l.touchpad
    l.modalita_touchpad()
    assert tp.spento == 1 and l.touchpad is None and l.tasti.su_esc is None
    assert l.voce.detto[-1] == _("Normal touchpad")
    if language == "it":  # ancora
        assert l.voce.detto[-1] == "Touchpad normale"


def test_la_modalita_touchpad_esce_con_esc(language, lettore_tp):
    l = lettore_tp
    l.modalita_touchpad()
    tp = l.touchpad
    l.tasti.su_esc()                         # dal thread del hook: il mouse si sblocca subito, il resto in coda
    assert not tp.attivo and tp.spento == 0
    _svuota(l)
    assert tp.spento == 1 and l.touchpad is None and l.tasti.su_esc is None
    assert l.voce.detto[-1] == _("Normal touchpad")
    if language == "it":  # ancora
        assert l.voce.detto[-1] == "Touchpad normale"


def test_grillo_maiuscolo_t_sblocca_il_mouse_gia_dal_hook(language, lettore_tp):
    # Il thread del lettore può essere fermo (UI Automation su un'app appesa): il mouse non deve aspettarlo.
    l = lettore_tp
    l.modalita_touchpad()
    tp = l.touchpad
    l._su_comando(False, False, 0x27, True)  # un altro comando: la modalità resta
    assert tp.attivo
    l._su_comando(False, True, 0x54, False)  # Grillo+Maiuscolo+T, dal thread del hook
    assert not tp.attivo and tp.spento == 0
    _svuota(l)
    assert tp.spento == 1 and l.touchpad is None
    assert l.voce.detto[-1] == _("Normal touchpad")
    if language == "it":  # ancora
        assert l.voce.detto[-1] == "Touchpad normale"


def test_senza_modalita_touchpad_il_comando_va_solo_in_coda(lettore_tp):
    l = lettore_tp
    l._su_comando(False, True, 0x54, False)
    ev = l._q.get_nowait()
    assert ev[:4] == ("comando", False, True, 0x54) and ev[5] is False and l._q.empty()


def test_la_modalita_touchpad_esce_se_il_thread_cade(language, lettore_tp):
    l = lettore_tp
    l.modalita_touchpad()
    tp = l.touchpad
    tp.attivo = False                        # il touchpad ha già rimesso tutto da sé
    tp.su_caduta()
    _svuota(l)
    assert l.touchpad is None and l.tasti.su_esc is None and tp.spento == 1
    assert l.voce.detto[-1] == _("Normal touchpad")
    if language == "it":  # ancora
        assert l.voce.detto[-1] == "Touchpad normale"


def test_un_esc_o_una_caduta_di_una_volta_vecchia_non_spegne_la_nuova(lettore_tp):
    l = lettore_tp
    l.modalita_touchpad()
    vecchio, esc_vecchio = l.touchpad, l.tasti.su_esc
    l.modalita_touchpad()                    # esce
    l.modalita_touchpad()                    # e rientra
    nuovo = l.touchpad
    vecchio.su_caduta()
    esc_vecchio()
    _svuota(l)
    assert l.touchpad is nuovo and nuovo.spento == 0


def test_chiudere_il_lettore_spegne_il_touchpad(lettore_tp):
    l = lettore_tp
    l.modalita_touchpad()
    tp = l.touchpad
    l.ricevitori = SimpleNamespace(chiudi=lambda: None)
    l.voce.aspetta = lambda s: None
    l.chiuso = threading.Event()
    l.chiudendo = threading.Event()
    l.chiudi(da_fuori=True)
    assert tp.spento == 1 and l.touchpad is None


def test_la_modalita_touchpad_non_disponibile_lo_dice(language, lettore_tp, monkeypatch):
    lettore = pytest.importorskip("grillo.lettore")
    monkeypatch.setattr(lettore.touchpad, "disponibile", lambda: _("Touchpad mode needs Windows 11"))
    lettore_tp.modalita_touchpad()
    assert lettore_tp.voce.detto == [_("Touchpad mode needs Windows 11")] and lettore_tp.touchpad is None
    if language == "it":  # ancora
        assert lettore_tp.voce.detto == ["La modalità touchpad vuole Windows 11"]


def test_la_modalita_touchpad_che_non_parte_lo_dice(language, lettore_tp, monkeypatch):
    lettore = pytest.importorskip("grillo.lettore")

    class Rotto(TouchpadFinto):
        def accendi(self):
            raise OSError("niente hook")

    monkeypatch.setattr(lettore.touchpad, "Touchpad", Rotto)
    lettore_tp.modalita_touchpad()
    assert lettore_tp.voce.detto == [_("Touchpad mode did not start")]
    if language == "it":  # ancora
        assert lettore_tp.voce.detto == ["La modalità touchpad non è partita"]
    assert lettore_tp.touchpad is None and lettore_tp.tasti.su_esc is None


def test_le_dita_passano_dalla_coda_e_diventano_gesti(lettore_tp, monkeypatch):
    l = lettore_tp
    fatti = []
    for nome in ("rotore_destra", "rotore_sinistra", "rotore_su", "rotore_giu", "oggetto_successivo",
                 "oggetto_precedente", "oggetto_attiva"):
        monkeypatch.setattr(l, nome, lambda nome=nome: fatti.append(nome), raising=False)
    l.contesto_rotore = lambda: "altro"
    l.modalita_touchpad()
    # un dito che scorre verso destra, dal thread del touchpad: in coda, non subito
    l.touchpad.su_dita({0: (0.2, 0.5)}, 1.0)
    l.touchpad.su_dita({0: (0.6, 0.5)}, 1.1)
    l.touchpad.su_dita({}, 1.2)
    assert fatti == []
    _svuota(l)
    assert fatti == ["oggetto_successivo"]
    for nome in ("gira+", "gira-", "su", "giu", "sinistra", "doppio_tocco"):
        l._gesto(nome)
    assert fatti[1:] == ["rotore_destra", "rotore_sinistra", "rotore_su", "rotore_giu", "oggetto_precedente",
                         "oggetto_attiva"]
    l._gesto("tocco_due")
    assert l.voce.detto[-1] == "[taci]"


def test_nella_pagina_i_gesti_sono_le_frecce_e_invio_della_navigazione(lettore_tp, monkeypatch):
    l = lettore_tp
    rapidi = []
    monkeypatch.setattr(l, "_rapido", lambda ca, m, vk, t: rapidi.append((ca, m, vk)), raising=False)
    l.contesto_rotore = lambda: "web"
    for nome in ("destra", "sinistra", "doppio_tocco"):
        l._gesto(nome)
    assert rapidi == [(False, False, 0x28), (False, False, 0x26), (False, False, 0x0D)]


# --- Esc al lettore solo mentre la modalità è accesa (tasti.py) ---

def test_esc_va_al_lettore_solo_se_chiesto(monkeypatch):
    modulo = pytest.importorskip("grillo.tasti")
    t = modulo.Tasti.__new__(modulo.Tasti)
    passati, esc = [], []
    t.su_tasto = lambda vk, ch: passati.append(vk)
    t.su_comando = lambda *a: None
    t.su_rapido, t.rapidi, t.anche_finti, t.cattura, t.su_rilascio, t.su_esc = None, None, False, None, None, None
    t.grillo, t.nome_grillo = modulo.TASTI_GRILLO["ins"]
    t._giu, t._grillo, t._usato, t._mangiati, t._ultimo_colpo, t._lascia = set(), 0, False, set(), (0, 0.0), 0
    monkeypatch.setattr(t, "_carattere", lambda vk, scan: "")

    def premi(vk, giu=True):
        return t._tasto(giu, SimpleNamespace(vk=vk, flags=0, scan=0))

    assert not premi(0x1B) and not premi(0x1B, False)          # senza modalità: Esc passa
    t.su_esc = lambda: esc.append(1)
    assert premi(0x1B) and premi(0x1B, False)                  # mangiato, anche il rilascio
    assert esc == [1]
    assert not premi(0x41) and not premi(0x41, False)          # gli altri tasti passano
    premi(0x11)
    assert not premi(0x1B)                                     # Ctrl+Esc è di Windows
    assert esc == [1]


# --- il ripristino all'avvio del lettore e dal supervisore ---

def test_il_lettore_rimette_il_touchpad_prima_di_partire(monkeypatch):
    lettore = pytest.importorskip("grillo.lettore")
    fatti = []

    class Fermo(Exception):
        pass

    def nuovo_lettore(*a, **k):
        fatti.append("lettore")
        raise Fermo

    kernel32 = SimpleNamespace(CreateMutexW=lambda *a: 1)
    monkeypatch.setattr(lettore, "ctypes", SimpleNamespace(WinDLL=lambda *a, **k: kernel32, get_last_error=lambda: 0,
                                                           c_void_p=ctypes.c_void_p))
    monkeypatch.setattr(lettore, "lettore_presente", lambda si: False)
    monkeypatch.setattr(lettore.ricevitori, "togli_registrazione", lambda: None)
    monkeypatch.setattr(lettore.touchpad, "ripristina_se_serve", lambda: fatti.append("ripristino"))
    monkeypatch.setattr(lettore, "Lettore", nuovo_lettore)
    with pytest.raises(Fermo):
        lettore.main()
    assert fatti == ["ripristino", "lettore"]


def test_il_lettore_parte_anche_se_il_ripristino_fallisce(monkeypatch):
    lettore = pytest.importorskip("grillo.lettore")
    fatti = []

    class Fermo(Exception):
        pass

    def rotto():
        raise OSError("finto")

    def nuovo_lettore(*a, **k):
        fatti.append("lettore")
        raise Fermo

    kernel32 = SimpleNamespace(CreateMutexW=lambda *a: 1)
    monkeypatch.setattr(lettore, "ctypes", SimpleNamespace(WinDLL=lambda *a, **k: kernel32, get_last_error=lambda: 0,
                                                           c_void_p=ctypes.c_void_p))
    monkeypatch.setattr(lettore, "lettore_presente", lambda si: False)
    monkeypatch.setattr(lettore.ricevitori, "togli_registrazione", lambda: None)
    monkeypatch.setattr(lettore.touchpad, "ripristina_se_serve", rotto)
    monkeypatch.setattr(lettore, "Lettore", nuovo_lettore)
    with pytest.raises(Fermo):
        lettore.main()
    assert fatti == ["lettore"]


@pytest.fixture
def supervisore(tp, monkeypatch):
    modulo = pytest.importorskip("grillo.supervisore")
    fatti = []
    monkeypatch.setattr(tp, "ripristina_se_serve", lambda: fatti.append("ripristino"))
    s = modulo.Supervisore.__new__(modulo.Supervisore)
    s.esci = threading.Event()
    s._giro_a = __import__("time").monotonic()
    s.centrale = SimpleNamespace(a_tutti=lambda msg: None)
    s._dici = lambda testo: None
    s._manda_pid = lambda: None
    monkeypatch.setattr(modulo.aggiorna, "in_prova", lambda radice: False)
    monkeypatch.setattr(modulo.aggiorna, "_radice", lambda: None)
    return modulo, s, fatti


def test_il_supervisore_rimette_il_touchpad_se_rinuncia_al_nucleo(supervisore):
    modulo, s, fatti = supervisore
    import time
    for chi in ("interfaccia", "nucleo"):
        f = modulo.Figlio(chi)
        f.processo = SimpleNamespace(poll=lambda: 1)
        f.avvii = [time.monotonic()] * (modulo.RIAVVII + 1)
        s.figli = {chi: f}
        s._guarda()
        assert f.rinuncia
    assert fatti == ["ripristino"]                             # solo per il nucleo


def test_il_supervisore_rimette_il_touchpad_quando_esce(supervisore):
    modulo, s, fatti = supervisore
    s.figli = {"nucleo": modulo.Figlio("nucleo")}
    s.chiudi()
    assert fatti == ["ripristino"]


def test_il_ripristino_del_supervisore_non_solleva_mai(supervisore, tp, monkeypatch):
    modulo, s, fatti = supervisore

    def rotto():
        raise OSError("finto")

    monkeypatch.setattr(tp, "ripristina_se_serve", rotto)
    modulo.ripristina_touchpad()
