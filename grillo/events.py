# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Eventi di Windows per il lettore di schermo: chi ha il focus, com'è fatto, cosa dicono le app.

- Segnali: gli eventi classici di Windows (WinEvent). Dicono solo «il focus è cambiato» o «qui è
  cambiato qualcosa», ma arrivano 2-5 ms dopo il tasto. Sono loro a far partire la lettura.
- L'elemento si descrive poi con UI Automation (focus_ora: circa 10 ms).
- Annunci: notifiche delle applicazioni, aree vive e notifiche di Windows, da UI Automation.

Questo modulo vale per il processo del lettore, non per l'assistente: imposta COM multithread
per tutto il processo (vedi sotto).
"""

import ctypes
import logging
import queue
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

from . import focus, menu, lines

# comtypes e pythoncom, quando vengono caricati, inizializzano COM sul thread che li carica, e di
# norma in modalità «apartment»: lì gli eventi di UI Automation arrivano solo se il thread smaltisce
# messaggi. I thread del lettore aspettano su code, quindi gli eventi non arrivavano mai (e senza
# errori: l'iscrizione riesce). Con questo valore, letto da entrambe le librerie, ogni thread nasce
# multithread e gli eventi arrivano sui thread di COM. Va impostato prima di caricarle.
sys.coinit_flags = 0  # COINIT_MULTITHREADED

log = logging.getLogger("grillo.events")

# Millisecondi oltre i quali UI Automation smette di aspettare un'app: per collegarsi e per ogni domanda.
# Tanti da non tagliare le letture lunghe di un'app sana (tutta la finestra di Esplora file), pochi da
# non lasciare muto il lettore per 20 secondi con un'app bloccata.
CONNECTION_WAIT = 1500
QUESTION_WAIT = 5000

# Coordinate in pixel veri anche con lo schermo scalato, come fa screen.py per l'assistente: senza,
# i rettangoli di UI Automation non combaciano con la cattura dello schermo e l'OCR legge la zona
# sbagliata (misurato al 125%). Va detto a Windows presto, prima di chiedere qualsiasi rettangolo.
try:
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

# Proprietà lette insieme all'elemento. Quelle «c'è il pattern» servono perché una proprietà non
# supportata torna col valore predefinito: senza controllare, ogni elemento sarebbe «non attivata».
PROPERTIES = {
    "nome": 30005, "tipo": 30003, "tipo_locale": 30004, "rect": 30001, "abilitato": 30010,
    "password": 30019, "aiuto": 30013, "classe": 30012, "hwnd": 30020, "pid": 30002,
    "ha_valore": 30043, "valore": 30045, "sola_lettura": 30046,
    "ha_spunta": 30041, "spunta": 30086,
    "ha_espansione": 30028, "espansione": 30070,
    "ha_selezione": 30036, "selezionato": 30079,
    "ha_intervallo": 30033, "intervallo": 30047,
    "posizione": 30152, "quanti": 30153,
    "rid": 30000,  # identificativo dell'elemento: serve a ritrovarlo nell'indice di una pagina web
    "id_auto": 30011,  # AutomationId: stabile tra un avvio e l'altro, serve alle etichette imparate
}
STATUS_BAR = 50017
TEXT_PATTERN, SELECTION_PATTERN = 10014, 10001
COMBO_BOX = 50003
CLASSIC_VALUE = 30093  # il «valore» dell'accessibilità classica (MSAA), visto da UI Automation
_local = threading.local()


_single = None            # l'oggetto UI Automation, uno per tutto il processo
_open_request = None        # la richiesta con cache delle PROPRIETA
_lock = threading.Lock()


def uia():
    """L'oggetto UI Automation, uno solo per tutto il processo (è quello che Microsoft raccomanda).
    Tutti i thread che lo usano sono multithread per COM, quindi lo possono condividere."""
    global _single, _open_request
    if not getattr(_local, "com", False):
        import comtypes

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread già inizializzato in un altro modo: va bene lo stesso
        _local.com = True
    if _single is None:
        with _lock:
            if _single is None:
                import comtypes.client

                comtypes.client.GetModule("UIAutomationCore.dll")
                from comtypes.gen import UIAutomationClient as U

                try:  # la versione con le notifiche (Windows 10 1709 e successivi)
                    new = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation5)
                except Exception:
                    new = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
                try:
                    # Un'app che non risponde non deve lasciare il lettore muto: di suo Windows aspetta
                    # fino a 20 secondi per ogni domanda, poi la domanda fallisce come ogni altro errore.
                    new.ConnectionTimeout = CONNECTION_WAIT
                    new.TransactionTimeout = QUESTION_WAIT
                except Exception:
                    log.info("Tempi massimi di UI Automation non impostati", exc_info=True)
                request = new.CreateCacheRequest()
                for pid in PROPERTIES.values():
                    request.AddProperty(pid)
                _open_request, _single = request, new
    return _single


def cache():
    uia()
    return _open_request


def describe(el) -> dict:
    """Le proprietà di un elemento letto con la cache, in un dizionario semplice (vedi lettore.frase)."""
    d = {}
    for name, pid in PROPERTIES.items():
        try:
            d[name] = el.GetCachedPropertyValue(pid)
        except Exception:
            d[name] = None
    d["nome"] = " ".join(str(d["nome"] or "").split())
    r = d["rect"]
    try:  # arriva come quattro numeri: sinistra, alto, larghezza, altezza
        d["rect"] = tuple(int(v) for v in r) if r is not None else ()
    except (TypeError, ValueError):
        d["rect"] = ()
    return d


_from_list = None     # l'elemento di un evento usato al posto della risposta di Windows perché voce di un elenco aperto
_last_focus = None  # (elemento, finestra in primo piano in quel momento) dell'ultimo evento di focus di UIA


def _in_front() -> int:
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def mark_focus(element, window: int | None = None) -> None:
    """Ricorda l'elemento di un evento di focus di UI Automation (vedi focus.py e Annunci)."""
    global _last_focus
    _last_focus = (element, _in_front() if window is None else window)


def _col_focus():
    """L'elemento che ha il focus, letto con la cache. Dentro una pagina ospitata (WhatsApp) Windows
    risponde col pannello che la ospita: allora vale l'elemento dell'ultimo evento (vedi focus.py)."""
    global _from_list
    _from_list = None
    el = uia().GetFocusedElementBuildCache(cache())
    last = _last_focus
    if last is None:
        return el
    try:
        asked, event = _few(el), _few(last[0])
        if focus.event_is_better(asked, event, last[1], _in_front()):
            return last[0]
        # Un elenco aperto (tendina di Qt 5, menu di un'intestazione): la voce sta solo nell'evento. Vale
        # finché ha ancora il focus: chiuso l'elenco non lo ha più, o non esiste più.
        if (last[1] == _in_front() and focus.item_of_open_list(asked, event)
                and last[0].CurrentHasKeyboardFocus):
            _from_list = last[0]
            return last[0]
        # LibreOffice: Windows risponde con la finestra intera, l'evento porta il paragrafo o la cella.
        if (last[1] == _in_front() and focus.inside_window(asked, event)
                and last[0].CurrentHasKeyboardFocus):
            return last[0]
    except Exception:
        pass  # l'elemento dell'evento non c'è più: resta la risposta di Windows
    return el


def _few(el) -> dict | None:
    """Tipo e nome di un elemento, quanto basta a focus.py."""
    if not el:
        return None
    return {"tipo": el.GetCachedPropertyValue(PROPERTIES["tipo"]), "nome": el.GetCachedPropertyValue(PROPERTIES["nome"])}


def focus_now() -> dict | None:
    """L'elemento che ha il focus adesso (una chiamata verso l'applicazione: 5-30 ms)."""
    try:
        el = _col_focus()
        d = describe(el)
    except Exception:
        return None
    if d.get("tipo") == COMBO_BOX and not d.get("ha_valore"):
        # Le caselle combinate delle finestre moderne (Impostazioni di Windows) non hanno un «valore»:
        # la voce scelta sta nella selezione. Una chiamata in più, solo per loro.
        choice = _chosen_item(el)
        if choice:
            d["ha_valore"], d["valore"] = True, choice
    if el is _from_list:
        d["elenco_aperto"] = True  # vedi fuoco.di_ritorno
    if focus.wants_classic_text(d):
        # Il paragrafo di LibreOffice Writer: il testo sta solo nel «valore» dell'accessibilità classica.
        try:
            text = " ".join(str(el.GetCurrentPropertyValue(CLASSIC_VALUE) or "").split())
        except Exception:
            text = ""
        if text:
            d["nome"], d["paragrafo"] = text[:2000], True
    return d


def _chosen_item(el) -> str:
    """Il nome della voce scelta in un elemento che espone la selezione, o una stringa vuota."""
    try:
        pattern = el.GetCurrentPattern(SELECTION_PATTERN)
        if not pattern:
            return ""
        from comtypes.gen.UIAutomationClient import IUIAutomationSelectionPattern

        choices = pattern.QueryInterface(IUIAutomationSelectionPattern).GetCurrentSelection()
        return " ".join(str(choices.GetElement(0).CurrentName or "").split()) if choices.Length else ""
    except Exception:
        return ""


def selection() -> str:
    """Il testo selezionato nell'elemento che ha il focus, se espone il testo."""
    try:
        from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

        el = _col_focus()
        pattern = el.GetCurrentPattern(TEXT_PATTERN)
        if not pattern:
            return ""
        zone = pattern.QueryInterface(IUIAutomationTextPattern).GetSelection()
        return " ".join(zone.GetElement(i).GetText(2000) for i in range(zone.Length)).strip()
    except Exception:
        return ""


CHARACTER, WORD, LINE = 0, 2, 3  # unità di testo di UI Automation


def _focus_text():
    """Il testo dell'elemento che ha il focus (TextPattern) e il punto dove sta il cursore."""
    from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

    pattern = _col_focus().GetCurrentPattern(TEXT_PATTERN)
    if not pattern:
        return None, None
    text = pattern.QueryInterface(IUIAutomationTextPattern)
    zone = text.GetSelection()
    return text, (zone.GetElement(0) if zone.Length else None)


def text_at_cursor(unit: int) -> str | None:
    """Il carattere, la parola o la riga dove sta il cursore. None se l'elemento non espone il testo."""
    try:
        _, here = _focus_text()
        if here is None:
            return None
        zone = here.Clone()
        zone.ExpandToEnclosingUnit(unit)
        text = zone.GetText(2000) or ""
        if unit == LINE and ("\n" in text.rstrip("\r\n") or "\r" in text.rstrip("\r\n")):
            # Un'area di testo in una pagina web: come «riga» arriva tutto il campo (vedi righe.py).
            before = zone.Clone()
            before.MoveEndpointByRange(1, here, 0)  # la fine di «prima» all'inizio del cursore
            text = lines.line_at(text, len(before.GetText(2000) or ""))
        return text
    except Exception:
        return None


def line_and_position() -> tuple[str, int] | None:
    """La riga dove sta il cursore e quanti caratteri ci sono prima di lui (per l'eco di Backspace)."""
    try:
        _, here = _focus_text()
        if here is None:
            return None
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        before = line.Clone()
        before.MoveEndpointByRange(1, here, 0)  # la fine di «prima» all'inizio del cursore
        return line.GetText(4000) or "", len(before.GetText(4000) or "")
    except Exception:
        return None


def line_with_selection() -> tuple[str, int, tuple[int, int] | None] | None:
    """Come riga_e_posizione, più la parte selezionata dentro la riga (da, a), per i punti 7 e 8 della barra."""
    try:
        _, here = _focus_text()
        if here is None:
            return None
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        text = line.GetText(4000) or ""
        before = line.Clone()
        before.MoveEndpointByRange(1, here, 0)  # la fine di «prima» all'inizio della selezione
        begin = len(before.GetText(4000) or "")
        long = len(here.GetText(4000) or "")
        return text, begin, ((begin, min(len(text), begin + long)) if long else None)
    except Exception:
        return None


_FORMAT = 1                                    # TextUnit_Format: un tratto con la stessa formattazione
_BOLD, _ITALIC, _UNDERLINED = 40007, 40014, 40030   # FontWeight, IsItalic, UnderlineStyle


def _formatted(zone) -> bool:
    """Grassetto (peso 600 o più), corsivo o sottolineato. Un valore misto non è un numero: non conta."""
    try:
        weight = zone.GetAttributeValue(_BOLD)
        if isinstance(weight, int) and not isinstance(weight, bool) and weight >= 600:
            return True
        if zone.GetAttributeValue(_ITALIC) is True:
            return True
        below = zone.GetAttributeValue(_UNDERLINED)
        return isinstance(below, int) and not isinstance(below, bool) and below != 0
    except Exception:
        return False


def line_formatting(maximum: int = 200) -> list[tuple[int, int]]:
    """I tratti della riga del cursore in grassetto, corsivo o sottolineato, come (da, a) nella riga. Si va di
    tratto di formattazione in tratto (di solito pochi per riga); [] se l'applicazione non lo dice."""
    try:
        _, here = _focus_text()
        if here is None:
            return []
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        long = len(line.GetText(4000) or "")
        chunk = line.Clone()
        chunk.MoveEndpointByRange(1, chunk, 0)   # vuoto, all'inizio della riga
        out, pos = [], 0
        for _ in range(maximum):
            chunk.ExpandToEnclosingUnit(_FORMAT)
            if chunk.CompareEndpoints(0, line, 0) < 0:
                chunk.MoveEndpointByRange(0, line, 0)   # un tratto che comincia nella riga prima
            if chunk.CompareEndpoints(1, line, 1) > 0:
                chunk.MoveEndpointByRange(1, line, 1)   # o che finisce in quella dopo
            n = len(chunk.GetText(4000) or "")
            if n <= 0:
                break
            if _formatted(chunk):
                out.append((pos, pos + n))
            pos += n
            if pos >= long:
                break
            chunk.MoveEndpointByRange(0, chunk, 1)      # vuoto, alla fine di questo tratto
        return out
    except Exception:
        return []


TABLE_CELL_PATTERN = 10013   # TableItemPattern: le intestazioni della cella


def column_header() -> str:
    """Il nome dell'intestazione di colonna della cella che ha il focus (Excel, Word, tabelle web); "" se non è
    una cella o non ha intestazioni."""
    try:
        from comtypes.gen.UIAutomationClient import IUIAutomationTableItemPattern

        p = _col_focus().GetCurrentPattern(TABLE_CELL_PATTERN)
        if not p:
            return ""
        headers = p.QueryInterface(IUIAutomationTableItemPattern).GetCurrentColumnHeaderItems()
        names = [" ".join(str(headers.GetElement(i).CurrentName or "").split()) for i in range(min(headers.Length, 3))]
        return " ".join(n for n in names if n)
    except Exception:
        return ""


def text_from_here(limit: int = 30000) -> str | None:
    """Dal cursore alla fine del testo, per la lettura continua."""
    try:
        text, here = _focus_text()
        if text is None:
            return None
        everything = text.DocumentRange
        if here is not None:
            zone = here.Clone()
            zone.MoveEndpointByRange(1, everything, 1)  # la fine della zona alla fine del documento
            everything = zone
        return everything.GetText(limit) or ""
    except Exception:
        return None


def more_lines(limit: int = 4000) -> bool:
    """Il testo dell'elemento che ha il focus va a capo almeno una volta (nei primi limite caratteri).
    Una casella di ricerca, l'unica con un elenco di suggerimenti sotto, ha sempre una riga sola."""
    text = (document_text(limit) or "").rstrip("\r\n")
    return "\n" in text or "\r" in text


def document_text(limit: int = 12000) -> str | None:
    """Tutto il testo dell'elemento che ha il focus, dall'inizio (per riassumerlo). None se non lo espone."""
    try:
        text, _ = _focus_text()
        return None if text is None else text.DocumentRange.GetText(limit) or ""
    except Exception:
        return None


# --- navigazione a oggetti: ci si muove nell'albero degli elementi senza spostare il focus ---

def focus_element():
    try:
        return _col_focus()
    except Exception:
        return None


def walk(el, toward: str):
    """verso: su (contenitore), giu (primo contenuto), dx (successivo), sx (precedente). None se non c'è."""
    try:
        w = uia().ControlViewWalker
        step = {"su": w.GetParentElementBuildCache, "giu": w.GetFirstChildElementBuildCache,
                 "dx": w.GetNextSiblingElementBuildCache, "sx": w.GetPreviousSiblingElementBuildCache}[toward]
        return step(el, cache()) or None
    except Exception:
        return None


def activate(el) -> bool:
    """Fa quello che farebbe Invio o un clic: premere, spuntare, scegliere, aprire; se no dà il focus."""
    from comtypes.gen import UIAutomationClient as U

    for pid, ui, method in ((10000, U.IUIAutomationInvokePattern, "Invoke"),
                                     (10015, U.IUIAutomationTogglePattern, "Toggle"),
                                     (10010, U.IUIAutomationSelectionItemPattern, "Select"),
                                     (10005, U.IUIAutomationExpandCollapsePattern, "Expand")):
        try:
            pattern = el.GetCurrentPattern(pid)
            if pattern:
                pattern = pattern.QueryInterface(ui)
                if pid == 10005 and pattern.CurrentExpandCollapseState == 1:
                    # Già aperto: attivarlo lo chiude. Un pulsante che apre e chiude una sezione di una
                    # pagina web espone solo questo, e altrimenti si poteva soltanto aprire.
                    method = "Collapse"
                getattr(pattern, method)()
                return True
        except Exception:
            continue
    try:
        el.SetFocus()
        return True
    except Exception:
        return False


def aggiorna(el):
    """Lo stesso elemento, riletto adesso (dopo averlo attivato lo stato è cambiato)."""
    try:
        return el.BuildUpdatedCache(cache())
    except Exception:
        return el


def find(hwnd: int, text: str, limit: int = 2000) -> list:
    """Gli elementi visibili della finestra il cui nome contiene il testo, nell'ordine della finestra."""
    try:
        u = uia()
        visible = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ControlViewCondition)
        found_ones = u.ElementFromHandle(hwnd).FindAllBuildCache(4, visible, cache())
        wanted_one = text.casefold()
        out = []
        for i in range(min(found_ones.Length, limit)):
            el = found_ones.GetElement(i)
            if wanted_one in (el.CachedName or "").casefold():
                out.append(el)
        return out
    except Exception as e:
        log.info("Ricerca non riuscita nella finestra %s: %s", hwnd, e)
        return []


def descendants(hwnd: int, limit: int = 400) -> list[dict]:
    """Gli elementi visibili di una finestra, nell'ordine in cui li espone (per leggerla tutta)."""
    try:
        u = uia()
        root = u.ElementFromHandle(hwnd)
        visible = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ContentViewCondition)
        found_ones = root.FindAllBuildCache(4, visible, cache())  # 4 = tutti i discendenti
        return [describe(found_ones.GetElement(i)) for i in range(min(found_ones.Length, limit))]
    except Exception as e:
        log.info("Non riesco a leggere la finestra %s: %s", hwnd, e)
        return []


def status_bar(hwnd: int) -> str:
    try:
        u = uia()
        bar = u.ElementFromHandle(hwnd).FindFirst(4, u.CreatePropertyCondition(30003, STATUS_BAR))
        if not bar:
            return ""
        children = bar.FindAllBuildCache(4, u.CreateTrueCondition(), cache())
        names = [describe(children.GetElement(i))["nome"] for i in range(children.Length)]
        return ", ".join(dict.fromkeys(n for n in names if n)) or (bar.CurrentName or "")
    except Exception:
        return ""


_WINEVENTPROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                   wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
_FOREGROUND, _FOCUS, _SELECTION = 0x0003, 0x8005, 0x8006
# selezione (tre varianti), stato, nome, valore: una voce scelta con le frecce, una spunta, un cursore
_CHANGES = {0x8006, 0x8007, 0x8008, 0x800A, 0x800C, 0x800E}
# il cursore del testo che si sposta: «posizione» dell'oggetto cursore, o la selezione del testo
_POSITION, _TEXT_CURSOR, _TEXT_SELECTION = 0x800B, -8, 0x8014
# Gli intervalli di eventi agganciati: solo quelli che servono. «Posizione» arriva anche a ogni movimento
# del mouse e di ogni finestra: il callback la scarta subito se non è il cursore del testo.
# IAccessible2: il cursore spostato e la selezione del testo cambiata. LibreOffice manda solo questi (niente
# eventi classici del cursore): valgono come il cursore classico.
IA2_CARET, IA2_TEXT_SELECTION = 0x11B, 0x121
HOOKS = ((_FOREGROUND, _FOREGROUND), (_FOCUS, 0x8008), (0x800A, 0x800C), (0x800E, 0x800E),
         (_TEXT_SELECTION, _TEXT_SELECTION), (IA2_CARET, IA2_CARET), (IA2_TEXT_SELECTION, IA2_TEXT_SELECTION))
# L'ultimo evento classico di focus (finestra, oggetto, figlio, istante): da qui i moduli prendono l'oggetto
# IAccessible2 del focus (vedi ia2.py). Una tupla assegnata in un colpo dal callback: niente lock.
last_classic_focus: tuple[int, int, int, float] | None = None
_EVENT_QUEUE = 500  # eventi in attesa oltre i quali, con il lettore di eventi fermo, i nuovi si buttano


def _in_foreground_window(hwnd) -> bool:
    """Vero se la finestra sta dentro quella in primo piano (due chiamate locali: va bene nel callback)."""
    u = ctypes.windll.user32
    root = u.GetAncestor(hwnd, 2)  # GA_ROOT
    return bool(root) and root == u.GetAncestor(u.GetForegroundWindow(), 2)


class Signals:
    """Chiama su_segnale("focus" | "cambio" | "cursore", istante) dagli eventi classici di Windows.

    Arrivano a raffica (una barra di avanzamento manda «valore» di continuo): qui non si filtra,
    chi ascolta decide se in quel momento gli interessano.

    Due thread: quello che riceve gli eventi da Windows li mette solo in coda, e non si ferma mai;
    l'altro li legge subito, anche quando serve chiedere qualcosa all'applicazione (le voci dei menu),
    e se l'applicazione non risponde resta fermo lui, non la ricezione degli eventi."""

    def __init__(self, on_signal: Callable[[str, float], None],
                 on_menu: Callable[[dict, float], None] | None = None,
                 on_choice: Callable[[str, int, float], None] | None = None,
                 wants_choice: Callable[[], bool] | None = None):
        self.on_signal = on_signal
        self.on_menu = on_menu  # su_menu(voce, istante): il focus è su una voce di un menu classico
        # su_scelta(nome, ruolo, istante): qualcosa è stato scelto senza prendere il focus (un suggerimento
        # sotto un campo, la scheda di una finestra). Si legge solo quando vuole_scelta() dice di sì: ogni
        # lettura è una chiamata verso l'applicazione, e gli elenchi mandano «scelta» a ogni freccia.
        self.on_choice = on_choice
        self.wants_choice = wants_choice
        self.ready_flag = threading.Event()
        self._queue: queue.Queue = queue.Queue(_EVENT_QUEUE)
        self._lost = 0
        threading.Thread(target=self._read, name="eventi-windows-lettura", daemon=True).start()
        threading.Thread(target=self._run, name="eventi-windows", daemon=True).start()

    def event(self, kind: int, hwnd, object: int, child: int) -> None:
        """Dal callback di Windows: deve tornare subito. Nessuna chiamata verso le applicazioni."""
        global last_classic_focus
        if kind == _POSITION and object != _TEXT_CURSOR:
            return  # il mouse o una finestra che si sposta
        if kind == _FOCUS:
            last_classic_focus = (int(hwnd or 0), object, child, time.perf_counter())
        elif kind in (IA2_CARET, IA2_TEXT_SELECTION) and not _in_foreground_window(hwnd):
            return  # gli eventi IA2 arrivano da tutti i processi: conta solo l'app che si sta usando
        try:
            self._queue.put_nowait((kind, hwnd, object, child, time.perf_counter()))
        except queue.Full:
            self._lost += 1
            if self._lost == 1:
                log.warning("Eventi di Windows persi: chi li legge è fermo su un'applicazione")

    def _read(self) -> None:
        while True:
            kind, hwnd, object, child, t = self._queue.get()
            if self._lost:
                log.info("Eventi di Windows di nuovo letti (%d persi)", self._lost)
                self._lost = 0
            try:
                self._one(kind, hwnd, object, child, t)
            except Exception:
                log.exception("Evento di Windows non letto")

    def _one(self, kind: int, hwnd, object: int, child: int, t: float) -> None:
        # Menu classici e tendine: il focus (e, nelle tendine, la selezione) portano la voce vera.
        if kind in (_FOCUS, _SELECTION) and self.on_menu and (
                menu.known_class(hwnd) == menu.DROPDOWN or (kind == _FOCUS and menu.is_popup(hwnd))):
            # La voce si legge qui e subito: più tardi UI Automation direbbe la voce della barra.
            voice = menu.read(hwnd, object, child)
            if voice:
                self.on_menu(voice, t)
                return
        if kind == _SELECTION and self.on_choice and self.wants_choice and self.wants_choice():
            choice = menu.choice(hwnd, object, child)
            if choice:
                self.on_choice(choice[0], choice[1], t)
        if kind in (_FOCUS, _FOREGROUND):
            self.on_signal("focus", t)
        elif kind in (_TEXT_SELECTION, IA2_CARET, IA2_TEXT_SELECTION) or (kind == _POSITION and object == _TEXT_CURSOR):
            self.on_signal("cursore", t)
        elif kind in _CHANGES:
            self.on_signal("cambio", t)

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWinEventHook.restype = ctypes.c_void_p

        def event(hook, kind, hwnd, object, child, thread, ms):
            self.event(kind, hwnd, object, child)

        self._proc = _WINEVENTPROC(event)  # tenuto in vita: Windows lo richiama
        # 0: fuori dal processo delle applicazioni, gli eventi arrivano qui come messaggi
        hooks = [user32.SetWinEventHook(a, b, None, self._proc, 0, 0, 0) for a, b in HOOKS]
        if not all(hooks):
            log.error("Eventi di Windows non agganciati (errore %d)", ctypes.get_last_error())
        else:
            log.info("In ascolto degli eventi di Windows")
        self.ready_flag.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


class Announcements:
    """Chiama su_annuncio(testo, pid, istante) per quello che le applicazioni dicono da sole.

    Tre fonti, tutte eventi di UI Automation (misurato: qui arrivano, a differenza del focus):
    - le notifiche che un'app manda apposta per i lettori di schermo (la Calcolatrice dice il
      risultato, Teams e Outlook gli avvisi);
    - le aree vive, cioè le zone di una finestra o di una pagina che si aggiornano da sole;
    - le notifiche di Windows, che compaiono come una finestra con tutto il testo nel nome.
    pid è il processo che parla (0 per le notifiche di Windows, che valgono sempre): chi ascolta
    decide se in quel momento gli interessa."""

    _LIVE, _ALERT, _WINDOW = 20024, 20023, 20016

    def __init__(self, on_announcement: Callable[[str, int, float], None],
                 on_focus: Callable[[float], None] | None = None,
                 on_notification: Callable[[str, int, str, float], None] | None = None):
        self.on_announcement = on_announcement
        # su_notifica(testo, pid, attività, istante): le notifiche di UI Automation con il testo intatto (a capo
        # compresi) e l'attività (TerminalTextOutput: l'output di Windows Terminal). Senza, vanno a su_annuncio.
        self.on_notification = on_notification
        # su_focus(istante): UI Automation dice che il focus è cambiato. Serve dove alla domanda «chi
        # ha il focus?» Windows risponde male e l'elemento giusto sta solo nell'evento (vedi fuoco.py).
        self.on_focus = on_focus
        self.ready_flag = threading.Event()
        # Gli elementi da leggere (elemento, pid, istante): leggere quello che contiene un'area viva è una
        # chiamata verso l'applicazione, e nel gestore dell'evento fermerebbe gli eventi di tutti.
        self._to_read: queue.Queue = queue.Queue(_EVENT_QUEUE)
        threading.Thread(target=self._run, name="annunci-uia", daemon=True).start()

    def _run(self) -> None:
        import comtypes

        try:
            u, request = uia(), cache()
            from comtypes.gen import UIAutomationClient as U

            announcements = self
            threading.Thread(target=self._read, name="annunci-lettura", daemon=True).start()

            class Events(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationEventHandler]

                def HandleAutomationEvent(self, sender, eventId):
                    t = time.perf_counter()
                    try:
                        log.debug("Evento %s da «%s» (%s)", eventId, (sender.CachedName or "")[:60],
                                  sender.CachedClassName)
                        if eventId == announcements._WINDOW:
                            if "Toast" not in (sender.CachedClassName or ""):
                                return 0  # si aprono finestre di continuo: interessano solo le notifiche
                            announcements.read_later(sender, 0, t)
                        else:
                            announcements.read_later(sender, int(sender.CachedProcessId or 0), t)
                    except Exception as e:  # l'elemento può sparire mentre lo si legge
                        log.debug("Annuncio non letto: %s", e)
                    return 0

            class Notifications(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationNotificationEventHandler]

                def HandleNotificationEvent(self, sender, kind, processing, text, activity):
                    t = time.perf_counter()
                    try:
                        log.debug("Notifica «%s» (%s)", (text or "")[:60], activity)
                        pid = int(sender.CachedProcessId or 0)
                        if announcements.on_notification:
                            announcements.on_notification(str(text or ""), pid, str(activity or ""), t)
                        else:
                            announcements.on_announcement(" ".join((text or "").split()), pid, t)
                    except Exception as e:
                        log.debug("Notifica non letta: %s", e)
                    return 0

            class Focus(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

                def HandleFocusChangedEvent(self, sender):
                    t = time.perf_counter()
                    try:
                        mark_focus(sender)
                        if announcements.on_focus:
                            announcements.on_focus(t)
                    except Exception as e:
                        log.debug("Evento di focus non letto: %s", e)
                    return 0

            self._handlers = (Events(), Notifications(), Focus())  # devono restare vivi quanto le iscrizioni
            root = u.GetRootElement()
            for event in (self._LIVE, self._ALERT, self._WINDOW):
                u.AddAutomationEventHandler(event, root, 7, request, self._handlers[0])  # 7: tutto il desktop
            try:
                u.AddNotificationEventHandler(root, 7, request, self._handlers[1])
            except AttributeError:  # Windows troppo vecchio: restano aree vive e notifiche di Windows
                log.warning("Questo Windows non ha le notifiche di UI Automation")
            try:
                u.AddFocusChangedEventHandler(request, self._handlers[2])
            except Exception as e:  # senza, resta il focus chiesto a Windows: come prima
                log.warning("Eventi di focus di UI Automation non agganciati: %s", e)
            log.info("In ascolto di notifiche e aree vive")
        except Exception:
            log.exception("Non riesco a iscrivermi a notifiche e aree vive")
        self.ready_flag.set()
        while True:
            time.sleep(3600)

    def read_later(self, element, pid: int, t: float) -> None:
        """Dal gestore dell'evento: l'elemento si legge in un altro thread."""
        try:
            self._to_read.put_nowait((element, pid, t))
        except queue.Full:
            log.debug("Annuncio perso: chi li legge è fermo su un'applicazione")

    def _read(self) -> None:
        u, request = uia(), cache()
        everything = u.CreateTrueCondition()
        while True:
            el, pid, t = self._to_read.get()
            try:
                self.on_announcement(_text_of(el, everything, request), pid, t)
            except Exception as e:  # l'elemento può sparire mentre lo si legge
                log.debug("Annuncio non letto: %s", e)


def _text_of(el, everything, request) -> str:
    """Il nome dell'elemento; se è vuoto (aree vive delle pagine), quello che contiene."""
    name = " ".join((el.CachedName or "").split())
    if name:
        return name
    inside = el.FindAllBuildCache(4, everything, request)
    chunks = [" ".join((inside.GetElement(i).CachedName or "").split())
             for i in range(min(inside.Length, 40))]
    return " ".join(dict.fromkeys(p for p in chunks if p))[:600]
