# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the reader receives from an application that «cannot be read»: for «Report a problem» (report_run.py) and for
tools\\diagnosi.bat.

For a window it writes: process, permissions, child windows, the element with focus (with the errors the reader usually
does not record), its containers, the tree of elements and what Grillo+B would find; it does this twice, a few seconds
apart, to see whether the application exposes the content late. The Recorder also writes the Windows events (the ones
Grillo listens to), the UI Automation focus ones (which it does not listen to) and the announcements, saying which ones
the reader would throw away. On the Mac the same, with the accessibility of macOS (mac/diagnosis.py): each system has a
class for what is asked of it (Windows, Mac) and one for the questions to an application (Uia, Ax), with the same calls.

The screen texts are masked (only the length stays), unless asked otherwise. The keyboard is not recorded.

Never in the reader's process: every question here may wait for an application that does not answer. And some
applications (Chromium-based ones) turn accessibility on precisely when someone queries them.
"""

import ctypes
import os
import re
import threading
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterator
from ctypes import wintypes

from . import platform

WAIT_FIRST = 1.0    # seconds after the window change: the first reading
WAIT_SECOND = 5.0  # seconds between the first and the second reading
TREE_MAX = 500  # elements of the tree written at most
TREE_TIME = 15.0   # seconds at most to walk the tree
FRAMEWORK = 30024     # UIA property «FrameworkId»: Win32, WPF, XAML, Chrome...
LOOK_EVERY = 0.3  # seconds between two looks at the window in front
TRIES = 3  # how many times a window left too soon is read again

Write = Callable[[str], None]


# --- parts without Windows (tested anywhere) ---------------------------------------------

def mask(text, texts: bool) -> str:
    """A text read from the screen: as it is with --texts, otherwise only how long it is."""
    text = str(text or "")
    if not text or text.isspace():
        return ""
    if texts:
        return " ".join(text[:2000].split())[:200]
    return f"<{len(text)} characters>"  # as it is, in no time: a field may hold megabytes, and a key waits for this


# A class or an identifier as programmers write them: one word, and not a long one.
_NAME = re.compile(r"[#\w][\w.:#@$-]{0,59}", re.ASCII)
_NAMES_WITH_SPACES = ("Internet Explorer_Server",)
# The classes of the windows that show web pages: there the names of the elements are chosen by the page.
_WEB = re.compile(r"Chrome_|Mozilla|CefBrowser|Internet Explorer_Server|WebView", re.IGNORECASE)

_WEB_FRAMEWORKS = ("Chrome", "Gecko", "InternetExplorer")  # also in a window of another class (Qt WebEngine)


def name_of(value, native: bool) -> str:
    """A class or an identifier, if a program chose it (native) and it looks like one: otherwise only its length."""
    value = str(value or "")
    if native and value.startswith("HwndWrapper["):  # WPF: inside there is the name of the program, and a number
        return "HwndWrapper[...]"
    if not value or native and (_NAME.fullmatch(value) or value in _NAMES_WITH_SPACES):
        return value
    return f"<{len(value)} characters>"


def masked_copy(d: dict, texts: bool) -> dict:
    """The description of an element with name, value and help masked: used to make
    reader.phrase say the same sentence Grillo would say, without the contents."""
    out = dict(d)
    for key in ("nome", "valore", "aiuto"):
        if out.get(key):
            out[key] = mask(out[key], texts)
    if not texts:
        out["pid"] = None  # without it the label the user gave (labels.py) is not found: it is a text too
        out["ha_intervallo"], out["intervallo"] = False, None  # the number of a slider says as much as a text
        out["tipo_locale"] = mask(out.get("tipo_locale"), texts)
        out["di_menu"] = [mask(text, texts) for text in out.get("di_menu") or []]
        if out.get("colonne"):
            out["colonne"] = [mask(text, texts) for text in out["colonne"]]
    return out


# What of an element goes in a report (events.PROPERTIES): the texts only as their length.
CARD_TEXTS = ("nome", "valore", "aiuto")
CARD_NUMBERS = ("tipo", "hwnd", "pid", "abilitato", "password", "ha_valore", "sola_lettura", "ha_spunta", "spunta",
                "ha_espansione", "espansione", "ha_selezione", "selezionato", "ha_intervallo", "posizione", "quanti")
CARD_NAMES = ("classe", "id_auto")


# The identifiers AppKit gives by itself. The others, on the Mac, hold what the app wants, also a phone number.
_APPKIT_IDENTIFIER = re.compile(r"_NS:\d+")


def element_card(d: dict) -> dict:
    """An element as the reader has it, without its texts: only simple values, for a message of the channel."""
    card = {k: mask(d[k], False) for k in CARD_TEXTS if d.get(k)}
    card.update({k: d[k] for k in CARD_NUMBERS if isinstance(d.get(k), (int, float))})
    # Only the elements that are a window of their own: of the others the reader does not know whether they are of a page.
    card.update({k: name_of(d[k], bool(d.get("hwnd"))) for k in CARD_NAMES if isinstance(d.get(k), str) and d[k]})
    if (platform.MAC and str(d.get("classe", "")).startswith("AX") and "id_auto" in card
            and not _APPKIT_IDENTIFIER.fullmatch(d["id_auto"])):
        card["id_auto"] = name_of(d["id_auto"], False)
    return card


def error_text(e: BaseException, texts: bool) -> str:
    """An error, and where it came from. Its words may hold a text of the screen: only the kind, with the texts masked."""
    frames = " < ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}"
                        for f in reversed(traceback.extract_tb(e.__traceback__)[-4:]))
    code = getattr(e, "hresult", None) or getattr(e, "winerror", None) or getattr(e, "errno", None)
    number = f" {code & 0xFFFFFFFF:#x}" if isinstance(code, int) else ""
    if number == " 0x80131505":  # UIA_E_TIMEOUT
        number += " timeout"
    what = repr(e) if texts else type(e).__name__ + number
    return f"{what} ({frames})" if frames else what


def spoken_by_grillo_b(elements: list[dict], containers: set, name_of) -> list[dict]:
    """The elements that Grillo+B would pronounce (see reader.read_window)."""
    return [d for d in elements if name_of(d) and d.get("tipo") not in containers]


def announcement_outcome(pid: int, foreground_pid: int) -> str:
    """The same rule as reader._announcement."""
    if pid and pid != foreground_pid:
        return f"DISCARDED by Grillo (process {pid}, the foreground is {foreground_pid})"
    return "accepted by Grillo"


# --- Windows ------------------------------------------------------------------------------

def trial(write: Write, what: str, function, texts: bool = False) -> None:
    """A piece of diagnosis that fails is noted and does not stop the rest."""
    try:
        function()
    except Exception as e:
        write(f"ERROR in «{what}»: {error_text(e, texts)}")


class Windows:
    """The few Windows calls needed, with the declared types (needed on 64 bit)."""

    SYSTEM, CHILDREN = "Windows", "Child windows"

    def questions(self, events):
        return Uia(events)

    def window(self, number: int) -> int:
        """The window of a request: on Windows its number is the same for every process."""
        return number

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

    def _path(self, pid: int) -> str:
        h = self.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return f"? (error {ctypes.get_last_error()})"
        try:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if self.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return buf.value
            return "?"
        finally:
            self.kernel32.CloseHandle(h)

    def program(self, pid: int) -> str:
        return os.path.basename(self._path(pid))

    def version(self, pid: int) -> str:
        """The version of the program, from its file: "-" if it does not say."""
        path, library = self._path(pid), ctypes.WinDLL("version", use_last_error=True)
        library.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        library.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        library.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                           ctypes.POINTER(wintypes.UINT)]
        size = library.GetFileVersionInfoSizeW(path, None)
        data = ctypes.create_string_buffer(size or 1)
        fixed, n = ctypes.c_void_p(), wintypes.UINT()
        if (not size or not library.GetFileVersionInfoW(path, 0, size, data)
                or not library.VerQueryValueW(data, "\\", ctypes.byref(fixed), ctypes.byref(n)) or n.value < 16):
            return "-"
        high, low = ctypes.cast(fixed, ctypes.POINTER(wintypes.DWORD))[2:4]  # VS_FIXEDFILEINFO: dwFileVersionMS, LS
        return f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"

    def elevated(self, pid: int | None = None) -> str:
        """Whether a process runs as administrator (pid None: this script)."""
        h = self.kernel32.GetCurrentProcess() if pid is None else self.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return f"cannot be checked (error {ctypes.get_last_error()})"
        token = ctypes.c_void_p()
        try:
            if not self.advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
                return f"cannot be checked (error {ctypes.get_last_error()}): maybe administrator"
            value, n = wintypes.DWORD(), wintypes.DWORD()
            if not self.advapi32.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(n)):
                return f"cannot be checked (error {ctypes.get_last_error()})"
            return "YES, administrator" if value.value else "no"
        finally:
            if token:
                self.kernel32.CloseHandle(token)
            if pid is not None:
                self.kernel32.CloseHandle(h)

    def about(self, pid: int) -> str:
        return f"Started as administrator: {self.elevated(pid)}"

    def visible(self, hwnd: int) -> bool:
        return bool(self.user32.IsWindowVisible(hwnd))

    def listen(self, events, write, changes: Counter, texts: bool) -> list:
        """Hooks the events of Windows and those of UI Automation. Returns what must be kept alive."""
        events.uia()
        listen_winevent(self, write, changes)
        kept: list = []
        trial(write, "UIA focus events", lambda: kept.append(listen_focus_uia(self, events, write)), texts)
        return kept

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


_EVENTS = {0x0003: "window in foreground", 0x0004: "menu bar start", 0x0006: "menu opening",
           0x0010: "dialog opening", 0x8005: "focus"}
_CHANGES = {0x8006: "selection", 0x8007: "selection added", 0x8008: "selection removed", 0x800A: "state",
          0x800C: "name", 0x800E: "value", 0x8014: "text selection"}


def listen_winevent(w: Windows, write, changes: Counter) -> None:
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
                    write(f"[WinEvent] {_EVENTS[kind]}: {w.program(pid)} ({pid}), class {name_of(w.class_name(hwnd), True)}")
                elif kind in _CHANGES:
                    changes[(w.program(w.pid(hwnd)), _CHANGES[kind])] += 1
            except Exception as e:
                write(f"[WinEvent] not read: {error_text(e, False)}")

        proc = proc_type(event)
        hooks = [user32.SetWinEventHook(a, b, None, proc, 0, 0, 2)  # 2: not the events of this process
                 for a, b in ((0x0003, 0x0010), (0x8005, 0x8014))]
        write("WinEvent hooked" if all(hooks) else f"WinEvent NOT hooked ({ctypes.get_last_error()})")
        ready_flag.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=run, daemon=True).start()
    ready_flag.wait(5)


def listen_focus_uia(w: Windows, events, write):
    """The UI Automation focus events: Grillo does not listen to them. If they arrive here and the
    WinEvents do not, that application moves focus without the reader knowing."""
    import comtypes
    from comtypes.gen import UIAutomationClient as U

    class Focus(comtypes.COMObject):
        _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

        def HandleFocusChangedEvent(self, sender):
            try:
                pid = int(sender.CachedProcessId or 0)
                write(f"[focus UIA] {w.program(pid)} ({pid}), type {sender.CachedControlType}, "
                       f"class {name_of(sender.CachedClassName, bool(sender.CachedNativeWindowHandle))}")
            except Exception as e:
                write(f"[focus UIA] not read: {error_text(e, False)}")
            return 0

    handler = Focus()
    events.uia().AddFocusChangedEventHandler(events.cache(), handler)
    return handler  # va tenuto in vita da chi chiama


class Uia:
    """The questions of the diagnosis to an application, with UI Automation."""

    NO_TEXT = "no TextPattern or no cursor"

    def __init__(self, events):
        self._events = events

    def focused(self):
        # Not events.focus_now(): that one swallows the error, which here is exactly what is needed.
        return self._events.uia().GetFocusedElementBuildCache(self._events.cache())

    def describe(self, el) -> dict:
        return self._events.describe(el)

    def more(self, el, write: Write) -> None:
        write(f"  framework: {name_of(el.GetCurrentPropertyValue(FRAMEWORK), True) or '-'}")

    def line_at_cursor(self) -> tuple[str, str] | None:
        """How the text with the focus gives the line of the cursor, and the line; None if it does not."""
        _, here, classic = self._events._focus_text()
        if classic:
            return "a classic field", classic.at_cursor(self._events.LINE)
        if here is None:
            return None
        zone = here.Clone()
        zone.ExpandToEnclosingUnit(self._events.LINE)
        return "exposed", zone.GetText(2000)

    def container(self, el):
        return self._events.walk(el, "su")

    def tree(self, hwnd: int) -> Iterator[tuple[int, dict]]:
        """(level, card) of the elements, in their order."""
        u = self._events.uia()
        root = u.ElementFromHandle(hwnd)
        walker, cache = u.ControlViewWalker, self._events.cache()
        stack = [(walker.GetFirstChildElementBuildCache(root, cache), 1)]
        while stack:
            el, level = stack.pop()
            if not el:
                continue
            yield level, self.describe(el)
            # First the sibling and then the child: the stack returns the child first.
            stack.append((walker.GetNextSiblingElementBuildCache(el, cache), level))
            stack.append((walker.GetFirstChildElementBuildCache(el, cache), level + 1))


def element_line(d: dict, reader, texts: bool, web: bool = False) -> str:
    """An element in a row: Grillo's sentence and the data that explain why it is that one. web: in a window that shows
    web pages, where the page chooses the names of its elements."""
    web = web or d.get("framework") in _WEB_FRAMEWORKS
    native = texts or not web or bool(d.get("hwnd"))
    kind = name_of(d.get("tipo_locale"), native) if texts or d.get("tipo") not in reader.ROLES else ""
    return (f"«{reader.phrase(masked_copy(d, texts))}»  [type {d.get('tipo')} {kind}, "
            f"class {name_of(d.get('classe'), native) or '-'}, process {d.get('pid')}"
            + (f", help «{mask(d.get('aiuto'), texts)}»" if d.get("aiuto") else "") + "]")


def web_window(w: Windows, hwnd: int) -> bool:
    """Whether the window, or a part of it, shows web pages (a browser, an Electron or WebView2 program)."""
    return any(_WEB.match(w.class_name(h)) for h in (hwnd, *w.children(hwnd)))


def diagnose_focus(w: Windows, events, reader, write: Write, texts: bool, web: bool) -> None:
    ask = w.questions(events)
    try:
        el = ask.focused()
    except Exception as e:
        write(f"Focus: ERROR, Grillo would stay mute: {error_text(e, texts)}")
        return
    if not el:
        write("Focus: no element, Grillo would stay mute")
        return
    from .app_modules import WRITABLE  # here: the supervisor, which reads this file, does not need it

    d = ask.describe(el)
    write("Focus: " + element_line(d, reader, texts, web))
    trial(write, "focus framework", lambda: ask.more(el, write))
    writable = d.get("tipo") in WRITABLE
    write(f"  Grillo considers it a text to read with the arrows: {'yes' if writable else 'NO'}")

    try:
        if line := ask.line_at_cursor():
            write(f"  text at the cursor: {line[0]}, line «{mask(line[1], texts)}»")
        else:
            write(f"  text at the cursor: NOT exposed ({ask.NO_TEXT}): arrows mute")
    except Exception as e:
        write(f"  text at the cursor: ERROR, arrows mute: {error_text(e, texts)}")

    def containers() -> None:
        here, chain = el, []
        for _ in range(15):
            here = ask.container(here)
            if here is None:
                break
            chain.append(element_line(ask.describe(here), reader, texts, web))
        write(f"  containers, from the nearest ({len(chain)}):")
        for c in chain:
            write("    " + c)

    trial(write, "focus containers", containers, texts)


def diagnose_tree(w: Windows, events, reader, write: Write, hwnd: int, texts: bool, whole: bool, web: bool) -> int:
    """Walks the tree of the window's elements. Returns how many it found."""
    elements = w.questions(events).tree(hwnd)
    types, processes, amount, end = Counter(), Counter(), 0, time.monotonic() + TREE_TIME
    while amount < TREE_MAX and time.monotonic() < end and (found := next(elements, None)):
        level, d = found
        amount += 1
        types[d.get("tipo")] += 1
        processes[d.get("pid")] += 1
        if whole:
            write("  " * min(level, 20) + element_line(d, reader, texts, web))
    interrupted = " (stopped: there are more)" if next(elements, None) else ""
    write(f"Tree: {amount} elements{interrupted}; by type {dict(types)}; by process "
           + str({f"{w.program(p)} ({p})": n for p, n in processes.items() if p}))
    return amount


def diagnose_grillo_b(events, reader, few: int, write: Write, hwnd: int, texts: bool, web: bool) -> None:
    spoken = spoken_by_grillo_b(events.descendants(hwnd), reader._CONTAINERS,
                              lambda d: d.get("nome") or reader.LABELS.name(d))
    # read_window does not repeat two equal sentences in a row
    phrases = [reader.phrase(d) for d in spoken]
    how_many = sum(1 for i, f in enumerate(phrases) if i == 0 or f != phrases[i - 1])
    write(f"Grillo+B would say {how_many} elements; reading from the pixels would start by itself: "
           f"{'yes' if how_many < few else 'NO'} (threshold: fewer than {few})")
    for d in spoken[:15]:
        write("    " + element_line(d, reader, texts, web))


def diagnose_window(w: Windows, events, reader, few: int, write: Write, hwnd: int, texts: bool, stay: bool = True) -> bool:
    """Reads a window twice. stay: only while it is in front (the recorder, which follows the person), and the tree is
    written at the second reading; otherwise also from behind, without the focus, and the tree is written both times
    (the photograph, which may be cut short). Returns whether both readings were made."""
    pid = w.pid(hwnd)
    write("")
    write("=" * 70)
    write(f"WINDOW: {w.program(pid)} (process {pid}), class {name_of(w.class_name(hwnd), True)}, title «{mask(w.title(hwnd), texts)}»")
    trial(write, "version", lambda: write(f"Program version: version {w.version(pid)}"), texts)
    write(w.about(pid))

    def children() -> None:
        groups = Counter((w.class_name(f), w.program(w.pid(f)), w.pid(f), w.visible(f))
                         for f in w.children(hwnd))
        write(f"{w.CHILDREN} ({sum(groups.values())}):")
        for (class_name, program, p, visible), n in groups.items():
            write(f"    {n} x {name_of(class_name, True)}, {program} ({p}){'' if visible else ', hidden'}")

    trial(write, "child windows", children, texts)
    web = web_window(w, hwnd)
    counts = []
    for pass_no in (1, 2):
        time.sleep(WAIT_FIRST if pass_no == 1 else WAIT_SECOND)
        in_front = w.in_front() == hwnd
        if stay and not in_front:
            write(f"The window changed before reading {pass_no}: stay longer on each app")
            return False
        write(f"--- reading {pass_no} ---")
        if in_front:
            trial(write, "focus", lambda: diagnose_focus(w, events, reader, write, texts, web), texts)
        else:
            write("The window is no longer in front: the element with focus is of another one, not read")
        trial(write, "tree", lambda: counts.append(
            diagnose_tree(w, events, reader, write, hwnd, texts, pass_no == 2 or not stay, web)), texts)
        trial(write, "Grillo+B", lambda: diagnose_grillo_b(events, reader, few, write, hwnd, texts, web), texts)
    if len(counts) == 2 and counts[1] > counts[0]:
        write(f"The tree GREW between the two readings ({counts[0]} -> {counts[1]}): content exposed late")
    return True


def load():
    """The system and the parts of Grillo that the diagnosis uses: (w, events, reader, few)."""
    if platform.MAC:
        from . import reader, understand
        from .mac import diagnosis, events

        return diagnosis.Mac(), events, reader, understand.TOO_FEW
    from . import events  # first: sets multithreaded COM, as in the reader
    from . import reader, understand

    # Read with the other properties, without a question more. Only in this process: the reader would pay at every key.
    events.PROPERTIES["framework"] = FRAMEWORK

    return Windows(), events, reader, understand.TOO_FEW


def photograph(write: Write, hwnd: int, texts: bool = False) -> None:
    """One window (0: the one in front), as it is now; on the Mac hwnd is the process of its app (Mac.window). It may wait
    for an application that does not answer: whoever calls has a deadline."""
    w, events, reader, few = load()
    diagnose_window(w, events, reader, few, write, w.window(hwnd) or w.in_front(), texts, stay=False)


def listen(w: Windows, events, write: Write, changes: Counter, texts: bool) -> list:
    """Hooks the events of the system and the announcements. Returns what must be kept alive."""
    kept = w.listen(events, write, changes, texts)

    def announcement(text: str, pid: int, t: float) -> None:
        write(f"[announcement] «{mask(text, texts)}» from {w.program(pid) if pid else w.SYSTEM}: "
              f"{announcement_outcome(pid, w.pid(w.in_front()))}")

    announcements = events.Announcements(announcement)
    announcements.ready_flag.wait(10)
    return [*kept, announcements]


class Recorder:
    """Every window visited and the events, until it is told to stop.

    first: a window to read at once, even if it is not in front any more (on the Mac the process of its app). skip:
    one of no interest (the Terminal).
    on_window: called after each window. finish: seconds given at the end to the window being read."""

    def __init__(self, write: Write, texts: bool = False, first: int = 0, skip: int = 0,
                 on_window: Callable[[], None] = lambda: None, finish: float = 0.3):
        self._output, self._texts, self._first, self._skip = write, texts, first, skip
        self._on_window, self._finish = on_window, finish
        self._lock = threading.Lock()  # the event threads write too
        self._closed = False
        self._changes: Counter = Counter()
        self._tools = load()
        self._kept: list = []
        self._listening: threading.Thread | None = None
        self.examined: Counter = Counter()

    def _write(self, line: str = "") -> None:
        with self._lock:
            if not self._closed:
                self._output(line)

    def listen(self, wait: float = 15.0) -> None:
        """Hooks the events, on a thread: with an application that does not answer even this may wait."""
        w, events, *__ = self._tools

        def run() -> None:
            trial(self._write, "events", lambda: self._kept.extend(
                listen(w, events, self._write, self._changes, self._texts)), self._texts)

        self._listening = threading.Thread(target=run, name="diagnosis-events", daemon=True)
        self._listening.start()
        self._listening.join(wait)

    def _windows(self, stop: threading.Event) -> None:
        w, events, reader, few = self._tools
        done: set[int] = set()
        hwnd, stay = w.window(self._first), False
        while not stop.is_set():
            hwnd = hwnd or w.in_front()
            if hwnd and hwnd != self._skip and hwnd not in done:
                self.examined[hwnd] += 1
                left = [False]
                trial(self._write, "window", lambda: left.__setitem__(0, diagnose_window(
                    w, events, reader, few, self._write, hwnd, self._texts, stay=stay) is False), self._texts)
                if not left[0] or self.examined[hwnd] >= TRIES:
                    done.add(hwnd)
                self._on_window()
            hwnd, stay = 0, True
            stop.wait(LOOK_EVERY)

    def run(self, stop: threading.Event, seconds: float) -> None:
        """Until stop, or for seconds. The windows are read on another thread: one that does not answer holds nobody."""
        if self._listening is None:
            self.listen(0)
        over = threading.Event()
        reading = threading.Thread(target=self._windows, args=(over,), name="diagnosis-windows", daemon=True)
        reading.start()
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end and not stop.wait(min(LOOK_EVERY, max(0.0, end - time.monotonic()))):
                pass  # in short waits: on Windows a long one does not hear Control+C
        except KeyboardInterrupt:
            self._write("Interrupted from the keyboard")
        over.set()
        reading.join(self._finish)
        if reading.is_alive():
            self._write("(the last window was still being read)")
        self._write()
        self._write(f"Windows examined: {len(self.examined)}")
        self._write("Change events counted (program, kind): number")
        for (program, kind), n in sorted(self._changes.copy().items()):
            self._write(f"    {program}, {kind}: {n}")
        with self._lock:
            self._closed = True
