# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettura dello schermo con UI Automation di Windows (tutto in locale).

Grillo legge i controlli della finestra attiva (pulsanti, campi, voci di elenco...),
ognuno con un numero [N] che resta lo stesso finché il controllo non cambia, e li
clicca per numero. Dopo ogni azione rilegge la finestra e racconta cosa è cambiato
(effect): è così che si accorge se un clic ha aperto, chiuso o non fatto niente.
Descrivere il controllo a parole resta possibile; quando il nome non basta a
scegliere, prima si prova in locale (scelta.py), poi decide il decisore rapido
(vedi decider.py).

Le finestre di cui UI Automation non vede l'interno (app in sessione remota) si
leggono con l'OCR (vedi ocr.py): le scritte diventano elementi «scritta» cliccabili
con il mouse. guarda_schermo fa vedere l'immagine della finestra al modello, per le
icone e per capire com'è fatta una schermata.
"""

import ctypes
import difflib
import itertools
import logging
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field

from PIL import Image

from . import decider, ocr, scelta
from .tools import DESCRIBERS, bring_to_front, tool

log = logging.getLogger("grillo.screen")

# Coordinate in pixel veri per finestre, immagini e mouse anche con lo schermo scalato.
# Per monitor v2, la stessa che vuole Qt per l'overlay; se manca (Windows vecchi), per monitor.
try:
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

# Chiamate prima di ogni clic col mouse con il punto (x, y) in pixel veri: l'overlay di Grillo,
# se copre quel punto, si toglie per un momento (vedi overlay.step_aside).
before_mouse: list = []

# Finestre di sessioni remote: RemoteApp, Desktop remoto, Citrix. Dentro sono solo pixel.
_REMOTE = {"RAIL_WINDOW", "TscShellContainerClass", "Transparent Windows Client", "CtxICADisp"}
_SCRITTA = "scritta"  # elemento letto con l'OCR: si clicca con il mouse

# Tipi di controllo UI Automation che si possono cliccare o compilare.
_TYPES = {50000: "pulsante", 50002: "casella", 50003: "menu a tendina", 50004: "campo di testo",
          50005: "link", 50007: "voce", 50011: "voce di menu", 50013: "opzione", 50019: "scheda",
          50024: "voce", 50029: "riga", 50031: "pulsante"}
_TEXT = 50020  # testo semplice: non si clicca, ma è quello che c'è scritto (display, risposte, messaggi)
_NAME, _TYPE, _RECT, _OFFSCREEN, _ENABLED, _VALUE = 30005, 30003, 30001, 30022, 30010, 30045
_INVOKE, _SELECT, _TOGGLE, _EXPAND = 10000, 10010, 10015, 10005

# Clic che fanno qualcosa di non annullabile, verso l'esterno o sui dati dell'utente: chiedono
# conferma. «Non salvare» butta le modifiche: il modello a volte lo sceglie da solo per chiudere.
_DANGER = re.compile(r"\b(invia|send|elimina|delete|cancella|rimuovi|remove|paga|pay|acquista|buy|"
                     r"compra|ordina|pubblica|publish|post|sottoscrivi|subscribe|esci|disconnetti|"
                     r"sign out|log ?out|formatta|reset|non salvare|don.t save|scarta|discard)\b", re.I)
# Il pulsante che chiude una finestra intera (non "Chiudi scheda" o simili).
_CLOSE = {"chiudi", "close"}

# Sotto questa fiducia il decisore non clicca e restituisce i candidati a chi pianifica.
MIN_CONFIDENCE = 0.35
MAX_CONTROLS = 600  # controlli letti al massimo per finestra
MAX_TEXTS = 800     # testi letti al massimo per finestra
SHOW = 150          # controlli mostrati da leggi_schermo (gli altri si trovano con cerca)
SHOW_TEXT = 1500    # caratteri di testo mostrati da leggi_schermo (tutto con leggi_testo)

_local = threading.local()


@dataclass
class Control:
    id: int
    kind: str
    name: str
    rect: tuple[int, int, int, int]
    element: object

    def label(self) -> str:
        return f"{self.kind} «{self.name}»" if self.name else self.kind  # senza nome: icone dai pixel


@dataclass
class Snapshot:
    hwnd: int
    title: str
    rect: tuple[int, int, int, int]
    controls: list[Control]
    focus: str  # il campo attivo, con il testo che contiene
    texts: list[str] = field(default_factory=list)  # testi visibili (etichette, risposte, display)
    ocr: bool = False  # letta dai pixel: scritte al posto di controlli veri
    app: str = ""  # programma della finestra (vedi app_of)
    at: float = 0.0  # quando è stata letta (time.monotonic)
    pixels: bytes = b""  # impronta dell'immagine, per le letture dai pixel (vedi _signature)

    def labels(self) -> Counter:
        return Counter(c.label() for c in self.controls)

    def to_dict(self) -> dict:
        """Senza gli oggetti UI Automation: per salvarla (banco di prova) e rileggerla."""
        return {"title": self.title, "app": self.app, "rect": self.rect, "ocr": self.ocr, "focus": self.focus,
                "controls": [{"kind": c.kind, "name": c.name, "rect": c.rect} for c in self.controls],
                "texts": self.texts}

    @classmethod
    def from_dict(cls, d: dict) -> "Snapshot":
        controls = [Control(i + 1, c["kind"], c["name"], tuple(c["rect"]), None) for i, c in enumerate(d["controls"])]
        return cls(0, d["title"], tuple(d["rect"]), controls, d.get("focus", ""), d.get("texts", []),
                   d.get("ocr", False), d.get("app", ""))


# Programmi che ospitano finestre di altre app: l'app vera si riconosce dal titolo.
_HOSTS = {"mstsc", "msrdc", "msrdcw", "wfica32", "cdviewer", "applicationframehost"}


def app_of(hwnd: int, title: str) -> str:
    """Nome breve del programma di una finestra: 'olk', 'teams', 'mstsc:gestionale'...
    Per le finestre ospitate (RemoteApp, Citrix, app UWP) il nome viene dal titolo: l'ultima
    parte dopo « - », che di solito è l'app («Offerta.docx - Word» → word), senza cifre."""
    import psutil
    import win32process

    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = psutil.Process(pid).name().lower().removesuffix(".exe")
    except Exception:
        return "sconosciuta"
    if exe in _HOSTS:
        name = re.sub(r"\s*\(.*?\)", "", title).split(" - ")[-1]
        name = re.sub(r"\s+", " ", re.sub(r"[\d\W_]+", " ", name.lower())).strip()
        return f"{exe}:{name}" if name else exe
    return exe


last: Snapshot | None = None       # l'ultima lettura della finestra in primo piano
last_work: Snapshot | None = None  # l'ultima di una finestra che non è la console di Grillo
OWN_TITLE = "Grillo"  # titolo della console di Grillo (lo imposta __main__) e dell'overlay
PROPRI: set[int] = set()  # con Grillo intero: i processi di Grillo (li manda il supervisore)


def is_own(hwnd: int) -> bool:
    """Una finestra di Grillo (console, overlay, impostazioni): non sono app su cui lavorare."""
    import win32gui

    try:
        if hwnd == ctypes.windll.kernel32.GetConsoleWindow() or win32gui.GetWindowText(hwnd) == OWN_TITLE:
            return True
        if PROPRI:
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return pid.value in PROPRI
        return False
    except Exception:
        return False


def work_snapshot(max_age: float = 5.0) -> Snapshot | None:
    """La finestra su cui l'utente sta lavorando: quella in primo piano, oppure, se in primo
    piano c'è la console di Grillo, l'ultima finestra di lavoro letta. Riusa l'ultima lettura
    se è recente."""
    import win32gui

    fg = win32gui.GetForegroundWindow()
    if is_own(fg):
        return last_work
    if last and last.hwnd == fg and time.monotonic() - last.at < max_age:
        return last
    return capture()


def _uia():
    # Grillo chiama gli strumenti da thread diversi: COM va inizializzato in ognuno.
    if not getattr(_local, "uia", None):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation

        _local.uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
    return _local.uia


# Numeri stabili: lo stesso controllo (finestra, tipo, nome, posizione) tiene lo stesso
# numero tra una lettura e l'altra, quelli nuovi prendono numeri mai usati. Così un
# numero visto qualche passaggio fa non può finire per indicare un altro controllo.
_ids: dict[tuple, int] = {}
_where: dict[int, tuple] = {}
_next_id = itertools.count(1)
_ids_lock = threading.Lock()


def _number(key: tuple) -> int:
    with _ids_lock:
        if key not in _ids:
            _ids[key] = n = next(_next_id)
            _where[n] = key
        return _ids[key]


def capture(hwnd: int | None = None) -> Snapshot:
    """Controlli visibili e abilitati di una finestra (quella attiva se hwnd manca)."""
    import win32gui

    with _ids_lock:  # pulizia prima di numerare, mai a metà di una lettura
        if len(_ids) > 50_000:
            _ids.clear(), _where.clear()
    hwnd = hwnd or win32gui.GetForegroundWindow()
    try:
        title = win32gui.GetWindowText(hwnd)
        wrect = win32gui.GetWindowRect(hwnd)
    except Exception:  # finestra chiusa nel frattempo
        return Snapshot(hwnd, "", (0, 0, 1, 1), [], "")
    uia = _uia()
    out, texts = [], []
    t0 = time.monotonic()
    try:
        root = uia.ElementFromHandle(hwnd)
        cache = uia.CreateCacheRequest()
        for pid in (_NAME, _TYPE, _RECT):
            cache.AddProperty(pid)
        types = None
        for ct in [*_TYPES, _TEXT]:
            c = uia.CreatePropertyCondition(_TYPE, ct)
            types = c if types is None else uia.CreateOrCondition(types, c)
        visible = uia.CreateAndCondition(uia.CreatePropertyCondition(_OFFSCREEN, False),
                                         uia.CreatePropertyCondition(_ENABLED, True))
        found = root.FindAllBuildCache(4, uia.CreateAndCondition(types, visible), cache)  # 4 = discendenti
        for i in range(found.Length):
            el = found.GetElement(i)
            name = (el.CachedName or "").strip().replace("\n", " ")
            ctype = el.CachedControlType
            if ctype == _TEXT:
                if name and len(texts) < MAX_TEXTS:
                    texts.append(name[:400])
                continue
            if not name and ctype != 50004:  # i campi di testo senza nome servono lo stesso
                continue
            r = el.CachedBoundingRectangle
            if r.right - r.left < 2 or r.bottom - r.top < 2 or len(out) >= MAX_CONTROLS:
                continue
            kind, name, rect = _TYPES[ctype], name[:80] or "(senza nome)", (r.left, r.top, r.right, r.bottom)
            out.append(Control(_number((hwnd, kind, name, rect)), kind, name, rect, el))
    except Exception as e:  # finestra che si chiude o non risponde (timeout di UI Automation)
        log.warning("UI Automation non legge «%s»: %s", title, e)
    log.info("Letti %d controlli e %d testi di «%s» in %.2fs", len(out), len(texts), title, time.monotonic() - t0)
    snap = Snapshot(hwnd, title, wrect, out, _focused(uia), texts)
    if _needs_ocr(snap):
        try:
            _read_pixels(snap)
        except Exception as e:
            log.warning("OCR non riuscito su «%s»: %s", title, e)
    snap.app, snap.at = app_of(hwnd, title), time.monotonic()
    global last, last_work
    if hwnd == win32gui.GetForegroundWindow():
        last = snap
        if not is_own(hwnd):
            last_work = snap
    return snap


def _inside(rect, boxes) -> bool:
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    return any(k[0] <= cx <= k[2] and k[1] <= cy <= k[3] for k in boxes)


def _read_pixels(snap: Snapshot) -> None:
    """Aggiunge a una lettura quello che si vede solo nei pixel: le scritte (OCR) e gli
    elementi senza testo (detect.py), entrambi cliccabili con il mouse."""
    from . import detect

    img = ocr.grab(snap.rect)
    snap.pixels = _signature(img)
    x0, y0 = snap.rect[0], snap.rect[1]
    known = [c.rect for c in snap.controls]
    written = []
    for text, rect in ocr.read_image(img, (x0, y0)):
        if _inside(rect, known):
            continue  # è il disegno di un controllo che UI Automation vede già (es. la X di chiusura)
        name = text[:80]  # lo stesso nome nella chiave e nel controllo, se no il numero non si ritrova
        snap.controls.append(Control(_number((snap.hwnd, _SCRITTA, name, rect)), _SCRITTA, name, rect, None))
        snap.texts.append(text)
        written.append(rect)
    for b in detect.propose(img):
        rect = (x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3])
        # Le scritte le ha già l'OCR (con il loro testo): qui restano icone, caselle, campi vuoti.
        if _inside(rect, known) or _inside(rect, written) or any(_inside(w, [rect]) for w in written):
            continue
        kind = "icona" if max(rect[2] - rect[0], rect[3] - rect[1]) <= 64 else "riquadro"
        snap.controls.append(Control(_number((snap.hwnd, kind, "", rect)), kind, "", rect, None))
    snap.ocr = True


def _needs_ocr(snap: Snapshot) -> bool:
    """Una finestra remota, o una che UI Automation vede vuota, si legge dai pixel. Solo se è
    in primo piano: l'OCR legge lo schermo, e di una finestra coperta vedrebbe quelle sopra."""
    import win32gui

    w, h = snap.rect[2] - snap.rect[0], snap.rect[3] - snap.rect[1]
    if w < 200 or h < 120 or win32gui.IsIconic(snap.hwnd) or win32gui.GetForegroundWindow() != snap.hwnd:
        return False
    return win32gui.GetClassName(snap.hwnd) in _REMOTE or (len(snap.controls) <= 6 and len(snap.texts) <= 2)


def _focused(uia) -> str:
    try:
        el = uia.GetFocusedElement()
        kind = _TYPES.get(el.CurrentControlType, "elemento")
        name = (el.CurrentName or "").strip().replace("\n", " ")[:60]
        value = el.GetCurrentPropertyValue(_VALUE)
    except Exception:
        return ""
    text = f"{kind} «{name or '(senza nome)'}»"
    if isinstance(value, str) and value.strip():
        v = value.strip().replace("\n", " ")
        text += f" che contiene «{v[:120]}{'…' if len(v) > 120 else ''}»"
    return text


def _zone(c: Control, w: tuple[int, int, int, int]) -> str:
    """Dove sta il controllo nella finestra, per orientarsi (barra a sinistra, in alto...)."""
    x = ((c.rect[0] + c.rect[2]) / 2 - w[0]) / max(1, w[2] - w[0])
    y = ((c.rect[1] + c.rect[3]) / 2 - w[1]) / max(1, w[3] - w[1])
    v = "alto " if y < 0.15 else "basso " if y > 0.85 else ""
    return v + ("sx" if x < 0.25 else "dx" if x > 0.75 else "centro")


def _lines(snap: Snapshot, items: list[Control], limit: int) -> list[str]:
    """Una riga per controllo; quelli identici (es. venti «Espandi conversazione») una volta sola."""
    counts = Counter(c.label() for c in items)
    shown, lines = set(), []
    for c in items:
        if not c.name:  # icone senza nome: ognuna è un elemento diverso, non si raggruppano
            lines.append(f"[{c.id}] {c.kind} · {_zone(c, snap.rect)}")
            if len(lines) >= limit:
                break
            continue
        if c.label() in shown:
            continue
        shown.add(c.label())
        many = f" ×{counts[c.label()]}" if counts[c.label()] > 1 else ""
        lines.append(f"[{c.id}] {c.label()}{many} · {_zone(c, snap.rect)}")
        if len(lines) >= limit:
            break
    return lines


# --- effetto delle azioni -------------------------------------------------------------

def _changed(a: Snapshot, b: Snapshot) -> bool:
    return (a.hwnd != b.hwnd or a.title != b.title or a.focus != b.focus or a.labels() != b.labels()
            or a.texts != b.texts)


def _quote(texts, limit: int) -> str:
    """Testi tra «», fino a limit caratteri in tutto."""
    out, used = [], 0
    for t in texts:
        if used + len(t) > limit and out:
            break
        out.append(f"«{t}»")
        used += len(t)
    more = len(texts) - len(out)
    return "; ".join(out) + (f" e altri {more}" if more > 0 else "")


def _signature(img) -> bytes:
    """Impronta leggera di un'immagine (piccola, in grigi): costa pochi millisecondi."""
    img = img.convert("L")
    img.thumbnail((160, 160))
    return bytes(b // 16 for b in img.tobytes())  # 16 livelli: ignora le sfumature dell'antialiasing


def _pixels(rect: tuple[int, int, int, int]) -> bytes:
    return _signature(ocr.grab(rect))


def observe(before: Snapshot, wait: float) -> Snapshot:
    """Rilegge la finestra dopo un'azione, aspettando fino a wait secondi che reagisca
    e poi che smetta di cambiare (un'app che si apre mostra prima la sola cornice).
    Le letture sono almeno due anche se una dura più di wait."""
    import win32gui

    deadline = time.monotonic() + wait
    if before.ocr and win32gui.GetForegroundWindow() == before.hwnd:
        return _observe_pixels(before, deadline)
    time.sleep(0.3)
    after, steady, samples = capture(), 0, 1
    while time.monotonic() < deadline or samples < 2:
        time.sleep(0.4)
        latest = capture()
        samples += 1
        steady = steady + 1 if not _changed(after, latest) else 0
        after = latest
        # Una finestra nuova ci mette di più ad assestarsi; con i soli pulsanti del titolo sta ancora caricando.
        new_window = after.hwnd != before.hwnd
        loading = new_window and len(after.controls) <= 5
        if _changed(before, after) and steady >= (2 if new_window else 1) and not loading:
            return after  # cambiata e ferma
    return after


def _observe_pixels(before: Snapshot, deadline: float) -> Snapshot:
    """Per le finestre lette con l'OCR (lento): aspetta guardando solo l'impronta dei pixel,
    e fa l'OCR una volta sola quando l'immagine ha smesso di cambiare o il tempo è finito.
    Le app remote ridisegnano con ritardo: si guarda almeno per 0,8 s."""
    import win32gui

    start = _pixels(before.rect)
    first, steady, moved = time.monotonic(), 0, False
    prev = start
    while True:
        time.sleep(0.25)
        if win32gui.GetForegroundWindow() != before.hwnd:
            break  # è cambiata la finestra: la legge capture()
        now = _pixels(before.rect)
        moved = moved or now != start
        steady = steady + 1 if now == prev else 0
        prev = now
        if moved and steady >= 2 and time.monotonic() - first >= 0.8:
            break  # cambiata e ferma
        if time.monotonic() >= deadline and time.monotonic() - first >= 0.8:
            break
    return capture()


def delta(before: Snapshot, after: Snapshot) -> tuple[set[str], set[str]]:
    """Cosa è comparso e cosa è sparito (controlli e testi), per confrontare un'azione con le precedenti."""
    if after.hwnd != before.hwnd:
        return {f"finestra «{after.title}»"}, {f"finestra «{before.title}»"}
    a = after.labels() + Counter(after.texts)
    b = before.labels() + Counter(before.texts)
    return set(a - b), set(b - a)


def effect(before: Snapshot, after: Snapshot, waiting: bool = False) -> str:
    """Cosa è cambiato sullo schermo: la «propriocezione» di Grillo dopo ogni azione.
    waiting: era un'attesa, quindi «niente di nuovo» non vuol dire che qualcosa non ha funzionato."""
    lines = []
    if after.hwnd != before.hwnd:
        was = f"prima «{before.title}», ora «{after.title}»" if before.title != after.title else f"ora «{after.title}»"
        lines.append(f"la finestra attiva è cambiata: {was}. Alcuni suoi controlli:")
        lines += _lines(after, after.controls, 25)
        if after.ocr:
            lines.append("è una finestra remota letta con l'OCR: le scritte si cliccano con il numero")
        elif after.texts:
            lines.append(f"testi: {_quote(list(dict.fromkeys(after.texts)), 600)}")
        if len(after.controls) <= 5:
            lines.append("la finestra sembra ancora in caricamento: rileggila tra poco con leggi_schermo")
    else:
        if after.title != before.title:
            lines.append(f"il titolo della finestra è cambiato da «{before.title}» a «{after.title}»")
        # Le icone senza nome lette dai pixel cambiano a ogni ridisegno: si contano soltanto.
        named = lambda s: Counter(c.label() for c in s.controls if c.name)  # noqa: E731
        added, removed = named(after) - named(before), named(before) - named(after)
        if added:
            new = [c for c in after.controls if c.name and c.label() in added]
            lines.append(f"comparsi {sum(added.values())} controlli:")
            lines += _lines(after, new, 20)
        if removed:
            gone = "; ".join(list(removed)[:10])
            lines.append(f"spariti {sum(removed.values())} controlli, tra cui: {gone}")
        icons = sum(1 for c in after.controls if not c.name) - sum(1 for c in before.controls if not c.name)
        if icons and (added or removed or after.title != before.title):
            lines.append(f"elementi senza testo: {'+' if icons > 0 else ''}{icons}")
        # Con l'OCR i testi sono le stesse scritte già elencate come controlli.
        new_texts = [] if after.ocr else list(Counter(after.texts) - Counter(before.texts))
        old_texts = [] if after.ocr else list(Counter(before.texts) - Counter(after.texts))
        if new_texts:
            lines.append(f"testi comparsi: {_quote(new_texts, 800)}")
        if old_texts:
            lines.append(f"testi spariti: {_quote(old_texts, 200)}")
    if after.focus and after.focus != before.focus:
        lines.append(f"campo attivo: {after.focus}")
    if (not lines and after.hwnd == before.hwnd and after.ocr and before.ocr and after.pixels != before.pixels
            and after.rect == before.rect):
        lines.append("le scritte sono le stesse ma l'immagine è cambiata (una casella, un'icona, un colore): "
                     "per sapere cosa usa guarda_schermo")
    if not lines and waiting:
        return f"Effetto: durante l'attesa non è cambiato niente in «{after.title}»."
    if not lines:
        return (f"Effetto: nessun cambiamento visibile in «{after.title}». Se ti aspettavi un cambiamento "
                "l'azione non ha funzionato: non ripeterla uguale.")
    return "Effetto: " + "\n".join(lines)


# --- scelta del controllo ---------------------------------------------------------

def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if len(w) > 2]


def _similarity(target: str, c: Control) -> float:
    t, n = target.lower(), c.name.lower()
    words = _words(t)
    contained = sum(w in n for w in words) / len(words) if words else 0
    return max(difflib.SequenceMatcher(None, t, n).ratio(), contained)


def _by_number(n: int) -> tuple[str, Control | None, str]:
    key = _where.get(n)
    if not key:
        return "", None, f"Non conosco il controllo [{n}]: rileggi lo schermo"
    hwnd, kind, name, rect = key
    import win32gui

    if kind == _SCRITTA and win32gui.GetForegroundWindow() != hwnd:
        # Una scritta si rilegge solo dai pixel della finestra in primo piano: per la conferma
        # vale l'ultima posizione vista; clicca riporta davanti la finestra e la ricontrolla.
        return win32gui.GetWindowText(hwnd), Control(n, kind, name, rect, None), ""
    # Una lettura di meno di un secondo fa della stessa finestra va ancora bene.
    fresh = last and last.hwnd == hwnd and time.monotonic() - last.at < 1.0
    snap = last if fresh else capture(hwnd)
    same = [c for c in snap.controls if (c.kind, c.name, c.rect) == (kind, name, rect)]
    moved = [c for c in snap.controls if (c.kind, c.name) == (kind, name)]
    c = same[0] if same else moved[0] if len(moved) == 1 else None
    if not c:
        where = f"nella finestra «{snap.title}»" if snap.title else "perché la sua finestra è stata chiusa"
        return snap.title, None, f"Il controllo [{n}] {kind} «{name}» non c'è più {where}: rileggi lo schermo"
    return snap.title, c, ""


_resolved: dict[tuple, tuple[float, str, Control | None, str]] = {}
RESOLVED_TTL = 45  # più dell'attesa della conferma (30 s): il clic usa il controllo confermato


def _local_choice(target: str, title: str, items: list[Control]) -> Control | None:
    """La scelta locale (scelta.py) su tutti i controlli della finestra, non solo sui primi venti:
    «uno solo ha le parole dell'obiettivo» vale solo se lo si è controllato su tutti."""
    if not scelta.attiva():
        return None
    try:
        s = scelta.scegli(target, {str(c.id): c.label() for c in items}, title)
    except Exception:
        log.exception("Scelta locale non riuscita")
        return None
    if not s.scelta:
        log.info("Scelta locale per «%s»: decide il decisore (%s)", target, s.motivo)
        return None
    c = next(c for c in items if str(c.id) == s.scelta)
    log.info("Scelta locale per «%s»: [%d] %s su %d controlli in %.0f ms", target, c.id, c.label(), len(items), s.ms)
    return c


def _resolve(target: str) -> tuple[str, Control | None, str]:
    """Trova il controllo descritto a parole nella finestra in primo piano. Ricorda il risultato,
    così la conferma e il clic usano lo stesso controllo anche se l'utente ci mette un po'."""
    import win32gui

    key = (target, win32gui.GetForegroundWindow())
    hit = _resolved.get(key)
    if hit and time.monotonic() - hit[0] < RESOLVED_TTL:
        return hit[1], hit[2], hit[3]
    snap = capture()
    title, items = snap.title, snap.controls
    # Un nome tra virgolette («Copilot») vale più della descrizione intorno.
    quoted = re.findall(r"[«\"“]([^»\"”]+)[»\"”]", target)
    exact = [c for c in items if quoted and c.name.lower() == quoted[0].strip().lower()]
    rest = [c for c in items if c.id not in {e.id for e in exact}]
    ranked = exact + sorted(rest, key=lambda c: _similarity(target, c), reverse=True)
    best = ranked[0] if ranked else None
    if not best:
        result = (title, None, "La finestra non ha controlli leggibili")
    elif len(exact) == 1 or (not exact and _similarity(target, best) >= 0.85
                             and (len(ranked) < 2 or _similarity(target, ranked[1]) < 0.85)):
        result = (title, best, "")  # un solo candidato evidente: niente decisore
    elif (local := _local_choice(target, title, items)) is not None:
        result = (title, local, "")
    else:
        candidates = ranked[:20]
        options = {str(c.id): c.label() for c in candidates}
        options["0"] = "nessuno di questi"  # senza questa scelta il decisore ne prende uno a caso
        try:
            d = decider.choose(f"Finestra: {title}", decider.DOMANDA.format(target), options, locale=False)
            chosen = next((c for c in candidates if str(c.id) == d.choice), None)
            sure = d.confidence >= MIN_CONFIDENCE
        except Exception as e:  # decisore lento o spento: decide il modello che pianifica
            log.warning("Decisore non disponibile: %s", e)
            chosen, sure = None, False
        if not chosen or not sure:
            names = "; ".join(f"[{c.id}] {c.label()}" for c in candidates[:10])
            result = (title, None, f"Non ho trovato con sicurezza «{target}». Candidati: {names}. "
                                   "Se nessuno va bene usa leggi_schermo con cerca.")
        else:
            result = (title, chosen, "")
    _resolved[key] = (time.monotonic(), *result)
    return result


def _numero(args: dict) -> int:
    """Il numero del controllo, anche se arriva come testo («[240]», «240»)."""
    digits = re.sub(r"\D", "", str(args.get("numero") or ""))
    return int(digits) if digits else 0


def _target(args: dict) -> tuple[str, Control | None, str]:
    n = _numero(args)
    return _by_number(n) if n else _resolve(args.get("obiettivo", ""))


def prepare(args: dict) -> None:
    """Prima di un clic per numero su un'altra finestra: la porta davanti, così la lettura
    «prima» dell'Effetto e il clic riguardano la stessa finestra."""
    import win32gui

    key = _where.get(_numero(args))
    if key and win32gui.GetForegroundWindow() != key[0] and win32gui.IsWindow(key[0]):
        bring_to_front(key[0])
        time.sleep(0.4)


def _dangerous(args: dict) -> bool:
    _, c, _ = _target(args)
    return bool(c and (_DANGER.search(c.name) or c.name.strip().lower() in _CLOSE))


def _describe(args: dict) -> str:
    title, c, _ = _target(args)
    return f"Clicco {c.label() if c else args.get('obiettivo')} in «{title[:50]}»"


DESCRIBERS["clicca"] = _describe


def _click(c: Control) -> str:
    import comtypes.gen.UIAutomationClient as U

    el = c.element
    for pid, iface, action in ((_INVOKE, U.IUIAutomationInvokePattern, "Invoke"),
                               (_SELECT, U.IUIAutomationSelectionItemPattern, "Select"),
                               (_TOGGLE, U.IUIAutomationTogglePattern, "Toggle"),
                               (_EXPAND, U.IUIAutomationExpandCollapsePattern, "Expand")):
        if el is None:  # scritta letta con l'OCR: solo il mouse
            break
        try:
            pattern = el.GetCurrentPattern(pid)
            if pattern:
                getattr(pattern.QueryInterface(iface), action)()
                return "uia"
        except Exception:
            continue
    # Nessun comando di accessibilità: clic vero del mouse al centro del controllo.
    x, y = (c.rect[0] + c.rect[2]) // 2, (c.rect[1] + c.rect[3]) // 2
    for hook in before_mouse:
        try:
            hook(x, y)
        except Exception:
            log.exception("Errore prima del clic")
    user32 = ctypes.windll.user32
    user32.SetCursorPos(x, y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # sinistro giù
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # sinistro su
    return "mouse"


# --- strumenti -----------------------------------------------------------------------

@tool("Legge i controlli della finestra attiva (pulsanti, campi, voci di elenco, schede), ognuno con il "
      "suo numero [N] da usare con clicca. Con cerca mostra solo i controlli che contengono quelle parole: "
      "usalo nelle finestre affollate o se un controllo non compare nell'elenco.",
      cerca="parole da cercare nei nomi dei controlli (facoltativo)")
def leggi_schermo(cerca: str = "") -> str:
    snap = capture()
    if not snap.controls and not snap.texts:
        return f"«{snap.title}»: nessun controllo leggibile"
    items, texts = snap.controls, list(dict.fromkeys(snap.texts))
    if cerca:
        words = _words(cerca) or [cerca.lower()]
        items = [c for c in items if any(w in c.name.lower() for w in words)]
        texts = [t for t in texts if any(w in t.lower() for w in words)]
        if not items and not texts:
            return (f"Nella finestra «{snap.title}» niente contiene «{cerca}» "
                    f"({len(snap.controls)} controlli e {len(snap.texts)} testi letti)")
    named = [c for c in items if c.name]
    lines = _lines(snap, named, SHOW)
    if snap.ocr:
        head = (f"Finestra remota «{snap.title}», letta dai pixel (scritte e icone si cliccano con il numero; "
                "per sapere cosa sono le icone usa guarda_schermo)")
    else:
        head = f"Finestra «{snap.title}»" + (f", campo attivo: {snap.focus}" if snap.focus else "")
    more = len({c.label() for c in named}) - len(lines)
    out = head + ":\n" + "\n".join(lines)
    if more > 0:
        out += f"\n… e altri {more} controlli: usa leggi_schermo con cerca"
    unnamed = [c for c in snap.controls if not c.name] if not cerca else []
    if unnamed:
        shown = "; ".join(f"[{c.id}] {c.kind} {_zone(c, snap.rect)}" for c in unnamed[:80])
        out += f"\nSenza testo ({len(unnamed)}): {shown}" + (" …" if len(unnamed) > 80 else "")
    if texts and not snap.ocr:
        out += f"\nTesti: {_quote(texts, SHOW_TEXT)}"
        if sum(map(len, texts)) > SHOW_TEXT:
            out += " (tutto il testo con leggi_testo)"
    return out


@tool("Legge tutto il testo scritto nella finestra attiva, nell'ordine in cui compare: risposte di una chat "
      "(per esempio Copilot), il contenuto di una mail, messaggi di errore, valori mostrati.",
      cerca="se indicato, solo i testi che contengono queste parole (facoltativo)")
def leggi_testo(cerca: str = "") -> str:
    snap = capture()
    # Solo i doppioni di fila (UI Automation ripete a volte lo stesso testo tra elemento e figlio):
    # i valori uguali in punti diversi, come le ore di una tabella, restano tutti.
    texts = [t for i, t in enumerate(snap.texts) if i == 0 or t != snap.texts[i - 1]]
    if cerca:
        words = _words(cerca) or [cerca.lower()]
        texts = [t for t in texts if any(w in t.lower() for w in words)]
    if not texts:
        return f"Nella finestra «{snap.title}» non c'è testo leggibile" + (f" con «{cerca}»" if cerca else "")
    body, cut = "\n".join(texts), ""
    if len(body) > 5500:
        body, cut = body[-5500:], " (solo la parte finale, la più recente)"
    return f"Testo di «{snap.title}»{cut}:\n{body}"


VISION_WIDTH = 1600  # larghezza massima dell'immagine mandata al modello
_VISION_SYSTEM = (
    "Guardi lo schermo di un PC per conto di un assistente che deve agire. Rispondi in italiano, preciso e "
    "conciso. I riquadri rossi con un numero sono elementi cliccabili: per indicarne uno usa il suo numero tra "
    "parentesi quadre, per esempio [123]. Il numero è nell'etichetta rossa attaccata al suo riquadro, di "
    "solito appena fuori, a volte dentro in un angolo o collegata da una linea rossa sottile: non fa parte "
    "dei testi né dei valori. Se quello che serve non ha numero, descrivi dove si trova rispetto agli "
    "elementi numerati vicini. Riporta i testi esattamente come li vedi e non inventare quello che non si legge.")

# I numeri sull'immagine, come nel set-of-marks. Ognuno sta in un'etichetta attaccata al suo
# riquadro e il posto si sceglie solo dalla geometria: riquadri dei controlli, scritte
# dell'immagine, numeri già messi, bordi dell'immagine. Vale per qualsiasi programma.
_MARK_RED = (230, 0, 60)
_MARK_FONTS = (13, 10)  # se per il numero normale non c'è un posto libero, uno più piccolo
_MARK_SIDE_SPOTS = 40  # posti provati lungo ogni lato, quando gli angoli sono occupati
_MARK_LINE = 40  # quanto si allunga a destra e a sinistra la riga di lettura di un controllo
_MARK_REACH = 400  # fin dove si cerca posto per un numero con la linea, se attaccato non c'è


def _straight_lines(e, n: int = 16):
    """I punti di e (una maschera) che stanno su una riga orizzontale lunga almeno n pixel.
    16 è più dell'asta di una lettera e meno del bordo di un campo alto una riga."""
    import numpy as np

    c = np.pad(e.cumsum(1, dtype=np.int32), ((0, 0), (1, 0)))
    full = (c[:, n:] - c[:, :-n]) == n  # la finestra di n pixel che comincia lì è tutta piena
    f = np.pad(full.cumsum(1, dtype=np.int32), ((0, 0), (1, 0)))
    x = np.arange(e.shape[1])
    return (f[:, np.minimum(x + 1, full.shape[1])] - f[:, np.clip(x - n + 1, 0, full.shape[1])]) > 0


def ink_map(img: Image.Image):
    """Dove ci sono scritte o disegni: i punti in cui la luminosità cambia di colpo, tolte le linee
    dritte lunghe (bordi, separatori, il fondo della barra del titolo) e gli archi degli angoli
    arrotondati (Windows 11), cioè quello che sta a 4 px dalla fine di una linea: coprirli non
    nasconde niente. Gli angoli dei riquadri senza bordo disegnato restano: spesso sono il
    rettangolo stretto intorno a un testo, e lì ci sono le lettere."""
    import numpy as np

    g = np.asarray(img.convert("L"), dtype=np.int16)
    edge = np.zeros(g.shape, dtype=bool)
    edge[:, 1:] |= np.abs(np.diff(g, axis=1)) > 48
    edge[1:, :] |= np.abs(np.diff(g, axis=0)) > 48
    across, down = _straight_lines(edge), _straight_lines(edge.T).T
    ends = np.zeros(g.shape, dtype=bool)
    ends[:, 1:] |= across[:, 1:] & ~across[:, :-1]
    ends[:, :-1] |= across[:, :-1] & ~across[:, 1:]
    ends[1:, :] |= down[1:, :] & ~down[:-1, :]
    ends[:-1, :] |= down[:-1, :] & ~down[1:, :]
    r = 4  # vicino alla fine di una linea: somma sul quadrato (2r+1)² con l'immagine integrale
    s = np.pad(ends.cumsum(0, dtype=np.int32).cumsum(1), ((r + 1, r), (r + 1, r)), mode="edge")
    s[:r + 1], s[:, :r + 1] = 0, 0
    near_end = (s[2 * r + 1:, 2 * r + 1:] - s[:-2 * r - 1, 2 * r + 1:] - s[2 * r + 1:, :-2 * r - 1]
                + s[:-2 * r - 1, :-2 * r - 1]) > 0
    return edge & ~across & ~down & ~near_end


def _mark_spots(box: tuple[int, int, int, int], lw: int, lh: int, sides: bool):
    """I posti di un'etichetta lw×lh attaccata al riquadro: (x, y, dentro, preferenza). Prima gli
    angoli fuori (sopra a sinistra, a sinistra, a destra, sopra a destra, sotto), poi gli angoli
    in alto dentro: un numero dentro un campo vuoto si può leggere come il suo valore, uno dentro
    il riquadro di un altro controllo si attribuisce a quello. Con sides anche i posti lungo
    tutti i lati, dentro e fuori, e gli angoli in diagonale."""
    x0, y0, x1, y1 = box
    xs = (x0 - lw, x0, x1 + 1 - lw, x1 + 1)  # prima, all'inizio, alla fine, dopo il riquadro
    ys = (y0 - lh, y0, y1 + 1 - lh, y1 + 1)
    corners = [(xs[1], ys[0], False), (xs[0], ys[1], False), (xs[3], ys[1], False), (xs[2], ys[0], False),
               (xs[1], ys[3], False), (xs[2], ys[3], False), (xs[2] - 1, ys[1] + 1, True),
               (xs[1] + 1, ys[1] + 1, True)]
    yield from ((x, y, inside, 0.5 * i) for i, (x, y, inside) in enumerate(corners))
    if not sides:
        return
    yield from ((x, y, False, 5) for x in (xs[0], xs[3]) for y in (ys[0], ys[3]))
    # Lungo i lati, a parità, più vicino a un angolo: lontano dai testi che stanno in mezzo.
    for x in range(xs[1], xs[2] + 1, max(2, (xs[2] - xs[1]) // _MARK_SIDE_SPOTS)):
        p = 5 + 0.05 * min(x - xs[1], xs[2] - x)
        yield from ((x, ys[0], False, p), (x, ys[3], False, p), (x, ys[1] + 1, True, p), (x, ys[2] - 1, True, p))
    for y in range(ys[1], ys[2] + 1, max(2, (ys[2] - ys[1]) // _MARK_SIDE_SPOTS)):
        p = 5 + 0.05 * min(y - ys[1], ys[2] - y)
        yield from ((xs[0], y, False, p), (xs[3], y, False, p), (xs[1] + 1, y, True, p), (xs[2] - 1, y, True, p))
    # Un po' staccati: quando il riquadro è stretto intorno al testo e i vicini lo toccano (le
    # voci di un albero o di un elenco), il posto libero è dopo la fine del testo.
    for g in (4, 8):
        for y in (ys[1], ys[2]):
            yield from ((xs[0] - g, y, False, 6 + g), (xs[3] + g, y, False, 6 + g))
        for x in (xs[1], xs[2]):
            yield from ((x, ys[0] - g // 2, False, 6 + g), (x, ys[3] + g // 2, False, 6 + g))


def _draw_marks(img: Image.Image, marks: list[tuple[int, tuple[int, int, int, int]]]) -> list:
    """Disegna i riquadri rossi e i loro numeri, e dice dove li ha messi: [(numero, riquadro,
    etichetta, linea o None)]. Un numero non va mai sopra una scritta e non tocca le scritte:
    prima stava sempre sopra il riquadro, e nelle maschere e nelle tabelle fitte toccava
    l'inizio del valore o copriva la riga sopra; la vista leggeva «12» invece di «4512» o dava
    il numero del controllo vicino. Poi evita i riquadri e le righe degli altri controlli e i
    numeri già messi. Se gli angoli non vanno, prova lungo i lati, poi con un numero più
    piccolo; se nemmeno così c'è posto, lo mette più in là con una linea verso il riquadro."""
    import numpy as np
    from PIL import ImageDraw, ImageFont

    W, H = img.size
    ink_pixels = ink_map(img)
    integral = np.pad(ink_pixels.cumsum(0, dtype=np.int32).cumsum(1), ((1, 0), (1, 0)))
    boxes = np.array([r for _, r in marks] or [(0, 0, 0, 0)])
    taken = np.zeros((H, W), dtype=bool)  # dove ci sono già numeri
    draw = ImageDraw.Draw(img)
    for _, r in marks:  # prima tutti i riquadri, così nessun bordo passa sopra un numero
        draw.rectangle(r, outline=_MARK_RED)
    fonts = [ImageFont.load_default(size=s) for s in _MARK_FONTS]

    def ink_at(x: int, y: int, lw: int, lh: int) -> int:
        """Punti di scritta toccati. Il margine è più largo di fianco (5 px) che sopra e sotto
        (2): un numero sulla stessa riga di un testo si legge come parte del testo."""
        a, b, c, d = max(0, x - 5), max(0, y - 2), min(W, x + lw + 5), min(H, y + lh + 2)
        return int(integral[d, c] - integral[b, c] - integral[d, a] + integral[b, a])

    def crowding(x: int, y: int, lw: int, lh: int, others) -> tuple[float, int]:
        """Pixel sui riquadri degli altri controlli (e, meno, sulla loro riga: un numero sulla
        stessa riga di un controllo vicino si attribuisce a quello, come «[430]» a fianco
        dell'etichetta «N. ticket») e pixel sui numeri già messi."""
        ox = np.maximum(np.minimum(boxes[:, 2] + 1, x + lw) - np.maximum(boxes[:, 0], x), 0)
        oy = np.maximum(np.minimum(boxes[:, 3] + 1, y + lh) - np.maximum(boxes[:, 1], y), 0)
        line = np.maximum(np.minimum(boxes[:, 2] + _MARK_LINE + 1, x + lw) - np.maximum(boxes[:, 0] - _MARK_LINE, x), 0)
        inside, near = int((ox * oy)[others].sum()), int((line * oy)[others].sum())
        return inside + 0.6 * (near - inside), int(taken[y:y + lh, x:x + lw].sum())

    def size(tag: str, font) -> tuple[int, int]:
        left, top, right, bottom = draw.textbbox((0, 0), tag, font=font)
        return right - left + 4, bottom - top + 4

    clipped = [(n, (max(0, x0), max(0, y0), min(W - 1, x1), min(H - 1, y1))) for n, (x0, y0, x1, y1) in marks]

    def free_spots(n: int, box) -> int:
        lw, lh = size(str(n), fonts[0])
        return sum(1 for x, y, _, _ in _mark_spots(box, lw, lh, True)
                   if x >= 0 and y >= 0 and x + lw <= W and y + lh <= H and not ink_at(x, y, lw, lh))

    # Prima i controlli con meno posti liberi, come si fa per le etichette delle mappe: chi ne ha
    # uno solo non se lo vede prendere da un vicino che poteva andare altrove. Da 6 in su conta
    # l'ordine di lettura.
    order = sorted(range(len(marks)), key=lambda i: (min(6, free_spots(*clipped[i])), i))

    def area_sums(table, x0, y0, x1, y1):  # somme su tanti rettangoli insieme (x1 e y1 esclusi)
        h, w = table.shape[0] - 1, table.shape[1] - 1
        x0, x1 = np.clip(x0, 0, w), np.clip(x1, 0, w)
        y0, y1 = np.clip(y0, 0, h), np.clip(y1, 0, h)
        return table[y1, x1] - table[y0, x1] - table[y1, x0] + table[y0, x0]

    def integral_of(a):
        return np.pad(a.cumsum(0, dtype=np.int32).cumsum(1), ((1, 0), (1, 0)))

    # Quanti riquadri coprono ogni punto, senza i contenitori grandi: un numero con la linea va
    # meglio nello spazio vuoto che dentro un altro controllo.
    cover = np.zeros((H, W), dtype=np.int16)
    for _, (a, b, c, d) in clipped:
        if (c - a) * (d - b) < W * H / 8:
            cover[b:d + 1, a:c + 1] += 1
    cover_sums = integral_of(cover)

    def with_line(box, lw: int, lh: int):
        """Il posto libero più vicino entro _MARK_REACH px, per un numero collegato al riquadro
        da una linea: niente scritte né numeri sotto l'etichetta, e la linea che ne attraversa
        meno possibile. (x, y, linea) o None."""
        bx0, by0, bx1, by1 = box
        X, Y = np.meshgrid(np.arange(max(0, bx0 - _MARK_REACH), min(W - lw, bx1 + _MARK_REACH) + 1, 3),
                           np.arange(max(0, by0 - _MARK_REACH), min(H - lh, by1 + _MARK_REACH) + 1, 3))
        if not X.size:
            return None
        # I numeri già messi: l'immagine integrale solo della zona dove si cerca.
        ax, ay = max(0, int(X.min()) - 2), max(0, int(Y.min()) - 2)
        local = integral_of(taken[ay:int(Y.max()) + lh + 2, ax:int(X.max()) + lw + 2])
        free = (area_sums(integral, X - 5, Y - 2, X + lw + 5, Y + lh + 2) == 0) & \
               (area_sums(local, X - 2 - ax, Y - 2 - ay, X + lw + 2 - ax, Y + lh + 2 - ay) == 0)
        if not free.any():
            return None
        dx = np.maximum(0, np.maximum(bx0 - (X + lw - 1), X - bx1))
        dy = np.maximum(0, np.maximum(by0 - (Y + lh - 1), Y - by1))
        score = np.where(free, 3 * np.hypot(dx, dy) + 0.5 * area_sums(cover_sums, X, Y, X + lw, Y + lh), np.inf)
        best = None
        for k in np.argsort(score, axis=None)[:40]:  # i più vicini: quanto attraversa la linea
            if not np.isfinite(score.flat[k]):
                break
            x, y = int(X.flat[k]), int(Y.flat[k])
            # Dal bordo dell'etichetta al punto più vicino del riquadro.
            cx, cy = min(max(x + lw // 2, bx0), bx1), min(max(y + lh // 2, by0), by1)
            sx, sy = min(max(cx, x), x + lw - 1), min(max(cy, y), y + lh - 1)
            steps = max(abs(cx - sx), abs(cy - sy), 1)
            px = np.linspace(sx, cx, steps + 1).round().astype(int)
            py = np.linspace(sy, cy, steps + 1).round().astype(int)
            crossed = int(ink_pixels[py, px].sum()) + int(taken[py, px].sum())
            total = score.flat[k] + 30 * crossed
            if best is None or total < best[0]:
                best = (total, x, y, (sx, sy, cx, cy))
        return best[1:] if best else None

    placed, labels, lines = {}, [], []
    for i in order:
        n, (x0, y0, x1, y1) = marks[i]
        tag, box = str(n), clipped[i][1]
        # Gli altri controlli: non quelli che contengono questo (la riga delle celle, il riquadro).
        others = ~((boxes[:, 0] <= x0) & (boxes[:, 1] <= y0) & (boxes[:, 2] >= x1) & (boxes[:, 3] >= y1))
        best = None  # (punteggio, x, y, lw, lh, font, scritte, altri, numeri)
        for f, font in enumerate(fonts):
            lw, lh = size(tag, font)
            for sides in (False, True):
                for x, y, inside, pref in _mark_spots(box, lw, lh, sides):
                    if x < 0 or y < 0 or x + lw > W or y + lh > H:
                        continue
                    ink = ink_at(x, y, lw, lh)
                    score = 10 * ink + (60 if inside else 0) + pref + 20 * f
                    if best is not None and score >= best[0]:
                        continue  # il resto si aggiunge soltanto: non può più vincere
                    over, other_marks = crowding(x, y, lw, lh, others)
                    score += 0.5 * over + 100 * other_marks
                    if best is None or score < best[0]:
                        best = (score, x, y, lw, lh, font, ink, over, other_marks)
                # Agli angoli basta un posto libero da tutto; lungo i lati, libero da scritte e numeri.
                if best and best[6] == best[8] == 0 and (sides or best[7] == 0):
                    break
            if best and best[6] == best[8] == 0:
                break
        line = None
        if best is None or best[6] or best[8]:
            # Attaccato al riquadro non c'è posto senza coprire scritte o numeri: più in là, con
            # una linea (il numero normale, che lì lo spazio c'è).
            lw, lh = size(tag, fonts[0])
            far = with_line(box, lw, lh)
            if far:
                best = (0, far[0], far[1], lw, lh, fonts[0])
                line = far[2]
        if best is None:  # più grande dell'immagine: nell'angolo
            best = (0, 0, 0, *size(tag, fonts[-1]), fonts[-1])
        _, x, y, lw, lh, font = best[:6]
        taken[y:y + lh, x:x + lw] = True
        if line:
            lines.append(line)
            sx, sy, cx, cy = line
            steps = max(abs(cx - sx), abs(cy - sy), 1)
            taken[np.linspace(sy, cy, steps + 1).round().astype(int),
                  np.linspace(sx, cx, steps + 1).round().astype(int)] = True
        labels.append((tag, font, x, y, lw, lh))
        placed[i] = (n, (x0, y0, x1, y1), (x, y, x + lw - 1, y + lh - 1), line)
    for line in lines:  # prima le linee, poi i numeri sopra
        draw.line(line, fill=_MARK_RED, width=1)
    for tag, font, x, y, lw, lh in labels:
        left, top, _, _ = draw.textbbox((0, 0), tag, font=font)
        draw.rectangle((x, y, x + lw - 1, y + lh - 1), fill=_MARK_RED)
        draw.text((x + 2 - left, y + 2 - top), tag, fill="white", font=font)
    return [placed[i] for i in range(len(marks))]


def vision_image(snap: Snapshot) -> tuple[Image.Image, Image.Image, list]:
    """L'immagine della finestra come la riceve la vista: rimpicciolita a VISION_WIDTH, con i
    riquadri e i numeri dei controlli. Restituisce (pulita, con i numeri, dove sono i numeri)."""
    w = snap.rect
    img = ocr.grab(w).convert("RGB")
    # Prima si rimpicciolisce, poi si disegnano i numeri: così restano leggibili anche
    # quando la finestra è molto più larga dell'immagine mandata.
    k = min(1.0, VISION_WIDTH / max(1, img.width))
    if k < 1:
        img = img.resize((VISION_WIDTH, round(img.height * k)), Image.LANCZOS)
    marks = []
    for c in snap.controls[:250]:
        r = tuple(round(v * k) for v in (c.rect[0] - w[0], c.rect[1] - w[1], c.rect[2] - w[0], c.rect[3] - w[1]))
        if r[2] > 0 and r[3] > 0 and r[0] < img.width and r[1] < img.height:
            marks.append((c.id, r))
    clean = img.copy()
    return clean, img, _draw_marks(img, marks)


@tool("Guarda la finestra attiva come un'immagine e risponde a una domanda su quello che si vede. Serve quando "
      "leggi_schermo e leggi_testo non bastano: finestre remote, icone senza nome, caselle spuntate, tabelle, "
      "grafici, o per capire lo stato di una schermata. Sull'immagine controlli e scritte hanno il loro numero [N].",
      domanda="cosa vuoi sapere della schermata (es. 'quali ticket ci sono e con quante ore?', 'come si salva?')")
def guarda_schermo(domanda: str) -> str:
    import base64
    import io

    from . import llm, provider

    snap = capture()
    _, img, _ = vision_image(snap)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    t0 = time.monotonic()
    r = provider.crea(
        llm.client("vista").with_options(timeout=90), "vista", **provider.argomenti("vista", 3000),
        messages=[{"role": "system", "content": _VISION_SYSTEM},
                  {"role": "user", "content": [{"type": "text", "text": f"Finestra «{snap.title}». {domanda}"},
                                               {"type": "image_url", "image_url": {"url": url}}]}])
    answer = re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S).strip()
    log.info("Visto «%s» in %.1fs: %s", snap.title, time.monotonic() - t0, answer[:300])
    return f"Guardando «{snap.title}»: {answer or 'non sono riuscito a capire la schermata'}"


@tool("Clicca un controllo della finestra. Usa il numero [N] visto con leggi_schermo o nell'Effetto "
      "dell'ultima azione; solo se non ce l'hai descrivi il controllo a parole con obiettivo, mettendo il "
      "nome esatto tra «». Per scrivere in un campo: prima clicca il campo, poi scrivi_testo.",
      rischioso=_dangerous, numero="numero [N] del controllo",
      obiettivo="in alternativa al numero: il controllo descritto a parole, es. 'pulsante «Invia»'")
def clicca(numero: int = 0, obiettivo: str = "") -> str:
    import win32gui

    args = {"numero": numero, "obiettivo": obiettivo}
    if not _numero(args) and not obiettivo:
        return "Dimmi il numero del controllo (da leggi_schermo) o descrivilo con obiettivo"
    title, c, note = _target(args)
    if not c:
        return note
    key, moved = _where.get(c.id), ""
    if key and win32gui.GetForegroundWindow() != key[0]:
        bring_to_front(key[0])  # il controllo è in un'altra finestra: prima la si mostra
        time.sleep(0.4)
        if win32gui.GetForegroundWindow() != key[0]:
            return f"Non riesco a portare in primo piano «{title}»: non ho cliccato"
        moved = f" (ho riportato in primo piano «{title}»)"
        # Con la finestra davanti si ricontrolla che il controllo ci sia ancora, nello stesso posto:
        # una scritta vista prima potrebbe ora essere coperta da un'altra schermata.
        title, again, note = _by_number(c.id)
        if not again or (again.kind, again.name) != (c.kind, c.name):
            return note or f"Al posto di [{c.id}] {c.label()} ora c'è altro: rileggi lo schermo"
        c = again
    _resolved.pop((obiettivo, win32gui.GetForegroundWindow()), None)
    how = _click(c)
    log.info("Cliccato [%d] %s (%s)", c.id, c.label(), how)
    return f"Cliccato [{c.id}] {c.label()} in «{title}»{moved}"
