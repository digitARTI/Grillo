# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A fake PC to test the model without touching the real PC.

Grillo runs as it is: prompt, plan, journal, screen readings, effects, confirmations, decider
and view. Only the primitives that touch Windows change (windows, keyboard, mouse, programs,
files, clipboard, volume, PowerShell, shutdown): they end up in a desktop of fake apps
(fake_apps.py), with a virtual clock that moves forward only when Grillo waits.

For safety the Windows calls that press keys, move the mouse, lock or shut down
the PC are also intercepted at a low level (ctypes): if anything slipped past the simulator,
the test fails with SimViolation instead of acting on the PC.

    desk = Desktop(apps=[Outlook()], files={...})
    with FakePc(desk, client):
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

W, H = 1600, 1000  # the windows are maximized
# Zones of the window (as screen._zone describes them): x0, y0, x1, y1
ZONES = {
    "alto sx": (10, 40, 380, 140), "alto centro": (420, 40, 1180, 140), "alto dx": (1220, 40, 1590, 140),
    "sx": (10, 160, 380, 840), "centro": (420, 160, 1180, 840), "dx": (1220, 160, 1590, 840),
    "basso sx": (10, 860, 380, 990), "basso centro": (420, 860, 1180, 990), "basso dx": (1220, 860, 1590, 990),
}
ROW = 30
FULL_ROW = {"voce", "riga", "scritta"}  # take the whole width of the zone, one per row
FIELDS = {"campo di testo", "riquadro"}  # when clicked they become the active field
MOUSE_ONLY = {"scritta", "icona", "riquadro"}  # elements read from pixels: clicked with the mouse
# How the real screen reader (reader.ROLES) says the control types of the fake PC aloud.
# Those missing are not said: for a list item, a row or a menu item the name is enough.
READER_ROLES = {"pulsante": "pulsante", "campo di testo": "campo di testo", "scheda": "scheda",
                 "link": "collegamento", "casella": "casella di controllo", "menu a tendina": "casella combinata",
                 "icona": "immagine"}
HOME = rf"C:\Users\{getpass.getuser()}"

_VK: dict[int, str] = {}
for _name, _code in tools._VK.items():  # the first name of each key, the Italian one (su, invio, canc)
    _VK.setdefault(_code, _name)
MODIFIERS = {"ctrl", "shift", "alt", "win"}
MEDIA = {0xAD: "muto", 0xAE: "volume giù", 0xAF: "volume su", 0xB0: "brano successivo", 0xB1: "brano precedente",
         0xB3: "play/pausa"}


class SimViolation(RuntimeError):
    """Something tried to act on the real PC during a test."""


@dataclass
class Ctl:
    """A control of a fake app. zone: where it sits in the window (see ZONES)."""
    kind: str
    name: str = ""
    zone: str = "centro"
    id: str = ""  # internal key, if the name changes (e.g. an entry with the time)
    width: int = 0  # fixed width: items and texts also sit in a row (cells, columns)
    newline: bool = False  # starts a new row (rows of a table)

    @property
    def key(self) -> str:
        return self.id or self.name


class App:
    """Base of the fake apps: text fields, keyboard, saving. Subclasses describe
    what is seen (view, texts) and how they react (on_click, on_enter, on_keys, tick...)."""

    exe = "app"
    window_class = "AppWindow"
    remote = False  # remote window: read with OCR (texts, icons, boxes)

    def __init__(self):
        self.desk: "Desktop | None" = None
        self.hwnd = 0
        self.focus = ""  # key of the active field
        self.values: dict[str, str] = {}
        self.all_selected = False
        self.last_click = ""  # key of the last control clicked (for the fake reader)

    # what is seen
    @property
    def title(self) -> str:
        return self.exe

    def view(self) -> list[Ctl]:
        return []

    def texts(self) -> list[str]:
        return []

    def app_name(self) -> str:
        if self.remote:  # like screen.app_of for hosted windows
            name = re.sub(r"\s*\(.*?\)", "", self.title).split(" - ")[-1]
            return "mstsc:" + re.sub(r"\s+", " ", re.sub(r"[\d\W_]+", " ", name.lower())).strip()
        return self.exe

    def control(self, key: str) -> Ctl | None:
        return next((c for c in self.view() if c.key == key), None)

    def focus_text(self) -> str:
        """Like screen._focused: «text field «Cerca» containing «...»»."""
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

    # what the screen reader knows (reader_context, only with FakePc(reader=True))
    def phrase(self, c: Ctl) -> str:
        """Like reader.phrase: «Invia, pulsante», «Oggetto, campo di testo, vuoto»."""
        parts = [c.name, READER_ROLES.get(c.kind, "")]
        if c.kind == "campo di testo":
            v = " ".join(self.value(c.key).split())
            parts.append(v[:200] if v else "vuoto")
        return ", ".join(p for p in parts if p)

    def reader_focus(self) -> str:
        """The element with focus as the reader announces it: the active field; if there is none, the last
        control clicked in this window, if it is still visible and is not a field (a field that was left
        no longer has focus). Of a remote window the reader sees only the image: nothing."""
        if self.remote:
            return ""
        c = self.control(self.focus) if self.focus else None
        if c is None and self.last_click:
            c = self.control(self.last_click)
            if c is not None and c.kind in FIELDS:
                c = None
        return self.phrase(c) if c else ""

    def reader_page(self) -> dict | None:
        """In a browser: title, mode, page headings and where you are (like Reader.context)."""
        return None

    def event(self, kind: str, **data) -> None:
        self.desk.event(kind, app=self.exe, **data)

    # come reagisce
    def click(self, c: Ctl) -> None:
        if c.key == "_close":  # the title bar buttons (see fake_apps.chrome)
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
        if len(combo) == 1 and len(next(iter(combo))) == 1:  # a key with one character types it, as in Windows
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
        """Orderly close (WM_CLOSE, alt+f4, X): True if the window really closes."""
        return True

    def opened(self, target: str = "") -> None:
        """Just opened (target: the file or address it was opened with)."""


class _SimPath(PureWindowsPath):
    """Path of tools during the test: the files and folders exist only in the fake desktop."""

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
    """The open windows, the files, the clipboard and everything that happens "outside" (events)."""

    def __init__(self, apps=(), installed: dict | None = None, files: dict[str, str] | None = None,
                 folders: list[str] = (), web: dict | None = None, powershell: dict | None = None,
                 clipboard: str = ""):
        self.windows: dict[int, App] = {}
        self.order: list[int] = []  # order of the windows: the last one is in the foreground
        self.clock = 0.0
        self.events: list[dict] = []
        self.installed = installed or {}  # shortcut name -> function(target) that creates the app
        self.files = {self.norm(k): v for k, v in (files or {}).items()}
        self._names = {self.norm(k): k for k in (files or {})}  # paths with the right capitalization
        self.folders: set[str] = set()
        for f in [*folders, *(HOME + "\\" + d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Music",
                                                         "Videos", "OneDrive"))]:
            self.add_folder(f)
        for f in files or {}:  # also the folders that contain the files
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
            self.event("chiusa", app=app.exe, title=app.title)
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
        """The first window of an app type (class or program name)."""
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
        """Something that will happen shortly (Copilot finishing its answer, a page loading)."""
        self._later.append((self.clock + seconds, next(self._seq), fn))
        self._later.sort()

    def advance(self, seconds: float, until_change: bool = False) -> None:
        """Lets the virtual time pass. until_change: stops as soon as something happens (like
        screen.observe, which returns at the first change)."""
        end = self.clock + seconds
        while self._later and self._later[0][0] <= end:
            at, _, fn = self._later.pop(0)
            self.clock = max(self.clock, at)
            fn()
            if until_change:
                self.clock += 0.4
                return
        self.clock = end

    # --- outside the PC ------------------------------------------------------------------------

    def event(self, kind: str, **data) -> None:
        # type and t last: a field with the same name cannot change them
        self.events.append({**data, "tipo": kind, "t": round(self.clock, 1)})

    def happened(self, kind: str, **match) -> list[dict]:
        """The events of that type whose fields contain the given texts (case-insensitive)."""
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
        self.event("file salvato", path=path, content=content[:500])

    def launch(self, target: str) -> bool:
        """Opens a program, a file or a folder (os.startfile, shortcuts, aliases)."""
        t = str(target)
        key = t.lower().removesuffix(".lnk").removesuffix(".exe").strip()
        for name, make in self.installed.items():
            if name.startswith(".") or name in ("cartella", "web"):
                continue
            if key == name.lower() or key.endswith("\\" + name.lower()):
                self.open(make(""))
                self.event("aperto", what=name)
                return True
        if self.exists(t):
            ext = PureWindowsPath(t).suffix.lower()
            make = self.installed.get(ext) or (self.installed.get("cartella") if self.norm(t) in self.folders else None)
            if make:
                self.open(make(t), t)
                self.event("aperto", what=self.pretty(t))
                return True
        self.event("apertura fallita", what=t)
        return False

    def launch_web(self, url: str) -> None:
        self.event("web", address=url)
        make = self.installed.get("web")
        if make:
            self.open(make(url), url)

    # --- schermo ---------------------------------------------------------------------------

    def layout(self, app: App) -> list[tuple[Ctl, tuple[int, int, int, int]]]:
        """Positions of the controls: in a row within their zones; those that do not fit are not
        seen (like the items of a list to scroll, which UI Automation does not report)."""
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
        # A remote window behind the others is not read (OCR sees only the screen).
        if not app.remote or front:
            for c, rect in self.layout(app):
                name = c.name[:80]
                if app.remote and c.kind == "scritta" and not name:
                    continue  # OCR does not read empty texts
                if not name and not app.remote:
                    if c.kind != "campo di testo":
                        continue  # like capture: controls without a name are of no use, fields are
                    name = screen._NO_NAME
                controls.append(screen.Control(screen._number((hwnd, c.kind, name, rect)), c.kind, name, rect, None))
        if app.remote:
            texts = [c.name for c in controls if c.kind == "scritta"]
        else:
            texts = [t[:400] for t in app.texts() if t]
        snap = screen.Snapshot(hwnd, app.title, (0, 0, W, H), controls, app.focus_text(), texts,
                               ocr=app.remote and front, app=app.app_name(), at=time.monotonic())
        if app.remote:  # pixel fingerprint: changes with what is seen (empty fields too)
            # The active field also changes the pixels (the highlighted border), as on the real PC.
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
            self.event("clic", app=app.exe, control=f"{hit.kind} «{hit.name}»")
            app.last_click = hit.key
            app.click(hit)
        return "mouse" if c.kind in MOUSE_ONLY else "uia"

    def render(self, rect=None) -> Image.Image:
        """The image of the foreground window, for look_at_screen: the controls with their
        name, the fields with what they contain, the texts in the window body."""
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
                active = c.key == app.focus  # the field being typed in has the blue border
                d.rounded_rectangle((x0, y0, x1, y1), 4, outline=(0, 95, 220) if active else (120, 120, 130),
                                    width=3 if active else 1,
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
            self.event("media", command=what)


class _Proc:
    def __init__(self, pid: int, name: str):
        self.pid, self.info = pid, {"name": name}


_MISSING = object()


class FakePc:
    """During the with, Grillo acts on the fake desktop: nothing reaches the real PC.

    reader=True: the screen reader is there too, as in the whole Grillo. The model is offered
    reader_context, which answers with context() (window, focus and web page of the fake desktop).
    Off (the default) the suite stays as it was: the tool is not there."""

    def __init__(self, desk: Desktop, client=None, reader: bool = False):
        self.desk = desk
        self.client = client  # the model client to use also for decider and view
        self.reader = reader
        self._saved: list = []

    def context(self) -> dict:
        """Like the real reader's Reader.context(): {"finestra", "focus", "pagina"?}. It reads only the
        state of the apps: it does not read the screen, so it does not change the [N] numbers or the last readings."""
        app = self.desk.windows.get(self.desk.foreground())
        if not app:
            return {"finestra": "", "focus": ""}
        out = {"finestra": app.title, "focus": app.reader_focus()}
        page = app.reader_page()
        if page:
            out["pagina"] = page
        return out

    def _set(self, obj, name: str, value) -> None:
        self._saved.append(("attr", obj, name, getattr(obj, name, _MISSING)))
        setattr(obj, name, value)

    def __enter__(self) -> "FakePc":
        import pyperclip
        import win32gui
        import win32process

        d = self.desk

        def window_rect(h):
            if h not in d.windows:
                raise ValueError("no such window")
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
        self._set(tools, "_place", lambda h: ((d.windows[h].exe, d.windows[h].window_class) if h in d.windows
                                              else (None, "")))
        self._set(win32process, "GetWindowThreadProcessId",
                  lambda h: (1, getattr(d.windows.get(h), "pid", 0)))

        # --- safety net: low-level input and power ---
        user32 = ctypes.windll.user32

        def forbid(name):
            def no(*a, **k):
                raise SimViolation(f"{name} called during a trial: it would have acted on the real PC")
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

        def matching(name: str):
            key = name.strip().lower().removesuffix(".exe")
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
        sims = {"find_file": self._find_file, "system_info": self._system_info, "volume": self._volume,
                "lock_pc": self._lock_pc, "shutdown_pc": self._shutdown_pc,
                "run_powershell": self._powershell, "timer": self._timer}
        for name, fn in sims.items():
            self._set_tool(name, fn)
        if self.reader:  # as assistant.py in the whole Grillo: reader_context asks the reader
            self._set(tools, "context", self.context)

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
        self._set(memory, "MAP", memory.AppMap(None))
        if self.client is not None:
            self._set(llm, "client", lambda role="cervello": self.client)

        # --- web (page.py, web.py): le missioni read_page, ask_page, browse_goal ---
        # Import qui e non in cima: web e page girano solo su Windows (web carica user32 all'import)
        # e __enter__ richiede comunque win32gui.
        from grillo import page, provider, web

        def build(hwnd: int):
            """L'indice della pagina finta: i testi del sito come _TEXT, i suoi link come _LINK,
            nella forma di quelli che web.build legge dal browser. Nel PC finto la pagina è già
            lì: anche una vuota ha una voce (il titolo), così la lettura non aspetta."""
            app = d.windows.get(hwnd)
            site = getattr(app, "page", None)
            if not isinstance(site, dict):  # Outlook and Settings have a page too: it is a name, not a site
                return None
            index = web.Index(hwnd, d.title(hwnd))
            texts = [t for t in site.get("testi", []) if t] or [site.get("titolo", "")]
            for kind, names in ((web._TEXT, texts), (web._LINK, site.get("link", {}))):
                for name in names:
                    v = web.Entry()
                    # el non è un elemento vero: un marcatore non None, così screen._by_number
                    # lo risolve senza rileggere la finestra (vedi page.py).
                    v.el, v.rid = name, ()
                    v.name, v.kind = name, kind
                    v.level, v.ref = 0, 0
                    v.aria, v.tab = "", False
                    index.voices.append(v)
            index.complete = True
            return index

        self._set(web, "build", build)
        # Il controllo di freschezza di page.index tiene conto del titolo della finestra: dopo una
        # navigazione il titolo cambia e l'indice viene riletto (nel PC finto cambia all'istante).
        self._set(web, "window_title", lambda h: d.title(h))
        self._set(web, "_with_patience", lambda read: read())  # la pagina non arriva in ritardo
        if self.client is not None:
            self._set(provider, "client", lambda role="cervello": self.client)

        # State of a previous test: control numbers, last readings, text typed, page readings.
        screen._ids.clear()
        screen._where.clear()
        screen._resolved.clear()
        screen.last = screen.last_work = None
        tools.forget_typed()
        tools.forget_said()
        page._last.clear()
        page._elements.clear()
        page._current = 0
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
        clock_before, events = self.desk.clock, len(self.desk._later)
        self.desk.advance(wait, until_change=True)
        if len(self.desk._later) < events:
            # Something happened (Copilot answered): it really waits too, so Grillo's «Aspettato N
            # secondi» ("Waited N seconds") is true. When nothing happens the time only passes in pretense.
            time.sleep(min(20.0, self.desk.clock - clock_before))
        return self.desk.snapshot()

    # --- simulated tools (same texts as the real ones) ---

    def _find_file(self, text: str, folder: str = "") -> str:
        needle = text.lower()
        root = self.desk.norm(folder) if folder else ""
        found = [p for p in self.desk.files if needle in PureWindowsPath(p).name.lower() and p.startswith(root)]
        pretty = [self.desk.pretty(p) for p in found]
        return "\n".join(pretty[:15]) or f"Nessun file con '{text}' nel nome"

    def _system_info(self) -> str:
        return ("CPU 12%\nRAM 61% (19.2 di 32 GB)\nDisco 74% (122 GB liberi)\nBatteria 87%\n"
                "Più memoria: ms-teams.exe 812 MB, olk.exe 640 MB, msedge.exe 455 MB, Code.exe 390 MB, "
                "claude.exe 310 MB")

    def _volume(self, level: int) -> str:
        if level < 0:
            self.desk.event("media", command="muto")
            return "Audio silenziato o riattivato"
        self.desk.volume = max(0, min(100, level))
        self.desk.event("volume", level=self.desk.volume)
        return f"Volume al {level}%"

    def _lock_pc(self) -> str:
        self.desk.locked = True
        self.desk.event("pc bloccato")
        return "PC bloccato"

    def _shutdown_pc(self, action: str) -> str:
        if action not in ("spegni", "riavvia", "sospendi"):
            return "Azione non valida"
        self.desk.event("spegnimento", action=action)
        return f"Ok, {action} tra pochi secondi"

    def _powershell(self, command: str) -> str:
        self.desk.event("powershell", command=command)
        for pattern, out in self.desk.powershell.items():
            if re.search(pattern, command, re.I):
                return out
        return "Fatto (codice 0)"

    def _timer(self, minutes: float, message: str = "Il timer è scaduto") -> str:
        self.desk.event("timer", minutes=minutes, message=message)
        h, m = divmod(9 * 60 + 30 + round(minutes), 60)  # the tests' clock: it is 9:30
        return f"Timer impostato per le {h % 24:02d}:{m:02d}"
