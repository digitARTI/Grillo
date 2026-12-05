# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tastiera globale del lettore di schermo: il «tasto Grillo» e l'eco di quello che si scrive.

Come in NVDA, Ins e Bloc Maiusc fanno da modificatore: tenuti premuti insieme a un altro tasto
danno un comando al lettore, e quei tasti non arrivano all'applicazione. Premuti due volte di
fila fanno il loro mestiere normale. Serve un hook di tastiera a basso livello: RegisterHotKey
non permette un modificatore proprio né di sentire tutti i tasti.

Il hook deve tornare in pochi millisecondi (Windows lo stacca se è lento): qui si decide solo
se il tasto è per Grillo, il resto si fa altrove.
"""

import ctypes
import logging
import threading
import time
from collections.abc import Mapping
from ctypes import wintypes
from typing import Callable

from . import guardia_tasti
from .i18n import _, current_language
from .impostazioni import leggi

log = logging.getLogger("grillo.tasti")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class _KBD(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_void_p)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int,
                               wintypes.UINT, ctypes.c_void_p]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

_GIU = (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
_RIMETTI = 0x8001        # WM_APP + 1: al thread del hook, «rimetti il gancio»
# Il gancio si considera staccato se negli ultimi due controlli della guardia (uno al secondo) la tastiera,
# vista col raw input, ha mandato almeno MINIMO eventi (un tasto premuto e lasciato ne fa due) e il gancio
# nessuno. Su due secondi, un tasto a cavallo tra un controllo e l'altro non basta a sbagliare.
# Si rimette al massimo una volta ogni RIMETTI_OGNI secondi.
MINIMO, RIMETTI_OGNI = 3, 10.0
_FINTO = 0x10            # tasto mandato da un programma (anche da Grillo quando scrive)


class TabellaPerLingua(Mapping):
    """Una tabella di testi detti a voce, fatta al momento dell'uso nella lingua di Grillo: costruisci() chiama
    _(), e il risultato si tiene per lingua. Così una tabella a livello di modulo non fissa la lingua
    all'importazione (si sceglie solo dopo, dalle impostazioni)."""

    def __init__(self, costruisci: Callable[[], dict]):
        self._costruisci = costruisci
        self._per_lingua: dict[str, dict] = {}

    def _dati(self) -> dict:
        lingua = current_language()
        if lingua not in self._per_lingua:
            self._per_lingua[lingua] = self._costruisci()
        return self._per_lingua[lingua]

    def __getitem__(self, chiave):
        return self._dati()[chiave]

    def __iter__(self):
        return iter(self._dati())

    def __len__(self) -> int:
        return len(self._dati())


def _tasti_grillo() -> dict:
    return {"entrambi": ((0x2D, 0x14), _("Insert or Caps Lock")), "ins": ((0x2D,), _("Insert")),
            "blocmaiusc": ((0x14,), _("Caps Lock")),
            # Due tasti che NVDA, JAWS e Narrator non usano: per chi vuole tenerli accesi insieme a Grillo.
            "applicazioni": ((0x5D,), _("the Applications key")), "bloccscorr": ((0x91,), _("Scroll Lock"))}


# Il tasto Grillo (tastiera.tasto_grillo nelle impostazioni) -> (tasti, come si chiamano a voce)
TASTI_GRILLO = TabellaPerLingua(_tasti_grillo)
CTRL, MAIUSC, ALT, WIN = {0x11, 0xA2, 0xA3}, {0x10, 0xA0, 0xA1}, {0x12, 0xA4, 0xA5}, {0x5B, 0x5C}
_ALTGR = 0xA5
_ESC = 0x1B
_NEUTRO = 0xFF           # un codice che non è nessun tasto: manda a vuoto Alt (vedi Tasti._tasto)
DOPPIO = 0.5             # secondi entro cui il secondo colpo del tasto Grillo lo fa passare

# Nomi dei tasti usati nei comandi (vedi lettore.COMANDI).
VK = {"tab": 0x09, "invio": 0x0D, "esc": 0x1B, "spazio": 0x20, "pagsu": 0x21, "paggiu": 0x22, "fine": 0x23,
      "inizio": 0x24, "sinistra": 0x25, "su": 0x26, "destra": 0x27, "giu": 0x28, "canc": 0x2E, "f1": 0x70, "f3": 0x72,
      "f12": 0x7B,
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


class Tasti:
    """su_tasto(vk, carattere): un tasto arrivato all'applicazione. su_comando(ctrl, maiusc, vk, alt):
    un tasto premuto insieme al tasto Grillo. Tutte e due chiamate dal thread del hook: devono
    solo mettere in coda."""

    def __init__(self, su_tasto: Callable[[int, str], None], su_comando: Callable[[bool, bool, int, bool], None],
                 anche_finti: bool = False, su_rapido: Callable[[bool, bool, int], None] | None = None):
        self.su_tasto, self.su_comando, self.su_rapido = su_tasto, su_comando, su_rapido
        # Nelle pagine web: i tasti (con Ctrl+Alt, tasto) che vanno al lettore invece che al browser,
        # senza tasto Grillo. Chi la imposta la sostituisce intera: il hook la legge da un altro thread.
        self.rapidi: frozenset[tuple[bool, int]] | None = None
        self.anche_finti = anche_finti  # per le prove: reagisce anche ai tasti mandati da programma
        self.grillo, self.nome_grillo = TASTI_GRILLO[leggi("tastiera.tasto_grillo")]
        # Il rilascio di un tasto dato come comando (Grillo+V tenuto: parla all'assistente finché lo tieni).
        self.su_rilascio: Callable[[int], None] | None = None
        self.pronto = threading.Event()
        # Se impostata, riceve (vk, carattere) di ogni tasto e l'applicazione non lo vede: serve
        # per scrivere qualcosa al lettore (il testo da cercare) senza scriverlo nel documento.
        self.cattura: Callable[[int, str], None] | None = None
        # Se impostata, Esc da solo va qui e non all'applicazione; gli altri tasti passano (la modalità touchpad).
        self.su_esc: Callable[[], None] | None = None
        self._giu: set[int] = set()
        self._grillo = 0           # il tasto Grillo tenuto premuto (0: nessuno)
        self._usato = False        # con quel tasto premuto è stato dato un comando
        self._mangiati: set[int] = set()
        self._ultimo_colpo = (0, 0.0)
        self._lascia = 0           # tasti Grillo che stiamo mandando noi e devono passare
        self.ok = False            # vero quando Windows ci ha dato il gancio della tastiera
        # Windows stacca senza dirlo un gancio che risponde troppo piano (LowLevelHooksTimeout): da lì
        # Grillo non sentirebbe più i tasti. su_rimesso() quando la guardia l'ha rimesso e funziona.
        self.su_rimesso: Callable[[], None] | None = None
        self.visti = 0             # gli eventi che il gancio ha visto (li conta la guardia)
        self._rimesso_a = 0.0      # quando la guardia l'ha rimesso l'ultima volta
        self._da_dire = False      # rimesso: si dice al primo tasto che il gancio vede di nuovo
        self._thread = threading.Thread(target=self._gira, name="tasti", daemon=True)
        self._thread.start()

    def _gira(self) -> None:
        self._proc = HOOKPROC(self._hook)  # tenuto in vita: Windows lo richiama
        self._h = self._aggancia()
        if not self._h:
            log.error("Hook di tastiera non installato (errore %d)", ctypes.get_last_error())
            self.pronto.set()
            return
        log.info("Tastiera in ascolto (tasto Grillo: %s)", self.nome_grillo)
        self.ok = True
        self.pronto.set()
        guardia_tasti.avvia(self)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _RIMETTI:  # dalla guardia: il gancio va rimesso, da questo thread
                user32.UnhookWindowsHookEx(self._h)  # se Windows l'ha già tolto non fa niente
                nuovo = self._aggancia()
                if nuovo:
                    self._h, self._da_dire = nuovo, True
                    log.warning("Gancio della tastiera rimesso")
                else:
                    log.error("Gancio della tastiera non rimesso (errore %d)", ctypes.get_last_error())
        user32.UnhookWindowsHookEx(self._h)

    def _aggancia(self):
        return user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL

    def rimetti(self) -> None:
        """Rimette il gancio (lo fa il suo thread, che è quello che riceve i tasti)."""
        self._rimesso_a = time.monotonic()
        user32.PostThreadMessageW(self._thread.ident, _RIMETTI, 0, 0)

    def staccato(self, grezzi: int, visti: int, adesso: float) -> bool:
        """Vero se in una finestra di controllo la tastiera ha mandato grezzi eventi (dal raw input) e il
        gancio ne ha visti visti. Non dice niente sul primo piano: vedi guardia_tasti."""
        return self.ok and grezzi >= MINIMO and visti == 0 and adesso - self._rimesso_a >= RIMETTI_OGNI

    def chiudi(self) -> None:
        user32.PostThreadMessageW(self._thread.ident, 0x0012, 0, 0)  # WM_QUIT

    def cambia_tasto(self, quale: str) -> None:
        """Il tasto Grillo cambiato nelle impostazioni: vale dal prossimo tasto."""
        self.grillo, self.nome_grillo = TASTI_GRILLO[quale]
        self._grillo = 0

    def _hook(self, code: int, wparam: int, lparam: int) -> int:
        self.visti += 1
        if self._da_dire:
            self._da_dire = False
            if self.su_rimesso:
                self.su_rimesso()  # deve solo mettere in coda, come gli altri
        try:
            if code == 0 and self._tasto(wparam in _GIU, ctypes.cast(lparam, ctypes.POINTER(_KBD)).contents):
                return 1  # mangiato: non arriva all'applicazione
        except Exception:
            log.exception("Errore nel hook di tastiera")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _tasto(self, giu: bool, k: _KBD) -> bool:
        vk = k.vk
        if k.flags & _FINTO:
            if vk in self.grillo and self._lascia:
                self._lascia -= 1
                return False
            if not self.anche_finti:
                return False  # quello che Grillo scrive da sé non va letto né interrompe la voce
        if vk in self.grillo:
            if giu:
                if not self._grillo:
                    self._grillo, self._usato = vk, False
            elif vk == self._grillo:
                self._grillo = 0
                if not self._usato:
                    self._colpo(vk)
            return True
        if k.flags & _FINTO and vk == _NEUTRO:
            return False  # il tasto neutro che mandiamo noi (vedi sotto): non è di nessuno
        if not giu:
            self._giu.discard(vk)
            if vk in self._mangiati:
                self._mangiati.discard(vk)
                if self.su_rilascio:
                    self.su_rilascio(vk)
                return True
            return False
        ripetuto = vk in self._giu
        self._giu.add(vk)
        if self.cattura and not self._grillo:
            if vk in CTRL | MAIUSC | ALT | WIN:
                return False
            self._mangiati.add(vk)
            self.cattura(vk, self._carattere(vk, k.scan))
            return True
        if self._grillo:
            if vk in CTRL | MAIUSC | ALT:
                return False  # i modificatori passano: servono a comporre il comando
            self._usato = True
            self._mangiati.add(vk)
            alt = bool(self._giu & ALT)
            if not ripetuto:
                if alt:
                    # Alt tenuto: l'applicazione l'ha visto scendere e non vedrà questo tasto, così al rilascio
                    # aprirebbe la barra dei menu. Un tasto che non fa niente, adesso che Alt è ancora giù, lo
                    # impedisce (lo stesso trucco di NVDA). Al rilascio sarebbe tardi: quello che il hook manda
                    # arriva dopo l'evento in corso, cioè dopo Alt su.
                    user32.keybd_event(_NEUTRO, 0, 0, 0)
                    user32.keybd_event(_NEUTRO, 0, 2, 0)
                self.su_comando(bool(self._giu & CTRL), bool(self._giu & MAIUSC), vk, alt)
            return True
        if vk == _ESC and self.su_esc and not self._giu & (CTRL | MAIUSC | ALT | WIN):
            self._mangiati.add(vk)
            self.su_esc()
            return True
        rapidi = self.rapidi
        if rapidi and self.su_rapido and vk not in CTRL | MAIUSC | ALT | WIN and not self._giu & WIN:
            ctrl, alt = bool(self._giu & CTRL), bool(self._giu & ALT)
            if ctrl == alt and (ctrl, vk) in rapidi:  # Ctrl o Alt da soli sono scorciatoie del browser
                self._mangiati.add(vk)
                self.su_rapido(ctrl, bool(self._giu & MAIUSC), vk)
                return True
        self.su_tasto(vk, "" if vk in CTRL | MAIUSC | ALT | WIN else self._carattere(vk, k.scan))
        return False

    def _colpo(self, vk: int) -> None:
        """Tasto Grillo premuto da solo: al secondo colpo ravvicinato fa quello che farebbe di suo."""
        prima, quando = self._ultimo_colpo
        adesso = time.monotonic()
        if prima == vk and adesso - quando < DOPPIO:
            self._ultimo_colpo = (0, 0.0)
            self._lascia += 2
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        else:
            self._ultimo_colpo = (vk, adesso)

    def _carattere(self, vk: int, scan: int) -> str:
        """Il carattere che questo tasto scrive, se ne scrive uno (con Ctrl o Alt è una scorciatoia)."""
        altgr = _ALTGR in self._giu
        if (self._giu & (CTRL | ALT | WIN)) and not altgr:
            return ""
        stato = (ctypes.c_ubyte * 256)()
        if self._giu & MAIUSC:
            stato[0x10] = 0x80
        if user32.GetKeyState(0x14) & 1:
            stato[0x14] = 1
        if altgr:
            stato[0x11] = stato[0x12] = 0x80
        buf = ctypes.create_unicode_buffer(8)
        finestra = user32.GetForegroundWindow()
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(finestra, None))
        # 4: non toccare lo stato della tastiera, altrimenti gli accenti morti si rompono
        n = user32.ToUnicodeEx(vk, scan, stato, buf, 8, 4, layout)
        return buf.value[:n] if n > 0 and buf.value[:n].isprintable() else ""
