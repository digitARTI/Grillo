# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The tools with which Grillo acts on the PC.

Each tool is a Python function registered with @tool. Those marked
risky=True run only after a confirmation on the display (or "s"
in the console).
"""

import ctypes
import datetime as dt
import inspect
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from pathlib import Path
from typing import Callable
from urllib.parse import quote_plus, unquote, urlsplit

import psutil

from . import desktop, unexpected
from .i18n import _, ngettext
from .private_log import said
from .settings import read

log = logging.getLogger("grillo.tools")

MAC = sys.platform == "darwin"  # the tools that act on the system go through grillo/mac there

TOOLS: dict[str, dict] = {}
# Confirmation texts of the tools defined in other modules (e.g. screen.click).
DESCRIBERS: dict[str, Callable[[dict], str]] = {}

RESULT_MAX = 6000  # characters of a tool's result that reach the model (llm.py cuts the rest)

_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def tool(description: str, risky: bool = False, **params: str):
    """Registers a function as a tool. params: name -> description."""

    def wrap(fn: Callable):
        sig = inspect.signature(fn)
        props, required = {}, []
        for name, p in sig.parameters.items():
            props[name] = {"type": _TYPES.get(p.annotation, "string"), "description": params.get(name, "")}
            if p.default is inspect.Parameter.empty:
                required.append(name)
        TOOLS[fn.__name__] = {
            "fn": fn,
            "rischioso": risky,
            "schema": {"type": "function", "function": {
                "name": fn.__name__, "description": description,
                "parameters": {"type": "object", "properties": props, "required": required}}},
        }
        return fn

    return wrap


def schemas() -> list[dict]:
    return [t["schema"] for name, t in TOOLS.items() if not off(name)]


def off(name: str) -> bool:
    """Tool removed: from the settings (Security and privacy), or reader_context when the
    reader is not there (the assistant alone, the model suite). The model does not see it and does not use it."""
    if name == "reader_context":
        return context is None
    if name in (_NOT_ON_MAC if MAC else _ONLY_ON_MAC):
        return True
    return name in ("run_powershell", "run_shell") and not read("security.powershell")


# The commands: PowerShell on Windows, the shell on the Mac (mac/shell.py), with the same setting. The web pages are read
# on both (page.py, with mac/web.py).
_NOT_ON_MAC = {"run_powershell"}
_ONLY_ON_MAC = {"run_shell"}


def refused(name: str, args: dict) -> str:
    """Why a risky action is not even asked for, for the model; '' if it can be."""
    if name != "run_shell":
        return ""
    from .mac import shell

    return shell.refused(str(args.get("command", "")))


# With the whole Grillo: asks the core for what the reader already knows (assistant.py sets it).
context: Callable[[], dict | None] | None = None


@tool("Tells what the screen reader already knows, without reading the window again: the title of the active "
      "window, the element that has the focus and, in a web page, the headings of the page and where the user "
      "is. Use it before read_screen when it is enough to know where the user is or which page they mean.")
def reader_context() -> str:
    if context is None:
        return "The screen reader is not running."
    c = context()
    if not c:
        return "The screen reader did not answer."
    lines = [f"Window: {c.get('finestra') or '(no title)'}", f"Focus: {c.get('focus') or '(none)'}"]
    p = c.get("pagina")
    if p:
        lines.append(f"Web page «{p.get('titolo', '')}», {p.get('modalita', '')} mode")
        if p.get("qui"):
            lines.append(f"The user is on: {p['qui']}")
        if p.get("titoli"):
            lines.append("Headings of the page: " + "; ".join(p["titoli"]))
    return "\n".join(lines)


def describe_call(name: str, args: dict) -> str:
    """Short text to ask for confirmation on the display."""
    if name in DESCRIBERS:
        return DESCRIBERS[name](args)
    if name == "open_program":
        path = str(args.get("name", "")).strip()
        if _on_network(path):
            return _("Open {name}, which is on another computer").format(name=path)
        suffix = _suffix(path)
        if suffix and suffix not in _RUNS:
            return _("Open {name}, a file of a type that could run a program").format(name=path)
        return _("Open {name}, a file that runs a program").format(name=path)
    if name == "find_file":
        return _("Search in {folder}, which is on another computer").format(folder=args.get("folder", ""))
    if name == "open_web":
        return _describe_web(str(args.get("address", "")))
    if name in ("write_text", "write_clipboard"):
        return _('Write in "{window}": "{text}"').format(window=_where_typed(), text=_shortened(args.get("text", "")))
    if name == "run_powershell":
        return _("Run: {command}").format(command=args.get("command", ""))
    if name == "run_shell":  # the warnings come before the command, which is always whole
        from .mac import shell

        command = str(args.get("command", ""))
        return " ".join([*shell.warnings(command), _("Run: {command}").format(command=command)])
    if name == "close_program" and MAC:
        from .mac import system

        apps = system.running(args.get("name", ""))
        if apps:
            return _("Close {name}").format(name=", ".join(sorted({str(a.localizedName()) for a in apps})))
        return _("Close {name}").format(name=args.get("name", ""))
    if name == "close_program":
        procs = _matching(args.get("name", ""))
        names = sorted({p.info["name"] for p in procs})
        if procs:
            return ngettext("Close {names} ({n} process)", "Close {names} ({n} processes)", len(procs)).format(
                names=", ".join(names), n=len(procs))
        return _("Close {name}").format(name=args.get("name", ""))
    if name == "press_keys" and sends_with_keys(args):
        from . import screen

        window = desktop.foreground()
        who = screen.certain_recipients(window) if screen.recipients(window) else ()
        return screen.with_recipients(_describe_keys(args), who)
    if name == "press_keys":
        return _describe_keys(args)
    if name == "shutdown_pc":
        action = args.get("action", "")
        if action == "riavvia":
            return _("Restart the PC")
        if action == "sospendi":
            return _("Put the PC to sleep")
        return _("Shut down the PC")
    return f"{name} {json.dumps(args, ensure_ascii=False)}"


# The commands whose question is read sign by sign, and whose yes counts only once it has been read to the end
# (reader._confirm_key). To switch it on for PowerShell too, its name goes here: nothing else is needed.
HEARD_WHOLE = {"run_shell"}


def describe_aloud(name: str, args: dict) -> str:
    """The question of describe_call as it is said aloud, for the tools of HEARD_WHOLE; '' for the others."""
    if name not in HEARD_WHOLE:
        return ""
    from . import spelling_code

    command = str(args.get("command", ""))
    return describe_call(name, args).removesuffix(command) + spelling_code.aloud(command)


def _describe_keys(args: dict) -> str:
    where, keys = _where_typed(), args.get("keys", "")
    text = _text_at_enter(args) if _has(args, _SEND_KEYS) else ""
    if _launches(args):
        if text:
            return _('Press {keys} in "{window}", where it can start a program. The text is: "{text}"').format(
                keys=keys, window=where, text=_shortened(text))
        return _('Press {keys} in "{window}", where it can start a program').format(keys=keys, window=where)
    if len(text.split()) >= 3:
        return _('Send in "{window}" the message: "{text}"').format(window=where, text=_shortened(text))
    if text:
        return _('Press {keys} in "{window}" after the text: "{text}"').format(
            keys=keys, window=where, text=_shortened(text))
    if question := _focused_question():
        return _('Press {keys} in "{window}", which asks: "{question}"').format(
            keys=keys, window=where, question=question)
    return _('Press {keys} in "{window}"').format(keys=keys, window=where)


def _where_typed() -> str:
    return (_active_title() or _("the active window"))[:50]


def _shortened(text: str) -> str:
    """A text to confirm: whole up to 600 characters; longer, its start and its end, and how long it is."""
    text = str(text)
    if len(text) <= 600:
        return text
    n = len(text.split())
    return f"{text[:400]} … {text[-150:]}" + ngettext(" ({n} word in all)", " ({n} words in all)", n).format(n=n)


# --- Programs and windows ------------------------------------------------------

_ALIAS = {
    "calcolatrice": "calc", "blocco note": "notepad", "notepad": "notepad",
    "esplora risorse": "explorer", "esplora file": "explorer", "file": "explorer",
    "prompt dei comandi": "cmd", "terminale": "wt", "powershell": "powershell",
    "gestione attività": "taskmgr", "task manager": "taskmgr", "paint": "mspaint",
    "impostazioni": "ms-settings:", "pannello di controllo": "control",
    "strumento di cattura": "snippingtool",
    # The English names of the same programs.
    "calculator": "calc", "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
    "command prompt": "cmd", "terminal": "wt", "settings": "ms-settings:", "control panel": "control",
    "snipping tool": "snippingtool",
}

_START_MENUS = [
    Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
]


def _find_shortcut(name: str) -> Path | None:
    name = name.lower()
    best = None
    for root in _START_MENUS:
        for lnk in root.rglob("*.lnk"):
            stem = lnk.stem.lower()
            if stem == name:
                return lnk
            if name in stem and (best is None or len(stem) < len(best.stem)):
                best = lnk
    return best


def _to_front_when_open(before: set[int], timeout: float = 6.0) -> str:
    """Grillo is not the active window (it is spoken to from the display while another app is in front),
    so Windows opens the programs it starts behind: it waits for the new window and brings it
    to the front. Returns its title, or '' if it did not appear."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(0.4)
        new = [(h, t) for h, t in _windows() if h not in before]
        if new:
            time.sleep(0.4)  # let the window finish appearing
            bring_to_front(new[0][0])
            return new[0][1]
    return ""


# Files that run something when they are opened: a page or a mail could have them opened by the model.
_RUNS = {".exe", ".msi", ".msp", ".msix", ".appx", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
         ".wsh", ".hta", ".lnk", ".url", ".scr", ".reg", ".com", ".pif", ".cpl", ".jar", ".app", ".pkg", ".mpkg",
         ".dmg", ".command", ".tool", ".terminal", ".workflow", ".sh", ".prefpane", ".saver", ".action",
         ".mailbundle", ".qlgenerator", ".mdimporter", ".kext", ".bundle", ".plugin"}


# Files that only a reader or a player opens. Any other type asks: the ones that run something are too many to list.
_DOCUMENTS = {".pdf", ".txt", ".md", ".log", ".csv", ".tsv", ".json", ".xml", ".rtf", ".epub", ".mobi", ".azw3",
              ".doc", ".docx", ".odt", ".pages", ".xls", ".xlsx", ".ods", ".numbers", ".ppt", ".pptx", ".pps", ".ppsx",
              ".odp", ".key", ".htm", ".html", ".mht", ".eml", ".msg", ".ics", ".vcf", ".srt", ".brf",
              ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".svg",
              ".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".m4b", ".aac", ".wma", ".aiff", ".mid",
              ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v", ".mpg", ".mpeg", ".m3u", ".m3u8", ".pls",
              ".zip", ".7z", ".rar", ".tar", ".gz", ".rpp", ".aup3"}


def _suffix(name: str) -> str:
    # Windows ignores the dots and the spaces at the end: "setup.exe." is setup.exe.
    return Path(str(name).rstrip(". ")).suffix.lower()


# file://server/share, not file:///C:/folder.
_FILE_ELSEWHERE = re.compile(r"\bfile:(?:[\\/]{2}[^\\/\s]|[\\/]{4})", re.I)
# \\\\server or //server inside a text ("// note" is a comment).
_NETWORK_PATH = re.compile(r"(?:^|[\s\"'=(])(?:[\\/]{2}[^\\/\s]|\\\?\?\\)")


def _networks(text: str) -> int:
    """How many paths of other computers a text names."""
    return len(_NETWORK_PATH.findall(text)) + len(_FILE_ELSEWHERE.findall(text))


def _on_network(name: str) -> bool:
    """A path of another computer (\\\\server\\share), from how it is written."""
    return name.strip().replace("\\", "/").startswith(("//", "/??/")) or _FILE_ELSEWHERE.search(name) is not None


def _opens_code(args: dict) -> bool:
    """Asks for confirmation for a path that is not a folder or a known document, and for any path of another computer:
    there even looking whether it exists sends the user's credentials. A program by its name ("Word") does not ask."""
    name = str(args.get("name", ""))
    if _on_network(name):
        return True
    path = Path(name).expanduser()
    if not name.strip() or not path.exists():
        return False
    suffix = _suffix(str(path))
    if path.is_dir():
        return suffix in _RUNS  # the apps of the Mac are folders
    if not suffix:  # on the Mac a program without extension runs in Terminal
        return MAC and path.is_file() and os.access(path, os.X_OK)
    return suffix not in _DOCUMENTS


@tool("Opens a program, a folder or a file on the PC. Use the common name (e.g. 'Word', 'Chrome', 'calculator', "
      "'Downloads').", risky=_opens_code,
      name="name of the program or folder, or path of the file")
def open_program(name: str) -> str:
    if MAC:
        return _open_program_mac(name)
    key = name.strip().lower()
    folders = {"download": "Downloads", "documenti": "Documents", "desktop": "Desktop",
               "immagini": "Pictures", "musica": "Music", "video": "Videos",
               "downloads": "Downloads", "documents": "Documents", "pictures": "Pictures", "music": "Music",
               "videos": "Videos"}
    before = {h for h, __ in _windows()}

    def opened(what: str) -> str:
        title = _to_front_when_open(before)
        return f"{what} opened" + (f", in the foreground «{title}»" if title else " (I do not see its window yet)")

    if key in folders:
        os.startfile(Path.home() / folders[key])
        return opened(f"Folder {name}")
    if Path(name).expanduser().exists():
        os.startfile(Path(name).expanduser())
        return opened(name)
    if len(key) >= 3:
        for __, title in _windows():
            if key in title.lower():
                return "It was already open. " + show_window(title)
    if key in _ALIAS:
        if _ALIAS[key].endswith(":"):
            os.startfile(_ALIAS[key])
        else:  # in a window of its own: the shells must not end up in Grillo's console
            subprocess.Popen([_ALIAS[key]], creationflags=subprocess.CREATE_NEW_CONSOLE)
        return opened(name)
    lnk = _find_shortcut(key)
    if lnk:
        os.startfile(lnk)
        return opened(lnk.stem)
    return f"No program called '{name}' found"


def _open_program_mac(name: str) -> str:
    from .mac import system

    key = name.strip().lower()
    before = {h for h, __ in _windows()}

    def opened(what: str) -> str:
        title = _to_front_when_open(before)
        return f"{what} opened" + (f", in the foreground «{title}»" if title else " (I do not see its window yet)")

    if key in system.FOLDERS:
        system.open_path(Path.home() / system.FOLDERS[key])
        return opened(f"Folder {name}")
    if Path(name).expanduser().exists():
        system.open_path(Path(name).expanduser())
        return opened(name)
    if len(key) >= 3:
        for __, title in _windows():
            if key in title.lower():
                return "It was already open. " + show_window(title)
    app = system.find_app(name)
    if app:
        system.open_path(app)
        return opened(app.stem)
    return f"No program called '{name}' found"


# Common name -> names of the executables (without .exe).
_PROCESSES = {"word": ["winword"], "excel": ["excel"], "powerpoint": ["powerpnt"], "edge": ["msedge"],
              "outlook": ["olk", "outlook"], "teams": ["ms-teams", "teams"], "chrome": ["chrome"],
              "firefox": ["firefox"], "blocco note": ["notepad"], "calcolatrice": ["calculatorapp"],
              "esplora risorse": ["explorer"], "esplora file": ["explorer"], "paint": ["mspaint"],
              "notepad": ["notepad"], "calculator": ["calculatorapp"], "file explorer": ["explorer"]}


def _matching(name: str) -> list:
    """Processes with exactly that name (not those that contain it), excluding Grillo."""
    key = name.strip().lower().removesuffix(".exe")
    if len(key) < 3:
        return []
    names = set(_PROCESSES.get(key, [key]))
    me = {os.getpid(), os.getppid()}
    return [p for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower().removesuffix(".exe") in names and p.pid not in me]


@tool("Closes a running program as if the user closed its windows: if there are changes to save, the program "
      "asks.", risky=True,
      name="name of the program or of its executable (e.g. 'Word', 'chrome', 'excel')")
def close_program(name: str) -> str:
    if MAC:
        from .mac import system

        apps = system.running(name)
        if not apps:
            return f"No program '{name}' is running"
        names = sorted({str(a.localizedName()) for a in apps})
        for a in apps:
            system.quit_app(a)
        time.sleep(2)
        still = [n for a, n in ((a, str(a.localizedName())) for a in apps) if not a.isTerminated()]
        if still:
            return f"I asked {', '.join(names)} to quit; still open: {', '.join(still)} (maybe it asks to save)"
        return f"Closed {', '.join(names)}"
    import win32con
    import win32gui
    import win32process

    procs = _matching(name)
    if not procs:
        return f"No process '{name}' is running (the exact name is needed, e.g. 'word' or 'winword')"
    pids = {p.pid for p in procs}
    closing = []
    for hwnd, title in _windows():
        if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)  # orderly close, does not kill the process
            closing.append(title)
    if not closing:
        return f"{name} has no open windows to close"
    time.sleep(2)
    still = [t for __, t in _windows() if t in closing]
    if still:
        return (f"I asked {len(closing)} windows to close; still open: {'; '.join(still[:5])} "
                "(maybe they ask to save)")
    return f"Closed {len(closing)} windows of {name}"


def _windows() -> list[tuple[int, str]]:
    from .screen import is_own

    if MAC:
        from .mac import ax

        return [(w, t) for w, t in ax.windows() if not is_own(w)]
    import win32gui

    found = []

    def cb(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if (title and win32gui.IsWindowVisible(hwnd) and title not in ("Program Manager", "Settings")
                and not is_own(hwnd)):  # Grillo's console and overlay are not work windows
            found.append((hwnd, title))

    win32gui.EnumWindows(cb, None)
    return found


@tool("Lists the open windows on the PC.")
def list_windows() -> str:
    return "\n".join(t for __, t in _windows()) or "No open windows"


def bring_to_front(hwnd: int) -> bool:
    """Brings a window to the front; False if Windows does not allow it."""
    if MAC:
        from .mac import ax

        return ax.bring_to_front(hwnd)
    import win32con
    import win32gui
    import win32process

    # Only if it is minimized: SW_RESTORE on a maximized window shrinks it.
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    if win32gui.GetForegroundWindow() == hwnd:
        return True  # already in front: the fake ALT here would open the menu or the key hints
    # Windows blocks SetForegroundWindow if no input comes first: a fake ALT unblocks it
    # (it goes to the previous window, which loses the menu when it loses the foreground).
    user32 = ctypes.windll.user32
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if win32gui.GetForegroundWindow() != hwnd:
        # It was not enough (for example a notification is in front): attach to the input of the
        # foreground window, which has the permission to give it up.
        fg_thread = win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())[0]
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = fg_thread != me and user32.AttachThreadInput(me, fg_thread, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(me, fg_thread, False)
    return win32gui.GetForegroundWindow() == hwnd


@tool("Brings an open window to the foreground.", title="part of the window title")
def show_window(title: str) -> str:
    for hwnd, window_title in _windows():
        if title.lower() in window_title.lower():
            if not bring_to_front(hwnd):
                return f"Error: {'macOS' if MAC else 'Windows'} does not let me bring «{window_title}» to the foreground"
            return f"In the foreground: {window_title}"
    return f"No window with '{title}' in its title"


# --- Keyboard ------------------------------------------------------------------

class _KeyInput(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KeyInput), ("pad", ctypes.c_byte * 32)]

    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def _send_key(vk: int = 0, scan: int = 0, flags: int = 0) -> None:
    input_event = _Input(type=1)  # INPUT_KEYBOARD
    input_event.ki = _KeyInput(vk, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(input_event), ctypes.sizeof(_Input))


_VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "invio": 0x0D, "enter": 0x0D, "tab": 0x09,
       "esc": 0x1B, "backspace": 0x08, "canc": 0x2E, "delete": 0x2E, "su": 0x26, "giu": 0x28, "giù": 0x28,
       "sinistra": 0x25, "destra": 0x27, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
       "home": 0x24, "end": 0x23, "pagsu": 0x21, "paggiu": 0x22, "spazio": 0x20, "space": 0x20,
       **{f"f{i}": 0x6F + i for i in range(1, 13)}}
_SEND_KEYS = {"invio", "enter"}
_SYNONYMS = {"enter": "invio", "delete": "canc", "space": "spazio", "giù": "giu", "control": "ctrl",
             "up": "su", "down": "giu", "left": "sinistra", "right": "destra", "pageup": "pagsu", "pagedown": "paggiu",
             "pgup": "pagsu", "pgdn": "paggiu", "escape": "esc", "del": "canc", "return": "invio",
             # The Mac's keys: Command, and Option that is Alt. Win on a Mac is Command, in the same place.
             "command": "cmd", "⌘": "cmd", "option": "alt", "opt": "alt", "⌥": "alt"}
# Shortcuts that send, delete forever or close: they always ask for confirmation.
_RISKY_COMBOS = [{"alt", "s"}, {"ctrl", "invio"}, {"alt", "f4"}, {"ctrl", "w"}, {"shift", "canc"},
                 {"ctrl", "shift", "canc"},
                 {"win", "x"},  # the menu where single letters open a terminal or shut down
                 # On the Mac: send, close the window, quit the app, move to the Trash, empty it.
                 {"cmd", "invio"}, {"cmd", "w"}, {"cmd", "q"}, {"cmd", "backspace"}, {"cmd", "canc"},
                 {"cmd", "shift", "backspace"}]
# Programs where Enter runs what was typed. With PowerShell turned off in the settings Enter is refused here.
_TERMINALS = {"cmd", "powershell", "pwsh", "powershell_ise", "wt", "windowsterminal", "conhost", "openconsole", "mintty",
              "alacritty", "wezterm-gui", "putty", "ssh", "wsl", "bash", "terminal", "iterm2", "kitty", "ghostty", "warp",
              "conemu", "conemu64", "tabby", "hyper"}
_TERMINAL_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"}
_TERMINAL_ENTER = ({"ctrl", "m"}, {"ctrl", "j"}, {"ctrl", "o"})  # they run the line like Enter
# A whole remote desktop: what is in front inside it cannot be known. Not RAIL_WINDOW, which is one app.
_REMOTE_DESKTOPS = {"TscShellContainerClass"}
# Programs where Enter opens whatever is chosen or written: Start, Explorer and its Run dialog, the editors with a
# terminal inside.
_LAUNCHERS = {"explorer", "searchhost", "searchapp", "searchui", "startmenuexperiencehost", "shellexperiencehost",
              "taskmgr", "mmc", "powertoys.powerlauncher", "powerlauncher", "finder", "spotlight", "alfred", "raycast",
              "script editor", "code", "code - insiders", "vscodium", "cursor", "windsurf", "electron", "devenv", "pycharm64",
              "idea64", "rundll32"}
# Shortcuts that open a place where programs are started, and those that only change window.
_OPENERS = [{"win"}, {"win", "r"}, {"win", "s"}, {"win", "q"}, {"win", "x"}, {"ctrl", "esc"}, {"cmd", "spazio"}]
_SWITCHERS = [{"win"}, {"alt", "tab"}, {"ctrl", "esc"}, {"cmd", "spazio"}, {"cmd", "tab"}]
_CANCEL = {"annulla", "cancel", "chiudi", "close", "no"}
_OPEN_NAMES = re.compile(r"^(?:apri|open|esegui|run)(?:\s+(?:come|as)\b.*)?$", re.I)
_PROGRAM_NAME = re.compile(r"\.(?:exe|msi|msix|appx|bat|cmd|ps1|vbs|hta|scr|jar|lnk|reg|pkg|dmg)$", re.I)
# Text typed or pasted in each window since its last Enter: Enter after a text that looks like a message (at least
# 3 words) sends it.
_typed: dict[int, list[tuple[str, str]]] = {}  # window -> pieces (field, text), in the order they were typed
_deleted: dict[int, list[tuple[str, str]]] = {}  # the pieces deleted last, which Ctrl+Z brings back
_letters: set[int] = set()  # windows where a letter was the last thing pressed: the next one goes in the same piece
_all_selected: set[int] = set()  # windows where Ctrl+A was the last thing pressed
# Start, Run or Spotlight has been opened from the keyboard, and Enter or Esc has not been pressed yet. They can take a
# moment to come in front, and on the Mac Spotlight is never the window in front.
# menu: the context menu has been opened from the keyboard: there a letter chooses an item. esc: Esc was pressed once (on
# the Mac the first Esc only empties Spotlight).
_launcher = {"open": False, "at": 0.0, "menu": False, "esc": False}
_LAUNCHER_SECONDS = 3.0  # if by then a window where programs do not start is in front, Start was left another way


def forget_typed() -> None:
    _typed.clear()
    _deleted.clear()
    _letters.clear()
    _all_selected.clear()
    _launcher.update(open=False, menu=False, esc=False)


def _active_title() -> str:
    return desktop.title(desktop.foreground())


def _place(w: int) -> tuple[str | None, str]:
    """(program, window class) of a window: the program in lower case without .exe, None if it cannot be known."""
    try:
        pid = desktop.pid(w)  # 0: no window, or it does not say
        program = psutil.Process(pid).name().lower().removesuffix(".exe") if pid else None
    except Exception:
        program = None
    try:
        return program, desktop.class_name(w)
    except Exception:
        return program, ""


def _in_terminal() -> bool:
    program, klass = _place(desktop.foreground())
    return program in _TERMINALS or klass in _TERMINAL_CLASSES


def starts_programs() -> bool:
    """In the window in front Enter can start a program. True too if the program cannot be known."""
    program, klass = _place(desktop.foreground())
    if program is None or program in _TERMINALS | _LAUNCHERS or klass in _TERMINAL_CLASSES | _REMOTE_DESKTOPS:
        return True
    if _launcher["open"] and not MAC and time.monotonic() - _launcher["at"] > _LAUNCHER_SECONDS:
        _launcher["open"] = False
    return _launcher["open"]


def click_starts_programs(kind: str, name: str) -> bool:
    """A click that can start a program: what has the name of one (a download), Open in Explorer, a button of the Run
    dialog (except Cancel), or anything in Start, in Explorer or in a terminal after a text was typed there."""
    if kind in ("pulsante", "link", "voce di menu", "scritta") and _PROGRAM_NAME.search(name.strip()):
        return True
    if name.strip().lower() in _CANCEL or not starts_programs():
        return False
    program, klass = _place(desktop.foreground())
    return (bool(_OPEN_NAMES.match(name.strip().replace("&", ""))) or bool(_typed.get(desktop.foreground()))
            or kind == "pulsante" and (program, klass) == ("explorer", "#32770"))


def _key_name(key: str) -> str:
    name = _SYNONYMS.get(key.strip().lower(), key.strip().lower())
    return "cmd" if MAC and name == "win" else name


def _combos(args: dict) -> list[set[str]]:
    return [{_key_name(k) for k in combo.split("+") if k.strip()} for combo in str(args.get("keys", "")).split()]


def _has(args: dict, keys: set[str]) -> bool:
    return any(c & keys for c in _combos(args))


def _pastes(combo: set[str]) -> bool:
    return {"cmd" if MAC else "ctrl", "v"} <= combo


def _letter(combo: set[str]) -> str:
    """The character that a combination writes, or ''."""
    keys = combo - {"shift"}
    key = next(iter(keys)) if len(keys) == 1 else ""
    return " " if key == "spazio" else key if len(key) == 1 else ""


def _field() -> str:
    """The field that has the focus, without its content; '' if it cannot be told."""
    from . import screen

    return screen.focused_label().partition(" containing «")[0]


def _note_typed(text: str, w: int | None = None) -> None:
    """Exactly what was typed, and in which field: an address or a path can come in pieces."""
    w = desktop.foreground() if w is None else w
    _launcher["esc"] = False
    if w in _all_selected:
        _forget_field(w)
    _typed.setdefault(w, []).append((_field(), text))


def _forget_field(w: int) -> None:
    """The whole field was selected and goes away: so does what was typed in it. If the field cannot be told it stays:
    one more confirmation, not one less."""
    from . import screen

    _all_selected.discard(w)
    field = _field()
    if not field or f"«{screen._NO_NAME}»" in field:
        return
    _deleted[w] = [p for p in _typed.get(w, []) if p[0] == field]
    _typed[w] = [p for p in _typed.get(w, []) if p[0] != field]


def _glued(pieces: list[tuple[str, str]]) -> str:
    return "".join(text for __, text in pieces)


def _readable(pieces: list[tuple[str, str]]) -> str:
    """The text to say: the pieces of one field together, a space between one field and the next."""
    out = ""
    for i, (field, text) in enumerate(pieces):
        out += (" " if i and field != pieces[i - 1][0] else "") + text
    return out.strip()


def _note_combo(combo: set[str], w: int) -> None:
    """After a combination pressed with the window w in front: what it wrote, deleted, opened or sent."""
    if _pastes(combo):
        _note_typed(_clipboard(), w)
    elif letter := _letter(combo):
        if w in _letters and _typed.get(w) and w not in _all_selected:
            field, text = _typed[w][-1]
            _typed[w][-1] = (field, text + letter)
        else:
            _note_typed(letter, w)
    elif combo in ({"canc"}, {"backspace"}) and w in _all_selected:
        _forget_field(w)
    elif {"cmd" if MAC else "ctrl", "z"} <= combo:
        _typed[w] = _deleted.pop(w, []) + _typed.get(w, [])
    (_letters.add if _letter(combo) else _letters.discard)(w)
    if combo == {"cmd" if MAC else "ctrl", "a"}:
        _all_selected.add(w)
    else:
        _all_selected.discard(w)
    if combo == {"esc"} and MAC and _launcher["open"] and not _launcher["esc"]:
        _launcher["esc"] = True
    elif combo & (_SEND_KEYS | {"esc"}):
        _launcher.update(open=False, esc=False)
    else:
        _launcher["esc"] = False
    if any(o == combo for o in _OPENERS):
        _launcher.update(open=True, at=time.monotonic())
    _launcher["menu"] = combo == {"shift", "f10"} or _launcher["menu"] and not (
        combo & (_SEND_KEYS | {"esc"}) or _letter(combo))
    if combo & _SEND_KEYS:
        _typed.pop(w, None)


def _pieces_at_enter(args: dict) -> list[tuple[str, str]]:
    """What will have been written in the window when the sequence gets to Enter: the text already typed, the letters and
    the pastes of the sequence itself."""
    pieces = list(_typed.get(desktop.foreground(), []))
    new = ""
    for combo in _combos(args):
        if _pastes(combo):
            new += _clipboard()  # ctrl+v and then Enter: what is pasted counts too
        elif not combo & _SEND_KEYS:
            new += _letter(combo)
    return pieces + [(pieces[-1][0] if pieces else "", new)] if new else pieces


def _text_at_enter(args: dict) -> str:
    return _readable(_pieces_at_enter(args))


def _launches(args: dict) -> bool:
    """The sequence can start a program."""
    combos = _combos(args)
    if any(c & _SEND_KEYS for c in combos):
        first = next(i for i, c in enumerate(combos) if c & _SEND_KEYS)
        if any(s <= c for c in combos[:first] for s in _SWITCHERS) or starts_programs():
            return True
    if any({"cmd"} < c and c & {"o", "giu"} for c in combos) and _place(desktop.foreground())[0] == "finder":
        return True
    if any(c in _TERMINAL_ENTER for c in combos) and _in_terminal():
        return True
    menu = _launcher["menu"]
    for c in combos:
        menu = menu or c == {"shift", "f10"}
        if menu and _letter(c) and starts_programs():
            return True  # a letter in the context menu: Open, Run as administrator
    return any(_pastes(c) for c in combos) and _has_break(_clipboard()) and starts_programs()


def _blind_press(combos: list[set[str]]) -> bool:
    """Tab and then Enter or space in the same sequence: they would press something nobody has looked at."""
    tabs = [i for i, c in enumerate(combos) if c in ({"tab"}, {"shift", "tab"})]
    return bool(tabs) and any(c & (_SEND_KEYS | {"spazio"}) for c in combos[tabs[0] + 1:])


def _in_a_box() -> bool:
    """A message box is in front, and what is typed there presses its buttons: no field has the focus."""
    w = desktop.foreground()
    try:
        box = _place(w)[1] == "#32770" or not desktop.MAC and desktop.is_dialog(w)
    except Exception:
        unexpected.note()  # the window has just closed
        box = False
    return box and not _field().startswith(("text field", "combo box"))


def _answers_a_box(combos: list[set[str]]) -> bool:
    """A letter that presses a button of a message box ("y", "alt+s"). N is No."""
    return bool({_letter(c - {"alt"}) for c in combos} - {"", " ", "n"}) and _in_a_box()


def _focused_question() -> str:
    """The question of the dialog in front when the focus is on its OK: what Enter or Space answer ('' otherwise)."""
    from . import screen

    focus = screen.focused_label()
    if not focus.startswith(screen.kind_name("pulsante") + " «"):
        return ""
    return screen.dialog_question(desktop.foreground()) if screen.goes_ahead(focus.partition("«")[2].partition("»")[0]) else ""


def _focus_commits() -> bool:
    """The button, the link or the menu item that has the focus is one that asks: Enter or space press it."""
    from . import screen

    focus = screen.focused_label()
    kind = next((k for k in ("pulsante", "link", "voce di menu") if focus.startswith(screen.kind_name(k) + " «")), "")
    name = focus.partition("«")[2].partition("»")[0]
    return bool(kind) and (screen.asks_to_press(kind, name, desktop.foreground()) or click_starts_programs(kind, name))


_BROWSERS = {"msedge", "chrome", "firefox", "brave", "opera", "vivaldi", "iexplore", "chromium", "librewolf", "arc", "zen",
             "safari", "google chrome", "microsoft edge", "brave browser", "duckduckgo", "orion"}
# Schemes that do something by themselves, also in the fields of other programs.
_SCHEMES = re.compile(r"(?:https?|file|ftp|smb|afp|vnc|ssh|javascript|data|view-source|search|search-ms|shell|ms-[a-z-]+|"
                      r"chrome|edge|about):.", re.I | re.S)
_IP = re.compile(r"\d+\.\d+\.\d+\.\d+")


def _leads_out(word: str, browser: bool) -> bool:
    """A word that would be taken as an address that asks (_carries), however it is written. browser: in a browser or in
    a file dialog; elsewhere "km/h" and "=A1/B1" are only words."""
    if re.fullmatch(r"[\d/:.,%-]+", word) and not _IP.search(word):
        return False  # a date, a time, a number
    if re.fullmatch(r"[^/?#:\\]+@[^/?#:\\]+|[a-z]:[\\/].*|[^/\\:]*:", word, re.I | re.S):
        return False  # a mail address, a path of this PC, "Re:"
    scheme, __, rest = word.partition(":")
    if _SCHEMES.match(word) or re.match(r"[a-z][a-z0-9+.-]*://", word, re.I):
        return scheme.lower() not in ("http", "https") or _carries(f"{scheme.lower()}://" + rest.lstrip("/\\"))
    if word.startswith(("//", "\\\\")):
        return True
    if re.search(r"[/\\]|:\d", word):
        host = re.split(r"[/\\?#]", word)[0]
        if browser and host or re.search(r"\.[^\W\d]{2,}\.?(?::\d+)?$", host) or _IP.search(host):
            return _carries("https://" + word)
        return False
    return _ADDRESS.fullmatch(word) is not None and _carries(word)


def _types_an_address(pieces: list[tuple[str, str]]) -> bool:
    """One of the words typed leads out: in a piece by itself, or with the pieces put together."""
    program, klass = _place(desktop.foreground())
    browser = program is None or program in _BROWSERS or klass == "#32770"
    words = {w for text in (_glued(pieces), *(t for __, t in pieces)) for w in text.split()}
    return any(_leads_out(w, browser) for w in words)


def needs_field(args: dict) -> bool:
    """The keys go to the field or the control that has the focus: not a shortcut of the window, such as Alt+F4."""
    return any(not c & {"ctrl", "alt", "cmd"} or c & _SEND_KEYS or _pastes(c) for c in _combos(args))


def keeps_field(args: dict) -> bool:
    """The keys leave the cursor in the field where it is: Control+A, Delete, letters."""
    return all(_letter(c) or c in ({"canc"}, {"backspace"}, {"ctrl", "a"}, {"cmd", "a"}) or _pastes(c)
               for c in _combos(args))


def writes_keys(args: dict) -> bool:
    """The keys write something."""
    return any(_letter(c) or _pastes(c) for c in _combos(args))


def erases_keys(args: dict) -> bool:
    """The keys delete or cut something."""
    return any(c & {"canc", "backspace"} or c in ({"ctrl", "x"}, {"cmd", "x"}) for c in _combos(args))


def acts_in_field(args: dict) -> bool:
    """The keys do something in the field that has the cursor: they write, delete or send."""
    return writes_keys(args) or erases_keys(args) or _has(args, _SEND_KEYS | {"spazio"}) or any(
        c in ({"ctrl", "a"}, {"cmd", "a"}) for c in _combos(args))


def sends_with_keys(args: dict) -> bool:
    """Control+Enter or Command+Enter, which send in the mail programs."""
    return any(c & _SEND_KEYS and c & {"ctrl", "cmd"} for c in _combos(args))


def _sends(args: dict) -> bool:
    """Asks for confirmation for: Enter where it can start a program, after a text that looks like a message or an
    address that can carry something out; the shortcuts that send, delete or close; Enter or space when the active field
    is a button or a link like Send or Delete. Enter after a single word (a search, a name) passes without confirmation."""
    combos = _combos(args)
    if _blind_press(combos):
        return False  # press_keys refuses it
    if any(set(r) <= c for c in combos for r in _RISKY_COMBOS) or _launches(args) or _answers_a_box(combos):
        return True
    if any(_pastes(c) for c in combos) and _networks(_glued(_pieces_at_enter(args))):
        return True
    if not _has(args, _SEND_KEYS | {"spazio"}):
        return False
    if _has(args, _SEND_KEYS):
        pieces = _pieces_at_enter(args)
        if len(" ".join(text for __, text in pieces).split()) >= 3 or _types_an_address(pieces):
            return True
    return _focus_commits()


def _has_break(text: str) -> bool:
    return bool(re.search(r"[\r\n]", text))


def _writes(args: dict) -> bool:
    """A text that acts by itself: a line break where Enter starts a program, or the path of another computer (Explorer
    and the file dialogs look for it while it is written, and send the user's credentials)."""
    text, before = str(args.get("text", "")), _glued(_typed.get(desktop.foreground(), []))
    if _networks(text) or _networks(before + text) > _networks(before):
        return True
    if text and (_launcher["menu"] and starts_programs() or text.strip().lower() != "n" and _in_a_box()):
        return True  # the letters choose an item of the menu, or a button of the box
    if re.search(r"\s", text) and _focus_commits():
        return True  # a space presses the button that has the focus
    return _has_break(text) and starts_programs()


def _refused_in_terminal() -> str:
    """Why Enter is not pressed in a terminal, or ''."""
    if read("security.powershell") or not _in_terminal():
        return ""
    return "Error: running commands is turned off in Grillo's settings: use another way or tell the user"


def _clipboard() -> str:
    try:
        import pyperclip

        return pyperclip.paste() or ""
    except Exception:
        return ""


_PRESS_KEYS = ("Presses keys or shortcuts in the active window. Combinations with +, sequences separated by spaces "
               "(e.g. 'ctrl+e', 'ctrl+a delete'). Tab and Enter go in two calls: first see where the focus is. Keys: ctrl shift alt win enter tab esc backspace "
               "delete up down left right home end pageup pagedown space f1-f12, letters and digits.")
if MAC:
    _PRESS_KEYS = ("Presses keys or shortcuts in the active window of the Mac. Combinations with +, sequences "
                   "separated by spaces (e.g. 'cmd+f', 'cmd+a delete'). Tab and Enter go in two calls: first see where the focus is. On the Mac the shortcuts "
                   "use cmd where Windows uses ctrl (cmd+c, cmd+v, cmd+s). Keys: cmd ctrl alt (option) shift enter "
                   "tab esc backspace delete up down left right home end pageup pagedown space f1-f12, letters "
                   "and digits.")


@tool(_PRESS_KEYS, risky=_sends, keys="keys to press")
def press_keys(keys: str) -> str:
    combos = _combos({"keys": keys})
    if _blind_press(combos):
        return "Error: press Tab alone, read in the Effect where the focus is, then press Enter in another call"
    if any(c & _SEND_KEYS or c in _TERMINAL_ENTER or (_pastes(c) and _has_break(_clipboard()))
           for c in combos) and (refused := _refused_in_terminal()):
        return refused
    if MAC:
        return _press_keys_mac(keys)
    presses = []
    for combo in str(keys).split():
        combo_keys = [_key_name(k) for k in combo.split("+") if k.strip()]
        codes = [_VK.get(k) or (ord(k.upper()) if len(k) == 1 and k.isalnum() else None) for k in combo_keys]
        if None in codes:
            return f"Unknown key in '{combo}'"
        presses.append((combo_keys, codes))
    for combo_keys, codes in presses:  # all checked first, as on the Mac
        w = desktop.foreground()
        for c in codes:
            _send_key(c)
        for c in reversed(codes):
            _send_key(c, flags=2)  # KEYEVENTF_KEYUP
        time.sleep(0.12)
        _note_combo(set(combo_keys), w)
    return f"Pressed {keys} in «{_active_title()}»"


def _press_keys_mac(keys: str) -> str:
    from .mac import keyboard

    combos = []
    for combo in str(keys).split():
        combo_keys = [_key_name(k) for k in combo.split("+") if k.strip()]
        if any(keyboard.code(k) is None for k in combo_keys):
            return f"Unknown key in '{combo}'"
        combos.append(combo_keys)
    for combo_keys in combos:  # all checked first: a wrong key does not leave half of the sequence done
        w = desktop.foreground()
        keyboard.combo(combo_keys)
        time.sleep(0.12)
        _note_combo(set(combo_keys), w)
    return f"Pressed {keys} in «{_active_title()}»"


@tool("Writes a text in the active window as if the user typed it (it does not send it: to send, use "
      "press_keys with enter).", risky=_writes, text="text to write")
def write_text(text: str) -> str:
    # Only the line break, and as Shift+Enter: a carriage return or an escape typed as a character acts like its key.
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]", "", re.sub(r"\r\n?", "\n", str(text)))
    if _has_break(text) and (refused := _refused_in_terminal()):
        return refused
    _note_typed(text)
    if MAC:
        from .mac import keyboard

        keyboard.write(text)
        return f"Written in «{_active_title()}»"
    for ch in text:
        if ch == "\n":  # a line break with Shift+Enter, so it does not send
            _send_key(0x10), _send_key(0x0D), _send_key(0x0D, flags=2), _send_key(0x10, flags=2)
            continue
        code = ord(ch)
        units = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in units:
            _send_key(scan=u, flags=4)       # KEYEVENTF_UNICODE
            _send_key(scan=u, flags=4 | 2)
    return f"Written in «{_active_title()}»"


# --- Files ----------------------------------------------------------------------

@tool("Searches files by name in the user's folders (Desktop, Documents, Downloads, etc.).",
      risky=lambda args: _on_network(str(args.get("folder", ""))),
      text="part of the file name", folder="folder to start from (optional)")
def find_file(text: str, folder: str = "") -> str:
    roots = [Path(folder).expanduser()] if folder else [
        Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
    roots += [] if folder else [Path.home() / "OneDrive"]
    if MAC:
        from .mac import system

        if not folder:  # the Mac's video folder is Movies
            roots = [Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Movies", "Music")]
        found = system.find_files(text, roots)
        if found:
            return "\n".join(found)
    needle, found, deadline = text.lower(), [], time.monotonic() + 5
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "AppData")]
            for f in filenames:
                if needle in f.lower():
                    found.append(str(Path(dirpath) / f))
            if len(found) >= 15 or time.monotonic() > deadline:
                break
    return "\n".join(found[:15]) or f"No file with '{text}' in its name"


# --- System --------------------------------------------------------------------

@tool("Information about the PC: CPU, memory, disk, battery, programs that use the most resources.")
def system_info() -> str:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(Path.home().anchor)
    lines = [f"CPU {psutil.cpu_percent(interval=0.5):.0f}%",
             f"RAM {vm.percent:.0f}% ({vm.used / 2**30:.1f} of {vm.total / 2**30:.0f} GB)",
             f"Disk {disk.percent:.0f}% ({disk.free / 2**30:.0f} GB free)"]
    bat = psutil.sensors_battery()
    if bat:
        lines.append(f"Battery {bat.percent:.0f}%{' charging' if bat.power_plugged else ''}")
    procs = sorted(psutil.process_iter(["name", "memory_info"]),
                   key=lambda p: p.info["memory_info"].rss if p.info["memory_info"] else 0, reverse=True)
    lines.append("Most memory: " + ", ".join(f"{p.info['name']} {p.info['memory_info'].rss / 2**20:.0f} MB"
                                             for p in procs[:5]))
    return "\n".join(lines)


def _key(vk: int, times: int = 1) -> None:
    for __ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


@tool("Sets or changes the volume of the PC.", level="volume from 0 to 100, or -1 to mute/unmute")
def volume(level: int) -> str:
    if MAC:
        from .mac import system

        if level < 0:
            system.toggle_mute()
            return "Audio muted or unmuted"
        system.set_volume(level)
        return f"Volume at {level}%"
    if level < 0:
        _key(0xAD)  # VK_VOLUME_MUTE
        return "Audio muted or unmuted"
    try:
        from pycaw.pycaw import AudioUtilities

        speakers = AudioUtilities.GetSpeakers()
        endpoint = getattr(speakers, "EndpointVolume", None)
        if endpoint is None:  # older pycaw
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            endpoint = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
        endpoint.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
    except Exception:
        _key(0xAE, 50)  # reset to zero, then rises in steps of 2
        _key(0xAF, max(0, min(100, level)) // 2)
    return f"Volume at {level}%"


@tool("Controls the music or videos playing.", command="play_pausa (play/pause), avanti (next) or indietro (previous)")
def media(command: str) -> str:
    vk = {"play_pausa": 0xB3, "avanti": 0xB0, "indietro": 0xB1}.get(command)
    if not vk:
        return "Invalid command: use play_pausa, avanti or indietro"
    if MAC:
        from .mac import keyboard

        keyboard.media_key(command)
        return "Done"
    _key(vk)
    return "Done"


@tool("Locks the PC (sign-in screen).")
def lock_pc() -> str:
    if MAC:
        from .mac import system

        system.lock()
        return "Mac locked"
    ctypes.windll.user32.LockWorkStation()
    return "PC locked"


@tool("Shuts down, restarts or puts the PC to sleep.", risky=True,
      action="spegni (shut down), riavvia (restart) or sospendi (sleep)")
def shutdown_pc(action: str) -> str:
    cmd = {"spegni": "shutdown /s /t 10", "riavvia": "shutdown /r /t 10",
           "sospendi": "rundll32.exe powrprof.dll,SetSuspendState 0,1,0"}.get(action)
    if not cmd:
        return "Invalid action"
    if MAC:
        from .mac import system

        system.shutdown(action)
        return f"Ok, {action}"
    subprocess.Popen(cmd, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return f"Ok, {action} in a few seconds"


@tool("Runs a PowerShell command and returns the output. Use it only if no other tool is enough.",
      risky=True, command="PowerShell command")
def run_powershell(command: str) -> str:
    # Without a window: with the overlay Grillo runs without a console and one would open for every command.
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", command], creationflags=subprocess.CREATE_NO_WINDOW,
                           capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    except Exception as e:  # its text can hold the whole command, and whoever catches it writes it in the log
        late = isinstance(e, subprocess.TimeoutExpired)
        what = "the command had not finished after 60 seconds" if late else f"PowerShell: {type(e).__name__}"
        log.error("PowerShell: %s, %s", "not finished in time" if late else type(e).__name__, said(e))
        raise RuntimeError(what) from None
    out = (r.stdout + r.stderr).strip()
    # What the command writes comes after: "Error log cleared" is not an error of Grillo's (llm._FAILED).
    return f"Done (code {r.returncode})" + (f"\n{out[-3000:]}" if out else "")


@tool("Runs a command of the Mac's shell (zsh) and returns the output. Use it only if no other tool is enough. It runs in a "
      "sandbox, in the user's home: no sudo, osascript, open, launchctl, ps or top, and nothing stays running "
      "afterwards. At most 1000 characters.",
      risky=True, command="Shell command")
def run_shell(command: str) -> str:
    from .mac import shell

    try:
        return shell.run(str(command))
    except Exception as e:  # as for PowerShell: its text can hold the whole command
        late = isinstance(e, subprocess.TimeoutExpired)
        what = f"the command had not finished after {shell.SECONDS} seconds" if late else f"shell: {type(e).__name__}"
        log.error("Shell: %s, %s", "not finished in time" if late else type(e).__name__, said(e))
        raise RuntimeError(what) from None


# --- Clipboard, web, time ---------------------------------------------------------

@tool("Reads the text copied to the clipboard.")
def read_clipboard() -> str:
    import pyperclip

    text = pyperclip.paste()[:4000]
    return f"In the clipboard:\n{text}" if text else "The clipboard is empty"


@tool("Copies a text to the clipboard; if paste is true it also pastes it in the active window.",
      risky=lambda args: bool(args.get("paste")) and _writes(args),
      text="text to copy", paste="true to paste it at once")
def write_clipboard(text: str, paste: bool = False) -> str:
    if paste and _has_break(text) and (refused := _refused_in_terminal()):
        return refused
    import pyperclip

    pyperclip.copy(text)
    if paste and MAC:
        from .mac import keyboard

        _note_typed(text)
        time.sleep(0.2)
        keyboard.combo(["cmd", "v"])
    elif paste:
        _note_typed(text)
        time.sleep(0.2)
        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)  # CTRL+V
        _key(0x56)
        ctypes.windll.user32.keybd_event(0x11, 0, 2, 0)
    return "Pasted" if paste else "Copied to the clipboard"


def _url(address: str) -> str:
    return address if address.startswith(("http://", "https://")) else (
        "https://" + address if "." in address and " " not in address
        else "https://www.google.com/search?q=" + quote_plus(address))


# The searches of these sites stay with them: (host, start of the path). Not their redirects (google.com/url).
_SEARCHES = [("google.com", "/search"), ("google.it", "/search"), ("google.com", "/maps"), ("google.it", "/maps"),
             ("bing.com", "/search"), ("duckduckgo.com", "/"), ("youtube.com", "/results"), ("youtube.com", "/watch"),
             ("amazon.com", "/s"), ("amazon.it", "/s"), ("wikipedia.org", "/w/index.php")]
_LOCAL_NAMES = (".local", ".lan", ".home", ".internal", ".localdomain", ".home.arpa", ".host.docker.internal",
                ".nip.io", ".sslip.io")
_ROUTERS = ("fritz.box", "routerlogin.net", "routerlogin.com", "tplinkwifi.net", "tplinkmodem.net", "router.asus.com",
            "asusrouter.com", "myfritz.net", "modemtim.it", "speedport.ip")
_ADDRESS = re.compile(r"(?:https?://\S+|[\w-]+(?:\.[\w-]+)+(?:[:/?#]\S*)?)", re.I)
_links: deque[str] = deque(maxlen=2000)  # the addresses the user has said or typed to Grillo


def _bare_address(address: str) -> str:
    """To compare two addresses: without http(s):// and the slash at the end."""
    return re.sub(r"^https?://", "", address.strip(), flags=re.I).rstrip("/")


def forget_said() -> None:
    _links.clear()


def note_said(text: str) -> None:
    """The addresses in a request of the user: opening one of them as it is carries nothing of his, because the model has
    put nothing in it. Not those that a page shows: a page also shows what was typed in it."""
    for word in re.split(r"[\s«»\"'<>]+", text):
        word = word.strip("([{").rstrip(".,;:!?)]}")
        if len(word) < 2000 and (_ADDRESS.fullmatch(word) or re.match(r"localhost\b", word, re.I)):
            _links.append(_bare_address(word))


def _site(url: str) -> str:
    """The host an address really leads to, or '' if it cannot be told."""
    try:
        return (urlsplit(url.replace("\\", "/")).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _is_local(host: str) -> bool:
    """This PC or the user's network, from how the host is written: any number is asked about, and a name without dots."""
    return ("." not in host or ":" in host or host.endswith(_LOCAL_NAMES)
            or any(host == r or host.endswith("." + r) for r in _ROUTERS)
            or re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*", host) is not None)


def _carries(address: str) -> bool:
    """Asks for confirmation for an address that could carry out what Grillo has read (a page can ask the model to put it
    there), or that gives an order to something in the user's network."""
    url = _url(address.strip())
    host = _site(url)
    if not host or "\\" in url:  # not every program reads a backslash the same way
        return True
    parts = urlsplit(url.replace("\\", "/"))
    if parts.username is not None:
        return True
    if _bare_address(url) in _links:
        return False
    if _is_local(host):
        return True
    copied = _clipboard().strip().lower()
    inside = len(copied) >= 4 and copied in unquote(
        f"{host.removeprefix('www.')}{parts.path}?{parts.query}#{parts.fragment}".replace("+", " ")).lower()
    site = host.removeprefix("www.")
    if inside and site.startswith(copied) and not parts.path.strip("/"):
        inside = False  # the copied text is the site itself
    if _bare_address(url).lower() == _bare_address(copied) and not parts.query and not parts.fragment:
        inside = False  # the address is what was copied: the rules below still count
    if not parts.fragment and any((site == h or (h == "wikipedia.org" and site.endswith("." + h)))
                                  and (parts.path == p or (p != "/" and parts.path.startswith(p + "/")))
                                  for h, p in _SEARCHES):
        # A search: only a copied text that is long or looks like a password or a code.
        return inside and (len(copied) >= 20 or bool(re.search(r"\d", copied) and re.search(r"[^\W\d_]", copied)))
    return inside or bool(parts.query or parts.fragment) or len(parts.path) > 60 or len(host) > 50


def _describe_web(address: str) -> str:
    url = _url(address.strip())
    host = _site(url) or url
    if _is_local(host):
        return _("Open {address}, which is on this computer or on your network").format(address=_shortened(url))
    return _("Open {site}. The address can tell that site what I have read: {address}").format(
        site=host, address=_shortened(url))


@tool("Opens a site or a web search in the browser.", risky=lambda args: _carries(str(args.get("address", ""))),
      address="URL to open or text to search for")
def open_web(address: str) -> str:
    url = _url(address)
    webbrowser.open(url)
    return f"Opened {url}"


@tool("Reads the page of the browser in front of you: its links, its fields and what is written on it, "
      "each with a number [N] that click uses. Use it instead of read_screen when you are on a web "
      "page: read_screen reads the whole window, the toolbar and the tabs with the page. Before "
      "saying you have arrived somewhere, read the page and check it is really about what was "
      "asked: a result whose title matches is not enough.",
      find="if given, only the elements and the texts that contain these words (optional)")
def read_page(find: str = "") -> str:
    from . import page

    return page.read(find)


@tool("Answers a question about the page of the browser in front of you, from the text of the page, "
      "without reading the screen again. Use it when you need a specific answer from the page (a date, "
      "a number, a name) instead of reading the page again: the model answers from what is written "
      "there, and says so when the answer is not on the page.",
      question="the question to answer about the page")
def ask_page(question: str) -> str:
    from . import page

    return page.ask(question)


@tool("Reports where a web mission stands: reads the page in front and says whether the goal looks "
      "reached, what the page shows, and what is still missing if it is not. Use it before claiming "
      "you have arrived, and when you are not sure whether to keep going: the page is read, so the "
      "answer is about what is really there and not about a title that matches. If the site does not "
      "have what was asked, it says so.",
      goal="what you are looking for on the site", tried="what you already tried in this request (optional)")
def browse_goal(goal: str, tried: str = "") -> str:
    from . import page

    return page.goal(goal, tried)


@tool("Waits a few seconds for an app to finish loading or answering (for example Copilot or a remote session "
      "that is opening); then you get the Effect with what changed.",
      seconds="how many seconds to wait, at most 30")
def wait_for(seconds: float) -> str:
    seconds = max(0.0, min(30.0, seconds))
    time.sleep(seconds)
    return f"Waited {seconds:g} seconds"


_timers: list[threading.Timer] = []
on_timer: Callable[[str], None] = lambda msg: None  # set by main


@tool("Sets a timer or a reminder: when it is time, Grillo says it aloud.",
      minutes="in how many minutes", message="what to remind, in the language you reply in")
def timer(minutes: float, message: str = "") -> str:
    t = threading.Timer(minutes * 60, lambda: on_timer(message or _("Time is up")))
    t.daemon = True
    t.start()
    _timers.append(t)
    at = (dt.datetime.now() + dt.timedelta(minutes=minutes)).strftime("%H:%M")
    return f"Timer set for {at}"


# Tools for reading and clicking the screen (registered by importing the module).
from . import screen  # noqa: E402,F401
