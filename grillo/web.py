# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Pagine web per il lettore di schermo (fase C): modalità di navigazione in Edge e Chrome.

Dentro una pagina le lettere non vanno al browser ma al lettore, come in NVDA: H il titolo
successivo, K il collegamento, F il campo, T la tabella, D il punto di riferimento, con Maiuscolo
all'indietro; frecce su e giù per scorrere la pagina un elemento alla volta; Invio per attivare.
Quando il focus entra in un campo si passa da soli alla modalità di scrittura, e i tasti tornano
alla pagina.

Leggere l'albero di una pagina costa (misurato: circa mezzo millisecondo a elemento, un secondo
per 2000 elementi), quindi non si fa a ogni tasto: la pagina si legge una volta, in un thread a
parte, e i tasti cercano in quell'indice. L'indice si rifà quando cambia il titolo della finestra
e, se è vecchio, dopo ogni tasto: il tasto risponde subito con quello che c'è.

Una pagina nuova si legge in due passi. Quasi tutto il tempo è della domanda unica al browser
(FindAllBuildCache: 400-900 ms in Edge, circa un secondo in Chrome per 2000 elementi; il ciclo in
Python ne pesa 150-200), e quella domanda non si può fermare a metà. Il primo passo legge allora
solo l'inizio della pagina con il TreeWalker, un elemento per domanda (più caro a elemento, ma si
ferma quando vuole): i tasti funzionano dopo 0,1-0,3 s invece di 0,4-1,3 (tools/measure_page.py,
a freddo). Il secondo passo è la lettura di sempre, e il suo indice prende il posto del primo
restando sullo stesso elemento; mentre lo si legge il browser risponde alle altre domande. Un tasto
che arriva in fondo all'indice parziale aspetta il resto invece di dire «non ce ne sono altri».
Una pagina corta il primo passo la legge tutta, e basta quello. Quando l'indice si rilegge per la
stessa pagina il primo passo non serve: c'è già quello vecchio.
"""

import ctypes
import logging
import queue
import threading
import time
from typing import Callable

from . import events
from .i18n import _, ngettext
from .settings import read
from .keys import VK

log = logging.getLogger("grillo.web")
user32 = ctypes.WinDLL("user32", use_last_error=True)

BROWSER = {"msedge.exe", "chrome.exe"}
OLD_VALUE = read("web.rileggi_dopo")  # secondi dopo i quali, a un tasto, l'indice si rifà (in sottofondo)
MINE = 1.5       # secondi entro cui un focus sull'elemento appena raggiunto è opera del lettore
FIRST_COUNT = 200     # elementi letti dal primo passo: più della prima schermata, per i primi tasti
FIRST_STEP = 0.2  # secondi al massimo per il primo passo, anche se non è arrivato a PRIMI
# Secondi per cui un tasto arrivato in fondo all'indice parziale aspetta il resto. Un altro tasto o
# il focus che si sposta lo annullano già; questo è solo un limite di buon senso.
WAIT = 30.0

_NO_HEADING = 80050  # HeadingLevel: 80050 nessuno, 80051 livello 1, ...
_PROPERTIES = {"rid": 30000, "nome": 30005, "tipo": 30003, "titolo": 30173, "rif": 30157, "aria": 30101,
              "tab": 30009}
_DOCUMENT, _TEXT, _LINE, _TABLE, _FIELD, _COMBO_BOX = 50030, 50020, 50029, 50036, 50004, 50003
_LINK, _BUTTON, _CHECKBOX, _RADIO, _IMAGE, _LIST = 50005, 50000, 50002, 50013, 50006, 50008
# Elementi che per funzionare vogliono le frecce o le lettere: arrivandoci con Tab si scrive.
_WRITES = {_FIELD, _COMBO_BOX, _LIST, 50007, 50015, 50016, 50019, 50011, 50024, _RADIO}
_WITH_STATE = {_FIELD, _COMBO_BOX, _CHECKBOX, _RADIO}  # il loro annuncio dipende da com'è adesso


def _reference(ref: int, aria: str) -> str:
    """Come si dice il punto di riferimento di una voce: dal tipo di UI Automation, se no dal ruolo ARIA."""
    by_kind = {80001: _("form"), 80002: _("main"), 80003: _("navigation"), 80004: _("search")}
    by_aria = {"contentinfo": _("footer"), "banner": _("page header"), "complementary": _("complementary"),
                "region": _("region"), "form": _("form"), "search": _("search")}
    return by_kind.get(ref) or by_aria.get(aria, "")


def _per_level(n: int) -> Callable[[], str]:
    return lambda: _("more level {level} headings").format(level=n)


# tasto -> (come si dice «non ce ne sono altri», condizione sulla voce dell'indice); il testo si
# traduce quando serve, non all'importazione
WHICH: dict[int, tuple[Callable[[], str], Callable]] = {
    VK["h"]: (lambda: _("more headings"), lambda v: v.level > 0),
    VK["k"]: (lambda: _("more links"), lambda v: v.kind == _LINK),
    VK["f"]: (lambda: _("more fields"), lambda v: v.kind in _WITH_STATE),
    VK["e"]: (lambda: _("more edit fields"), lambda v: v.kind == _FIELD),
    VK["b"]: (lambda: _("more buttons"), lambda v: v.kind == _BUTTON),
    VK["x"]: (lambda: _("more check boxes"), lambda v: v.kind == _CHECKBOX),
    VK["c"]: (lambda: _("more combo boxes"), lambda v: v.kind == _COMBO_BOX),
    VK["r"]: (lambda: _("more radio buttons"), lambda v: v.kind == _RADIO),
    VK["t"]: (lambda: _("more tables"), lambda v: v.kind == _TABLE),
    VK["d"]: (lambda: _("more landmarks"), lambda v: v.ref != 0),
    VK["g"]: (lambda: _("more images"), lambda v: v.kind == _IMAGE),
    VK["l"]: (lambda: _("more lists"), lambda v: v.kind == _LIST),
    **{VK[str(n)]: (_per_level(n), lambda v, n=n: v.level == n) for n in range(1, 7)},
}
_UP, _DOWN, _LEFT, _RIGHT, _ENTER, _SPACE, _ESC = (VK["su"], VK["giu"], VK["sinistra"], VK["destra"],
                                                         VK["invio"], VK["spazio"], VK["esc"])
# (con Ctrl+Alt, tasto): quello che il lettore si prende in una pagina, nelle due modalità
_NAVIGATION_KEYS = frozenset({(False, vk) for vk in (*WHICH, _UP, _DOWN, _ENTER, _SPACE)}
                               | {(True, vk) for vk in (_UP, _DOWN, _LEFT, _RIGHT)})
_TYPING_KEYS = frozenset({(False, _ESC)})


class Entry:
    """Una voce dell'indice: un elemento della pagina con quel poco che serve a cercarlo e a dirlo."""
    __slots__ = ("el", "rid", "name", "kind", "level", "ref", "aria", "tab")


class Index:
    def __init__(self, hwnd: int, title: str):
        # ms: quanto si è aspettato prima di poter usare i tasti (con due passi, il primo);
        # ms_tutto: quanto è costato leggere tutta la pagina (con due passi, la somma; 0 se non si sa ancora).
        self.hwnd, self.title, self.when, self.ms, self.ms_total = hwnd, title, time.perf_counter(), 0.0, 0.0
        self.voices: list[Entry] = []
        self.by_rid: dict[tuple, int] = {}
        self.doc_rid: tuple = ()
        self.complete = True  # False: solo l'inizio della pagina (il primo passo), il resto sta arrivando


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value.strip()


_open_request = None


def _cache():
    global _open_request
    if _open_request is None:
        r = events.uia().CreateCacheRequest()
        for pid in _PROPERTIES.values():
            r.AddProperty(pid)
        _open_request = r
    return _open_request


def _rid(value) -> tuple:
    try:
        return tuple(int(x) for x in value) if value is not None else ()
    except (TypeError, ValueError):
        return ()


def _add(index: Index, el) -> None:
    """Un elemento letto con la cache di _PROPRIETA, in fondo all'indice."""
    value = {}
    for name, pid in _PROPERTIES.items():
        try:
            value[name] = el.GetCachedPropertyValue(pid)
        except Exception:
            value[name] = None
    v = Entry()
    v.el, v.rid = el, _rid(value["rid"])
    v.name = " ".join(str(value["nome"] or "").split())
    v.kind, v.aria, v.tab = value["tipo"], str(value["aria"] or ""), bool(value["tab"])
    title = value["titolo"] if isinstance(value["titolo"], int) else _NO_HEADING
    v.level = title - _NO_HEADING if _NO_HEADING < title <= _NO_HEADING + 9 else 0
    v.ref = value["rif"] if isinstance(value["rif"], int) else 0
    index.by_rid[v.rid] = len(index.voices)
    index.voices.append(v)


def _document(u, index: Index):
    doc = u.ElementFromHandle(index.hwnd).FindFirst(4, u.CreatePropertyCondition(30003, _DOCUMENT))
    if doc:
        index.doc_rid = _rid(doc.GetRuntimeId())
    return doc


def build(hwnd: int) -> Index | None:
    """Legge tutta la pagina della finestra. Lento (vedi in cima): va chiamato fuori dal thread del lettore."""
    try:
        u = events.uia()
        index = Index(hwnd, window_title(hwnd))
        t0 = time.perf_counter()
        doc = _document(u, index)
        if not doc:
            return None
        found_ones = doc.FindAllBuildCache(4, u.CreateTrueCondition(), _cache())
        for i in range(found_ones.Length):
            _add(index, found_ones.GetElement(i))
        index.ms = index.ms_total = (time.perf_counter() - t0) * 1000
        index.when = time.perf_counter()
        return index
    except Exception as e:
        log.info("Pagina non letta nella finestra %s: %s", hwnd, e)
        return None


def build_start(hwnd: int, amount: int = FIRST_COUNT, seconds: float = FIRST_STEP) -> Index | None:
    """Il primo passo: i primi elementi della pagina, nello stesso ordine di costruisci (quello del
    documento, nella vista dei controlli), letti con il TreeWalker una domanda al browser per volta.
    Si ferma a `quanti` elementi o dopo `secondi`: allora l'indice ha completo=False. Se arriva in
    fondo alla pagina prima, l'indice è completo e il secondo passo non serve."""
    try:
        u = events.uia()
        index = Index(hwnd, window_title(hwnd))
        t0 = time.perf_counter()
        doc = _document(u, index)
        if not doc:
            return None
        w, c, t1 = u.ControlViewWalker, _cache(), time.perf_counter()
        # giu: quanti livelli sotto il documento si è. Tornati a zero, la pagina è finita: non si
        # confronta con il documento a ogni risalita, e non si esce mai nell'interfaccia del browser.
        el, down = w.GetFirstChildElementBuildCache(doc, c), 1
        while el:
            n = len(index.voices)
            # Almeno un elemento: un indice vuoto vuol dire «la pagina non c'è ancora» (vedi _con_pazienza).
            if n >= amount or (n and time.perf_counter() - t1 > seconds):
                index.complete = False
                break
            _add(index, el)
            child = w.GetFirstChildElementBuildCache(el, c)
            if child:
                el, down = child, down + 1
                continue
            while True:  # niente figli: il fratello dopo, o quello del primo antenato che ne ha uno
                sibling = w.GetNextSiblingElementBuildCache(el, c)
                if sibling:
                    el = sibling
                    break
                down -= 1
                if down == 0:
                    el = None
                    break
                el = w.GetParentElementBuildCache(el, c)
                if not el:  # l'elemento non c'è più: il resto lo legge il secondo passo
                    index.complete = False
                    break
        index.ms = (time.perf_counter() - t0) * 1000
        if index.complete:
            index.ms_total = index.ms
        index.when = time.perf_counter()
        return index
    except Exception as e:
        log.info("Inizio della pagina non letto nella finestra %s: %s", hwnd, e)
        return None


def _with_patience(read: Callable[[], Index | None]) -> Index | None:
    """I browser accendono l'accessibilità alla prima domanda, e una pagina appena aperta non c'è
    ancora: la risposta arriva dopo (misurato: 0,1-0,8 s). Si riprova spesso, per un paio di secondi
    in tutto: un tentativo a vuoto costa pochi millisecondi."""
    index = read()
    for __ in range(24):
        if index is not None and index.voices:
            break
        time.sleep(0.1)
        index = read()
    return index


def _readable(voices: list[Entry], i: int) -> bool:
    """Quello su cui si fermano le frecce: tutto ciò che ha qualcosa da dire, una volta sola."""
    v = voices[i]
    if v.ref:
        return True
    if not v.name or (v.kind == _LINE and v.aria == "row"):
        return False
    if v.kind == _TEXT:
        # L'etichetta scritta accanto a un campo e la didascalia di una tabella: le dice già l'elemento.
        neighbors = [voices[j] for j in (i - 1, i + 1) if 0 <= j < len(voices)]
        if any(o.name == v.name and o.kind != _TEXT for o in neighbors):
            return False
    return True


class Page:
    """Lo stato della navigazione nella pagina che si ha davanti. Tutto nel thread del lettore,
    tranne la lettura dell'indice, che ha il suo thread e avvisa con accoda(("indice", ...))."""

    def __init__(self, voice, keys, phrase: Callable[[dict], str], roles: dict, queue_up: Callable):
        self.voice, self.keys, self.phrase, self.roles, self.queue_up = voice, keys, phrase, roles, queue_up
        self.index: Index | None = None
        self.cursor = -1          # la voce dell'indice dove si è arrivati (-1: da nessuna parte)
        self.inside = False        # il focus è nella pagina (non nella barra del browser)
        self.typing = False
        self._a_mano = False       # la modalità è stata scelta con il tasto: il focus non la cambia
        self._mine: tuple[tuple, float] = ((), 0.0)  # elemento a cui il lettore ha dato il focus, e quando
        self._focus_rid: tuple = ()  # l'elemento che aveva il focus all'ultima occhiata
        self._requests: queue.Queue = queue.Queue()
        self._in_progress = False     # una lettura è in corso: vale fino all'indice completo (o a None)
        # Con l'indice parziale: quello che aspetta il resto della pagina (indice, quando, cosa rifare
        # quando arriva), e la lettura di Grillo+A da continuare (rid dell'ultima voce detta, quante ancora).
        self._suspended: tuple[Index, float, Callable] | None = None
        self._resume: tuple[tuple, int] | None = None
        threading.Thread(target=self._reads, name="pagina", daemon=True).start()

    # --- l'indice ------------------------------------------------------------------------------

    def _reads(self) -> None:
        while True:
            hwnd, first = self._requests.get()
            while not self._requests.empty():  # conta solo l'ultima richiesta
                hwnd, first = self._requests.get()
            index = begin = None
            try:
                if first:
                    # Pagina nuova: prima l'inizio, perché i tasti funzionino subito (vedi in cima).
                    begin = _with_patience(lambda: build_start(hwnd))
                    if begin is None or begin.complete:
                        index, begin = begin, None  # niente pagina, o pagina corta già letta tutta
                    else:
                        self.queue_up(("indice", hwnd, begin))
                if index is None and (begin is not None or not first):
                    index = _with_patience(lambda: build(hwnd))
                    if index is not None and begin is not None:
                        index.ms, index.ms_total = begin.ms, begin.ms + index.ms
            except Exception:
                log.exception("Errore leggendo la pagina della finestra %s", hwnd)
                index = None
            if index is None:
                log.info("Nessuna pagina leggibile nella finestra %s", hwnd)
            self.queue_up(("indice", hwnd, index))  # sempre: chiude la lettura (_in_corso)

    def _request(self, hwnd: int) -> None:
        if not self._in_progress:
            self._in_progress = True
            old_value = self.index
            first = old_value is None or old_value.hwnd != hwnd or old_value.title != window_title(hwnd)
            self._requests.put((hwnd, first))

    def ready_flag(self, hwnd: int, index: Index | None, focus: dict | None) -> None:
        """È arrivato un indice nuovo: solo l'inizio della pagina (completo False, e allora la
        lettura continua), tutta la pagina, o None (la pagina non si legge)."""
        partial = index is not None and not index.complete
        if not partial:
            self._in_progress = False
        if index is None or hwnd != user32.GetForegroundWindow():
            if not partial:
                self._suspended = self._resume = None
            return
        if window_title(hwnd) != index.title:
            if not partial:
                self._suspended = self._resume = None
                self._request(hwnd)  # nel frattempo la pagina è cambiata
            return  # (con l'inizio si aspetta il resto: a quel punto si rilegge)
        old_value = self.index
        same_word = bool(old_value) and old_value.hwnd == hwnd and old_value.title == index.title
        if partial and same_word and old_value.complete:
            return  # c'è già tutta la pagina (anche se vecchia): l'inizio non serve
        if same_word and 0 <= self.cursor < len(old_value.voices):
            # Stessa pagina riletta, o completata dopo l'inizio: si resta sullo stesso elemento.
            self.cursor = index.by_rid.get(old_value.voices[self.cursor].rid, min(self.cursor, len(index.voices) - 1))
        else:
            self.cursor = -1
        self.index = index
        if partial:
            log.info("Pagina «%s»: i primi %d elementi in %.0f ms", index.title[:60], len(index.voices), index.ms)
        else:
            log.info("Pagina «%s»: %d elementi in %.0f ms (tutta in %.0f ms)", index.title[:60],
                     len(index.voices), index.ms, index.ms_total)
        if focus:
            self._evaluate(focus)  # (se il focus è andato altrove, qui si scordano tasto e lettura in attesa)
        if partial:
            return
        suspended, resume = self._suspended, self._resume
        self._suspended = self._resume = None
        if not same_word:
            return
        # La pagina è completa: quello che aspettava il resto riparte (se nel frattempo non si è fatto altro).
        if suspended and suspended[0].hwnd == hwnd and suspended[0].title == index.title \
                and time.perf_counter() - suspended[1] < WAIT:
            suspended[2]()
        elif resume and self.voice.speak():
            after = index.by_rid.get(resume[0])
            if after is not None:
                for i in [i for i in range(after + 1, len(index.voices)) if _readable(index.voices, i)][:resume[1]]:
                    self.voice.say(self._spoken(index.voices[i]), interrupt=False)

    def outside(self) -> None:
        self.inside, self._a_mano, self._focus_rid = False, False, ()
        self._suspended = self._resume = None
        self.keys.quick_ones = None

    def _keys(self) -> None:
        self.keys.quick_ones = None if not self.inside else _TYPING_KEYS if self.typing else _NAVIGATION_KEYS

    def _evaluate(self, d: dict) -> bool:
        """Dove sta il focus rispetto alla pagina, e in che modalità si è. True se il focus ce l'ha
        messo il lettore navigando (allora è già stato detto)."""
        index, rid = self.index, _rid(d.get("rid"))
        mine = bool(rid) and rid == self._mine[0] and time.perf_counter() - self._mine[1] < MINE
        before = (self.inside, self.typing)
        pos = index.by_rid.get(rid) if rid else None
        self.inside = pos is not None or (bool(rid) and rid == index.doc_rid)
        # Cursore e modalità si rivedono solo quando il focus va davvero su un altro elemento. Il
        # lettore guarda il focus anche dopo ogni tasto: se ogni volta riportasse lì il cursore, le
        # frecce ripartirebbero dal focus invece che da dove si è arrivati; e lo stesso campo che
        # cambia valore non deve riportare in scrittura chi ne è uscito con Esc.
        moved = rid != self._focus_rid
        if index.complete or self.inside:
            # Con solo l'inizio della pagina, un focus che non c'è forse è più avanti: lo si guarda
            # di nuovo, come nuovo, quando arriva tutta la pagina.
            self._focus_rid = rid
        if moved and not mine:
            self._suspended = self._resume = None  # il focus è andato altrove: il tasto in attesa non vale più
        if pos is not None and moved and not mine:
            self.cursor = pos
        if self.inside and moved and not mine and not self._a_mano:
            self.typing = d.get("tipo") in _WRITES
        self._keys()
        if self.inside and before[0] and before[1] != self.typing:
            self.voice.say(_("focus mode") if self.typing else _("browse mode"), interrupt=False)
        return mine

    def on_focus(self, d: dict, window: int) -> bool:
        """Chiamata ogni volta che il lettore guarda il focus in un browser (moduli/web.py). True se l'annuncio va
        saltato (vedi _valuta)."""
        index = self.index
        if index is None or index.hwnd != window or index.title != window_title(window):
            self.outside()
            self.index, self.cursor = None, -1
            self._request(window)
            return False
        mine = self._evaluate(d)
        if not self.inside and time.perf_counter() - index.when > 1.0:
            self._request(window)  # un elemento che l'indice non conosce: forse la pagina è cambiata
        return mine

    # --- i tasti -------------------------------------------------------------------------------

    def _announcement(self, v: Entry) -> str:
        if v.level:
            return _("{name}, heading level {level}").format(name=v.name, level=v.level)
        if v.ref:
            which_one = _reference(v.ref, v.aria)
            return ", ".join(p for p in (v.name, which_one, _("landmark")) if p)
        if v.kind in _WITH_STATE:
            try:  # una domanda al browser (5-30 ms): il valore e la spunta sono quelli di adesso
                return self.phrase(events.describe(v.el.BuildUpdatedCache(events.cache())))
            except Exception:
                pass
        if v.kind == _TABLE:
            try:
                lines, columns = v.el.GetCurrentPropertyValue(30062), v.el.GetCurrentPropertyValue(30063)
                if lines and columns:
                    if columns == 1:
                        spoken = ngettext("{name}, table, {n} row, 1 column", "{name}, table, {n} rows, 1 column", lines)
                    else:
                        spoken = ngettext("{name}, table, {n} row, {columns} columns",
                                         "{name}, table, {n} rows, {columns} columns", lines)
                    return spoken.format(name=v.name, n=lines, columns=columns).lstrip(", ")
            except Exception:
                pass
        return ", ".join(p for p in (v.name, self.roles.get(v.kind, "")) if p) or _("unnamed item")

    def _arrive(self, pos: int, t: float, text: str | None = None) -> None:
        v = self.index.voices[pos]
        self.cursor = pos
        self.voice.say(text or self._announcement(v), since=t)
        # Dopo la voce, non prima: il focus segue il cursore (così Tab riparte da qui e la pagina
        # scorre), ma è una domanda al browser e non deve ritardare il suono.
        try:
            if v.tab:
                self._mine = (v.rid, time.perf_counter())
                v.el.SetFocus()
            else:
                from comtypes.gen.UIAutomationClient import IUIAutomationScrollItemPattern

                scroll = v.el.GetCurrentPattern(10017)
                if scroll:
                    scroll.QueryInterface(IUIAutomationScrollItemPattern).ScrollIntoView()
        except Exception as e:
            log.debug("Focus non spostato su «%s»: %s", v.name[:40], e)

    def _find(self, applies: Callable[[int], bool], back: bool) -> int | None:
        n = len(self.index.voices)
        turn = range(self.cursor - 1, -1, -1) if back else range(self.cursor + 1, n)
        return next((i for i in turn if applies(i)), None)

    def quick(self, ctrl_alt: bool, shift: bool, vk: int, t: float) -> object | None:
        """Un tasto preso dal lettore dentro una pagina. Restituisce l'elemento da attivare, se il
        tasto era Invio o Spazio: l'attivazione e il suo esito li dice il lettore."""
        self._suspended = self._resume = None  # un tasto nuovo prende il posto di quello in attesa
        index = self._in_front()
        if index is None:
            return None
        if vk == _ESC:
            self.typing, self._a_mano = False, False
            self._keys()
            self.voice.say(_("browse mode"), since=t)
            return None
        if self._changed(index, t):
            return None
        voices = index.voices
        to_activate = None
        if ctrl_alt:
            self._table(vk, t)
        elif vk in (_ENTER, _SPACE):
            v = voices[self.cursor] if 0 <= self.cursor < len(voices) else None
            if v is not None and v.kind in (_FIELD, _COMBO_BOX):
                self.typing, self._a_mano = True, False
                self._keys()
                self._mine = (v.rid, time.perf_counter())
                try:
                    v.el.SetFocus()
                except Exception:
                    pass
                self.voice.say(_("focus mode"), since=t)
            else:
                to_activate = v.el if v is not None else events.focus_element()
        elif vk in (_UP, _DOWN):
            pos = self._find(lambda i: _readable(voices, i), vk == _UP)
            if pos is not None:
                self._arrive(pos, t)
            elif vk == _DOWN and not index.complete:
                self._wait_for(index, t, lambda: self.quick(ctrl_alt, shift, vk, t))
            else:
                self.voice.say(_("Start of page") if vk == _UP else _("End of page"), since=t)
        elif vk in WHICH:
            self.go_kind(vk, shift, t)
        self._if_stale(index)
        return to_activate

    # I controlli di rapido, che valgono anche per il rotore (dal_rotore).
    def _in_front(self) -> Index | None:
        """L'indice, se è della finestra in primo piano; altrimenti si esce dalla pagina."""
        index = self.index
        if index is None or user32.GetForegroundWindow() != index.hwnd:
            self.outside()
            return None
        return index

    def _changed(self, index: Index, t: float) -> bool:
        """Il titolo della finestra è cambiato (si è andati a un'altra pagina): l'indice non vale più."""
        if window_title(index.hwnd) == index.title:
            return False
        self.voice.say(_("Page loading"), since=t)
        self.index, self.cursor = None, -1
        self.outside()
        self._request(index.hwnd)
        return True

    def _if_stale(self, index: Index) -> None:
        if time.perf_counter() - index.when > OLD_VALUE:
            self._request(index.hwnd)

    def from_rotor(self, vk_kind: int, back: bool, t: float) -> None:
        """Il rotore su un tipo (titoli, collegamenti...): come il tasto, con gli stessi controlli della pagina."""
        self._suspended = self._resume = None
        index = self._in_front()
        if index is None or self._changed(index, t):
            return
        self.go_kind(vk_kind, back, t)
        self._if_stale(index)

    def go_kind(self, vk_kind: int, back: bool, t: float) -> None:
        """Al prossimo (o al precedente) elemento di un tipo: il tasto di QUALI (H, K, ...), o il rotore.
        In avanti, oltre la parte della pagina già letta, aspetta il resto invece di dire «non ci sono»."""
        self._suspended = self._resume = None
        index = self.index
        others, applies = WHICH[vk_kind]
        pos = self._find(lambda i: applies(index.voices[i]), back)
        if pos is not None:
            self._arrive(pos, t)
        elif not back and not index.complete:
            self._wait_for(index, t, lambda: self.go_kind(vk_kind, back, t))
        else:
            self.voice.say(_("There are no {things} {where}").format(
                things=others(), where=_("above") if back else _("below")), since=t)

    def _wait_for(self, index: Index, t: float, redo: Callable[[], object]) -> None:
        """Si è arrivati in fondo all'indice parziale: all'indietro c'è tutto (l'indice parziale è
        l'inizio della pagina), in avanti il resto deve ancora arrivare. Il tasto si rifà allora
        quando arriva (vedi pronto), invece di dire «non ce ne sono altri»."""
        self._suspended = (index, t, redo)
        self.voice.say(_("Reading the rest of the page"), since=t)
        self._request(index.hwnd)  # di solito la lettura è già in corso, e allora non fa niente

    def change(self) -> None:
        """Tasto Grillo + Spazio: da navigazione a scrittura e ritorno, a mano."""
        if not self.inside:
            self.voice.say(_("There is no web page here"))
            return
        self._suspended = self._resume = None
        self.typing, self._a_mano = not self.typing, True
        self._keys()
        self.voice.say(_("focus mode") if self.typing else _("browse mode"))

    def _spoken(self, v: Entry) -> str:
        """Come _annuncio, ma senza domande al browser: per leggere o mandare via tutta la pagina."""
        if v.level or v.ref:
            return self._announcement(v)
        return ", ".join(p for p in (v.name, self.roles.get(v.kind, "")) if p)

    def text(self, hwnd: int) -> str:
        """Il testo della pagina di quella finestra, un elemento per riga. Vuoto se non è stata letta
        tutta: con solo l'inizio, chi chiede (understand.py) fa meglio a prendere il testo per altre vie."""
        index = self.index
        if index is None or index.hwnd != hwnd or not index.complete:
            return ""
        return "\n".join(self._spoken(index.voices[i]) for i in range(len(index.voices)) if _readable(index.voices, i))

    def read_from_here(self) -> bool:
        """Legge la pagina dal cursore in poi. False se non si è in navigazione: decide il lettore."""
        if not self.inside or self.typing or self.index is None:
            return False
        self._suspended = self._resume = None
        index, amount = self.index, 500
        voices = index.voices
        to_say = [i for i in range(max(self.cursor, 0), len(voices)) if _readable(voices, i)][:amount]
        if not to_say:
            if index.complete:
                self.voice.say(_("End of page"))
            else:  # con solo l'inizio della pagina, si ricomincia quando arriva il resto
                self._wait_for(index, time.perf_counter(), self.read_from_here)
            return True
        for n, i in enumerate(to_say):
            self.voice.say(self._spoken(voices[i]), interrupt=n == 0)
        if not index.complete and len(to_say) < amount:
            # Con solo l'inizio della pagina, il resto si mette in coda quando arriva, se intanto la
            # lettura non è stata interrotta (vedi pronto).
            self._resume = (voices[to_say[-1]].rid, amount - len(to_say))
        return True

    # --- tabelle: Ctrl+Alt+frecce --------------------------------------------------------------

    def _table(self, vk: int, t: float) -> None:
        from comtypes.gen import UIAutomationClient as U

        voices = self.index.voices
        if not 0 <= self.cursor < len(voices):
            self.voice.say(_("You are not in a table"), since=t)
            return
        u, el = events.uia(), voices[self.cursor].el
        try:
            if voices[self.cursor].kind == _TABLE:
                grid = el.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
                line, column, motion = 0, 0, (0, 0)
            else:
                cell = None
                for __ in range(6):  # la cella è l'elemento stesso o uno dei suoi contenitori
                    if el is None:
                        break
                    schema = el.GetCurrentPattern(10007)
                    if schema:
                        cell = schema.QueryInterface(U.IUIAutomationGridItemPattern)
                        break
                    el = u.ControlViewWalker.GetParentElement(el)
                if cell is None:
                    self.voice.say(_("You are not in a table"), since=t)
                    return
                line, column = cell.CurrentRow, cell.CurrentColumn
                grid = cell.CurrentContainingGrid.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
                motion = {_UP: (-1, 0), _DOWN: (1, 0), _LEFT: (0, -1), _RIGHT: (0, 1)}[vk]
            line, column = line + motion[0], column + motion[1]
            if not (0 <= line < grid.CurrentRowCount and 0 <= column < grid.CurrentColumnCount):
                self.voice.say(_("Table edge"), since=t)
                return
            new_one = grid.GetItem(line, column)
            parts = []
            if motion[1] and line > 0:  # cambiando colonna si dice prima di che colonna si tratta
                head = grid.GetItem(0, column)
                if head and (head.CurrentAriaRole or "") == "columnheader":
                    parts.append(self._text(head))
            parts.append(self._text(new_one) or _("empty cell"))
            parts.append(_("column {number}").format(number=column + 1) if motion[1]
                         else _("row {number}").format(number=line + 1) if motion[0]
                         else _("row {row}, column {column}").format(row=line + 1, column=column + 1))
            pos = self.index.by_rid.get(_rid(new_one.GetRuntimeId()))
            if pos is not None:
                self.cursor = pos
            self.voice.say(", ".join(p for p in parts if p), since=t)
        except Exception as e:
            log.info("Tabella non letta: %s", e)
            self.voice.say(_("I can't read the table"), since=t)

    @staticmethod
    def _text(el) -> str:
        name = " ".join((el.CurrentName or "").split())
        if name:
            return name
        inside = el.FindAll(4, events.uia().CreateTrueCondition())
        chunks = [" ".join((inside.GetElement(i).CurrentName or "").split()) for i in range(min(inside.Length, 20))]
        return " ".join(dict.fromkeys(p for p in chunks if p))
