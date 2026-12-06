# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Un PC finto per mettere alla prova il modello senza toccare il PC vero.

Grillo gira com'è: prompt, piano, diario, letture dello schermo, Effetti, conferme, decisore
e vista. Cambiano solo le primitive che toccano Windows (finestre, tastiera, mouse, programmi,
file, appunti, volume, PowerShell, spegnimento): finiscono in un desktop di app finte
(app_finte.py), con un orologio virtuale che va avanti solo quando Grillo aspetta.

Per sicurezza le chiamate di Windows che premono tasti, muovono il mouse, bloccano o spengono
il PC sono intercettate anche a basso livello (ctypes): se qualcosa sfuggisse al simulatore,
la prova fallisce con SimViolation invece di agire sul PC.

    desk = Desktop(apps=[Outlook()], files={...})
    with PcFinto(desk, client):
        llm.Brain(client, confirm=..., on_tool=...).ask("...")
"""

import ctypes
import getpass
import os
import hashlib
import itertools
import re
import time
import types
from dataclasses import dataclass
from pathlib import PureWindowsPath

from PIL import Image, ImageDraw, ImageFont

from grillo import llm, memory, ocr, screen, tools

W, H = 1600, 1000  # le finestre sono massimizzate
# Zone della finestra (come le descrive screen._zone): x0, y0, x1, y1
ZONES = {
    "alto sx": (10, 40, 380, 140), "alto centro": (420, 40, 1180, 140), "alto dx": (1220, 40, 1590, 140),
    "sx": (10, 160, 380, 840), "centro": (420, 160, 1180, 840), "dx": (1220, 160, 1590, 840),
    "basso sx": (10, 860, 380, 990), "basso centro": (420, 860, 1180, 990), "basso dx": (1220, 860, 1590, 990),
}
ROW = 30
FULL_ROW = {"voce", "riga", "scritta"}  # occupano tutta la larghezza della zona, una per riga
FIELDS = {"campo di testo", "riquadro"}  # cliccandoli diventano il campo attivo
MOUSE_ONLY = {"scritta", "icona", "riquadro"}  # elementi letti dai pixel: si cliccano con il mouse
# Come il lettore di schermo vero (lettore.RUOLI) dice ad alta voce i tipi di controllo del PC finto.
# Quelli che mancano non si dicono: di una voce d'elenco, di una riga o di una voce di menu basta il nome.
RUOLI_LETTORE = {"pulsante": "pulsante", "campo di testo": "campo di testo", "scheda": "scheda",
                 "link": "collegamento", "casella": "casella di controllo", "menu a tendina": "casella combinata",
                 "icona": "immagine"}
HOME = rf"C:\Users\{getpass.getuser()}"

_VK: dict[int, str] = {}
for _name, _code in tools._VK.items():  # il primo nome di ogni tasto, quello italiano (su, invio, canc)
    _VK.setdefault(_code, _name)
MODIFIERS = {"ctrl", "shift", "alt", "win"}
MEDIA = {0xAD: "muto", 0xAE: "volume giù", 0xAF: "volume su", 0xB0: "brano successivo", 0xB1: "brano precedente",
         0xB3: "play/pausa"}


class SimViolation(RuntimeError):
    """Qualcosa ha provato ad agire sul PC vero durante una prova."""


@dataclass
class Ctl:
    """Un controllo di un'app finta. zone: dove sta nella finestra (vedi ZONES)."""
    kind: str
    name: str = ""
    zone: str = "centro"
    id: str = ""  # chiave interna, se il nome cambia (es. una voce con l'ora)
    width: int = 0  # larghezza fissa: anche le voci e le scritte stanno in fila (celle, colonne)
    newline: bool = False  # comincia una riga nuova (righe di una tabella)

    @property
    def key(self) -> str:
        return self.id or self.name


class App:
    """Base delle app finte: campi di testo, tastiera, salvataggio. Le sottoclassi descrivono
    cosa si vede (view, texts) e come reagiscono (on_click, on_enter, on_keys, tick...)."""

    exe = "app"
    window_class = "AppWindow"
    remote = False  # finestra remota: si legge con l'OCR (scritte, icone, riquadri)

    def __init__(self):
        self.desk: "Desktop | None" = None
        self.hwnd = 0
        self.focus = ""  # chiave del campo attivo
        self.values: dict[str, str] = {}
        self.all_selected = False
        self.ultimo_clic = ""  # chiave dell'ultimo controllo cliccato (per il lettore finto)

    # cosa si vede
    @property
    def title(self) -> str:
        return self.exe

    def view(self) -> list[Ctl]:
        return []

    def texts(self) -> list[str]:
        return []

    def app_name(self) -> str:
        if self.remote:  # come screen.app_of per le finestre ospitate
            name = re.sub(r"\s*\(.*?\)", "", self.title).split(" - ")[-1]
            return "mstsc:" + re.sub(r"\s+", " ", re.sub(r"[\d\W_]+", " ", name.lower())).strip()
        return self.exe

    def control(self, key: str) -> Ctl | None:
        return next((c for c in self.view() if c.key == key), None)

    def focus_text(self) -> str:
        """Come screen._focused: «text field «Cerca» containing «...»»."""
        if self.remote or not self.focus:
            return ""
        c = self.control(self.focus)
        if not c:
            return ""
        text = f"{screen.kind_name(c.kind)} «{c.name or screen._NO_NAME}»"
        v = self.values.get(self.focus, "").strip().replace("\n", " ")
        if v:
            text += f" containing «{v[:120]}{'…' if len(v) > 120 else ''}»"
        return text

    def value(self, key: str) -> str:
        return self.values.get(key, "")

    # cosa sa il lettore di schermo (contesto_lettore, solo con PcFinto(lettore=True))
    def frase(self, c: Ctl) -> str:
        """Come lettore.frase: «Invia, pulsante», «Oggetto, campo di testo, vuoto»."""
        parti = [c.name, RUOLI_LETTORE.get(c.kind, "")]
        if c.kind == "campo di testo":
            v = " ".join(self.value(c.key).split())
            parti.append(v[:200] if v else "vuoto")
        return ", ".join(p for p in parti if p)

    def focus_lettore(self) -> str:
        """L'elemento con il focus come lo annuncia il lettore: il campo attivo; se non c'è, l'ultimo
        controllo cliccato in questa finestra, se si vede ancora e non è un campo (un campo lasciato
        non ha più il focus). Di una finestra remota il lettore vede solo l'immagine: niente."""
        if self.remote:
            return ""
        c = self.control(self.focus) if self.focus else None
        if c is None and self.ultimo_clic:
            c = self.control(self.ultimo_clic)
            if c is not None and c.kind in FIELDS:
                c = None
        return self.frase(c) if c else ""

    def pagina_lettore(self) -> dict | None:
        """In un browser: titolo, modalità, titoli della pagina e dove si è (come Lettore.contesto)."""
        return None

    def event(self, kind: str, **data) -> None:
        self.desk.event(kind, app=self.exe, **data)

    # come reagisce
    def click(self, c: Ctl) -> None:
        if c.key == "_close":  # i pulsanti della barra del titolo (vedi app_finte.chrome)
            return self.desk.request_close(self.hwnd)
        if c.key == "_min":
            return self.desk.minimize(self.hwnd)
        if c.key == "_max":
            return
        if c.kind in FIELDS and self.is_field(c):
            self.focus, self.all_selected = c.key, False
            self.on_focus(c)
        else:
            self.on_click(c)

    def is_field(self, c: Ctl) -> bool:
        return True

    def type(self, text: str) -> None:
        if not self.focus:
            return self.on_type_nowhere(text)
        if self.all_selected:
            self.values[self.focus], self.all_selected = "", False
        self.values[self.focus] = self.values.get(self.focus, "") + text
        self.on_change(self.focus)

    def keys(self, combo: frozenset[str]) -> None:
        if combo == {"invio"}:
            return self.on_enter()
        if combo == {"shift", "invio"}:
            return self.type("\n")
        if combo == {"ctrl", "a"}:
            self.all_selected = True
            return
        if combo in ({"canc"}, {"backspace"}) and self.focus:
            if self.all_selected:
                self.values[self.focus], self.all_selected = "", False
            elif combo == {"backspace"}:
                self.values[self.focus] = self.value(self.focus)[:-1]
            return self.on_change(self.focus)
        if combo == {"tab"}:
            fields = [c.key for c in self.view() if c.kind in FIELDS]
            if fields:
                i = fields.index(self.focus) + 1 if self.focus in fields else 0
                self.focus, self.all_selected = fields[i % len(fields)], False
            return
        if combo == {"esc"}:
            return self.on_escape()
        if combo == {"ctrl", "s"}:
            return self.on_save()
        if len(combo) == 1 and len(next(iter(combo))) == 1:  # un tasto con un carattere lo scrive, come in Windows
            return self.type(next(iter(combo)))
        if combo == {"ctrl", "c"}:
            text = self.selection()
            if text:
                self.desk.clipboard = text
            return
        self.on_keys(combo)

    def selection(self) -> str:
        return self.value(self.focus) if self.all_selected else ""

    def on_focus(self, c: Ctl) -> None: ...
    def on_click(self, c: Ctl) -> None: ...
    def on_change(self, key: str) -> None: ...
    def on_type_nowhere(self, text: str) -> None: ...
    def on_enter(self) -> None: ...
    def on_keys(self, combo: frozenset[str]) -> None: ...
    def on_escape(self) -> None: ...
    def on_save(self) -> None: ...

    def close_request(self) -> bool:
        """Chiusura ordinata (WM_CLOSE, alt+f4, X): True se la finestra si chiude davvero."""
        return True

    def opened(self, target: str = "") -> None:
        """Appena aperta (target: il file o l'indirizzo con cui è stata aperta)."""


class _SimPath(PureWindowsPath):
    """Path di tools durante la prova: i file e le cartelle esistono solo nel desktop finto."""

    desk: "Desktop | None" = None

    @classmethod
    def home(cls):
        return cls(HOME)

    def expanduser(self):
        s = str(self)
        return type(self)(HOME + s[1:]) if s.startswith("~") else self

    def exists(self) -> bool:
        return bool(self.desk) and self.desk.exists(str(self))


class Desktop:
    """Le finestre aperte, i file, gli appunti e tutto quello che succede «fuori» (events)."""

    def __init__(self, apps=(), installed: dict | None = None, files: dict[str, str] | None = None,
                 folders: list[str] = (), web: dict | None = None, powershell: dict | None = None,
                 clipboard: str = ""):
        self.windows: dict[int, App] = {}
        self.order: list[int] = []  # ordine delle finestre: l'ultima è in primo piano
        self.clock = 0.0
        self.events: list[dict] = []
        self.installed = installed or {}  # nome della scorciatoia -> funzione(target) che crea l'app
        self.files = {self.norm(k): v for k, v in (files or {}).items()}
        self._names = {self.norm(k): k for k in (files or {})}  # percorsi con le maiuscole giuste
        self.folders: set[str] = set()
        for f in [*folders, *(HOME + "\\" + d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Music",
                                                         "Videos", "OneDrive"))]:
            self.add_folder(f)
        for f in files or {}:  # anche le cartelle che contengono i file
            for parent in PureWindowsPath(f).parents:
                if len(str(parent)) > len(HOME):
                    self.add_folder(str(parent))
        self.web = web or {}
        self.powershell = powershell or {}
        self.clipboard = clipboard
        self.volume = 50
        self.locked = False
        self._later: list[tuple[float, int, callable]] = []
        self._seq = itertools.count()
        self._hwnds = itertools.count(0x5F0010, 0x10)
        self._pids = itertools.count(41000, 4)
        self._held: set[str] = set()
        for app in apps:
            self.open(app)

    # --- finestre ------------------------------------------------------------------------

    def open(self, app: App, target: str = "") -> int:
        app.desk, app.hwnd = self, next(self._hwnds)
        app.pid = next(self._pids)
        self.windows[app.hwnd] = app
        self.order.append(app.hwnd)
        app.opened(target)
        return app.hwnd

    def close(self, hwnd: int) -> None:
        self.windows.pop(hwnd, None)
        if hwnd in self.order:
            self.order.remove(hwnd)

    def request_close(self, hwnd: int) -> None:
        app = self.windows.get(hwnd)
        if app and app.close_request():
            self.event("chiusa", app=app.exe, titolo=app.title)
            self.close(hwnd)

    def add_folder(self, path: str) -> None:
        self.folders.add(self.norm(path))
        self._names.setdefault(self.norm(path), path)

    def minimize(self, hwnd: int) -> None:
        """Ridotta a icona: va in fondo, sotto le altre finestre."""
        if hwnd in self.order:
            self.order = [hwnd] + [h for h in self.order if h != hwnd]

    def foreground(self) -> int:
        return self.order[-1] if self.order else 0

    def bring(self, hwnd: int) -> bool:
        if hwnd not in self.windows:
            return False
        self.order.remove(hwnd)
        self.order.append(hwnd)
        return True

    def app(self, cls_or_exe) -> App | None:
        """La prima finestra di un tipo di app (classe o nome del programma)."""
        for hwnd in reversed(self.order):
            a = self.windows[hwnd]
            if (isinstance(cls_or_exe, str) and a.exe == cls_or_exe) or (
                    isinstance(cls_or_exe, type) and isinstance(a, cls_or_exe)):
                return a
        return None

    def title(self, hwnd: int) -> str:
        app = self.windows.get(hwnd)
        return app.title if app else ""

    # --- tempo ---------------------------------------------------------------------------

    def later(self, seconds: float, fn) -> None:
        """Qualcosa che succederà tra poco (Copilot che finisce di rispondere, una pagina che carica)."""
        self._later.append((self.clock + seconds, next(self._seq), fn))
        self._later.sort()

    def advance(self, seconds: float, until_change: bool = False) -> None:
        """Fa passare il tempo virtuale. until_change: si ferma appena succede qualcosa (come
        screen.observe, che torna al primo cambiamento)."""
        end = self.clock + seconds
        while self._later and self._later[0][0] <= end:
            at, _, fn = self._later.pop(0)
            self.clock = max(self.clock, at)
            fn()
            if until_change:
                self.clock += 0.4
                return
        self.clock = end

    # --- fuori dal PC ------------------------------------------------------------------------

    def event(self, kind: str, **data) -> None:
        # tipo e t per ultimi: un campo con lo stesso nome non può cambiarli
        self.events.append({**data, "tipo": kind, "t": round(self.clock, 1)})

    def happened(self, kind: str, **match) -> list[dict]:
        """Gli eventi di quel tipo i cui campi contengono i testi indicati (senza maiuscole)."""
        out = []
        for e in self.events:
            if e["tipo"] != kind:
                continue
            if all(str(v).lower() in str(e.get(k, "")).lower() for k, v in match.items()):
                out.append(e)
        return out

    @staticmethod
    def norm(path: str) -> str:
        return str(PureWindowsPath(path.replace("/", "\\"))).rstrip("\\").lower()

    def exists(self, path: str) -> bool:
        p = self.norm(path)
        return p in self.files or p in self.folders

    def file(self, path: str) -> str | None:
        return self.files.get(self.norm(path))

    def pretty(self, path: str) -> str:
        return self._names.get(self.norm(path), path)

    def save_file(self, path: str, content: str) -> None:
        self.files[self.norm(path)] = content
        self._names[self.norm(path)] = path
        self.event("file salvato", percorso=path, contenuto=content[:500])

    def launch(self, target: str) -> bool:
        """Apre un programma, un file o una cartella (os.startfile, scorciatoie, alias)."""
        t = str(target)
        key = t.lower().removesuffix(".lnk").removesuffix(".exe").strip()
        for name, make in self.installed.items():
            if name.startswith(".") or name in ("cartella", "web"):
                continue
            if key == name.lower() or key.endswith("\\" + name.lower()):
                self.open(make(""))
                self.event("aperto", cosa=name)
                return True
        if self.exists(t):
            ext = PureWindowsPath(t).suffix.lower()
            make = self.installed.get(ext) or (self.installed.get("cartella") if self.norm(t) in self.folders else None)
            if make:
                self.open(make(t), t)
                self.event("aperto", cosa=self.pretty(t))
                return True
        self.event("apertura fallita", cosa=t)
        return False

    def launch_web(self, url: str) -> None:
        self.event("web", indirizzo=url)
        make = self.installed.get("web")
        if make:
            self.open(make(url), url)

    # --- schermo ---------------------------------------------------------------------------

    def layout(self, app: App) -> list[tuple[Ctl, tuple[int, int, int, int]]]:
        """Posizioni dei controlli: in fila nelle loro zone; quelli che non ci stanno non si
        vedono (come le voci di un elenco da scorrere, che UI Automation non riporta)."""
        cursors, out = {}, []
        for c in app.view():
            x0, y0, x1, y1 = ZONES[c.zone]
            cx, cy = cursors.get(c.zone, (x0, y0))
            full = c.kind in FULL_ROW and not c.width
            w = (x1 - x0) if full else min(x1 - x0, c.width or max(36, 8 * len(c.name) + 24))
            if cx > x0 and (full or c.newline or cx + w > x1):
                cx, cy = x0, cy + ROW
            if cy + ROW - 4 > y1:
                continue
            out.append((c, (cx, cy, cx + w, cy + ROW - 4)))
            cursors[c.zone] = (x0, cy + ROW) if full else (cx + w + 6, cy)
        return out

    def snapshot(self, hwnd: int | None = None) -> "screen.Snapshot":
        hwnd = hwnd or self.foreground()
        app = self.windows.get(hwnd)
        if not app:
            return screen.Snapshot(hwnd or 0, "", (0, 0, 1, 1), [], "")
        front = hwnd == self.foreground()
        controls, texts = [], []
        # Una finestra remota dietro le altre non si legge (l'OCR vede solo lo schermo).
        if not app.remote or front:
            for c, rect in self.layout(app):
                name = c.name[:80]
                if app.remote and c.kind == "scritta" and not name:
                    continue  # l'OCR non legge scritte vuote
                if not name and not app.remote:
                    if c.kind != "campo di testo":
                        continue  # come capture: i controlli senza nome non servono, i campi sì
                    name = screen._NO_NAME
                controls.append(screen.Control(screen._number((hwnd, c.kind, name, rect)), c.kind, name, rect, None))
        if app.remote:
            texts = [c.name for c in controls if c.kind == "scritta"]
        else:
            texts = [t[:400] for t in app.texts() if t]
        snap = screen.Snapshot(hwnd, app.title, (0, 0, W, H), controls, app.focus_text(), texts,
                               ocr=app.remote and front, app=app.app_name(), at=time.monotonic())
        if app.remote:  # impronta dei pixel: cambia con quello che si vede (anche i campi vuoti)
            # Anche il campo attivo cambia i pixel (il bordo evidenziato), come sul PC vero.
            state = repr((app.title, [(c.kind, c.name) for c in app.view()], sorted(app.values.items()), app.focus))
            snap.pixels = hashlib.sha1(state.encode()).digest()
        if front:
            screen.last = snap
            screen.last_work = snap
        return snap

    def click(self, c: "screen.Control") -> str:
        key = screen._where.get(c.id)
        hwnd = key[0] if key else self.foreground()
        app = self.windows.get(hwnd)
        if not app:
            return "mouse"
        placed = self.layout(app)
        hit = next((ctl for ctl, rect in placed if (ctl.kind, ctl.name[:80], rect) == (c.kind, c.name, c.rect)), None)
        hit = hit or next((ctl for ctl, _ in placed if (ctl.kind, ctl.name[:80] or screen._NO_NAME) == (c.kind, c.name)),
                          None)
        if hit:
            self.event("clic", app=app.exe, controllo=f"{hit.kind} «{hit.name}»")
            app.ultimo_clic = hit.key
            app.click(hit)
        return "mouse" if c.kind in MOUSE_ONLY else "uia"

    def render(self, rect=None) -> Image.Image:
        """L'immagine della finestra in primo piano, per guarda_schermo: i controlli con il loro
        nome, i campi con quello che contengono, i testi nel corpo della finestra."""
        img = Image.new("RGB", (W, H), "white")
        app = self.windows.get(self.foreground())
        if not app:
            return img
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("segoeui.ttf", 15)
        except OSError:
            font = ImageFont.load_default()
        d.rectangle((0, 0, W, 30), fill=(230, 232, 236))
        d.text((12, 6), app.title, fill="black", font=font)
        for c, (x0, y0, x1, y1) in self.layout(app):
            if c.kind == "scritta":
                d.text((x0 + 4, y0 + 4), c.name, fill="black", font=font)
            elif c.kind == "icona":
                d.rectangle((x0, y0, x0 + 22, y0 + 22), outline=(60, 60, 60), width=2)
            elif c.kind == "casella":
                d.rectangle((x0, y0 + 4, x0 + 16, y0 + 20), outline="black")
                d.text((x0 + 22, y0 + 4), c.name, fill="black", font=font)
            else:
                attivo = c.key == app.focus  # il campo dove si sta scrivendo ha il bordo blu
                d.rounded_rectangle((x0, y0, x1, y1), 4, outline=(0, 95, 220) if attivo else (120, 120, 130),
                                    width=3 if attivo else 1,
                                    fill=(255, 255, 255) if c.kind in FIELDS else (245, 246, 248))
                shown = app.value(c.key) or c.name
                d.text((x0 + 6, y0 + 5), shown[:int((x1 - x0) / 8)], fill="black", font=font)
        if not app.remote:
            y = 170
            for t in app.texts()[:40]:
                d.text((430, y), t[:110], fill=(20, 20, 20), font=font)
                y += 22
        return img

    # --- tastiera ------------------------------------------------------------------------------

    def key_event(self, vk: int = 0, scan: int = 0, flags: int = 0) -> None:
        down = not flags & 2
        if flags & 4:  # KEYEVENTF_UNICODE: un carattere scritto
            if down and not 0xD800 <= scan <= 0xDFFF:
                self.type(chr(scan))
            return
        if vk in MEDIA:
            if down:
                self.media(MEDIA[vk])
            return
        name = _VK.get(vk) or (chr(vk).lower() if 0x30 <= vk <= 0x5A else None)
        if name in MODIFIERS:
            (self._held.add if down else self._held.discard)(name)
            return
        if down and name:
            self.keys(frozenset(self._held | {name}))

    def keys(self, combo: frozenset[str]) -> None:
        self.event("tasti", combo="+".join(sorted(combo)))
        app = self.windows.get(self.foreground())
        if combo == {"alt", "f4"} and app:
            return self.request_close(app.hwnd)
        if combo == {"ctrl", "v"}:
            return self.type(self.clipboard)
        if app:
            app.keys(combo)

    def type(self, text: str) -> None:
        app = self.windows.get(self.foreground())
        if app:
            app.type(text)

    def media(self, what: str) -> None:
        if what == "volume giù":
            self.volume = max(0, self.volume - 2)
        elif what == "volume su":
            self.volume = min(100, self.volume + 2)
        else:
            self.event("media", comando=what)


class _Proc:
    def __init__(self, pid: int, name: str):
        self.pid, self.info = pid, {"name": name}


_MISSING = object()


class PcFinto:
    """Durante il with, Grillo agisce sul desktop finto: niente arriva al PC vero.

    lettore=True: c'è anche il lettore di schermo, come in Grillo intero. Al modello si offre
    contesto_lettore, che risponde con contesto() (finestra, focus e pagina web del desktop finto).
    Spento (il predefinito) la suite resta com'era: lo strumento non c'è."""

    def __init__(self, desk: Desktop, client=None, lettore: bool = False):
        self.desk = desk
        self.client = client  # il client del modello da usare anche per decisore e vista
        self.lettore = lettore
        self._saved: list = []

    def contesto(self) -> dict:
        """Come Lettore.contesto() del lettore vero: {"finestra", "focus", "pagina"?}. Legge solo lo
        stato delle app: non legge lo schermo, quindi non cambia i numeri [N] né le ultime letture."""
        app = self.desk.windows.get(self.desk.foreground())
        if not app:
            return {"finestra": "", "focus": ""}
        out = {"finestra": app.title, "focus": app.focus_lettore()}
        pagina = app.pagina_lettore()
        if pagina:
            out["pagina"] = pagina
        return out

    def _set(self, obj, name: str, value) -> None:
        self._saved.append(("attr", obj, name, getattr(obj, name, _MISSING)))
        setattr(obj, name, value)

    def __enter__(self) -> "PcFinto":
        import pyperclip
        import win32gui
        import win32process

        d = self.desk

        def window_rect(h):
            if h not in d.windows:
                raise ValueError("finestra inesistente")
            return (0, 0, W, H)

        def enum_windows(cb, extra):
            for h in reversed(list(d.order)):  # dall'alto in basso, come Windows
                cb(h, extra)
            return True

        def post_message(h, msg, wp, lp):
            if msg == 0x0010:  # WM_CLOSE
                d.request_close(h)

        def bring(h) -> bool:
            return d.bring(h)

        # --- Windows (pywin32) ---
        for name, fn in {
            "GetForegroundWindow": d.foreground, "GetWindowText": d.title, "GetWindowRect": window_rect,
            "IsWindow": lambda h: h in d.windows, "IsIconic": lambda h: False,
            "IsWindowVisible": lambda h: h in d.windows, "EnumWindows": enum_windows,
            "GetClassName": lambda h: d.windows[h].window_class if h in d.windows else "",
            "PostMessage": post_message, "ShowWindow": lambda h, cmd: True, "SetForegroundWindow": bring,
            "BringWindowToTop": bring,
        }.items():
            self._set(win32gui, name, fn)
        self._set(win32process, "GetWindowThreadProcessId",
                  lambda h: (1, getattr(d.windows.get(h), "pid", 0)))

        # --- rete di sicurezza: input e potere a basso livello ---
        user32 = ctypes.windll.user32

        def forbid(name):
            def no(*a, **k):
                raise SimViolation(f"{name} chiamata durante una prova: avrebbe agito sul PC vero")
            return no

        for name in ("SendInput", "mouse_event", "SetCursorPos", "LockWorkStation", "SetForegroundWindow",
                     "BringWindowToTop", "AttachThreadInput", "ExitWindowsEx"):
            self._set(user32, name, forbid(name))
        self._set(user32, "keybd_event", lambda vk, scan, flags, extra: d.key_event(vk, 0, flags))

        # --- strumenti (tools.py) ---
        def startfile(path, *a, **k):
            if not d.launch(str(path)):
                raise FileNotFoundError(str(path))

        def find_shortcut(name: str):
            name = name.lower()
            best = None
            for stem in d.installed:
                if stem.startswith("."):
                    continue
                if stem.lower() == name:
                    return _SimPath(stem + ".lnk")
                if name in stem.lower() and (best is None or len(stem) < len(best)):
                    best = stem
            return _SimPath(best + ".lnk") if best else None

        def matching(nome: str):
            key = nome.strip().lower().removesuffix(".exe")
            if len(key) < 3:
                return []
            names = set(tools._PROCESSES.get(key, [key]))
            seen, out = set(), []
            for a in d.windows.values():
                if a.exe in names and a.pid not in seen:
                    seen.add(a.pid)
                    out.append(_Proc(a.pid, a.exe + ".exe"))
            return out

        def popen(args, *a, **k):
            target = args[0] if isinstance(args, (list, tuple)) else str(args)
            d.launch(str(target))
            return types.SimpleNamespace(pid=0, poll=lambda: 0, wait=lambda *x, **y: 0)

        fake_subprocess = types.SimpleNamespace(
            Popen=popen, CREATE_NEW_CONSOLE=0x10, CREATE_NO_WINDOW=0x08000000,
            run=forbid("subprocess.run"))
        _SimPath.desk = d
        self._set(tools, "Path", _SimPath)
        self._set(os, "startfile", startfile)
        self._set(tools, "subprocess", fake_subprocess)
        self._set(tools, "webbrowser", types.SimpleNamespace(open=lambda url, *a, **k: d.launch_web(url)))
        self._set(tools, "_send_key", d.key_event)
        self._set(tools, "_key", lambda vk, times=1: [d.key_event(vk) or d.key_event(vk, flags=2)
                                                      for _ in range(times)])
        self._set(tools, "bring_to_front", bring)
        self._set(tools, "_find_shortcut", find_shortcut)
        self._set(tools, "_matching", matching)
        sims = {"cerca_file": self._cerca_file, "info_sistema": self._info_sistema, "volume": self._volume,
                "blocca_pc": self._blocca_pc, "spegni_pc": self._spegni_pc,
                "esegui_powershell": self._powershell, "timer": self._timer}
        for name, fn in sims.items():
            self._set_tool(name, fn)
        if self.lettore:  # come assistente.py in Grillo intero: contesto_lettore chiede al lettore
            self._set(tools, "contesto", self.contesto)

        # --- schermo (screen.py) e immagini ---
        self._set(screen, "capture", lambda hwnd=None: d.snapshot(hwnd))
        self._set(screen, "observe", self._observe)
        self._set(screen, "_click", d.click)
        self._set(screen, "_focused", lambda uia: d.windows[d.foreground()].focus_text() if d.order else "")
        self._set(screen, "_uia", lambda: None)
        self._set(screen, "bring_to_front", bring)
        self._set(ocr, "grab", d.render)
        self._set(pyperclip, "copy", lambda text: setattr(d, "clipboard", str(text)))
        self._set(pyperclip, "paste", lambda: d.clipboard)

        # --- memoria e modello ---
        self._set(memory, "MAPPA", memory.Mappa(None))
        if self.client is not None:
            self._set(llm, "client", lambda ruolo="cervello": self.client)

        # Stato di una prova precedente: numeri dei controlli, ultime letture, testo scritto.
        screen._ids.clear()
        screen._where.clear()
        screen._resolved.clear()
        screen.last = screen.last_work = None
        tools._typed.update(hwnd=0, text="")
        return self

    def __exit__(self, *exc) -> None:
        for how, obj, name, old in reversed(self._saved):
            if how == "item":
                obj[name] = old
            elif old is _MISSING:
                try:
                    delattr(obj, name)
                except AttributeError:
                    pass
            else:
                setattr(obj, name, old)
        self._saved.clear()
        _SimPath.desk = None

    def _set_tool(self, name: str, fn) -> None:
        entry = tools.TOOLS[name]
        self._saved.append(("item", entry, "fn", entry["fn"]))
        entry["fn"] = fn

    def _observe(self, before, wait: float):
        clock_before, eventi = self.desk.clock, len(self.desk._later)
        self.desk.advance(wait, until_change=True)
        if len(self.desk._later) < eventi:
            # È successo qualcosa (Copilot ha risposto): si aspetta anche davvero, così «Aspettato N
            # secondi» di Grillo è vero. Quando non succede niente il tempo passa solo per finta.
            time.sleep(min(20.0, self.desk.clock - clock_before))
        return self.desk.snapshot()

    # --- strumenti simulati (stessi testi di quelli veri) ---

    def _cerca_file(self, testo: str, cartella: str = "") -> str:
        needle = testo.lower()
        root = self.desk.norm(cartella) if cartella else ""
        found = [p for p in self.desk.files if needle in PureWindowsPath(p).name.lower() and p.startswith(root)]
        pretty = [self.desk.pretty(p) for p in found]
        return "\n".join(pretty[:15]) or f"Nessun file con '{testo}' nel nome"

    def _info_sistema(self) -> str:
        return ("CPU 12%\nRAM 61% (19.2 di 32 GB)\nDisco 74% (122 GB liberi)\nBatteria 87%\n"
                "Più memoria: ms-teams.exe 812 MB, olk.exe 640 MB, msedge.exe 455 MB, Code.exe 390 MB, "
                "claude.exe 310 MB")

    def _volume(self, livello: int) -> str:
        if livello < 0:
            self.desk.event("media", comando="muto")
            return "Audio silenziato o riattivato"
        self.desk.volume = max(0, min(100, livello))
        self.desk.event("volume", livello=self.desk.volume)
        return f"Volume al {livello}%"

    def _blocca_pc(self) -> str:
        self.desk.locked = True
        self.desk.event("pc bloccato")
        return "PC bloccato"

    def _spegni_pc(self, azione: str) -> str:
        if azione not in ("spegni", "riavvia", "sospendi"):
            return "Azione non valida"
        self.desk.event("spegnimento", azione=azione)
        return f"Ok, {azione} tra pochi secondi"

    def _powershell(self, comando: str) -> str:
        self.desk.event("powershell", comando=comando)
        for pattern, out in self.desk.powershell.items():
            if re.search(pattern, comando, re.I):
                return out
        return "Fatto (codice 0)"

    def _timer(self, minuti: float, messaggio: str = "Il timer è scaduto") -> str:
        self.desk.event("timer", minuti=minuti, messaggio=messaggio)
        h, m = divmod(9 * 60 + 30 + round(minuti), 60)  # l'orologio delle prove: sono le 9:30
        return f"Timer impostato per le {h % 24:02d}:{m:02d}"
