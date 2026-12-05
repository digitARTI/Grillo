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

from . import fuoco, menu, righe

# comtypes e pythoncom, quando vengono caricati, inizializzano COM sul thread che li carica, e di
# norma in modalità «apartment»: lì gli eventi di UI Automation arrivano solo se il thread smaltisce
# messaggi. I thread del lettore aspettano su code, quindi gli eventi non arrivavano mai (e senza
# errori: l'iscrizione riesce). Con questo valore, letto da entrambe le librerie, ogni thread nasce
# multithread e gli eventi arrivano sui thread di COM. Va impostato prima di caricarle.
sys.coinit_flags = 0  # COINIT_MULTITHREADED

log = logging.getLogger("grillo.eventi")

# Millisecondi oltre i quali UI Automation smette di aspettare un'app: per collegarsi e per ogni domanda.
# Tanti da non tagliare le letture lunghe di un'app sana (tutta la finestra di Esplora file), pochi da
# non lasciare muto il lettore per 20 secondi con un'app bloccata.
ATTESA_CONNESSIONE = 1500
ATTESA_DOMANDA = 5000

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
PROPRIETA = {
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
BARRA_DI_STATO = 50017
TESTO_PATTERN, SELEZIONE_PATTERN = 10014, 10001
COMBINATA = 50003
VALORE_CLASSICO = 30093  # il «valore» dell'accessibilità classica (MSAA), visto da UI Automation
_local = threading.local()


_unico = None            # l'oggetto UI Automation, uno per tutto il processo
_richiesta = None        # la richiesta con cache delle PROPRIETA
_blocco = threading.Lock()


def uia():
    """L'oggetto UI Automation, uno solo per tutto il processo (è quello che Microsoft raccomanda).
    Tutti i thread che lo usano sono multithread per COM, quindi lo possono condividere."""
    global _unico, _richiesta
    if not getattr(_local, "com", False):
        import comtypes

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread già inizializzato in un altro modo: va bene lo stesso
        _local.com = True
    if _unico is None:
        with _blocco:
            if _unico is None:
                import comtypes.client

                comtypes.client.GetModule("UIAutomationCore.dll")
                from comtypes.gen import UIAutomationClient as U

                try:  # la versione con le notifiche (Windows 10 1709 e successivi)
                    nuovo = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation5)
                except Exception:
                    nuovo = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
                try:
                    # Un'app che non risponde non deve lasciare il lettore muto: di suo Windows aspetta
                    # fino a 20 secondi per ogni domanda, poi la domanda fallisce come ogni altro errore.
                    nuovo.ConnectionTimeout = ATTESA_CONNESSIONE
                    nuovo.TransactionTimeout = ATTESA_DOMANDA
                except Exception:
                    log.info("Tempi massimi di UI Automation non impostati", exc_info=True)
                richiesta = nuovo.CreateCacheRequest()
                for pid in PROPRIETA.values():
                    richiesta.AddProperty(pid)
                _richiesta, _unico = richiesta, nuovo
    return _unico


def cache():
    uia()
    return _richiesta


def descrivi(el) -> dict:
    """Le proprietà di un elemento letto con la cache, in un dizionario semplice (vedi lettore.frase)."""
    d = {}
    for nome, pid in PROPRIETA.items():
        try:
            d[nome] = el.GetCachedPropertyValue(pid)
        except Exception:
            d[nome] = None
    d["nome"] = " ".join(str(d["nome"] or "").split())
    r = d["rect"]
    try:  # arriva come quattro numeri: sinistra, alto, larghezza, altezza
        d["rect"] = tuple(int(v) for v in r) if r is not None else ()
    except (TypeError, ValueError):
        d["rect"] = ()
    return d


_da_elenco = None     # l'elemento di un evento usato al posto della risposta di Windows perché voce di un elenco aperto
_ultimo_focus = None  # (elemento, finestra in primo piano in quel momento) dell'ultimo evento di focus di UIA


def _davanti() -> int:
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def segna_focus(elemento, finestra: int | None = None) -> None:
    """Ricorda l'elemento di un evento di focus di UI Automation (vedi fuoco.py e Annunci)."""
    global _ultimo_focus
    _ultimo_focus = (elemento, _davanti() if finestra is None else finestra)


def _col_focus():
    """L'elemento che ha il focus, letto con la cache. Dentro una pagina ospitata (WhatsApp) Windows
    risponde col pannello che la ospita: allora vale l'elemento dell'ultimo evento (vedi fuoco.py)."""
    global _da_elenco
    _da_elenco = None
    el = uia().GetFocusedElementBuildCache(cache())
    ultimo = _ultimo_focus
    if ultimo is None:
        return el
    try:
        chiesto, evento = _poco(el), _poco(ultimo[0])
        if fuoco.meglio_l_evento(chiesto, evento, ultimo[1], _davanti()):
            return ultimo[0]
        # Un elenco aperto (tendina di Qt 5, menu di un'intestazione): la voce sta solo nell'evento. Vale
        # finché ha ancora il focus: chiuso l'elenco non lo ha più, o non esiste più.
        if (ultimo[1] == _davanti() and fuoco.voce_di_un_elenco_aperto(chiesto, evento)
                and ultimo[0].CurrentHasKeyboardFocus):
            _da_elenco = ultimo[0]
            return ultimo[0]
        # LibreOffice: Windows risponde con la finestra intera, l'evento porta il paragrafo o la cella.
        if (ultimo[1] == _davanti() and fuoco.dentro_la_finestra(chiesto, evento)
                and ultimo[0].CurrentHasKeyboardFocus):
            return ultimo[0]
    except Exception:
        pass  # l'elemento dell'evento non c'è più: resta la risposta di Windows
    return el


def _poco(el) -> dict | None:
    """Tipo e nome di un elemento, quanto basta a fuoco.py."""
    if not el:
        return None
    return {"tipo": el.GetCachedPropertyValue(PROPRIETA["tipo"]), "nome": el.GetCachedPropertyValue(PROPRIETA["nome"])}


def focus_ora() -> dict | None:
    """L'elemento che ha il focus adesso (una chiamata verso l'applicazione: 5-30 ms)."""
    try:
        el = _col_focus()
        d = descrivi(el)
    except Exception:
        return None
    if d.get("tipo") == COMBINATA and not d.get("ha_valore"):
        # Le caselle combinate delle finestre moderne (Impostazioni di Windows) non hanno un «valore»:
        # la voce scelta sta nella selezione. Una chiamata in più, solo per loro.
        scelta = _voce_scelta(el)
        if scelta:
            d["ha_valore"], d["valore"] = True, scelta
    if el is _da_elenco:
        d["elenco_aperto"] = True  # vedi fuoco.di_ritorno
    if fuoco.vuole_testo_classico(d):
        # Il paragrafo di LibreOffice Writer: il testo sta solo nel «valore» dell'accessibilità classica.
        try:
            testo = " ".join(str(el.GetCurrentPropertyValue(VALORE_CLASSICO) or "").split())
        except Exception:
            testo = ""
        if testo:
            d["nome"], d["paragrafo"] = testo[:2000], True
    return d


def _voce_scelta(el) -> str:
    """Il nome della voce scelta in un elemento che espone la selezione, o una stringa vuota."""
    try:
        pattern = el.GetCurrentPattern(SELEZIONE_PATTERN)
        if not pattern:
            return ""
        from comtypes.gen.UIAutomationClient import IUIAutomationSelectionPattern

        scelte = pattern.QueryInterface(IUIAutomationSelectionPattern).GetCurrentSelection()
        return " ".join(str(scelte.GetElement(0).CurrentName or "").split()) if scelte.Length else ""
    except Exception:
        return ""


def selezione() -> str:
    """Il testo selezionato nell'elemento che ha il focus, se espone il testo."""
    try:
        from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

        el = _col_focus()
        pattern = el.GetCurrentPattern(TESTO_PATTERN)
        if not pattern:
            return ""
        zone = pattern.QueryInterface(IUIAutomationTextPattern).GetSelection()
        return " ".join(zone.GetElement(i).GetText(2000) for i in range(zone.Length)).strip()
    except Exception:
        return ""


CARATTERE, PAROLA, RIGA = 0, 2, 3  # unità di testo di UI Automation


def _testo_del_focus():
    """Il testo dell'elemento che ha il focus (TextPattern) e il punto dove sta il cursore."""
    from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

    pattern = _col_focus().GetCurrentPattern(TESTO_PATTERN)
    if not pattern:
        return None, None
    testo = pattern.QueryInterface(IUIAutomationTextPattern)
    zone = testo.GetSelection()
    return testo, (zone.GetElement(0) if zone.Length else None)


def testo_al_cursore(unita: int) -> str | None:
    """Il carattere, la parola o la riga dove sta il cursore. None se l'elemento non espone il testo."""
    try:
        _, qui = _testo_del_focus()
        if qui is None:
            return None
        zona = qui.Clone()
        zona.ExpandToEnclosingUnit(unita)
        testo = zona.GetText(2000) or ""
        if unita == RIGA and ("\n" in testo.rstrip("\r\n") or "\r" in testo.rstrip("\r\n")):
            # Un'area di testo in una pagina web: come «riga» arriva tutto il campo (vedi righe.py).
            prima = zona.Clone()
            prima.MoveEndpointByRange(1, qui, 0)  # la fine di «prima» all'inizio del cursore
            testo = righe.riga_al(testo, len(prima.GetText(2000) or ""))
        return testo
    except Exception:
        return None


def riga_e_posizione() -> tuple[str, int] | None:
    """La riga dove sta il cursore e quanti caratteri ci sono prima di lui (per l'eco di Backspace)."""
    try:
        _, qui = _testo_del_focus()
        if qui is None:
            return None
        riga = qui.Clone()
        riga.ExpandToEnclosingUnit(RIGA)
        prima = riga.Clone()
        prima.MoveEndpointByRange(1, qui, 0)  # la fine di «prima» all'inizio del cursore
        return riga.GetText(4000) or "", len(prima.GetText(4000) or "")
    except Exception:
        return None


def riga_con_selezione() -> tuple[str, int, tuple[int, int] | None] | None:
    """Come riga_e_posizione, più la parte selezionata dentro la riga (da, a), per i punti 7 e 8 della barra."""
    try:
        _, qui = _testo_del_focus()
        if qui is None:
            return None
        riga = qui.Clone()
        riga.ExpandToEnclosingUnit(RIGA)
        testo = riga.GetText(4000) or ""
        prima = riga.Clone()
        prima.MoveEndpointByRange(1, qui, 0)  # la fine di «prima» all'inizio della selezione
        inizio = len(prima.GetText(4000) or "")
        lunga = len(qui.GetText(4000) or "")
        return testo, inizio, ((inizio, min(len(testo), inizio + lunga)) if lunga else None)
    except Exception:
        return None


_FORMATO = 1                                    # TextUnit_Format: un tratto con la stessa formattazione
_GRASSETTO, _CORSIVO, _SOTTOLINEATO = 40007, 40014, 40030   # FontWeight, IsItalic, UnderlineStyle


def _formattato(zona) -> bool:
    """Grassetto (peso 600 o più), corsivo o sottolineato. Un valore misto non è un numero: non conta."""
    try:
        peso = zona.GetAttributeValue(_GRASSETTO)
        if isinstance(peso, int) and not isinstance(peso, bool) and peso >= 600:
            return True
        if zona.GetAttributeValue(_CORSIVO) is True:
            return True
        sotto = zona.GetAttributeValue(_SOTTOLINEATO)
        return isinstance(sotto, int) and not isinstance(sotto, bool) and sotto != 0
    except Exception:
        return False


def formattazione_riga(massimo: int = 200) -> list[tuple[int, int]]:
    """I tratti della riga del cursore in grassetto, corsivo o sottolineato, come (da, a) nella riga. Si va di
    tratto di formattazione in tratto (di solito pochi per riga); [] se l'applicazione non lo dice."""
    try:
        _, qui = _testo_del_focus()
        if qui is None:
            return []
        riga = qui.Clone()
        riga.ExpandToEnclosingUnit(RIGA)
        lunga = len(riga.GetText(4000) or "")
        pezzo = riga.Clone()
        pezzo.MoveEndpointByRange(1, pezzo, 0)   # vuoto, all'inizio della riga
        out, pos = [], 0
        for _ in range(massimo):
            pezzo.ExpandToEnclosingUnit(_FORMATO)
            if pezzo.CompareEndpoints(0, riga, 0) < 0:
                pezzo.MoveEndpointByRange(0, riga, 0)   # un tratto che comincia nella riga prima
            if pezzo.CompareEndpoints(1, riga, 1) > 0:
                pezzo.MoveEndpointByRange(1, riga, 1)   # o che finisce in quella dopo
            n = len(pezzo.GetText(4000) or "")
            if n <= 0:
                break
            if _formattato(pezzo):
                out.append((pos, pos + n))
            pos += n
            if pos >= lunga:
                break
            pezzo.MoveEndpointByRange(0, pezzo, 1)      # vuoto, alla fine di questo tratto
        return out
    except Exception:
        return []


TABELLA_CELLA_PATTERN = 10013   # TableItemPattern: le intestazioni della cella


def intestazione_colonna() -> str:
    """Il nome dell'intestazione di colonna della cella che ha il focus (Excel, Word, tabelle web); "" se non è
    una cella o non ha intestazioni."""
    try:
        from comtypes.gen.UIAutomationClient import IUIAutomationTableItemPattern

        p = _col_focus().GetCurrentPattern(TABELLA_CELLA_PATTERN)
        if not p:
            return ""
        teste = p.QueryInterface(IUIAutomationTableItemPattern).GetCurrentColumnHeaderItems()
        nomi = [" ".join(str(teste.GetElement(i).CurrentName or "").split()) for i in range(min(teste.Length, 3))]
        return " ".join(n for n in nomi if n)
    except Exception:
        return ""


def testo_da_qui(limite: int = 30000) -> str | None:
    """Dal cursore alla fine del testo, per la lettura continua."""
    try:
        testo, qui = _testo_del_focus()
        if testo is None:
            return None
        tutto = testo.DocumentRange
        if qui is not None:
            zona = qui.Clone()
            zona.MoveEndpointByRange(1, tutto, 1)  # la fine della zona alla fine del documento
            tutto = zona
        return tutto.GetText(limite) or ""
    except Exception:
        return None


def piu_righe(limite: int = 4000) -> bool:
    """Il testo dell'elemento che ha il focus va a capo almeno una volta (nei primi limite caratteri).
    Una casella di ricerca, l'unica con un elenco di suggerimenti sotto, ha sempre una riga sola."""
    testo = (testo_documento(limite) or "").rstrip("\r\n")
    return "\n" in testo or "\r" in testo


def testo_documento(limite: int = 12000) -> str | None:
    """Tutto il testo dell'elemento che ha il focus, dall'inizio (per riassumerlo). None se non lo espone."""
    try:
        testo, _ = _testo_del_focus()
        return None if testo is None else testo.DocumentRange.GetText(limite) or ""
    except Exception:
        return None


# --- navigazione a oggetti: ci si muove nell'albero degli elementi senza spostare il focus ---

def elemento_focus():
    try:
        return _col_focus()
    except Exception:
        return None


def cammina(el, verso: str):
    """verso: su (contenitore), giu (primo contenuto), dx (successivo), sx (precedente). None se non c'è."""
    try:
        w = uia().ControlViewWalker
        passo = {"su": w.GetParentElementBuildCache, "giu": w.GetFirstChildElementBuildCache,
                 "dx": w.GetNextSiblingElementBuildCache, "sx": w.GetPreviousSiblingElementBuildCache}[verso]
        return passo(el, cache()) or None
    except Exception:
        return None


def attiva(el) -> bool:
    """Fa quello che farebbe Invio o un clic: premere, spuntare, scegliere, aprire; se no dà il focus."""
    from comtypes.gen import UIAutomationClient as U

    for pid, interfaccia, metodo in ((10000, U.IUIAutomationInvokePattern, "Invoke"),
                                     (10015, U.IUIAutomationTogglePattern, "Toggle"),
                                     (10010, U.IUIAutomationSelectionItemPattern, "Select"),
                                     (10005, U.IUIAutomationExpandCollapsePattern, "Expand")):
        try:
            pattern = el.GetCurrentPattern(pid)
            if pattern:
                pattern = pattern.QueryInterface(interfaccia)
                if pid == 10005 and pattern.CurrentExpandCollapseState == 1:
                    # Già aperto: attivarlo lo chiude. Un pulsante che apre e chiude una sezione di una
                    # pagina web espone solo questo, e altrimenti si poteva soltanto aprire.
                    metodo = "Collapse"
                getattr(pattern, metodo)()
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


def cerca(hwnd: int, testo: str, limite: int = 2000) -> list:
    """Gli elementi visibili della finestra il cui nome contiene il testo, nell'ordine della finestra."""
    try:
        u = uia()
        visibili = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ControlViewCondition)
        trovati = u.ElementFromHandle(hwnd).FindAllBuildCache(4, visibili, cache())
        voluto = testo.casefold()
        out = []
        for i in range(min(trovati.Length, limite)):
            el = trovati.GetElement(i)
            if voluto in (el.CachedName or "").casefold():
                out.append(el)
        return out
    except Exception as e:
        log.info("Ricerca non riuscita nella finestra %s: %s", hwnd, e)
        return []


def discendenti(hwnd: int, limite: int = 400) -> list[dict]:
    """Gli elementi visibili di una finestra, nell'ordine in cui li espone (per leggerla tutta)."""
    try:
        u = uia()
        radice = u.ElementFromHandle(hwnd)
        visibili = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ContentViewCondition)
        trovati = radice.FindAllBuildCache(4, visibili, cache())  # 4 = tutti i discendenti
        return [descrivi(trovati.GetElement(i)) for i in range(min(trovati.Length, limite))]
    except Exception as e:
        log.info("Non riesco a leggere la finestra %s: %s", hwnd, e)
        return []


def barra_di_stato(hwnd: int) -> str:
    try:
        u = uia()
        barra = u.ElementFromHandle(hwnd).FindFirst(4, u.CreatePropertyCondition(30003, BARRA_DI_STATO))
        if not barra:
            return ""
        figli = barra.FindAllBuildCache(4, u.CreateTrueCondition(), cache())
        nomi = [descrivi(figli.GetElement(i))["nome"] for i in range(figli.Length)]
        return ", ".join(dict.fromkeys(n for n in nomi if n)) or (barra.CurrentName or "")
    except Exception:
        return ""


_WINEVENTPROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                   wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
_PRIMO_PIANO, _FOCUS, _SELEZIONE = 0x0003, 0x8005, 0x8006
# selezione (tre varianti), stato, nome, valore: una voce scelta con le frecce, una spunta, un cursore
_CAMBI = {0x8006, 0x8007, 0x8008, 0x800A, 0x800C, 0x800E}
# il cursore del testo che si sposta: «posizione» dell'oggetto cursore, o la selezione del testo
_POSIZIONE, _CURSORE_TESTO, _SELEZIONE_TESTO = 0x800B, -8, 0x8014
# Gli intervalli di eventi agganciati: solo quelli che servono. «Posizione» arriva anche a ogni movimento
# del mouse e di ogni finestra: il callback la scarta subito se non è il cursore del testo.
# IAccessible2: il cursore spostato e la selezione del testo cambiata. LibreOffice manda solo questi (niente
# eventi classici del cursore): valgono come il cursore classico.
IA2_CURSORE, IA2_SELEZIONE_TESTO = 0x11B, 0x121
GANCI = ((_PRIMO_PIANO, _PRIMO_PIANO), (_FOCUS, 0x8008), (0x800A, 0x800C), (0x800E, 0x800E),
         (_SELEZIONE_TESTO, _SELEZIONE_TESTO), (IA2_CURSORE, IA2_CURSORE), (IA2_SELEZIONE_TESTO, IA2_SELEZIONE_TESTO))
# L'ultimo evento classico di focus (finestra, oggetto, figlio, istante): da qui i moduli prendono l'oggetto
# IAccessible2 del focus (vedi ia2.py). Una tupla assegnata in un colpo dal callback: niente lock.
ultimo_focus_classico: tuple[int, int, int, float] | None = None
_CODA_EVENTI = 500  # eventi in attesa oltre i quali, con il lettore di eventi fermo, i nuovi si buttano


def _nella_finestra_davanti(hwnd) -> bool:
    """Vero se la finestra sta dentro quella in primo piano (due chiamate locali: va bene nel callback)."""
    u = ctypes.windll.user32
    radice = u.GetAncestor(hwnd, 2)  # GA_ROOT
    return bool(radice) and radice == u.GetAncestor(u.GetForegroundWindow(), 2)


class Segnali:
    """Chiama su_segnale("focus" | "cambio" | "cursore", istante) dagli eventi classici di Windows.

    Arrivano a raffica (una barra di avanzamento manda «valore» di continuo): qui non si filtra,
    chi ascolta decide se in quel momento gli interessano.

    Due thread: quello che riceve gli eventi da Windows li mette solo in coda, e non si ferma mai;
    l'altro li legge subito, anche quando serve chiedere qualcosa all'applicazione (le voci dei menu),
    e se l'applicazione non risponde resta fermo lui, non la ricezione degli eventi."""

    def __init__(self, su_segnale: Callable[[str, float], None],
                 su_menu: Callable[[dict, float], None] | None = None,
                 su_scelta: Callable[[str, int, float], None] | None = None,
                 vuole_scelta: Callable[[], bool] | None = None):
        self.su_segnale = su_segnale
        self.su_menu = su_menu  # su_menu(voce, istante): il focus è su una voce di un menu classico
        # su_scelta(nome, ruolo, istante): qualcosa è stato scelto senza prendere il focus (un suggerimento
        # sotto un campo, la scheda di una finestra). Si legge solo quando vuole_scelta() dice di sì: ogni
        # lettura è una chiamata verso l'applicazione, e gli elenchi mandano «scelta» a ogni freccia.
        self.su_scelta = su_scelta
        self.vuole_scelta = vuole_scelta
        self.pronto = threading.Event()
        self._coda: queue.Queue = queue.Queue(_CODA_EVENTI)
        self._persi = 0
        threading.Thread(target=self._leggi, name="eventi-windows-lettura", daemon=True).start()
        threading.Thread(target=self._gira, name="eventi-windows", daemon=True).start()

    def evento(self, tipo: int, hwnd, oggetto: int, figlio: int) -> None:
        """Dal callback di Windows: deve tornare subito. Nessuna chiamata verso le applicazioni."""
        global ultimo_focus_classico
        if tipo == _POSIZIONE and oggetto != _CURSORE_TESTO:
            return  # il mouse o una finestra che si sposta
        if tipo == _FOCUS:
            ultimo_focus_classico = (int(hwnd or 0), oggetto, figlio, time.perf_counter())
        elif tipo in (IA2_CURSORE, IA2_SELEZIONE_TESTO) and not _nella_finestra_davanti(hwnd):
            return  # gli eventi IA2 arrivano da tutti i processi: conta solo l'app che si sta usando
        try:
            self._coda.put_nowait((tipo, hwnd, oggetto, figlio, time.perf_counter()))
        except queue.Full:
            self._persi += 1
            if self._persi == 1:
                log.warning("Eventi di Windows persi: chi li legge è fermo su un'applicazione")

    def _leggi(self) -> None:
        while True:
            tipo, hwnd, oggetto, figlio, t = self._coda.get()
            if self._persi:
                log.info("Eventi di Windows di nuovo letti (%d persi)", self._persi)
                self._persi = 0
            try:
                self._uno(tipo, hwnd, oggetto, figlio, t)
            except Exception:
                log.exception("Evento di Windows non letto")

    def _uno(self, tipo: int, hwnd, oggetto: int, figlio: int, t: float) -> None:
        # Menu classici e tendine: il focus (e, nelle tendine, la selezione) portano la voce vera.
        if tipo in (_FOCUS, _SELEZIONE) and self.su_menu and (
                menu.classe_nota(hwnd) == menu.TENDINA or (tipo == _FOCUS and menu.e_popup(hwnd))):
            # La voce si legge qui e subito: più tardi UI Automation direbbe la voce della barra.
            voce = menu.leggi(hwnd, oggetto, figlio)
            if voce:
                self.su_menu(voce, t)
                return
        if tipo == _SELEZIONE and self.su_scelta and self.vuole_scelta and self.vuole_scelta():
            scelta = menu.scelta(hwnd, oggetto, figlio)
            if scelta:
                self.su_scelta(scelta[0], scelta[1], t)
        if tipo in (_FOCUS, _PRIMO_PIANO):
            self.su_segnale("focus", t)
        elif tipo in (_SELEZIONE_TESTO, IA2_CURSORE, IA2_SELEZIONE_TESTO) or (tipo == _POSIZIONE and oggetto == _CURSORE_TESTO):
            self.su_segnale("cursore", t)
        elif tipo in _CAMBI:
            self.su_segnale("cambio", t)

    def _gira(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWinEventHook.restype = ctypes.c_void_p

        def evento(hook, tipo, hwnd, oggetto, figlio, thread, ms):
            self.evento(tipo, hwnd, oggetto, figlio)

        self._proc = _WINEVENTPROC(evento)  # tenuto in vita: Windows lo richiama
        # 0: fuori dal processo delle applicazioni, gli eventi arrivano qui come messaggi
        ganci = [user32.SetWinEventHook(a, b, None, self._proc, 0, 0, 0) for a, b in GANCI]
        if not all(ganci):
            log.error("Eventi di Windows non agganciati (errore %d)", ctypes.get_last_error())
        else:
            log.info("In ascolto degli eventi di Windows")
        self.pronto.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


class Annunci:
    """Chiama su_annuncio(testo, pid, istante) per quello che le applicazioni dicono da sole.

    Tre fonti, tutte eventi di UI Automation (misurato: qui arrivano, a differenza del focus):
    - le notifiche che un'app manda apposta per i lettori di schermo (la Calcolatrice dice il
      risultato, Teams e Outlook gli avvisi);
    - le aree vive, cioè le zone di una finestra o di una pagina che si aggiornano da sole;
    - le notifiche di Windows, che compaiono come una finestra con tutto il testo nel nome.
    pid è il processo che parla (0 per le notifiche di Windows, che valgono sempre): chi ascolta
    decide se in quel momento gli interessa."""

    _VIVA, _ALLARME, _FINESTRA = 20024, 20023, 20016

    def __init__(self, su_annuncio: Callable[[str, int, float], None],
                 su_focus: Callable[[float], None] | None = None,
                 su_notifica: Callable[[str, int, str, float], None] | None = None):
        self.su_annuncio = su_annuncio
        # su_notifica(testo, pid, attività, istante): le notifiche di UI Automation con il testo intatto (a capo
        # compresi) e l'attività (TerminalTextOutput: l'output di Windows Terminal). Senza, vanno a su_annuncio.
        self.su_notifica = su_notifica
        # su_focus(istante): UI Automation dice che il focus è cambiato. Serve dove alla domanda «chi
        # ha il focus?» Windows risponde male e l'elemento giusto sta solo nell'evento (vedi fuoco.py).
        self.su_focus = su_focus
        self.pronto = threading.Event()
        # Gli elementi da leggere (elemento, pid, istante): leggere quello che contiene un'area viva è una
        # chiamata verso l'applicazione, e nel gestore dell'evento fermerebbe gli eventi di tutti.
        self._da_leggere: queue.Queue = queue.Queue(_CODA_EVENTI)
        threading.Thread(target=self._gira, name="annunci-uia", daemon=True).start()

    def _gira(self) -> None:
        import comtypes

        try:
            u, richiesta = uia(), cache()
            from comtypes.gen import UIAutomationClient as U

            annunci = self
            threading.Thread(target=self._leggi, name="annunci-lettura", daemon=True).start()

            class Eventi(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationEventHandler]

                def HandleAutomationEvent(self, sender, eventId):
                    t = time.perf_counter()
                    try:
                        log.debug("Evento %s da «%s» (%s)", eventId, (sender.CachedName or "")[:60],
                                  sender.CachedClassName)
                        if eventId == annunci._FINESTRA:
                            if "Toast" not in (sender.CachedClassName or ""):
                                return 0  # si aprono finestre di continuo: interessano solo le notifiche
                            annunci.leggi_poi(sender, 0, t)
                        else:
                            annunci.leggi_poi(sender, int(sender.CachedProcessId or 0), t)
                    except Exception as e:  # l'elemento può sparire mentre lo si legge
                        log.debug("Annuncio non letto: %s", e)
                    return 0

            class Notifiche(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationNotificationEventHandler]

                def HandleNotificationEvent(self, sender, kind, processing, testo, attivita):
                    t = time.perf_counter()
                    try:
                        log.debug("Notifica «%s» (%s)", (testo or "")[:60], attivita)
                        pid = int(sender.CachedProcessId or 0)
                        if annunci.su_notifica:
                            annunci.su_notifica(str(testo or ""), pid, str(attivita or ""), t)
                        else:
                            annunci.su_annuncio(" ".join((testo or "").split()), pid, t)
                    except Exception as e:
                        log.debug("Notifica non letta: %s", e)
                    return 0

            class Focus(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

                def HandleFocusChangedEvent(self, sender):
                    t = time.perf_counter()
                    try:
                        segna_focus(sender)
                        if annunci.su_focus:
                            annunci.su_focus(t)
                    except Exception as e:
                        log.debug("Evento di focus non letto: %s", e)
                    return 0

            self._gestori = (Eventi(), Notifiche(), Focus())  # devono restare vivi quanto le iscrizioni
            radice = u.GetRootElement()
            for evento in (self._VIVA, self._ALLARME, self._FINESTRA):
                u.AddAutomationEventHandler(evento, radice, 7, richiesta, self._gestori[0])  # 7: tutto il desktop
            try:
                u.AddNotificationEventHandler(radice, 7, richiesta, self._gestori[1])
            except AttributeError:  # Windows troppo vecchio: restano aree vive e notifiche di Windows
                log.warning("Questo Windows non ha le notifiche di UI Automation")
            try:
                u.AddFocusChangedEventHandler(richiesta, self._gestori[2])
            except Exception as e:  # senza, resta il focus chiesto a Windows: come prima
                log.warning("Eventi di focus di UI Automation non agganciati: %s", e)
            log.info("In ascolto di notifiche e aree vive")
        except Exception:
            log.exception("Non riesco a iscrivermi a notifiche e aree vive")
        self.pronto.set()
        while True:
            time.sleep(3600)

    def leggi_poi(self, elemento, pid: int, t: float) -> None:
        """Dal gestore dell'evento: l'elemento si legge in un altro thread."""
        try:
            self._da_leggere.put_nowait((elemento, pid, t))
        except queue.Full:
            log.debug("Annuncio perso: chi li legge è fermo su un'applicazione")

    def _leggi(self) -> None:
        u, richiesta = uia(), cache()
        tutto = u.CreateTrueCondition()
        while True:
            el, pid, t = self._da_leggere.get()
            try:
                self.su_annuncio(_testo_di(el, tutto, richiesta), pid, t)
            except Exception as e:  # l'elemento può sparire mentre lo si legge
                log.debug("Annuncio non letto: %s", e)


def _testo_di(el, tutto, richiesta) -> str:
    """Il nome dell'elemento; se è vuoto (aree vive delle pagine), quello che contiene."""
    nome = " ".join((el.CachedName or "").split())
    if nome:
        return nome
    dentro = el.FindAllBuildCache(4, tutto, richiesta)
    pezzi = [" ".join((dentro.GetElement(i).CachedName or "").split())
             for i in range(min(dentro.Length, 40))]
    return " ".join(dict.fromkeys(p for p in pezzi if p))[:600]
