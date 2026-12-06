# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Diagnosis on the test PC: what the reader receives from an application that «cannot be read».

    tools\\diagnosi.bat                      (double click; finds Grillo's Python by itself)
    python tools\\diagnose_app.py [--secondi 120] [--testi] [--grillo CARTELLA]

Launch it with Grillo open, as during the test. At the first beep you switch from one
application to another (desktop, WhatsApp, Sonarpad): on each you press a few Tabs or
arrows and stay until two beeps sound. Three beeps: done.

For each new window it writes: process, permissions, child windows, the element with focus
(with the errors the reader usually does not record), its containers, the tree of
elements and what Grillo+B would find; it does this twice, a few seconds apart, to
see whether the application exposes the content late. Meanwhile it records the Windows
events (the ones Grillo listens to), the UI Automation focus ones (which it does not listen to) and the
announcements, saying which ones the reader would throw away.

The screen texts are masked (only the length stays): with --testi they are shown, and
then it is better to use test chats and documents. The keyboard is not recorded.

Warning: this script also queries the applications with UI Automation, and some
(Chromium-based ones) turn accessibility on precisely when someone queries them.
"""

import argparse
import ctypes
import datetime as dt
import os
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from ctypes import wintypes
from pathlib import Path

WAIT_FIRST = 1.0    # seconds after the window change: the first reading
WAIT_SECOND = 5.0  # seconds between the first and the second reading
TREE_MAX = 500  # elements of the tree written at most
TREE_TIME = 15.0   # seconds at most to walk the tree
FRAMEWORK = 30024     # UIA property «FrameworkId»: Win32, WPF, XAML, Chrome...


# --- parts without Windows (tested anywhere) ---------------------------------------------

def mask(text, texts: bool) -> str:
    """A text read from the screen: as it is with --testi, otherwise only how long it is."""
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    if texts:
        return text[:200]
    return f"<{len(text)} caratteri>"


def masked_copy(d: dict, texts: bool) -> dict:
    """The description of an element with name, value and help masked: used to make
    reader.phrase say the same sentence Grillo would say, without the contents."""
    out = dict(d)
    for key in ("nome", "valore", "aiuto"):
        if out.get(key):
            out[key] = mask(out[key], texts)
    return out


def spoken_by_grillo_b(elements: list[dict], containers: set, name_of) -> list[dict]:
    """The elements that Grillo+B would pronounce (see reader.read_window)."""
    return [d for d in elements if name_of(d) and d.get("tipo") not in containers]


def announcement_outcome(pid: int, foreground_pid: int) -> str:
    """The same rule as reader._announcement."""
    if pid and pid != foreground_pid:
        return f"SCARTATO da Grillo (processo {pid}, in primo piano c'è {foreground_pid})"
    return "accettato da Grillo"


# --- Windows ------------------------------------------------------------------------------

class Log:
    def __init__(self, path: Path):
        self.path = path
        self._f = open(path, "w", encoding="utf-8")
        self._lock = threading.Lock()  # the event threads write too
        self._begin = time.perf_counter()

    def __call__(self, text: str = "") -> None:
        with self._lock:
            self._f.write(f"{time.perf_counter() - self._begin:7.2f}  {text}\n")
            self._f.flush()  # if the script hangs on an app that does not answer, the rest is there


def trial(log_name, what: str, function) -> None:
    """A piece of diagnosis that fails is noted and does not stop the rest."""
    try:
        function()
    except Exception:
        log_name(f"ERRORE in «{what}»: " + traceback.format_exc(limit=4).strip().replace("\n", " | "))


class Windows:
    """The few Windows calls needed, with the declared types (needed on 64 bit)."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.kernel32.OpenProcess.restype = ctypes.c_void_p
        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        self.kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                             ctypes.POINTER(wintypes.DWORD)]
        self.advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                                   ctypes.POINTER(ctypes.c_void_p)]
        self.advapi32.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                                      wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

    def in_front(self) -> int:
        return self.user32.GetForegroundWindow() or 0

    def pid(self, hwnd: int) -> int:
        n = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(n))
        return n.value

    def title(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(512)
        self.user32.GetWindowTextW(hwnd, buf, 512)
        return buf.value

    def class_name(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def program(self, pid: int) -> str:
        h = self.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return f"? (errore {ctypes.get_last_error()})"
        try:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if self.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return os.path.basename(buf.value)
            return "?"
        finally:
            self.kernel32.CloseHandle(h)

    def elevated(self, pid: int | None = None) -> str:
        """Whether a process runs as administrator (pid None: this script)."""
        h = self.kernel32.GetCurrentProcess() if pid is None else self.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return f"non verificabile (errore {ctypes.get_last_error()})"
        token = ctypes.c_void_p()
        try:
            if not self.advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
                return f"non verificabile (errore {ctypes.get_last_error()}): forse è amministratore"
            value, n = wintypes.DWORD(), wintypes.DWORD()
            if not self.advapi32.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(n)):
                return f"non verificabile (errore {ctypes.get_last_error()})"
            return "SÌ, amministratore" if value.value else "no"
        finally:
            if token:
                self.kernel32.CloseHandle(token)
            if pid is not None:
                self.kernel32.CloseHandle(h)

    def children(self, hwnd: int) -> list[int]:
        found: list[int] = []
        kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def child_callback(child, _):
            found.append(child)
            return len(found) < 200

        self.user32.EnumChildWindows.argtypes = [wintypes.HWND, kind, wintypes.LPARAM]
        self.user32.EnumChildWindows(hwnd, kind(child_callback), 0)
        return found

    def reader_declared(self) -> bool:
        on = wintypes.BOOL()
        self.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(on), 0)  # SPI_GETSCREENREADER
        return bool(on.value)


_EVENTS = {0x0003: "finestra in primo piano", 0x0004: "inizio barra dei menu", 0x0006: "apertura menu",
           0x0010: "apertura finestra di dialogo", 0x8005: "focus"}
_CHANGES = {0x8006: "selezione", 0x8007: "selezione aggiunta", 0x8008: "selezione tolta", 0x800A: "stato",
          0x800C: "nome", 0x800E: "valore", 0x8014: "selezione di testo"}


def listen_winevent(w: Windows, log_name, changes: Counter) -> None:
    """The classic Windows events. The first ones are written one by one; the «changes», which arrive in
    a burst, are only counted, per process."""
    ready_flag = threading.Event()
    proc_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                   wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

    def run() -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWinEventHook.restype = ctypes.c_void_p

        def event(hook, kind, hwnd, object, child, thread, ms):
            try:
                if kind in _EVENTS:
                    pid = w.pid(hwnd)
                    log_name(f"[WinEvent] {_EVENTS[kind]}: {w.program(pid)} ({pid}), classe {w.class_name(hwnd)}")
                elif kind in _CHANGES:
                    changes[(w.program(w.pid(hwnd)), _CHANGES[kind])] += 1
            except Exception as e:
                log_name(f"[WinEvent] non letto: {e}")

        proc = proc_type(event)
        hooks = [user32.SetWinEventHook(a, b, None, proc, 0, 0, 2)  # 2: not the events of this process
                 for a, b in ((0x0003, 0x0010), (0x8005, 0x8014))]
        log_name("WinEvent agganciati" if all(hooks) else f"WinEvent NON agganciati ({ctypes.get_last_error()})")
        ready_flag.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=run, daemon=True).start()
    ready_flag.wait(5)


def listen_focus_uia(w: Windows, events, log_name):
    """The UI Automation focus events: Grillo does not listen to them. If they arrive here and the
    WinEvents do not, that application moves focus without the reader knowing."""
    import comtypes
    from comtypes.gen import UIAutomationClient as U

    class Focus(comtypes.COMObject):
        _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

        def HandleFocusChangedEvent(self, sender):
            try:
                pid = int(sender.CachedProcessId or 0)
                log_name(f"[focus UIA] {w.program(pid)} ({pid}), tipo {sender.CachedControlType}, "
                       f"classe {sender.CachedClassName}")
            except Exception as e:
                log_name(f"[focus UIA] non letto: {e}")
            return 0

    handler = Focus()
    events.uia().AddFocusChangedEventHandler(events.cache(), handler)
    return handler  # va tenuto in vita da chi chiama


def element_line(d: dict, reader, texts: bool) -> str:
    """An element in a row: Grillo's sentence and the data that explain why it is that one."""
    return (f"«{reader.phrase(masked_copy(d, texts))}»  [tipo {d.get('tipo')} {d.get('tipo_locale') or ''}, "
            f"classe {d.get('classe') or '-'}, processo {d.get('pid')}"
            + (f", aiuto «{mask(d.get('aiuto'), texts)}»" if d.get("aiuto") else "") + "]")


def diagnose_focus(w: Windows, events, reader, log_name, texts: bool) -> None:
    # Not events.focus_now(): that one swallows the error, which here is exactly what is needed.
    try:
        el = events.uia().GetFocusedElementBuildCache(events.cache())
    except Exception as e:
        log_name(f"Focus: ERRORE, Grillo resterebbe muto: {e!r}")
        return
    if not el:
        log_name("Focus: nessun elemento, Grillo resterebbe muto")
        return
    d = events.describe(el)
    log_name("Focus: " + element_line(d, reader, texts))
    trial(log_name, "framework del focus",
          lambda: log_name(f"  framework: {el.GetCurrentPropertyValue(FRAMEWORK) or '-'}"))
    writable = d.get("tipo") in reader._WRITABLE
    log_name(f"  Grillo lo considera un testo da leggere con le frecce: {'sì' if writable else 'NO'}")

    def text() -> None:
        _, here = events._focus_text()
        if here is None:
            log_name("  testo al cursore: NON esposto (niente TextPattern o niente cursore): frecce mute")
            return
        zone = here.Clone()
        zone.ExpandToEnclosingUnit(events.LINE)
        log_name(f"  testo al cursore: esposto, riga «{mask(zone.GetText(2000), texts)}»")

    try:
        text()
    except Exception as e:
        log_name(f"  testo al cursore: ERRORE, frecce mute: {e!r}")

    def containers() -> None:
        here, chain = el, []
        for _ in range(15):
            here = events.walk(here, "su")
            if here is None:
                break
            chain.append(element_line(events.describe(here), reader, texts))
        log_name(f"  contenitori, dal più vicino ({len(chain)}):")
        for c in chain:
            log_name("    " + c)

    trial(log_name, "contenitori del focus", containers)


def diagnose_tree(w: Windows, events, reader, log_name, hwnd: int, texts: bool, write: bool) -> int:
    """Walks the tree of the window's elements. Returns how many it found."""
    u = events.uia()
    root = u.ElementFromHandle(hwnd)
    walker, cache = u.ControlViewWalker, events.cache()
    types, processes, amount, end = Counter(), Counter(), 0, time.monotonic() + TREE_TIME
    stack = [(walker.GetFirstChildElementBuildCache(root, cache), 1)]
    while stack and amount < TREE_MAX and time.monotonic() < end:
        el, level = stack.pop()
        if not el:
            continue
        d = events.describe(el)
        amount += 1
        types[d.get("tipo")] += 1
        processes[d.get("pid")] += 1
        if write:
            log_name("  " * min(level, 20) + element_line(d, reader, texts))
        # First the sibling and then the child: the stack returns the child first.
        stack.append((walker.GetNextSiblingElementBuildCache(el, cache), level))
        stack.append((walker.GetFirstChildElementBuildCache(el, cache), level + 1))
    interrupted = " (interrotto: ce ne sono altri)" if any(el for el, _ in stack) else ""
    log_name(f"Albero: {amount} elementi{interrupted}; per tipo {dict(types)}; per processo "
           + str({f"{w.program(p)} ({p})": n for p, n in processes.items() if p}))
    return amount


def diagnose_grillo_b(events, reader, few: int, log_name, hwnd: int, texts: bool) -> None:
    spoken = spoken_by_grillo_b(events.descendants(hwnd), reader._CONTAINERS,
                              lambda d: d.get("nome") or reader.LABELS.name(d))
    # read_window does not repeat two equal sentences in a row
    phrases = [reader.phrase(d) for d in spoken]
    how_many = sum(1 for i, f in enumerate(phrases) if i == 0 or f != phrases[i - 1])
    log_name(f"Grillo+B direbbe {how_many} elementi; la lettura dai pixel partirebbe da sola: "
           f"{'sì' if how_many < few else 'NO'} (soglia: meno di {few})")
    for d in spoken[:15]:
        log_name("    " + element_line(d, reader, texts))


def diagnose_window(w: Windows, events, reader, few: int, log_name, hwnd: int, texts: bool) -> None:
    pid = w.pid(hwnd)
    log_name("")
    log_name("=" * 70)
    log_name(f"FINESTRA: {w.program(pid)} (processo {pid}), classe {w.class_name(hwnd)}, "
           f"titolo «{mask(w.title(hwnd), texts)}»")
    log_name(f"Avviata come amministratore: {w.elevated(pid)}")

    def children() -> None:
        groups = Counter((w.class_name(f), w.program(w.pid(f)), w.pid(f), bool(w.user32.IsWindowVisible(f)))
                         for f in w.children(hwnd))
        log_name(f"Finestre figlie ({sum(groups.values())}):")
        for (class_name, program, p, visible), n in groups.items():
            log_name(f"    {n} x {class_name}, {program} ({p}){'' if visible else ', nascosta'}")

    trial(log_name, "finestre figlie", children)
    counts = []
    for pass_no in (1, 2):
        time.sleep(WAIT_FIRST if pass_no == 1 else WAIT_SECOND)
        if w.in_front() != hwnd:
            log_name(f"La finestra è cambiata prima della lettura {pass_no}: resta più a lungo su ogni app")
            return
        log_name(f"--- lettura {pass_no} ---")
        trial(log_name, "focus", lambda: diagnose_focus(w, events, reader, log_name, texts))
        trial(log_name, "albero", lambda: counts.append(
            diagnose_tree(w, events, reader, log_name, hwnd, texts, write=pass_no == 2)))
        trial(log_name, "Grillo+B", lambda: diagnose_grillo_b(events, reader, few, log_name, hwnd, texts))
    if len(counts) == 2 and counts[1] > counts[0]:
        log_name(f"L'albero è CRESCIUTO tra le due letture ({counts[0]} -> {counts[1]}): contenuto esposto in ritardo")


def grillo_folder(given: str | None) -> Path:
    candidate = [Path(given)] if given else [Path(__file__).resolve().parent.parent,
                                                   Path(os.environ.get("LOCALAPPDATA", "")) / "Grillo"]
    for c in candidate:
        if (c / "grillo" / "reader.py").is_file():
            return c
    sys.exit("Non trovo il codice di Grillo. Indica la cartella con --grillo.")


def log_path() -> Path:
    name = f"diagnosi-{dt.datetime.now():%Y%m%d-%H%M%S}.txt"
    here = Path(__file__).resolve().parent / name
    try:
        here.touch()
        return here
    except OSError:
        return Path(tempfile.gettempdir()) / name


def bip(repeats: int) -> None:
    import winsound

    for _ in range(repeats):
        winsound.Beep(880, 150)
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnosi delle applicazioni che Grillo non legge.")
    parser.add_argument("--secondi", type=int, default=120, help="durata della registrazione", dest='seconds')
    parser.add_argument("--testi", action="store_true", help="scrive i testi dello schermo invece di mascherarli", dest='texts')
    parser.add_argument("--grillo", help="la cartella di Grillo (quella che contiene «grillo»)")
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Questa diagnosi gira solo su Windows.")
    root = grillo_folder(args.grillo)
    sys.path.insert(0, str(root))
    from grillo import events  # first: sets multithreaded COM, as in the reader
    from grillo import understand, reader

    w = Windows()
    log_name = Log(log_path())
    log_name(f"Diagnosi del {dt.datetime.now():%d/%m/%Y %H:%M}, Windows {sys.getwindowsversion().build}, "
           f"Grillo in {root}, testi {'visibili' if args.texts else 'mascherati'}")
    log_name(f"Windows sa che c'è un lettore di schermo: {'sì' if w.reader_declared() else 'NO'}")
    log_name(f"Questo script è amministratore: {w.elevated()}")
    events.uia()
    changes: Counter = Counter()
    listen_winevent(w, log_name, changes)
    kept = []
    trial(log_name, "eventi del focus UIA", lambda: kept.append(listen_focus_uia(w, events, log_name)))

    def announcement(text: str, pid: int, t: float) -> None:
        in_front = w.pid(w.in_front())
        log_name(f"[annuncio] «{mask(text, args.texts)}» da {w.program(pid) if pid else 'Windows'}: "
               f"{announcement_outcome(pid, in_front)}")

    announcements = events.Announcements(announcement)
    announcements.ready_flag.wait(10)

    start_position = w.in_front()  # the window the script was launched from is of no interest
    print(f"Registro per {args.seconds} secondi. Dopo il bip passa al desktop, poi alle applicazioni "
          "da provare. Su ognuna premi qualche Tab o freccia e aspetta due bip. Tre bip: finito.")
    bip(1)
    done: set[int] = set()
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end:
            hwnd = w.in_front()
            if hwnd and hwnd != start_position and hwnd not in done:
                done.add(hwnd)
                trial(log_name, "finestra", lambda: diagnose_window(w, events, reader, understand.TOO_FEW, log_name,
                                                                    hwnd, args.texts))
                bip(2)
            time.sleep(0.3)
    except KeyboardInterrupt:
        log_name("Interrotto da tastiera")
    log_name("")
    log_name(f"Finestre esaminate: {len(done)}")
    log_name("Eventi di cambiamento contati (programma, tipo): numero")
    for (program, kind), n in sorted(changes.copy().items()):
        log_name(f"    {program}, {kind}: {n}")
    bip(3)
    print(f"Finito. Il risultato è nel file: {log_name.path}")


if __name__ == "__main__":
    main()
