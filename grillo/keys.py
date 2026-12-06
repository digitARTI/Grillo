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

from . import key_guard
from .i18n import _, current_language
from .settings import read

log = logging.getLogger("grillo.keys")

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

_DOWN = (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
_REINSTALL = 0x8001        # WM_APP + 1: al thread del hook, «rimetti il gancio»
# Il gancio si considera staccato se negli ultimi due controlli della guardia (uno al secondo) la tastiera,
# vista col raw input, ha mandato almeno MINIMO eventi (un tasto premuto e lasciato ne fa due) e il gancio
# nessuno. Su due secondi, un tasto a cavallo tra un controllo e l'altro non basta a sbagliare.
# Si rimette al massimo una volta ogni RIMETTI_OGNI secondi.
MINIMUM, RESTORE_EVERY = 3, 10.0
_INJECTED = 0x10            # tasto mandato da un programma (anche da Grillo quando scrive)


class TablePerLanguage(Mapping):
    """Una tabella di testi detti a voce, fatta al momento dell'uso nella lingua di Grillo: costruisci() chiama
    _(), e il risultato si tiene per lingua. Così una tabella a livello di modulo non fissa la lingua
    all'importazione (si sceglie solo dopo, dalle impostazioni)."""

    def __init__(self, build: Callable[[], dict]):
        self._build = build
        self._per_language: dict[str, dict] = {}

    def _data(self) -> dict:
        language = current_language()
        if language not in self._per_language:
            self._per_language[language] = self._build()
        return self._per_language[language]

    def __getitem__(self, key):
        return self._data()[key]

    def __iter__(self):
        return iter(self._data())

    def __len__(self) -> int:
        return len(self._data())


def _grillo_keys() -> dict:
    return {"entrambi": ((0x2D, 0x14), _("Insert or Caps Lock")), "ins": ((0x2D,), _("Insert")),
            "blocmaiusc": ((0x14,), _("Caps Lock")),
            # Due tasti che NVDA, JAWS e Narrator non usano: per chi vuole tenerli accesi insieme a Grillo.
            "applicazioni": ((0x5D,), _("the Applications key")), "bloccscorr": ((0x91,), _("Scroll Lock"))}


# Il tasto Grillo (tastiera.tasto_grillo nelle impostazioni) -> (tasti, come si chiamano a voce)
GRILLO_KEYS = TablePerLanguage(_grillo_keys)
CTRL, SHIFT, ALT, WIN = {0x11, 0xA2, 0xA3}, {0x10, 0xA0, 0xA1}, {0x12, 0xA4, 0xA5}, {0x5B, 0x5C}
_ALTGR = 0xA5
_ESC = 0x1B
_NEUTRAL = 0xFF           # un codice che non è nessun tasto: manda a vuoto Alt (vedi Tasti._tasto)
DOUBLE = 0.5             # secondi entro cui il secondo colpo del tasto Grillo lo fa passare

# Nomi dei tasti usati nei comandi (vedi lettore.COMANDI).
VK = {"tab": 0x09, "invio": 0x0D, "esc": 0x1B, "spazio": 0x20, "pagsu": 0x21, "paggiu": 0x22, "fine": 0x23,
      "inizio": 0x24, "sinistra": 0x25, "su": 0x26, "destra": 0x27, "giu": 0x28, "canc": 0x2E, "f1": 0x70, "f3": 0x72,
      "f12": 0x7B,
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


class Keys:
    """su_tasto(vk, carattere): un tasto arrivato all'applicazione. su_comando(ctrl, maiusc, vk, alt):
    un tasto premuto insieme al tasto Grillo. Tutte e due chiamate dal thread del hook: devono
    solo mettere in coda."""

    def __init__(self, on_key: Callable[[int, str], None], on_command: Callable[[bool, bool, int, bool], None],
                 also_injected: bool = False, on_quick: Callable[[bool, bool, int], None] | None = None):
        self.on_key, self.on_command, self.on_quick = on_key, on_command, on_quick
        # Nelle pagine web: i tasti (con Ctrl+Alt, tasto) che vanno al lettore invece che al browser,
        # senza tasto Grillo. Chi la imposta la sostituisce intera: il hook la legge da un altro thread.
        self.quick_ones: frozenset[tuple[bool, int]] | None = None
        self.also_injected = also_injected  # per le prove: reagisce anche ai tasti mandati da programma
        self.grillo, self.grillo_name = GRILLO_KEYS[read("tastiera.tasto_grillo")]
        # Il rilascio di un tasto dato come comando (Grillo+V tenuto: parla all'assistente finché lo tieni).
        self.on_release: Callable[[int], None] | None = None
        self.ready_flag = threading.Event()
        # Se impostata, riceve (vk, carattere) di ogni tasto e l'applicazione non lo vede: serve
        # per scrivere qualcosa al lettore (il testo da cercare) senza scriverlo nel documento.
        self.capture: Callable[[int, str], None] | None = None
        # Se impostata, Esc da solo va qui e non all'applicazione; gli altri tasti passano (la modalità touchpad).
        self.on_esc: Callable[[], None] | None = None
        self._down: set[int] = set()
        self._grillo = 0           # il tasto Grillo tenuto premuto (0: nessuno)
        self._used = False        # con quel tasto premuto è stato dato un comando
        self._swallowed: set[int] = set()
        self._last_stroke = (0, 0.0)
        self._leave = 0           # tasti Grillo che stiamo mandando noi e devono passare
        self.ok = False            # vero quando Windows ci ha dato il gancio della tastiera
        # Windows stacca senza dirlo un gancio che risponde troppo piano (LowLevelHooksTimeout): da lì
        # Grillo non sentirebbe più i tasti. su_rimesso() quando la guardia l'ha rimesso e funziona.
        self.on_restored: Callable[[], None] | None = None
        self.seen_ones = 0             # gli eventi che il gancio ha visto (li conta la guardia)
        self._reinstalled_at = 0.0      # quando la guardia l'ha rimesso l'ultima volta
        self._to_say = False      # rimesso: si dice al primo tasto che il gancio vede di nuovo
        self._thread = threading.Thread(target=self._run, name="tasti", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._proc = HOOKPROC(self._hook)  # tenuto in vita: Windows lo richiama
        self._h = self._install_hook()
        if not self._h:
            log.error("Hook di tastiera non installato (errore %d)", ctypes.get_last_error())
            self.ready_flag.set()
            return
        log.info("Tastiera in ascolto (tasto Grillo: %s)", self.grillo_name)
        self.ok = True
        self.ready_flag.set()
        key_guard.start(self)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _REINSTALL:  # dalla guardia: il gancio va rimesso, da questo thread
                user32.UnhookWindowsHookEx(self._h)  # se Windows l'ha già tolto non fa niente
                new = self._install_hook()
                if new:
                    self._h, self._to_say = new, True
                    log.warning("Gancio della tastiera rimesso")
                else:
                    log.error("Gancio della tastiera non rimesso (errore %d)", ctypes.get_last_error())
        user32.UnhookWindowsHookEx(self._h)

    def _install_hook(self):
        return user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL

    def restore(self) -> None:
        """Rimette il gancio (lo fa il suo thread, che è quello che riceve i tasti)."""
        self._reinstalled_at = time.monotonic()
        user32.PostThreadMessageW(self._thread.ident, _REINSTALL, 0, 0)

    def detached(self, raw_count: int, seen_ones: int, now: float) -> bool:
        """Vero se in una finestra di controllo la tastiera ha mandato grezzi eventi (dal raw input) e il
        gancio ne ha visti visti. Non dice niente sul primo piano: vedi guardia_tasti."""
        return self.ok and raw_count >= MINIMUM and seen_ones == 0 and now - self._reinstalled_at >= RESTORE_EVERY

    def close(self) -> None:
        user32.PostThreadMessageW(self._thread.ident, 0x0012, 0, 0)  # WM_QUIT

    def change_key(self, which_one: str) -> None:
        """Il tasto Grillo cambiato nelle impostazioni: vale dal prossimo tasto."""
        self.grillo, self.grillo_name = GRILLO_KEYS[which_one]
        self._grillo = 0

    def _hook(self, code: int, wparam: int, lparam: int) -> int:
        self.seen_ones += 1
        if self._to_say:
            self._to_say = False
            if self.on_restored:
                self.on_restored()  # deve solo mettere in coda, come gli altri
        try:
            if code == 0 and self._key(wparam in _DOWN, ctypes.cast(lparam, ctypes.POINTER(_KBD)).contents):
                return 1  # mangiato: non arriva all'applicazione
        except Exception:
            log.exception("Errore nel hook di tastiera")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _key(self, down: bool, k: _KBD) -> bool:
        vk = k.vk
        if k.flags & _INJECTED:
            if vk in self.grillo and self._leave:
                self._leave -= 1
                return False
            if not self.also_injected:
                return False  # quello che Grillo scrive da sé non va letto né interrompe la voce
        if vk in self.grillo:
            if down:
                if not self._grillo:
                    self._grillo, self._used = vk, False
            elif vk == self._grillo:
                self._grillo = 0
                if not self._used:
                    self._stroke(vk)
            return True
        if k.flags & _INJECTED and vk == _NEUTRAL:
            return False  # il tasto neutro che mandiamo noi (vedi sotto): non è di nessuno
        if not down:
            self._down.discard(vk)
            if vk in self._swallowed:
                self._swallowed.discard(vk)
                if self.on_release:
                    self.on_release(vk)
                return True
            return False
        repeated = vk in self._down
        self._down.add(vk)
        if self.capture and not self._grillo:
            if vk in CTRL | SHIFT | ALT | WIN:
                return False
            self._swallowed.add(vk)
            self.capture(vk, self._character(vk, k.scan))
            return True
        if self._grillo:
            if vk in CTRL | SHIFT | ALT:
                return False  # i modificatori passano: servono a comporre il comando
            self._used = True
            self._swallowed.add(vk)
            alt = bool(self._down & ALT)
            if not repeated:
                if alt:
                    # Alt tenuto: l'applicazione l'ha visto scendere e non vedrà questo tasto, così al rilascio
                    # aprirebbe la barra dei menu. Un tasto che non fa niente, adesso che Alt è ancora giù, lo
                    # impedisce (lo stesso trucco di NVDA). Al rilascio sarebbe tardi: quello che il hook manda
                    # arriva dopo l'evento in corso, cioè dopo Alt su.
                    user32.keybd_event(_NEUTRAL, 0, 0, 0)
                    user32.keybd_event(_NEUTRAL, 0, 2, 0)
                self.on_command(bool(self._down & CTRL), bool(self._down & SHIFT), vk, alt)
            return True
        if vk == _ESC and self.on_esc and not self._down & (CTRL | SHIFT | ALT | WIN):
            self._swallowed.add(vk)
            self.on_esc()
            return True
        quick_ones = self.quick_ones
        if quick_ones and self.on_quick and vk not in CTRL | SHIFT | ALT | WIN and not self._down & WIN:
            ctrl, alt = bool(self._down & CTRL), bool(self._down & ALT)
            if ctrl == alt and (ctrl, vk) in quick_ones:  # Ctrl o Alt da soli sono scorciatoie del browser
                self._swallowed.add(vk)
                self.on_quick(ctrl, bool(self._down & SHIFT), vk)
                return True
        self.on_key(vk, "" if vk in CTRL | SHIFT | ALT | WIN else self._character(vk, k.scan))
        return False

    def _stroke(self, vk: int) -> None:
        """Tasto Grillo premuto da solo: al secondo colpo ravvicinato fa quello che farebbe di suo."""
        before, when = self._last_stroke
        now = time.monotonic()
        if before == vk and now - when < DOUBLE:
            self._last_stroke = (0, 0.0)
            self._leave += 2
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        else:
            self._last_stroke = (vk, now)

    def _character(self, vk: int, scan: int) -> str:
        """Il carattere che questo tasto scrive, se ne scrive uno (con Ctrl o Alt è una scorciatoia)."""
        altgr = _ALTGR in self._down
        if (self._down & (CTRL | ALT | WIN)) and not altgr:
            return ""
        state = (ctypes.c_ubyte * 256)()
        if self._down & SHIFT:
            state[0x10] = 0x80
        if user32.GetKeyState(0x14) & 1:
            state[0x14] = 1
        if altgr:
            state[0x11] = state[0x12] = 0x80
        buf = ctypes.create_unicode_buffer(8)
        window = user32.GetForegroundWindow()
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(window, None))
        # 4: non toccare lo stato della tastiera, altrimenti gli accenti morti si rompono
        n = user32.ToUnicodeEx(vk, scan, state, buf, 8, 4, layout)
        return buf.value[:n] if n > 0 and buf.value[:n].isprintable() else ""
