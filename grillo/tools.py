# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Strumenti con cui Grillo agisce sul PC.

Ogni strumento è una funzione Python registrata con @tool. Quelli segnati
rischioso=True vengono eseguiti solo dopo una conferma sul display (o "s"
nella console).
"""

import ctypes
import datetime as dt
import inspect
import json
import os
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable
from urllib.parse import quote_plus

import psutil

from .i18n import _, ngettext
from .settings import read

TOOLS: dict[str, dict] = {}
# Testi di conferma degli strumenti definiti in altri moduli (es. screen.clicca).
DESCRIBERS: dict[str, Callable[[dict], str]] = {}

_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def tool(description: str, risky: bool = False, **params: str):
    """Registra una funzione come strumento. params: nome -> descrizione."""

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
    """Strumento tolto: dalle impostazioni (Sicurezza e riservatezza), oppure reader_context quando il
    lettore non c'è (l'assistente da solo, la suite del modello). Il modello non lo vede e non lo usa."""
    if name == "reader_context":
        return context is None
    return name == "run_powershell" and not read("sicurezza.powershell")


# Con Grillo intero: chiede al nucleo quello che il lettore sa già (assistente.py lo imposta).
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
    """Testo breve per chiedere conferma sul display."""
    if name in DESCRIBERS:
        return DESCRIBERS[name](args)
    if name == "run_powershell":
        return _("Run: {command}").format(command=args.get("command", ""))
    if name == "close_program":
        procs = _matching(args.get("name", ""))
        names = sorted({p.info["name"] for p in procs})
        if procs:
            return ngettext("Close {names} ({n} process)", "Close {names} ({n} processes)", len(procs)).format(
                names=", ".join(names), n=len(procs))
        return _("Close {name}").format(name=args.get("name", ""))
    if name == "press_keys":
        where = (_active_title() or _("the active window"))[:50]
        if _typed["text"] and _has(args, _SEND_KEYS):
            return _('Send in "{window}" the message: "{text}"').format(window=where, text=_typed["text"][-160:])
        return _('Press {keys} in "{window}"').format(keys=args.get("keys", ""), window=where)
    if name == "shutdown_pc":
        action = args.get("action", "")
        if action == "riavvia":
            return _("Restart the PC")
        if action == "sospendi":
            return _("Put the PC to sleep")
        return _("Shut down the PC")
    return f"{name} {json.dumps(args, ensure_ascii=False)}"


# --- Programmi e finestre ------------------------------------------------------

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
    """Grillo non è la finestra attiva (si parla dal display mentre davanti c'è un'altra app),
    quindi Windows apre i programmi che avvia dietro: aspetta la finestra nuova e la porta
    davanti. Restituisce il suo titolo, o '' se non è comparsa."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(0.4)
        new = [(h, t) for h, t in _windows() if h not in before]
        if new:
            time.sleep(0.4)  # lascia che la finestra finisca di comparire
            bring_to_front(new[0][0])
            return new[0][1]
    return ""


@tool("Opens a program, a folder or a file on the PC. Use the common name (e.g. 'Word', 'Chrome', 'calculator', "
      "'Downloads').",
      name="name of the program or folder, or path of the file")
def open_program(name: str) -> str:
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
        else:  # in una finestra sua: le shell non devono finire nella console di Grillo
            subprocess.Popen([_ALIAS[key]], creationflags=subprocess.CREATE_NEW_CONSOLE)
        return opened(name)
    lnk = _find_shortcut(key)
    if lnk:
        os.startfile(lnk)
        return opened(lnk.stem)
    return f"No program called '{name}' found"


# Nome comune -> nomi degli eseguibili (senza .exe).
_PROCESSES = {"word": ["winword"], "excel": ["excel"], "powerpoint": ["powerpnt"], "edge": ["msedge"],
              "outlook": ["olk", "outlook"], "teams": ["ms-teams", "teams"], "chrome": ["chrome"],
              "firefox": ["firefox"], "blocco note": ["notepad"], "calcolatrice": ["calculatorapp"],
              "esplora risorse": ["explorer"], "esplora file": ["explorer"], "paint": ["mspaint"],
              "notepad": ["notepad"], "calculator": ["calculatorapp"], "file explorer": ["explorer"]}


def _matching(name: str) -> list:
    """Processi con quel nome esatto (non quelli che lo contengono), escluso Grillo."""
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
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)  # chiusura ordinata, non uccide il processo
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
    import win32gui

    from .screen import is_own

    found = []

    def cb(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if (title and win32gui.IsWindowVisible(hwnd) and title not in ("Program Manager", "Settings")
                and not is_own(hwnd)):  # la console e l'overlay di Grillo non sono finestre di lavoro
            found.append((hwnd, title))

    win32gui.EnumWindows(cb, None)
    return found


@tool("Lists the open windows on the PC.")
def list_windows() -> str:
    return "\n".join(t for __, t in _windows()) or "No open windows"


def bring_to_front(hwnd: int) -> bool:
    """Porta davanti una finestra; False se Windows non lo permette."""
    import win32con
    import win32gui
    import win32process

    # Solo se è ridotta a icona: SW_RESTORE su una finestra massimizzata la rimpicciolisce.
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    if win32gui.GetForegroundWindow() == hwnd:
        return True  # già davanti: l'ALT finto qui aprirebbe il menu o i suggerimenti dei tasti
    # Windows blocca SetForegroundWindow se non arriva prima un input: un ALT finto lo sblocca
    # (arriva alla finestra di prima, che perde il menu quando perde il primo piano).
    user32 = ctypes.windll.user32
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if win32gui.GetForegroundWindow() != hwnd:
        # Non è bastato (per esempio davanti c'è una notifica): ci si aggancia all'input della
        # finestra in primo piano, che ha il permesso di cederlo.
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
                return f"Error: Windows does not let me bring «{window_title}» to the foreground"
            return f"In the foreground: {window_title}"
    return f"No window with '{title}' in its title"


# --- Tastiera ------------------------------------------------------------------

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
             "pgup": "pagsu", "pgdn": "paggiu", "escape": "esc", "del": "canc"}
# Scorciatoie che inviano, eliminano per sempre o chiudono: chiedono sempre conferma.
_RISKY_COMBOS = [{"alt", "s"}, {"ctrl", "invio"}, {"alt", "f4"}, {"ctrl", "w"}, {"shift", "canc"},
                 {"ctrl", "shift", "canc"}]
# Testo scritto o incollato nella finestra attiva dall'ultimo Invio: Invio dopo un testo che sembra
# un messaggio (almeno 3 parole) lo spedisce. Si azzera all'Invio e quando cambia la finestra.
_typed = {"hwnd": 0, "text": ""}


def _active_title() -> str:
    import win32gui

    return win32gui.GetWindowText(win32gui.GetForegroundWindow())


def _combos(args: dict) -> list[set[str]]:
    return [{_SYNONYMS.get(k.strip().lower(), k.strip().lower()) for k in combo.split("+") if k.strip()}
            for combo in str(args.get("keys", "")).split()]


def _has(args: dict, keys: set[str]) -> bool:
    return any(c & keys for c in _combos(args))


def _note_typed(text: str) -> None:
    import win32gui

    hwnd = win32gui.GetForegroundWindow()
    if hwnd != _typed["hwnd"]:
        _typed.update(hwnd=hwnd, text="")
    _typed["text"] = (_typed["text"] + " " + text).strip()


def _sends(args: dict) -> bool:
    """Chiede conferma per: Invio dopo un testo che sembra un messaggio; le scorciatoie che inviano,
    eliminano o chiudono; Invio o spazio quando il campo attivo è un pulsante come Invia o Elimina.
    Invio dopo una parola sola (una ricerca, un nome) passa senza conferma."""
    import win32gui

    combos = _combos(args)
    if any(set(r) <= c for c in combos for r in _RISKY_COMBOS):
        return True
    if not _has(args, _SEND_KEYS | {"spazio"}):
        return False
    typed = _typed["text"] if _typed["hwnd"] == win32gui.GetForegroundWindow() else ""
    if _has(args, {"ctrl"}) and any({"ctrl", "v"} <= c for c in combos):
        typed += " " + _clipboard()  # ctrl+v e poi Invio: conta anche quello che si incolla
    if _has(args, _SEND_KEYS) and len(typed.split()) >= 3:
        return True
    from . import screen  # il pulsante che ha il focus: Invio o spazio lo premono

    focus = screen._focused(screen._uia())
    return focus.startswith(screen.kind_name("pulsante") + " «") and bool(
        screen._DANGER.search(focus) or any(f"«{c}»" in focus.lower() for c in screen._CLOSE))


def _clipboard() -> str:
    try:
        import pyperclip

        return pyperclip.paste() or ""
    except Exception:
        return ""


@tool("Presses keys or shortcuts in the active window. Combinations with +, sequences separated by spaces "
      "(e.g. 'ctrl+e', 'ctrl+a delete', 'tab tab enter'). Keys: ctrl shift alt win enter tab esc backspace delete "
      "up down left right home end pageup pagedown space f1-f12, letters and digits.",
      risky=_sends, keys="keys to press")
def press_keys(keys: str) -> str:
    for combo in str(keys).split():
        combo_keys = [_SYNONYMS.get(k.strip().lower(), k.strip().lower()) for k in combo.split("+") if k.strip()]
        codes = [_VK.get(k) or (ord(k.upper()) if len(k) == 1 and k.isalnum() else None) for k in combo_keys]
        if None in codes:
            return f"Unknown key in '{combo}'"
        if set(combo_keys) == {"ctrl", "v"}:
            _note_typed(_clipboard())
        for c in codes:
            _send_key(c)
        for c in reversed(codes):
            _send_key(c, flags=2)  # KEYEVENTF_KEYUP
        time.sleep(0.12)
        if any(k in _SEND_KEYS for k in combo_keys):
            _typed["text"] = ""
    return f"Pressed {keys} in «{_active_title()}»"


@tool("Writes a text in the active window as if the user typed it (it does not send it: to send, use "
      "press_keys with enter).", text="text to write")
def write_text(text: str) -> str:
    _note_typed(text)
    for ch in text:
        if ch == "\n":  # a capo con Maiusc+Invio, così non invia
            _send_key(0x10), _send_key(0x0D), _send_key(0x0D, flags=2), _send_key(0x10, flags=2)
            continue
        code = ord(ch)
        units = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in units:
            _send_key(scan=u, flags=4)       # KEYEVENTF_UNICODE
            _send_key(scan=u, flags=4 | 2)
    return f"Written in «{_active_title()}»"


# --- File ----------------------------------------------------------------------

@tool("Searches files by name in the user's folders (Desktop, Documents, Downloads, etc.).",
      text="part of the file name", folder="folder to start from (optional)")
def find_file(text: str, folder: str = "") -> str:
    roots = [Path(folder).expanduser()] if folder else [
        Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
    roots += [] if folder else [Path.home() / "OneDrive"]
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


# --- Sistema -------------------------------------------------------------------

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
    if level < 0:
        _key(0xAD)  # VK_VOLUME_MUTE
        return "Audio muted or unmuted"
    try:
        from pycaw.pycaw import AudioUtilities

        speakers = AudioUtilities.GetSpeakers()
        endpoint = getattr(speakers, "EndpointVolume", None)
        if endpoint is None:  # pycaw più vecchie
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            endpoint = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
        endpoint.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
    except Exception:
        _key(0xAE, 50)  # azzera, poi sale a passi di 2
        _key(0xAF, max(0, min(100, level)) // 2)
    return f"Volume at {level}%"


@tool("Controls the music or videos playing.", command="play_pausa (play/pause), avanti (next) or indietro (previous)")
def media(command: str) -> str:
    vk = {"play_pausa": 0xB3, "avanti": 0xB0, "indietro": 0xB1}.get(command)
    if not vk:
        return "Invalid command: use play_pausa, avanti or indietro"
    _key(vk)
    return "Done"


@tool("Locks the PC (sign-in screen).")
def lock_pc() -> str:
    ctypes.windll.user32.LockWorkStation()
    return "PC locked"


@tool("Shuts down, restarts or puts the PC to sleep.", risky=True,
      action="spegni (shut down), riavvia (restart) or sospendi (sleep)")
def shutdown_pc(action: str) -> str:
    cmd = {"spegni": "shutdown /s /t 10", "riavvia": "shutdown /r /t 10",
           "sospendi": "rundll32.exe powrprof.dll,SetSuspendState 0,1,0"}.get(action)
    if not cmd:
        return "Invalid action"
    subprocess.Popen(cmd, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return f"Ok, {action} in a few seconds"


@tool("Runs a PowerShell command and returns the output. Use it only if no other tool is enough.",
      risky=True, command="PowerShell command")
def run_powershell(command: str) -> str:
    # Senza finestra: con l'overlay Grillo gira senza console e se ne aprirebbe una per ogni comando.
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command], creationflags=subprocess.CREATE_NO_WINDOW,
                       capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    return out[-3000:] or f"Done (code {r.returncode})"


# --- Appunti, web, tempo ---------------------------------------------------------

@tool("Reads the text copied to the clipboard.")
def read_clipboard() -> str:
    import pyperclip

    return pyperclip.paste()[:4000] or "The clipboard is empty"


@tool("Copies a text to the clipboard; if incolla is true it also pastes it in the active window.",
      text="text to copy", paste="true to paste it at once")
def write_clipboard(text: str, paste: bool = False) -> str:
    import pyperclip

    pyperclip.copy(text)
    if paste:
        _note_typed(text)
        time.sleep(0.2)
        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)  # CTRL+V
        _key(0x56)
        ctypes.windll.user32.keybd_event(0x11, 0, 2, 0)
    return "Pasted" if paste else "Copied to the clipboard"


@tool("Opens a site or a web search in the browser.", address="URL to open or text to search for")
def open_web(address: str) -> str:
    url = address if address.startswith(("http://", "https://")) else (
        "https://" + address if "." in address and " " not in address
        else "https://www.google.com/search?q=" + quote_plus(address))
    webbrowser.open(url)
    return f"Opened {url}"


@tool("Waits a few seconds for an app to finish loading or answering (for example Copilot or a remote session "
      "that is opening); then you get the Effect with what changed.",
      seconds="how many seconds to wait, at most 30")
def wait_for(seconds: float) -> str:
    seconds = max(0.0, min(30.0, seconds))
    time.sleep(seconds)
    return f"Waited {seconds:g} seconds"


_timers: list[threading.Timer] = []
on_timer: Callable[[str], None] = lambda msg: None  # impostato da main


@tool("Sets a timer or a reminder: when it is time, Grillo says it aloud.",
      minutes="in how many minutes", message="what to remind, in the language you reply in")
def timer(minutes: float, message: str = "") -> str:
    t = threading.Timer(minutes * 60, lambda: on_timer(message or _("Time is up")))
    t.daemon = True
    t.start()
    _timers.append(t)
    at = (dt.datetime.now() + dt.timedelta(minutes=minutes)).strftime("%H:%M")
    return f"Timer set for {at}"


# Strumenti per leggere e cliccare lo schermo (registrati importando il modulo).
from . import screen  # noqa: E402,F401
