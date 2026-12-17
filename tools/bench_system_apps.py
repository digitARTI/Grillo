# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live tour of the Windows system apps: can Grillo read them and act in them?

    .venv\\Scripts\\python tools\\bench_system_apps.py                 all of them, mute
    .venv\\Scripts\\python tools\\bench_system_apps.py blocconote servizi   just these
    ... --report FILE                       everything said, step by step (JSON), to judge by reading it
    ... --outcome FILE                      the outcome per step, like the other benches

For every app: it opens it, asks the title (Grillo+T) and the focus (Grillo+Tab), moves with Tab and,
only on lists, trees and documents, with the arrows; reads the window (Grillo+B); then does what the
assistant does: reads the controls (read_screen) and clicks a harmless one (a tab or a list item).
Some apps also get typed text. It never presses Enter or Space on a control and never moves a combo
box, a slider or a radio button, so no setting changes; every window it opened is closed again
(WM_CLOSE: a dialog closes as with Cancel). The checks are generic (something was said, the focus has
a name): the real judgement is reading the report.

For about half an hour it holds keyboard and foreground: never launch it while someone uses the PC.
"""

import argparse
import collections

from cliflags import add_flag
import ctypes
import faulthandler
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])

import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402

from bench_reader import CTRL, DOWN, INS, TAB, in_foreground  # noqa: E402
from grillo import events, screen  # noqa: E402
from grillo.dictionary import Pronunciation  # noqa: E402
from grillo.reader import Reader  # noqa: E402
from grillo.reader_start import reader_present  # noqa: E402
from grillo.speech import Speaker  # noqa: E402

user32 = ctypes.windll.user32
ALT, ESC, WIN, ENTER, HOME, UP, RIGHT, LEFT, F6 = 0x12, 0x1B, 0x5B, 0x0D, 0x24, 0x26, 0x27, 0x25, 0x75
PAUSE = 0.8
W = os.environ.get("SystemRoot", r"C:\Windows")

# UIA control types where the arrows only move (lists, trees, grids, documents, menus, tabs).
# Never combo boxes, sliders, spinners, radio buttons: there an arrow changes a setting.
ARROW_SAFE = {50007, 50008, 50023, 50024, 50028, 50029, 50030, 50011, 50009, 50010, 50019, 50018, 50025}
# What a click by the assistant may touch: tabs and items, never buttons, boxes or links.
CLICK_SAFE = {"scheda", "voce"}
# Keys that exist twice on the keyboard: without the "extended" flag Windows takes them for the numeric
# keypad, and with Num Lock on the modern apps (the Start search) write «2» instead of going down.
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B}


def key(vk: int, down: bool = True, up: bool = True) -> None:
    flag = 1 if vk in EXTENDED else 0
    if down:
        user32.keybd_event(vk, 0, flag, 0)
    if up:
        user32.keybd_event(vk, 0, flag | 2, 0)


UNKNOWN = re.compile(r"\b(sconosciut|unknown|senza nome|no name)\w*", re.I)


def combo(*keys: int) -> None:
    for vk in keys[:-1]:
        key(vk, up=False)
    key(keys[-1])
    for vk in reversed(keys[:-1]):
        key(vk, down=False)


def grillo(*keys: int) -> None:
    combo(INS, *keys)


def visible_windows() -> set[int]:
    out: set[int] = set()

    def add(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h):
            out.add(h)

    win32gui.EnumWindows(add, None)
    return out


def process_name(hwnd: int) -> str:
    try:
        from grillo.app_modules import programs
        return programs.name(win32process.GetWindowThreadProcessId(hwnd)[1])
    except Exception:
        return ""


def elevated(hwnd: int) -> bool | None:
    """True if the window's process runs as administrator (the reader cannot read it from below)."""
    import win32api
    import win32security
    try:
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        h = win32api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        tok = win32security.OpenProcessToken(h, win32security.TOKEN_QUERY)
        return bool(win32security.GetTokenInformation(tok, win32security.TokenElevation))
    except Exception:
        return None


def wait_new_window(before: set[int], title: str = "", seconds: float = 15.0) -> int:
    """The window the launch produced: the new one in front, else a new one whose title has the fragment,
    else (an app that reuses its window) any visible one with the fragment."""
    end = time.monotonic() + seconds
    fragments = [t.lower() for t in title.split("|") if t]
    while time.monotonic() < end:
        fg = user32.GetForegroundWindow()
        if fg and fg not in before and win32gui.IsWindowVisible(fg) and (
                not fragments or any(f in win32gui.GetWindowText(fg).lower() for f in fragments)):
            return fg
        new = visible_windows() - before
        for h in new:
            if not fragments or any(f in win32gui.GetWindowText(h).lower() for f in fragments):
                time.sleep(0.5)
                return h
        time.sleep(0.2)
    if fragments:
        for h in visible_windows():
            if any(f in win32gui.GetWindowText(h).lower() for f in fragments):
                return h
    return 0


class Tour:
    """One app: the steps, with everything said and who had the focus."""

    def __init__(self, name: str, reader: Reader, hwnd: int):
        self.name, self.reader, self.hwnd = name, reader, hwnd
        self.steps: list[dict] = []
        self.notes: list[str] = []

    def front(self) -> bool:
        fg = user32.GetForegroundWindow()
        if fg == self.hwnd:
            return True
        # A dialog or a popup of the same process is still "the app".
        try:
            if win32process.GetWindowThreadProcessId(fg)[1] == win32process.GetWindowThreadProcessId(self.hwnd)[1]:
                return True
            if win32gui.GetAncestor(fg, 3) == self.hwnd or win32gui.GetWindow(fg, 4) == self.hwnd:
                return True
        except Exception:
            pass
        return False

    def step(self, name: str, action, wait: float = PAUSE, until: float = 0.0, check: str = "",
             more: int = 1) -> dict:
        """until: seconds to wait for at least `more` new sentences (Grillo+B says the title at once, the
        window seconds later: an MMC console takes 3-5 s)."""
        voice = self.reader.voice
        voice.wait_for(3)
        n = len(voice.spoken)
        t0 = time.perf_counter()
        action()
        time.sleep(wait)
        while until and time.perf_counter() - t0 < until and len(voice.spoken) < n + more:
            time.sleep(0.1)
        if until:
            voice.wait_for(min(until, 6))
        said = list(voice.spoken)[n:]
        f = events.focus_now() or {}
        fg = user32.GetForegroundWindow()
        s = {"passo": name, "detto": said, "focus_nome": (f.get("nome") or "")[:80], "focus_tipo": f.get("tipo"),
             "focus_classe": f.get("classe"), "primo_piano": win32gui.GetWindowText(fg)[:80],
             "muto": not any(d.strip() for d in said), "sconosciuto": any(UNKNOWN.search(d) for d in said)}
        if check:
            s["atteso"] = check
            s["ok"] = any(c.lower() in " ".join(said).lower() for c in check.split("|"))
        else:
            s["ok"] = not s["muto"]
        self.steps.append(s)
        return s

    def walk(self, tabs: int = 6, arrows: int = 3) -> None:
        """Tab through the window; on lists, trees and documents also a few arrows down."""
        for i in range(tabs):
            if not self.front():
                self.notes.append(f"lost the foreground after {i} Tab")
                return
            s = self.step(f"Tab {i + 1}", lambda: key(TAB))
            if s["focus_tipo"] in ARROW_SAFE and arrows:
                for j in range(arrows):
                    if not self.front():
                        return
                    self.step(f"Giù {j + 1} (dopo Tab {i + 1})", lambda: key(DOWN))
                arrows = 0  # once per app is enough

    def basics(self) -> None:
        s = self.step("Grillo+T: titolo", lambda: grillo(ord("T")))
        if s["muto"]:
            # The title is always said: silence here means the reader (or its voice) is stuck. Where:
            r, k = self.reader, self.reader.keys
            g = getattr(k, "guard", None)
            print(f"-- {self.name}: Grillo+T silent; reader queue {r._q.qsize()}, voice on {r.voice.activate}, "
                  f"voice queue {r.voice._queue.qsize()}, gen {r.voice._gen}; keys ok {k.ok} grillo {k._grillo} "
                  f"down {sorted(k._down)} capture {k.capture} esc {k.on_esc} quick {bool(k.quick_ones)} "
                  f"seen {k.seen_ones}; guard raw {g.raw_count if g else None}; threads:", flush=True)
            faulthandler.dump_traceback(file=sys.stdout, all_threads=True)
        self.step("Grillo+Tab: focus", lambda: grillo(TAB))

    def read_window(self) -> None:
        s = self.step("Grillo+B: finestra", lambda: grillo(ord("B")), wait=1.5, until=12, more=3)
        # The title and "still reading" are not the window: something more must be said.
        title = win32gui.GetWindowText(self.hwnd)
        s["ok"] = any(d.strip() and d not in (title, "Leggo la finestra", "Reading the window") for d in s["detto"])
        self.reader.voice.silence()

    def assistant(self, click: bool = True) -> None:
        """What the assistant sees and does: read_screen, then a click on a harmless control."""
        t0 = time.perf_counter()
        try:
            snap = screen.capture()
            text = screen.read_screen()
        except Exception as e:
            self.steps.append({"passo": "assistente: read_screen", "ok": False, "detto": [repr(e)]})
            return
        named = [c for c in snap.controls if c.name and c.name != screen._NO_NAME]
        unnamed = [c for c in snap.controls if not c.name or c.name == screen._NO_NAME]
        self.steps.append({"passo": "assistente: read_screen", "ok": bool(named or snap.texts),
                           "detto": [text[:1500]], "controlli": len(snap.controls), "senza_nome": len(unnamed),
                           "testi": len(snap.texts), "ocr": snap.ocr, "ms": round((time.perf_counter() - t0) * 1000)})
        if not click:
            return
        target = next((c for c in named if c.kind in CLICK_SAFE and not screen._DANGER.search(c.name)), None)
        if not target:
            self.notes.append("no harmless control to click (tab or item)")
            return
        voice = self.reader.voice
        n = len(voice.spoken)
        try:
            result = screen.click(number=target.id)
        except Exception as e:
            result = repr(e)
        time.sleep(1.2)
        f = events.focus_now() or {}
        self.steps.append({"passo": f"assistente: click [{target.id}] {target.label()}",
                           "ok": result.startswith("Clicked"), "detto": [result, *list(voice.spoken)[n:]],
                           "focus_nome": (f.get("nome") or "")[:80], "focus_tipo": f.get("tipo")})

    def type_text(self, text: str, check: str = "") -> None:
        def go():
            for c in text:
                if c == " ":
                    key(0x20)
                elif c.isdigit() or c.isalpha():
                    key(ord(c.upper()))
                time.sleep(0.08)
        self.step(f"scrive «{text}»", go, check=check or text[-1])


# --- the apps ---------------------------------------------------------------------------

def opened(reader, name, command, title="", wait=15.0, shell=False, invoker=False):
    """invoker: for the programs that ask to run as administrator (MMC consoles, Registry Editor) they are
    started as a normal user would get them, without the UAC prompt that would stop the tour."""
    before = visible_windows()
    n_said = len(reader.voice.spoken)
    env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker") if invoker else None
    try:
        if isinstance(command, str):
            os.startfile(command)
        else:
            subprocess.Popen(command, shell=shell, env=env)
    except Exception as e:
        return None, f"cannot launch: {e!r}", before
    hwnd = wait_new_window(before, title, wait)
    if not hwnd:
        return None, "no window appeared", before
    time.sleep(1.0)
    if not in_foreground(hwnd):
        title = win32gui.GetWindowText(hwnd)
        if hwnd not in before:  # never leave behind a window the tour opened
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:  # an administrator window: a normal program cannot close it
                pass
        return None, f"«{title}» did not come to the foreground", before
    t = Tour(name, reader, hwnd)
    reader.voice.wait_for(3)
    said = list(reader.voice.spoken)[n_said:]
    t.steps.append({"passo": "apertura", "detto": said, "ok": any(d.strip() for d in said),
                    "muto": not any(d.strip() for d in said)})
    t.notes.append(f"window «{win32gui.GetWindowText(hwnd)}», class {win32gui.GetClassName(hwnd)}, "
                   f"process {process_name(hwnd)}, elevated {elevated(hwnd)}")
    return t, "", before


def close(t: Tour, before: set[int]) -> None:
    t.reader.voice.silence()
    if t.hwnd in before:
        t.notes.append("the window was already open: left open")
        return
    for h in (visible_windows() - before):
        try:
            if win32process.GetWindowThreadProcessId(h)[1] == win32process.GetWindowThreadProcessId(t.hwnd)[1] \
                    and h != t.hwnd:
                win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass
    try:
        win32gui.PostMessage(t.hwnd, win32con.WM_CLOSE, 0, 0)
    except Exception:
        pass
    time.sleep(1.0)
    if win32gui.IsWindow(t.hwnd) and user32.GetForegroundWindow() == t.hwnd:
        key(ESC)  # a dialog that ignores WM_CLOSE (Optimize Drives) closes with Esc, as with its Close button
        time.sleep(1.0)
        if win32gui.IsWindow(t.hwnd):
            # Still there (Optimize Drives ignores both): the tour opened it, so it ends its process, or it would
            # stay in front and spoil every app after it.
            try:
                import win32api
                pid = win32process.GetWindowThreadProcessId(t.hwnd)[1]
                win32api.TerminateProcess(win32api.OpenProcess(0x0001, False, pid), 1)  # PROCESS_TERMINATE
                t.notes.append("the window did not close: its process was ended")
            except Exception:
                t.notes.append("the window did not close")


def generic(command, title="", tabs=6, arrows=3, click=True, wait=15.0, extra=None, settle=1.0, invoker=False):
    def run(reader, folder, name):
        t, err, before = opened(reader, name, command, title, wait, invoker=invoker)
        if not t:
            return err
        try:
            time.sleep(settle)
            t.basics()
            t.walk(tabs, arrows)
            if extra:
                extra(t, folder)
            if t.front():
                t.read_window()
                t.assistant(click)
        finally:
            close(t, before)
        return t
    return run


def notepad(reader, folder, name):
    file = os.path.join(folder, "grillo sistema.txt")
    with open(file, "w", encoding="utf-8") as f:
        f.write("Prima riga\nSeconda riga\n")
    t, err, before = opened(reader, name, ["notepad.exe", file], "grillo sistema")
    if not t:
        return err
    try:
        t.basics()
        # The Open dialog of Windows (common file dialog).
        t.step("Ctrl+O: finestra Apri", lambda: combo(CTRL, ord("O")), wait=2.0, check="Apri|Open")
        for i in range(5):
            t.step(f"Apri: Tab {i + 1}", lambda: key(TAB))
        t.step("Apri: Grillo+B", lambda: grillo(ord("B")), wait=1.5, until=10)
        t.reader.voice.silence()
        t.step("Apri: Esc", lambda: key(ESC), wait=1.0)
        t.step("Ctrl+Fine", lambda: combo(CTRL, 0x23))
        t.type_text("ciao grillo", check="grillo|o")
        t.step("Su: riga", lambda: key(UP), check="Seconda riga")
        t.step("Alt: barra dei menu", lambda: key(ALT), check="File|menu")
        t.step("Destra: menu Modifica", lambda: key(RIGHT), check="Modifica|Edit")
        t.step("Giù: apre il menu", lambda: key(DOWN))
        t.step("Giù: voce", lambda: key(DOWN))
        t.step("Esc", lambda: key(ESC))
        t.step("Esc", lambda: key(ESC))
        # Closing a modified file: the "save?" question.
        t.step("Alt+F4: salvare?", lambda: combo(ALT, 0x73), wait=1.5, check="salvare|save")
        t.step("Tab nella domanda", lambda: key(TAB))
        t.read_window()
        t.step("N: non salvare", lambda: key(ord("N")), wait=1.0)
    finally:
        close(t, before)
    return t


def wordpad(reader, folder, name):
    t, err, before = opened(reader, name, ["write.exe"], "wordpad")
    if not t:
        return err
    try:
        time.sleep(1.0)
        t.basics()
        t.type_text("prova grillo", check="grillo|o")
        t.step("Home", lambda: key(HOME), check="prova")
        t.step("Alt: barra multifunzione", lambda: key(ALT))
        t.step("Esc", lambda: key(ESC))
        t.read_window()
        t.assistant(click=True)
        t.step("Alt+F4: salvare?", lambda: combo(ALT, 0x73), wait=1.5, check="salvare|save")
        t.step("N: non salvare", lambda: key(ord("N")), wait=1.0)
    finally:
        close(t, before)
    return t


def console(command, title, line):
    def run(reader, folder, name):
        t, err, before = opened(reader, name, command, title)
        if not t:
            return err
        try:
            time.sleep(1.5)
            t.basics()
            t.type_text(line, check=line.split()[-1][-1])
            t.step("Invio: risultato", lambda: key(ENTER), wait=2.0, until=6, check="grillo")
            t.read_window()
            t.assistant(click=False)
        finally:
            close(t, before)
        return t
    return run


def explorer_props(reader, folder, name):
    where = os.path.join(folder, "grillo cartella sistema")
    os.mkdir(where)
    for f in ("alfa.txt", "beta.txt"):
        open(os.path.join(where, f), "w").close()
    t, err, before = opened(reader, name, ["explorer.exe", where], "grillo cartella sistema")
    if not t:
        return err
    try:
        time.sleep(1.5)
        t.basics()
        t.step("Giù: file", lambda: key(DOWN), check="beta")
        t.step("Alt+Invio: proprietà", lambda: combo(ALT, ENTER), wait=2.0, check="Proprietà|Properties")
        for i in range(4):
            t.step(f"Proprietà: Tab {i + 1}", lambda: key(TAB))
        t.step("Ctrl+Tab: scheda dopo", lambda: combo(CTRL, TAB), check="Sicurezza|Security|Dettagli|Details|Versioni")
        t.read_window()
        t.step("Esc: chiude proprietà", lambda: key(ESC), wait=1.0)
        t.step("F6: riquadri", lambda: key(F6))
        t.step("F6: riquadri", lambda: key(F6))
        t.step("Alt+D: indirizzo", lambda: combo(ALT, ord("D")), check="indirizzo|address|grillo")
        t.step("Esc", lambda: key(ESC))
        t.read_window()
        t.assistant(click=False)
    finally:
        close(t, before)
    return t


def shell(name_key, keys, title="", tabs=0, arrows=3, typed="", close_keys=(ESC,), launch=None):
    """A part of the Windows shell (Start, search, Win+X): opened with keys (or with `launch`, a command, for the
    flyouts of the notification area), closed with Esc."""
    def run(reader, folder, name):
        fg0 = user32.GetForegroundWindow()
        t = Tour(name, reader, fg0)
        t.front = lambda: True  # the shell surfaces are other windows: never stop for the foreground
        start = launch if callable(launch) else (lambda: subprocess.Popen(launch))
        t.step(f"{name_key}: apre", start if launch else (lambda: combo(*keys)),
               wait=2.5 if launch else 1.5, until=4)
        fg = user32.GetForegroundWindow()
        t.notes.append(f"in front «{win32gui.GetWindowText(fg)}», class {win32gui.GetClassName(fg)}, "
                       f"process {process_name(fg)}")
        t.hwnd = fg
        try:
            if typed:
                t.type_text(typed)
                time.sleep(1.0)
            t.step("Grillo+Tab: focus", lambda: grillo(TAB))
            for j in range(arrows):
                t.step(f"Giù {j + 1}", lambda: key(DOWN))
            for i in range(tabs):
                t.step(f"Tab {i + 1}", lambda: key(TAB))
            t.assistant(click=False)
        finally:
            for k in close_keys:
                key(k)
                time.sleep(0.4)
            reader.voice.silence()
            time.sleep(0.8)
        return t
    return run


def tray_button(*fragments: str):
    """Presses the notification-area icon whose name has one of the fragments, as a click does: the flyout
    that opens is the one Windows 10 shows (sndvol -f opens the old one of Windows 7)."""
    def press():
        root = events.uia().ElementFromHandle(win32gui.FindWindow("Shell_TrayWnd", None))
        found = root.FindAll(4, events.uia().CreatePropertyCondition(30003, 50000))  # 4 = descendants, buttons
        for i in range(found.Length):
            button = found.GetElement(i)
            if any(f in (button.CurrentName or "").lower() for f in fragments):
                import comtypes.gen.UIAutomationClient as U
                button.GetCurrentPattern(10000).QueryInterface(U.IUIAutomationInvokePattern).Invoke()
                return
        raise RuntimeError(f"no notification-area icon with {fragments}")
    return press


def print_dialog(reader, folder, name):
    """The Print dialog of Windows, from Notepad (Ctrl+P), closed with Esc: nothing is printed."""
    file = os.path.join(folder, "grillo stampa.txt")
    with open(file, "w", encoding="utf-8") as f:
        f.write("Prova di stampa\n")
    t, err, before = opened(reader, name, ["notepad.exe", file], "grillo stampa")
    if not t:
        return err
    try:
        t.step("Ctrl+P: finestra Stampa", lambda: combo(CTRL, ord("P")), wait=2.5, check="Stampa|Print")
        t.step("Grillo+Tab: focus", lambda: grillo(TAB))
        for i in range(6):
            t.step(f"Stampa: Tab {i + 1}", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
        t.step("Esc: chiude Stampa", lambda: key(ESC), wait=1.0)
    finally:
        close(t, before)
    return t


def disk_cleanup(reader, folder, name):
    """Disk Cleanup: first a small dialog while it measures the files, then the real one («Pulizia disco per (C:)»).
    It never presses Enter or Space: the files are not deleted. Closed with Esc, as Cancel."""
    before = visible_windows()
    subprocess.Popen(["cleanmgr.exe", "/d", "C"])
    hwnd, end = 0, time.monotonic() + 120
    while not hwnd and time.monotonic() < end:
        for h in visible_windows() - before:
            if re.search(r"pulizia disco per|disk cleanup for", win32gui.GetWindowText(h), re.I):
                hwnd = h
        time.sleep(0.5)
    if not hwnd:
        return "the Disk Cleanup dialog did not appear"
    time.sleep(1.5)
    if not in_foreground(hwnd):
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return "Disk Cleanup did not come to the foreground"
    t = Tour(name, reader, hwnd)
    try:
        t.basics()
        t.walk(5, 3)
        t.read_window()
        t.assistant(click=False)
    finally:
        close(t, before)
    return t


def in_notepad(name_key, keys, arrows=2, tabs=2):
    """A shell panel that needs a text field (Win+V clipboard history, Win+. emoji): opened from Notepad, closed
    with Esc. Nothing is chosen, so nothing is written."""
    def run(reader, folder, name):
        file = os.path.join(folder, f"grillo {name}.txt")
        open(file, "w").close()
        t, err, before = opened(reader, name, ["notepad.exe", file], f"grillo {name}")
        if not t:
            return err
        t.front = lambda: True
        try:
            t.step(f"{name_key}: apre", lambda: combo(*keys), wait=2.0, until=4)
            fg = user32.GetForegroundWindow()
            t.notes.append(f"in front «{win32gui.GetWindowText(fg)}», class {win32gui.GetClassName(fg)}, "
                           f"process {process_name(fg)}")
            t.step("Grillo+Tab: focus", lambda: grillo(TAB))
            for j in range(arrows):
                t.step(f"Giù {j + 1}", lambda: key(DOWN))
            for i in range(tabs):
                t.step(f"Tab {i + 1}", lambda: key(TAB))
            t.assistant(click=False)
            t.step("Esc", lambda: key(ESC), wait=1.0)
        finally:
            close(t, before)
        return t
    return run


def alt_tab(reader, folder, name):
    t = Tour(name, reader, user32.GetForegroundWindow())
    t.front = lambda: True
    key(ALT, up=False)
    try:
        t.step("Alt+Tab", lambda: key(TAB), wait=1.2)
        t.step("Tab", lambda: key(TAB))
        t.step("Tab", lambda: key(TAB))
        t.step("Esc", lambda: key(ESC))
    finally:
        key(ALT, down=False)
        reader.voice.silence()
    return t


def run_dialog(reader, folder, name):
    t = Tour(name, reader, 0)
    t.front = lambda: True
    t.step("Win+R: Esegui", lambda: combo(WIN, ord("R")), wait=1.5, check="Esegui|Run|Apri|Open")
    t.hwnd = user32.GetForegroundWindow()
    try:
        t.type_text("notepad", check="d")
        t.step("Tab", lambda: key(TAB), check="OK")
        t.step("Tab", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
    finally:
        win32gui.PostMessage(t.hwnd, win32con.WM_CLOSE, 0, 0)
        reader.voice.silence()
        time.sleep(0.8)
    return t


def cpl(applet):
    return ["control.exe", applet]


def msc(snapin, title, **k):
    return generic(["mmc.exe", snapin], title, invoker=True, **k)


APPS = {
    # Classic Win32 programs
    "blocconote": notepad,
    "wordpad": wordpad,
    "paint": generic(["mspaint.exe"], "paint", tabs=4, arrows=0),
    "mappa_caratteri": generic(["charmap.exe"], "caratteri|character", tabs=6),
    "prompt": console(["cmd.exe"], "cmd.exe|prompt", "echo grillo"),
    "powershell": console(["powershell.exe", "-NoLogo"], "powershell", "echo grillo"),
    "esplora_proprieta": explorer_props,
    "esegui": run_dialog,
    "versione": generic(["winver.exe"], "windows", tabs=2),
    "mixer": generic(["sndvol.exe"], "mixer|volume", tabs=4, arrows=0),
    "info_sistema": generic(["msinfo32.exe"], "informazioni|information", tabs=4, wait=25, settle=4),
    "dxdiag": generic(["dxdiag.exe"], "directx", tabs=4, wait=20, settle=4),
    "desktop_remoto": generic(["mstsc.exe"], "desktop remoto|remote desktop", tabs=4, arrows=0),
    # Control Panel and its applets
    "pannello_controllo": generic(["control.exe"], "pannello di controllo|control panel", tabs=6),
    "programmi": generic(cpl("appwiz.cpl"), "programmi|programs", tabs=6, settle=2),
    "audio": generic(cpl("mmsys.cpl"), "audio|sound", tabs=4),
    "mouse": generic(cpl("main.cpl"), "mouse", tabs=4),
    "data_ora": generic(cpl("timedate.cpl"), "data|date", tabs=4),
    "connessioni_rete": generic(cpl("ncpa.cpl"), "connessioni|connections", tabs=4),
    "opzioni_risparmio": generic(cpl("powercfg.cpl"), "risparmio|power", tabs=4),
    "area_geografica": generic(cpl("intl.cpl"), "area|region", tabs=4),
    # Management consoles (MMC)
    "servizi": msc("services.msc", "servizi|services", tabs=3, settle=2),
    "visualizzatore_eventi": msc("eventvwr.msc", "eventi|event", tabs=3, settle=3),
    "utilita_pianificazione": msc("taskschd.msc", "pianificazione|scheduler", tabs=3, settle=3),
    "gestione_computer": msc("compmgmt.msc", "gestione computer|computer management", tabs=3, settle=3),
    "editor_registro": generic(["regedit.exe"], "registro|registry", tabs=3, invoker=True),
    "gestione_dispositivi": msc("devmgmt.msc", "dispositivi|device", tabs=3, settle=2),
    # Modern apps (UWP)
    "calcolatrice": generic("calculator:", "calcolatrice|calculator", tabs=4, arrows=0),
    "impostazioni": generic("ms-settings:", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_info": generic("ms-settings:about", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_audio": generic("ms-settings:sound", "impostazioni|settings", tabs=6, settle=2),
    "foto": generic("ms-photos:", "foto|photos", tabs=5, settle=3),
    "sveglie": generic("ms-clock:", "sveglie|alarms", tabs=5, settle=2),
    "store": generic("ms-windows-store:", "store", tabs=5, settle=4),
    "cattura": generic("ms-screensketch:", "cattura|snip", tabs=4, arrows=0, settle=2),
    "registratore": generic("ms-callrecording:", "registratore|recorder", tabs=3, arrows=0, settle=2),
    "posta": generic("outlookmail:", "posta|mail", tabs=5, settle=4),
    "mappe": generic("bingmaps:", "mappe|maps", tabs=4, arrows=0, settle=4),
    "film_tv": generic("mswindowsvideo:", "film|movies", tabs=5, settle=3),
    "groove": generic("mswindowsmusic:", "groove", tabs=5, settle=3),
    "suggerimenti": generic("ms-get-started:", "suggerimenti|tips", tabs=4, settle=3),
    # The shell
    "start": shell("Win", (WIN,), arrows=4, tabs=2),
    "cerca": shell("Win+S", (WIN, ord("S")), typed="calcolatrice", arrows=3),
    "menu_win_x": shell("Win+X", (WIN, ord("X")), arrows=5),
    "centro_notifiche": shell("Win+A", (WIN, ord("A")), arrows=2, tabs=3),
    "barra_applicazioni": shell("Win+T", (WIN, ord("T")), arrows=0, tabs=0, close_keys=(RIGHT, RIGHT, ESC)),
    "area_notifica": shell("Win+B", (WIN, ord("B")), arrows=0, tabs=0, close_keys=(ESC,)),
    "alt_tab": alt_tab,
    # Added on 2026-12-14 from «App di sistema non provate»: the high priority ones that can be automated.
    "sicurezza_windows": generic("windowsdefender:", "sicurezza|security", tabs=6, settle=3),
    "impostazioni_update": generic("ms-settings:windowsupdate", "impostazioni|settings", tabs=6, settle=3),
    "impostazioni_bluetooth": generic("ms-settings:bluetooth", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_rete": generic("ms-settings:network", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_app": generic("ms-settings:appsfeatures", "impostazioni|settings", tabs=6, settle=4),
    "impostazioni_schermo": generic("ms-settings:display", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_archiviazione": generic("ms-settings:storagesense", "impostazioni|settings", tabs=6, settle=3),
    "impostazioni_accessibilita": generic("ms-settings:easeofaccess-narrator", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_account": generic("ms-settings:yourinfo", "impostazioni|settings", tabs=6, settle=2),
    "impostazioni_privacy": generic("ms-settings:privacy", "impostazioni|settings", tabs=6, settle=2),
    "assistenza_rapida": generic("quickassist.exe", "assistenza rapida|quick assist", tabs=4, click=False, settle=4),
    "stampa": print_dialog,
    "pulizia_disco": disk_cleanup,
    "deframmenta": generic(["dfrgui.exe"], "ottimizza|optimize", tabs=4, settle=3, invoker=True, click=False),
    "appunti_win_v": in_notepad("Win+V", (WIN, ord("V"))),
    "emoji_win_punto": in_notepad("Win+.", (WIN, 0xBE)),
    "visualizzazione_attivita": shell("Win+Tab", (WIN, TAB), arrows=0, tabs=3),
    "proietta_win_p": shell("Win+P", (WIN, ord("P")), arrows=2, tabs=0),
    "connetti_win_k": shell("Win+K", (WIN, ord("K")), arrows=1, tabs=2),
    "volume_riquadro": shell("riquadro volume", (), arrows=0, tabs=3,
                             launch=tray_button("altoparlant", "speaker", "cuffie", "headphones", "volume")),
    "rete_riquadro": shell("riquadro rete", (), arrows=2, tabs=2, launch=["explorer.exe", "ms-availablenetworks:"]),
    # Last: always-on-top windows (on-screen keyboard, Steps Recorder) and administrator ones, which a
    # normal program cannot close and which would cover the apps after them.
    "sistema_proprieta": generic("SystemPropertiesAdvanced.exe", "propriet|properties", tabs=4),
    "registratore_passi": generic("psr.exe", "registrazione azioni|steps recorder", tabs=3, arrows=0),
    "tastiera_su_schermo": generic("osk.exe", "tastiera|keyboard", tabs=0, arrows=0, click=False),
    "monitoraggio_risorse": generic(["resmon.exe"], "risorse|resource", tabs=4, settle=3),
    "gestione_attivita": generic("taskmgr.exe", "gestione attivit|task manager", tabs=4),
    # Always on top and it zooms the screen: the very last one.
    "lente": generic("magnify.exe", "lente|magnifier", tabs=3, arrows=0, click=False, settle=2),
}


def summary(t: Tour) -> dict:
    nav = [s for s in t.steps if s["passo"].startswith(("Tab", "Giù", "Apri: Tab", "Proprietà: Tab", "Grillo+Tab"))]
    return {"passi": len(t.steps), "passi_ok": sum(bool(s.get("ok")) for s in t.steps),
            "muti": sum(bool(s.get("muto")) for s in nav), "navigazione": len(nav),
            "focus_senza_nome": sum(1 for s in nav if s.get("focus_tipo") and not s.get("focus_nome")),
            "sconosciuto": sum(bool(s.get("sconosciuto")) for s in t.steps)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("which", nargs="*", help=f"which apps (default: all): {', '.join(APPS)}")
    add_flag(parser, "--play", "--suona", action="store_true", help="with the real voice", dest="play")
    parser.add_argument("--report", metavar="FILE", help="everything said, per app (JSON)")
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="the outcome per step", dest="outcome")
    args = parser.parse_args()
    unknown = [a for a in args.which if a not in APPS]
    if unknown:
        sys.exit(f"unknown apps: {unknown}")
    logging.basicConfig(level=logging.WARNING)
    sys.stdout.reconfigure(line_buffering=True)
    voice = Speaker(mute=not args.play)
    voice.pronunciation = Pronunciation([])
    # The voice keeps only the last 500 sentences: on a long tour the count of the new ones would stop at 500
    # and everything would look silent. Here it keeps them all.
    voice.spoken = collections.deque()
    reader = Reader(voice=voice, also_injected=True, with_receivers=False)
    original = reader.change_voice

    def change_voice():  # who turns the voice off, if someone does
        print("-- change_voice called from:", flush=True)
        faulthandler.dump_traceback(file=sys.stdout, all_threads=False)
        original()
    reader.change_voice = change_voice
    if not reader.ready_flag():
        sys.exit("The reader did not start")
    before = reader_present(True)
    folder = tempfile.mkdtemp(prefix="grillo_sistema_")
    report: dict[str, dict] = {}
    steps: list[dict] = []
    try:
        for name in args.which or list(APPS):
            faulthandler.dump_traceback_later(240, exit=True)
            t0 = time.monotonic()
            try:
                result = APPS[name](reader, folder, name)
            except Exception as e:
                result = repr(e)
            if isinstance(result, str):
                report[name] = {"errore": result}
                steps.append({"nome": f"{name}: avvio", "ok": False, "detto": result})
                print(f"== {name}: NOT RUN, {result}")
                continue
            sm = summary(result)
            report[name] = {"note": result.notes, "riassunto": sm, "passi": result.steps,
                            "secondi": round(time.monotonic() - t0, 1)}
            steps += [{"nome": f"{name}: {s['passo']}", "ok": bool(s.get("ok")),
                       "detto": " | ".join(map(str, s.get("detto", [])))[:300]} for s in result.steps]
            print(f"== {name}: {sm['passi_ok']}/{sm['passi']} ok, {sm['muti']} silent of {sm['navigazione']} moves, "
                  f"{sm['focus_senza_nome']} unnamed focus; {'; '.join(result.notes)}")
            if args.report:  # written after every app: a hang later does not lose what was done
                with open(args.report, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
    finally:
        faulthandler.cancel_dump_traceback_later()
        reader_present(before)
        reader.keys.close()
        time.sleep(0.5)
        shutil.rmtree(folder, ignore_errors=True)
    sys.exit(outcome.write(args.outcome, "sistema", outcome.unique_names(steps)))


if __name__ == "__main__":
    main()
