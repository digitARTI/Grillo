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

from .impostazioni import leggi

TOOLS: dict[str, dict] = {}
# Testi di conferma degli strumenti definiti in altri moduli (es. screen.clicca).
DESCRIBERS: dict[str, Callable[[dict], str]] = {}

_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def tool(description: str, rischioso: bool = False, **params: str):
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
            "rischioso": rischioso,
            "schema": {"type": "function", "function": {
                "name": fn.__name__, "description": description,
                "parameters": {"type": "object", "properties": props, "required": required}}},
        }
        return fn

    return wrap


def schemas() -> list[dict]:
    return [t["schema"] for nome, t in TOOLS.items() if not spento(nome)]


def spento(nome: str) -> bool:
    """Strumento tolto: dalle impostazioni (Sicurezza e riservatezza), oppure contesto_lettore quando il
    lettore non c'è (l'assistente da solo, la suite del modello). Il modello non lo vede e non lo usa."""
    if nome == "contesto_lettore":
        return contesto is None
    return nome == "esegui_powershell" and not leggi("sicurezza.powershell")


# Con Grillo intero: chiede al nucleo quello che il lettore sa già (assistente.py lo imposta).
contesto: Callable[[], dict | None] | None = None


@tool("Dice quello che il lettore di schermo sa già, senza rileggere la finestra: il titolo della finestra "
      "attiva, l'elemento che ha il focus e, in una pagina web, i titoli della pagina e dove si trova "
      "l'utente. Usalo prima di leggi_schermo quando basta sapere dov'è l'utente o di che pagina si parla.")
def contesto_lettore() -> str:
    if contesto is None:
        return "Il lettore di schermo non è attivo."
    c = contesto()
    if not c:
        return "Il lettore di schermo non ha risposto."
    righe = [f"Finestra: {c.get('finestra') or '(senza titolo)'}", f"Focus: {c.get('focus') or '(nessuno)'}"]
    p = c.get("pagina")
    if p:
        righe.append(f"Pagina web «{p.get('titolo', '')}», modalità {p.get('modalita', '')}")
        if p.get("qui"):
            righe.append(f"L'utente è su: {p['qui']}")
        if p.get("titoli"):
            righe.append("Titoli della pagina: " + "; ".join(p["titoli"]))
    return "\n".join(righe)


def describe_call(name: str, args: dict) -> str:
    """Testo breve per chiedere conferma sul display."""
    if name in DESCRIBERS:
        return DESCRIBERS[name](args)
    if name == "esegui_powershell":
        return f"Eseguo: {args.get('comando', '')}"
    if name == "chiudi_programma":
        procs = _matching(args.get("nome", ""))
        names = sorted({p.info["name"] for p in procs})
        return f"Chiudo {', '.join(names)} ({len(procs)} processi)" if procs else f"Chiudo {args.get('nome', '')}"
    if name == "premi_tasti":
        where = (_active_title() or "la finestra attiva")[:50]
        if _typed["text"] and _has(args, _SEND_KEYS):
            return f"Invio in «{where}» il messaggio: «{_typed['text'][-160:]}»"
        return f"Premo {args.get('tasti', '')} in «{where}»"
    if name == "spegni_pc":
        return {"spegni": "Spengo il PC", "riavvia": "Riavvio il PC", "sospendi": "Sospendo il PC"}.get(
            args.get("azione", ""), "Spengo il PC")
    return f"{name} {json.dumps(args, ensure_ascii=False)}"


# --- Programmi e finestre ------------------------------------------------------

_ALIAS = {
    "calcolatrice": "calc", "blocco note": "notepad", "notepad": "notepad",
    "esplora risorse": "explorer", "esplora file": "explorer", "file": "explorer",
    "prompt dei comandi": "cmd", "terminale": "wt", "powershell": "powershell",
    "gestione attività": "taskmgr", "task manager": "taskmgr", "paint": "mspaint",
    "impostazioni": "ms-settings:", "pannello di controllo": "control",
    "strumento di cattura": "snippingtool",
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


@tool("Apre un programma, una cartella o un file sul PC. Usa il nome comune (es. 'Word', 'Chrome', 'calcolatrice', 'Download').",
      nome="nome del programma, della cartella o percorso del file")
def apri_programma(nome: str) -> str:
    key = nome.strip().lower()
    folders = {"download": "Downloads", "documenti": "Documents", "desktop": "Desktop",
               "immagini": "Pictures", "musica": "Music", "video": "Videos"}
    before = {h for h, _ in _windows()}

    def opened(what: str) -> str:
        title = _to_front_when_open(before)
        return f"{what} aperto" + (f", in primo piano «{title}»" if title else " (non vedo ancora la sua finestra)")

    if key in folders:
        os.startfile(Path.home() / folders[key])
        return opened(f"Cartella {nome}")
    if Path(nome).expanduser().exists():
        os.startfile(Path(nome).expanduser())
        return opened(nome)
    if len(key) >= 3:
        for _, title in _windows():
            if key in title.lower():
                return "Era già aperto. " + mostra_finestra(title)
    if key in _ALIAS:
        if _ALIAS[key].endswith(":"):
            os.startfile(_ALIAS[key])
        else:  # in una finestra sua: le shell non devono finire nella console di Grillo
            subprocess.Popen([_ALIAS[key]], creationflags=subprocess.CREATE_NEW_CONSOLE)
        return opened(nome)
    lnk = _find_shortcut(key)
    if lnk:
        os.startfile(lnk)
        return opened(lnk.stem)
    return f"Non ho trovato un programma chiamato '{nome}'"


# Nome comune -> nomi degli eseguibili (senza .exe).
_PROCESSES = {"word": ["winword"], "excel": ["excel"], "powerpoint": ["powerpnt"], "edge": ["msedge"],
              "outlook": ["olk", "outlook"], "teams": ["ms-teams", "teams"], "chrome": ["chrome"],
              "firefox": ["firefox"], "blocco note": ["notepad"], "calcolatrice": ["calculatorapp"],
              "esplora risorse": ["explorer"], "esplora file": ["explorer"], "paint": ["mspaint"]}


def _matching(nome: str) -> list:
    """Processi con quel nome esatto (non quelli che lo contengono), escluso Grillo."""
    key = nome.strip().lower().removesuffix(".exe")
    if len(key) < 3:
        return []
    names = set(_PROCESSES.get(key, [key]))
    me = {os.getpid(), os.getppid()}
    return [p for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower().removesuffix(".exe") in names and p.pid not in me]


@tool("Chiude un programma in esecuzione come se l'utente chiudesse le sue finestre: se ci sono modifiche "
      "da salvare, il programma lo chiede.", rischioso=True,
      nome="nome del programma o del suo eseguibile (es. 'Word', 'chrome', 'excel')")
def chiudi_programma(nome: str) -> str:
    import win32con
    import win32gui
    import win32process

    procs = _matching(nome)
    if not procs:
        return f"Nessun processo '{nome}' in esecuzione (serve il nome esatto, es. 'word' o 'winword')"
    pids = {p.pid for p in procs}
    closing = []
    for hwnd, title in _windows():
        if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)  # chiusura ordinata, non uccide il processo
            closing.append(title)
    if not closing:
        return f"{nome} non ha finestre aperte da chiudere"
    time.sleep(2)
    still = [t for _, t in _windows() if t in closing]
    if still:
        return (f"Ho chiesto di chiudere {len(closing)} finestre; ancora aperte: {'; '.join(still[:5])} "
                "(forse chiedono di salvare)")
    return f"Chiuse {len(closing)} finestre di {nome}"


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


@tool("Elenca le finestre aperte sul PC.")
def elenco_finestre() -> str:
    return "\n".join(t for _, t in _windows()) or "Nessuna finestra aperta"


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


@tool("Porta in primo piano una finestra aperta.", titolo="parte del titolo della finestra")
def mostra_finestra(titolo: str) -> str:
    for hwnd, title in _windows():
        if titolo.lower() in title.lower():
            if not bring_to_front(hwnd):
                return f"Errore: Windows non mi lascia portare in primo piano «{title}»"
            return f"In primo piano: {title}"
    return f"Nessuna finestra con '{titolo}' nel titolo"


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
    inp = _Input(type=1)  # INPUT_KEYBOARD
    inp.ki = _KeyInput(vk, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_Input))


_VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "invio": 0x0D, "enter": 0x0D, "tab": 0x09,
       "esc": 0x1B, "backspace": 0x08, "canc": 0x2E, "delete": 0x2E, "su": 0x26, "giu": 0x28, "giù": 0x28,
       "sinistra": 0x25, "destra": 0x27, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
       "home": 0x24, "end": 0x23, "pagsu": 0x21, "paggiu": 0x22, "spazio": 0x20, "space": 0x20,
       **{f"f{i}": 0x6F + i for i in range(1, 13)}}
_SEND_KEYS = {"invio", "enter"}
_SYNONYMS = {"enter": "invio", "delete": "canc", "space": "spazio", "giù": "giu", "control": "ctrl"}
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
            for combo in str(args.get("tasti", "")).split()]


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
    return focus.startswith("pulsante") and bool(screen._DANGER.search(focus) or "«chiudi»" in focus.lower())


def _clipboard() -> str:
    try:
        import pyperclip

        return pyperclip.paste() or ""
    except Exception:
        return ""


@tool("Preme tasti o scorciatoie nella finestra attiva. Combinazioni con +, sequenze separate da spazi "
      "(es. 'ctrl+e', 'ctrl+a canc', 'tab tab invio'). Tasti: ctrl shift alt win invio tab esc backspace canc "
      "su giu sinistra destra home end spazio f1-f12, lettere e cifre.",
      rischioso=_sends, tasti="tasti da premere")
def premi_tasti(tasti: str) -> str:
    for combo in str(tasti).split():
        keys = [_SYNONYMS.get(k.strip().lower(), k.strip().lower()) for k in combo.split("+") if k.strip()]
        codes = [_VK.get(k) or (ord(k.upper()) if len(k) == 1 and k.isalnum() else None) for k in keys]
        if None in codes:
            return f"Tasto sconosciuto in '{combo}'"
        if set(keys) == {"ctrl", "v"}:
            _note_typed(_clipboard())
        for c in codes:
            _send_key(c)
        for c in reversed(codes):
            _send_key(c, flags=2)  # KEYEVENTF_KEYUP
        time.sleep(0.12)
        if any(k in _SEND_KEYS for k in keys):
            _typed["text"] = ""
    return f"Premuto {tasti} in «{_active_title()}»"


@tool("Scrive un testo nella finestra attiva come se lo digitasse l'utente (non lo invia: per inviare usa "
      "premi_tasti con invio).", testo="testo da scrivere")
def scrivi_testo(testo: str) -> str:
    _note_typed(testo)
    for ch in testo:
        if ch == "\n":  # a capo con Maiusc+Invio, così non invia
            _send_key(0x10), _send_key(0x0D), _send_key(0x0D, flags=2), _send_key(0x10, flags=2)
            continue
        code = ord(ch)
        units = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in units:
            _send_key(scan=u, flags=4)       # KEYEVENTF_UNICODE
            _send_key(scan=u, flags=4 | 2)
    return f"Scritto in «{_active_title()}»"


# --- File ----------------------------------------------------------------------

@tool("Cerca file per nome nelle cartelle dell'utente (Desktop, Documenti, Download, ecc.).",
      testo="parte del nome del file", cartella="cartella da cui partire (facoltativa)")
def cerca_file(testo: str, cartella: str = "") -> str:
    roots = [Path(cartella).expanduser()] if cartella else [
        Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
    roots += [] if cartella else [Path.home() / "OneDrive"]
    needle, found, deadline = testo.lower(), [], time.monotonic() + 5
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "AppData")]
            for f in filenames:
                if needle in f.lower():
                    found.append(str(Path(dirpath) / f))
            if len(found) >= 15 or time.monotonic() > deadline:
                break
    return "\n".join(found[:15]) or f"Nessun file con '{testo}' nel nome"


# --- Sistema -------------------------------------------------------------------

@tool("Informazioni sul PC: CPU, memoria, disco, batteria, programmi che usano più risorse.")
def info_sistema() -> str:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(Path.home().anchor)
    lines = [f"CPU {psutil.cpu_percent(interval=0.5):.0f}%",
             f"RAM {vm.percent:.0f}% ({vm.used / 2**30:.1f} di {vm.total / 2**30:.0f} GB)",
             f"Disco {disk.percent:.0f}% ({disk.free / 2**30:.0f} GB liberi)"]
    bat = psutil.sensors_battery()
    if bat:
        lines.append(f"Batteria {bat.percent:.0f}%{' in carica' if bat.power_plugged else ''}")
    procs = sorted(psutil.process_iter(["name", "memory_info"]),
                   key=lambda p: p.info["memory_info"].rss if p.info["memory_info"] else 0, reverse=True)
    lines.append("Più memoria: " + ", ".join(f"{p.info['name']} {p.info['memory_info'].rss / 2**20:.0f} MB"
                                             for p in procs[:5]))
    return "\n".join(lines)


def _key(vk: int, times: int = 1) -> None:
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


@tool("Imposta o cambia il volume del PC.", livello="volume da 0 a 100, oppure -1 per silenziare/riattivare")
def volume(livello: int) -> str:
    if livello < 0:
        _key(0xAD)  # VK_VOLUME_MUTE
        return "Audio silenziato o riattivato"
    try:
        from pycaw.pycaw import AudioUtilities

        speakers = AudioUtilities.GetSpeakers()
        endpoint = getattr(speakers, "EndpointVolume", None)
        if endpoint is None:  # pycaw più vecchie
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            endpoint = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
        endpoint.SetMasterVolumeLevelScalar(max(0, min(100, livello)) / 100, None)
    except Exception:
        _key(0xAE, 50)  # azzera, poi sale a passi di 2
        _key(0xAF, max(0, min(100, livello)) // 2)
    return f"Volume al {livello}%"


@tool("Controlla la musica o i video in riproduzione.", comando="play_pausa, avanti, indietro")
def media(comando: str) -> str:
    vk = {"play_pausa": 0xB3, "avanti": 0xB0, "indietro": 0xB1}.get(comando)
    if not vk:
        return "Comando non valido: usa play_pausa, avanti o indietro"
    _key(vk)
    return "Fatto"


@tool("Blocca il PC (schermata di accesso).")
def blocca_pc() -> str:
    ctypes.windll.user32.LockWorkStation()
    return "PC bloccato"


@tool("Spegne, riavvia o sospende il PC.", rischioso=True, azione="spegni, riavvia o sospendi")
def spegni_pc(azione: str) -> str:
    cmd = {"spegni": "shutdown /s /t 10", "riavvia": "shutdown /r /t 10",
           "sospendi": "rundll32.exe powrprof.dll,SetSuspendState 0,1,0"}.get(azione)
    if not cmd:
        return "Azione non valida"
    subprocess.Popen(cmd, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return f"Ok, {azione} tra pochi secondi"


@tool("Esegue un comando PowerShell e restituisce l'output. Usalo solo se nessun altro strumento basta.",
      rischioso=True, comando="comando PowerShell")
def esegui_powershell(comando: str) -> str:
    # Senza finestra: con l'overlay Grillo gira senza console e se ne aprirebbe una per ogni comando.
    r = subprocess.run(["powershell", "-NoProfile", "-Command", comando], creationflags=subprocess.CREATE_NO_WINDOW,
                       capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    return out[-3000:] or f"Fatto (codice {r.returncode})"


# --- Appunti, web, tempo ---------------------------------------------------------

@tool("Legge il testo copiato negli appunti.")
def leggi_appunti() -> str:
    import pyperclip

    return pyperclip.paste()[:4000] or "Gli appunti sono vuoti"


@tool("Copia un testo negli appunti; se incolla è vero lo incolla anche nella finestra attiva.",
      testo="testo da copiare", incolla="true per incollarlo subito")
def scrivi_appunti(testo: str, incolla: bool = False) -> str:
    import pyperclip

    pyperclip.copy(testo)
    if incolla:
        _note_typed(testo)
        time.sleep(0.2)
        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)  # CTRL+V
        _key(0x56)
        ctypes.windll.user32.keybd_event(0x11, 0, 2, 0)
    return "Incollato" if incolla else "Copiato negli appunti"


@tool("Apre un sito o una ricerca web nel browser.", indirizzo="URL da aprire oppure testo da cercare")
def apri_web(indirizzo: str) -> str:
    url = indirizzo if indirizzo.startswith(("http://", "https://")) else (
        "https://" + indirizzo if "." in indirizzo and " " not in indirizzo
        else "https://www.google.com/search?q=" + quote_plus(indirizzo))
    webbrowser.open(url)
    return f"Aperto {url}"


@tool("Aspetta qualche secondo che un'app finisca di caricare o di rispondere (per esempio Copilot o una "
      "sessione remota che si apre); poi ricevi l'Effetto con quello che è cambiato.",
      secondi="quanti secondi aspettare, al massimo 30")
def aspetta(secondi: float) -> str:
    secondi = max(0.0, min(30.0, secondi))
    time.sleep(secondi)
    return f"Aspettato {secondi:g} secondi"


_timers: list[threading.Timer] = []
on_timer: Callable[[str], None] = lambda msg: None  # impostato da main


@tool("Imposta un timer o un promemoria: allo scadere Grillo lo dice ad alta voce.",
      minuti="tra quanti minuti", messaggio="cosa ricordare")
def timer(minuti: float, messaggio: str = "Il timer è scaduto") -> str:
    t = threading.Timer(minuti * 60, lambda: on_timer(messaggio))
    t.daemon = True
    t.start()
    _timers.append(t)
    at = (dt.datetime.now() + dt.timedelta(minutes=minuti)).strftime("%H:%M")
    return f"Timer impostato per le {at}"


# Strumenti per leggere e cliccare lo schermo (registrati importando il modulo).
from . import screen  # noqa: E402,F401
