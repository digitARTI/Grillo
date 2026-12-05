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
ferma quando vuole): i tasti funzionano dopo 0,1-0,3 s invece di 0,4-1,3 (tools/misura_pagina.py,
a freddo). Il secondo passo è la lettura di sempre, e il suo indice prende il posto del primo
restando sullo stesso elemento; mentre lo si legge il browser risponde alle altre domande. Un tasto
che arriva in fondo all'indice parziale aspetta il resto invece di dire «non ce ne sono altri».
Una pagina corta il primo passo la legge tutta, e basta quello. Quando l'indice si rilegge per la
stessa pagina il primo passo non serve: c'è già quello vecchio.
"""

import ctypes
import logging
import os
import queue
import threading
import time
from ctypes import wintypes
from typing import Callable

from . import eventi
from .i18n import _, ngettext
from .impostazioni import leggi
from .tasti import VK

log = logging.getLogger("grillo.web")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

BROWSER = {"msedge.exe", "chrome.exe"}
VECCHIO = leggi("web.rileggi_dopo")  # secondi dopo i quali, a un tasto, l'indice si rifà (in sottofondo)
MIO = 1.5       # secondi entro cui un focus sull'elemento appena raggiunto è opera del lettore
PRIMI = 200     # elementi letti dal primo passo: più della prima schermata, per i primi tasti
PRIMO_PASSO = 0.2  # secondi al massimo per il primo passo, anche se non è arrivato a PRIMI
# Secondi per cui un tasto arrivato in fondo all'indice parziale aspetta il resto. Un altro tasto o
# il focus che si sposta lo annullano già; questo è solo un limite di buon senso.
ATTESA = 30.0

_NESSUN_TITOLO = 80050  # HeadingLevel: 80050 nessuno, 80051 livello 1, ...
_PROPRIETA = {"rid": 30000, "nome": 30005, "tipo": 30003, "titolo": 30173, "rif": 30157, "aria": 30101,
              "tab": 30009}
_DOCUMENTO, _TESTO, _RIGA, _TABELLA, _CAMPO, _COMBINATA = 50030, 50020, 50029, 50036, 50004, 50003
_COLLEGAMENTO, _PULSANTE, _CASELLA, _OPZIONE, _IMMAGINE, _ELENCO = 50005, 50000, 50002, 50013, 50006, 50008
# Elementi che per funzionare vogliono le frecce o le lettere: arrivandoci con Tab si scrive.
_SCRIVE = {_CAMPO, _COMBINATA, _ELENCO, 50007, 50015, 50016, 50019, 50011, 50024, _OPZIONE}
_CON_STATO = {_CAMPO, _COMBINATA, _CASELLA, _OPZIONE}  # il loro annuncio dipende da com'è adesso


def _riferimento(rif: int, aria: str) -> str:
    """Come si dice il punto di riferimento di una voce: dal tipo di UI Automation, se no dal ruolo ARIA."""
    per_tipo = {80001: _("form"), 80002: _("main"), 80003: _("navigation"), 80004: _("search")}
    per_aria = {"contentinfo": _("footer"), "banner": _("page header"), "complementary": _("complementary"),
                "region": _("region"), "form": _("form"), "search": _("search")}
    return per_tipo.get(rif) or per_aria.get(aria, "")


def _per_livello(n: int) -> Callable[[], str]:
    return lambda: _("more level {level} headings").format(level=n)


# tasto -> (come si dice «non ce ne sono altri», condizione sulla voce dell'indice); il testo si
# traduce quando serve, non all'importazione
QUALI: dict[int, tuple[Callable[[], str], Callable]] = {
    VK["h"]: (lambda: _("more headings"), lambda v: v.livello > 0),
    VK["k"]: (lambda: _("more links"), lambda v: v.tipo == _COLLEGAMENTO),
    VK["f"]: (lambda: _("more fields"), lambda v: v.tipo in _CON_STATO),
    VK["e"]: (lambda: _("more edit fields"), lambda v: v.tipo == _CAMPO),
    VK["b"]: (lambda: _("more buttons"), lambda v: v.tipo == _PULSANTE),
    VK["x"]: (lambda: _("more check boxes"), lambda v: v.tipo == _CASELLA),
    VK["c"]: (lambda: _("more combo boxes"), lambda v: v.tipo == _COMBINATA),
    VK["r"]: (lambda: _("more radio buttons"), lambda v: v.tipo == _OPZIONE),
    VK["t"]: (lambda: _("more tables"), lambda v: v.tipo == _TABELLA),
    VK["d"]: (lambda: _("more landmarks"), lambda v: v.rif != 0),
    VK["g"]: (lambda: _("more images"), lambda v: v.tipo == _IMMAGINE),
    VK["l"]: (lambda: _("more lists"), lambda v: v.tipo == _ELENCO),
    **{VK[str(n)]: (_per_livello(n), lambda v, n=n: v.livello == n) for n in range(1, 7)},
}
_SU, _GIU, _SINISTRA, _DESTRA, _INVIO, _SPAZIO, _ESC = (VK["su"], VK["giu"], VK["sinistra"], VK["destra"],
                                                         VK["invio"], VK["spazio"], VK["esc"])
# (con Ctrl+Alt, tasto): quello che il lettore si prende in una pagina, nelle due modalità
_TASTI_NAVIGAZIONE = frozenset({(False, vk) for vk in (*QUALI, _SU, _GIU, _INVIO, _SPAZIO)}
                               | {(True, vk) for vk in (_SU, _GIU, _SINISTRA, _DESTRA)})
_TASTI_SCRITTURA = frozenset({(False, _ESC)})


class Voce_:
    """Una voce dell'indice: un elemento della pagina con quel poco che serve a cercarlo e a dirlo."""
    __slots__ = ("el", "rid", "nome", "tipo", "livello", "rif", "aria", "tab")


class Indice:
    def __init__(self, hwnd: int, titolo: str):
        # ms: quanto si è aspettato prima di poter usare i tasti (con due passi, il primo);
        # ms_tutto: quanto è costato leggere tutta la pagina (con due passi, la somma; 0 se non si sa ancora).
        self.hwnd, self.titolo, self.quando, self.ms, self.ms_tutto = hwnd, titolo, time.perf_counter(), 0.0, 0.0
        self.voci: list[Voce_] = []
        self.per_rid: dict[tuple, int] = {}
        self.doc_rid: tuple = ()
        self.completo = True  # False: solo l'inizio della pagina (il primo passo), il resto sta arrivando


def titolo_finestra(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value.strip()


_programmi: dict[int, str] = {}


def e_browser(hwnd: int) -> bool:
    """La finestra è di Edge o di Chrome. Non basta la classe: è la stessa di Teams e di VS Code."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value not in _programmi:
        nome = ""
        h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                nome = os.path.basename(buf.value).lower()
            kernel32.CloseHandle(h)
        if len(_programmi) > 200:
            _programmi.clear()
        _programmi[pid.value] = nome
    return _programmi[pid.value] in BROWSER


_richiesta = None


def _cache():
    global _richiesta
    if _richiesta is None:
        r = eventi.uia().CreateCacheRequest()
        for pid in _PROPRIETA.values():
            r.AddProperty(pid)
        _richiesta = r
    return _richiesta


def _rid(valore) -> tuple:
    try:
        return tuple(int(x) for x in valore) if valore is not None else ()
    except (TypeError, ValueError):
        return ()


def _aggiungi(indice: Indice, el) -> None:
    """Un elemento letto con la cache di _PROPRIETA, in fondo all'indice."""
    valore = {}
    for nome, pid in _PROPRIETA.items():
        try:
            valore[nome] = el.GetCachedPropertyValue(pid)
        except Exception:
            valore[nome] = None
    v = Voce_()
    v.el, v.rid = el, _rid(valore["rid"])
    v.nome = " ".join(str(valore["nome"] or "").split())
    v.tipo, v.aria, v.tab = valore["tipo"], str(valore["aria"] or ""), bool(valore["tab"])
    titolo = valore["titolo"] if isinstance(valore["titolo"], int) else _NESSUN_TITOLO
    v.livello = titolo - _NESSUN_TITOLO if _NESSUN_TITOLO < titolo <= _NESSUN_TITOLO + 9 else 0
    v.rif = valore["rif"] if isinstance(valore["rif"], int) else 0
    indice.per_rid[v.rid] = len(indice.voci)
    indice.voci.append(v)


def _documento(u, indice: Indice):
    doc = u.ElementFromHandle(indice.hwnd).FindFirst(4, u.CreatePropertyCondition(30003, _DOCUMENTO))
    if doc:
        indice.doc_rid = _rid(doc.GetRuntimeId())
    return doc


def costruisci(hwnd: int) -> Indice | None:
    """Legge tutta la pagina della finestra. Lento (vedi in cima): va chiamato fuori dal thread del lettore."""
    try:
        u = eventi.uia()
        indice = Indice(hwnd, titolo_finestra(hwnd))
        t0 = time.perf_counter()
        doc = _documento(u, indice)
        if not doc:
            return None
        trovati = doc.FindAllBuildCache(4, u.CreateTrueCondition(), _cache())
        for i in range(trovati.Length):
            _aggiungi(indice, trovati.GetElement(i))
        indice.ms = indice.ms_tutto = (time.perf_counter() - t0) * 1000
        indice.quando = time.perf_counter()
        return indice
    except Exception as e:
        log.info("Pagina non letta nella finestra %s: %s", hwnd, e)
        return None


def costruisci_inizio(hwnd: int, quanti: int = PRIMI, secondi: float = PRIMO_PASSO) -> Indice | None:
    """Il primo passo: i primi elementi della pagina, nello stesso ordine di costruisci (quello del
    documento, nella vista dei controlli), letti con il TreeWalker una domanda al browser per volta.
    Si ferma a `quanti` elementi o dopo `secondi`: allora l'indice ha completo=False. Se arriva in
    fondo alla pagina prima, l'indice è completo e il secondo passo non serve."""
    try:
        u = eventi.uia()
        indice = Indice(hwnd, titolo_finestra(hwnd))
        t0 = time.perf_counter()
        doc = _documento(u, indice)
        if not doc:
            return None
        w, c, t1 = u.ControlViewWalker, _cache(), time.perf_counter()
        # giu: quanti livelli sotto il documento si è. Tornati a zero, la pagina è finita: non si
        # confronta con il documento a ogni risalita, e non si esce mai nell'interfaccia del browser.
        el, giu = w.GetFirstChildElementBuildCache(doc, c), 1
        while el:
            n = len(indice.voci)
            # Almeno un elemento: un indice vuoto vuol dire «la pagina non c'è ancora» (vedi _con_pazienza).
            if n >= quanti or (n and time.perf_counter() - t1 > secondi):
                indice.completo = False
                break
            _aggiungi(indice, el)
            figlio = w.GetFirstChildElementBuildCache(el, c)
            if figlio:
                el, giu = figlio, giu + 1
                continue
            while True:  # niente figli: il fratello dopo, o quello del primo antenato che ne ha uno
                fratello = w.GetNextSiblingElementBuildCache(el, c)
                if fratello:
                    el = fratello
                    break
                giu -= 1
                if giu == 0:
                    el = None
                    break
                el = w.GetParentElementBuildCache(el, c)
                if not el:  # l'elemento non c'è più: il resto lo legge il secondo passo
                    indice.completo = False
                    break
        indice.ms = (time.perf_counter() - t0) * 1000
        if indice.completo:
            indice.ms_tutto = indice.ms
        indice.quando = time.perf_counter()
        return indice
    except Exception as e:
        log.info("Inizio della pagina non letto nella finestra %s: %s", hwnd, e)
        return None


def _con_pazienza(leggi: Callable[[], Indice | None]) -> Indice | None:
    """I browser accendono l'accessibilità alla prima domanda, e una pagina appena aperta non c'è
    ancora: la risposta arriva dopo (misurato: 0,1-0,8 s). Si riprova spesso, per un paio di secondi
    in tutto: un tentativo a vuoto costa pochi millisecondi."""
    indice = leggi()
    for __ in range(24):
        if indice is not None and indice.voci:
            break
        time.sleep(0.1)
        indice = leggi()
    return indice


def _leggibile(voci: list[Voce_], i: int) -> bool:
    """Quello su cui si fermano le frecce: tutto ciò che ha qualcosa da dire, una volta sola."""
    v = voci[i]
    if v.rif:
        return True
    if not v.nome or (v.tipo == _RIGA and v.aria == "row"):
        return False
    if v.tipo == _TESTO:
        # L'etichetta scritta accanto a un campo e la didascalia di una tabella: le dice già l'elemento.
        vicini = [voci[j] for j in (i - 1, i + 1) if 0 <= j < len(voci)]
        if any(o.nome == v.nome and o.tipo != _TESTO for o in vicini):
            return False
    return True


class Pagina:
    """Lo stato della navigazione nella pagina che si ha davanti. Tutto nel thread del lettore,
    tranne la lettura dell'indice, che ha il suo thread e avvisa con accoda(("indice", ...))."""

    def __init__(self, voce, tasti, frase: Callable[[dict], str], ruoli: dict, accoda: Callable):
        self.voce, self.tasti, self.frase, self.ruoli, self.accoda = voce, tasti, frase, ruoli, accoda
        self.indice: Indice | None = None
        self.cursore = -1          # la voce dell'indice dove si è arrivati (-1: da nessuna parte)
        self.dentro = False        # il focus è nella pagina (non nella barra del browser)
        self.scrittura = False
        self._a_mano = False       # la modalità è stata scelta con il tasto: il focus non la cambia
        self._mio: tuple[tuple, float] = ((), 0.0)  # elemento a cui il lettore ha dato il focus, e quando
        self._focus_rid: tuple = ()  # l'elemento che aveva il focus all'ultima occhiata
        self._richieste: queue.Queue = queue.Queue()
        self._in_corso = False     # una lettura è in corso: vale fino all'indice completo (o a None)
        # Con l'indice parziale: quello che aspetta il resto della pagina (indice, quando, cosa rifare
        # quando arriva), e la lettura di Grillo+A da continuare (rid dell'ultima voce detta, quante ancora).
        self._sospeso: tuple[Indice, float, Callable] | None = None
        self._continua: tuple[tuple, int] | None = None
        threading.Thread(target=self._legge, name="pagina", daemon=True).start()

    # --- l'indice ------------------------------------------------------------------------------

    def _legge(self) -> None:
        while True:
            hwnd, primo = self._richieste.get()
            while not self._richieste.empty():  # conta solo l'ultima richiesta
                hwnd, primo = self._richieste.get()
            indice = inizio = None
            try:
                if primo:
                    # Pagina nuova: prima l'inizio, perché i tasti funzionino subito (vedi in cima).
                    inizio = _con_pazienza(lambda: costruisci_inizio(hwnd))
                    if inizio is None or inizio.completo:
                        indice, inizio = inizio, None  # niente pagina, o pagina corta già letta tutta
                    else:
                        self.accoda(("indice", hwnd, inizio))
                if indice is None and (inizio is not None or not primo):
                    indice = _con_pazienza(lambda: costruisci(hwnd))
                    if indice is not None and inizio is not None:
                        indice.ms, indice.ms_tutto = inizio.ms, inizio.ms + indice.ms
            except Exception:
                log.exception("Errore leggendo la pagina della finestra %s", hwnd)
                indice = None
            if indice is None:
                log.info("Nessuna pagina leggibile nella finestra %s", hwnd)
            self.accoda(("indice", hwnd, indice))  # sempre: chiude la lettura (_in_corso)

    def _richiedi(self, hwnd: int) -> None:
        if not self._in_corso:
            self._in_corso = True
            vecchio = self.indice
            primo = vecchio is None or vecchio.hwnd != hwnd or vecchio.titolo != titolo_finestra(hwnd)
            self._richieste.put((hwnd, primo))

    def pronto(self, hwnd: int, indice: Indice | None, focus: dict | None) -> None:
        """È arrivato un indice nuovo: solo l'inizio della pagina (completo False, e allora la
        lettura continua), tutta la pagina, o None (la pagina non si legge)."""
        parziale = indice is not None and not indice.completo
        if not parziale:
            self._in_corso = False
        if indice is None or hwnd != user32.GetForegroundWindow():
            if not parziale:
                self._sospeso = self._continua = None
            return
        if titolo_finestra(hwnd) != indice.titolo:
            if not parziale:
                self._sospeso = self._continua = None
                self._richiedi(hwnd)  # nel frattempo la pagina è cambiata
            return  # (con l'inizio si aspetta il resto: a quel punto si rilegge)
        vecchio = self.indice
        stessa = bool(vecchio) and vecchio.hwnd == hwnd and vecchio.titolo == indice.titolo
        if parziale and stessa and vecchio.completo:
            return  # c'è già tutta la pagina (anche se vecchia): l'inizio non serve
        if stessa and 0 <= self.cursore < len(vecchio.voci):
            # Stessa pagina riletta, o completata dopo l'inizio: si resta sullo stesso elemento.
            self.cursore = indice.per_rid.get(vecchio.voci[self.cursore].rid, min(self.cursore, len(indice.voci) - 1))
        else:
            self.cursore = -1
        self.indice = indice
        if parziale:
            log.info("Pagina «%s»: i primi %d elementi in %.0f ms", indice.titolo[:60], len(indice.voci), indice.ms)
        else:
            log.info("Pagina «%s»: %d elementi in %.0f ms (tutta in %.0f ms)", indice.titolo[:60],
                     len(indice.voci), indice.ms, indice.ms_tutto)
        if focus:
            self._valuta(focus)  # (se il focus è andato altrove, qui si scordano tasto e lettura in attesa)
        if parziale:
            return
        sospeso, continua = self._sospeso, self._continua
        self._sospeso = self._continua = None
        if not stessa:
            return
        # La pagina è completa: quello che aspettava il resto riparte (se nel frattempo non si è fatto altro).
        if sospeso and sospeso[0].hwnd == hwnd and sospeso[0].titolo == indice.titolo \
                and time.perf_counter() - sospeso[1] < ATTESA:
            sospeso[2]()
        elif continua and self.voce.parla():
            dopo = indice.per_rid.get(continua[0])
            if dopo is not None:
                for i in [i for i in range(dopo + 1, len(indice.voci)) if _leggibile(indice.voci, i)][:continua[1]]:
                    self.voce.di(self._detto(indice.voci[i]), interrompi=False)

    def fuori(self) -> None:
        self.dentro, self._a_mano, self._focus_rid = False, False, ()
        self._sospeso = self._continua = None
        self.tasti.rapidi = None

    def _tasti(self) -> None:
        self.tasti.rapidi = None if not self.dentro else _TASTI_SCRITTURA if self.scrittura else _TASTI_NAVIGAZIONE

    def _valuta(self, d: dict) -> bool:
        """Dove sta il focus rispetto alla pagina, e in che modalità si è. True se il focus ce l'ha
        messo il lettore navigando (allora è già stato detto)."""
        indice, rid = self.indice, _rid(d.get("rid"))
        mio = bool(rid) and rid == self._mio[0] and time.perf_counter() - self._mio[1] < MIO
        prima = (self.dentro, self.scrittura)
        pos = indice.per_rid.get(rid) if rid else None
        self.dentro = pos is not None or (bool(rid) and rid == indice.doc_rid)
        # Cursore e modalità si rivedono solo quando il focus va davvero su un altro elemento. Il
        # lettore guarda il focus anche dopo ogni tasto: se ogni volta riportasse lì il cursore, le
        # frecce ripartirebbero dal focus invece che da dove si è arrivati; e lo stesso campo che
        # cambia valore non deve riportare in scrittura chi ne è uscito con Esc.
        spostato = rid != self._focus_rid
        if indice.completo or self.dentro:
            # Con solo l'inizio della pagina, un focus che non c'è forse è più avanti: lo si guarda
            # di nuovo, come nuovo, quando arriva tutta la pagina.
            self._focus_rid = rid
        if spostato and not mio:
            self._sospeso = self._continua = None  # il focus è andato altrove: il tasto in attesa non vale più
        if pos is not None and spostato and not mio:
            self.cursore = pos
        if self.dentro and spostato and not mio and not self._a_mano:
            self.scrittura = d.get("tipo") in _SCRIVE
        self._tasti()
        if self.dentro and prima[0] and prima[1] != self.scrittura:
            self.voce.di(_("typing mode") if self.scrittura else _("browse mode"), interrompi=False)
        return mio

    def su_focus(self, d: dict, finestra: int) -> bool:
        """Chiamata ogni volta che il lettore guarda il focus. True se l'annuncio va saltato (vedi _valuta)."""
        if not e_browser(finestra):
            if self.dentro or self.tasti.rapidi:
                self.fuori()
            return False
        indice = self.indice
        if indice is None or indice.hwnd != finestra or indice.titolo != titolo_finestra(finestra):
            self.fuori()
            self.indice, self.cursore = None, -1
            self._richiedi(finestra)
            return False
        mio = self._valuta(d)
        if not self.dentro and time.perf_counter() - indice.quando > 1.0:
            self._richiedi(finestra)  # un elemento che l'indice non conosce: forse la pagina è cambiata
        return mio

    # --- i tasti -------------------------------------------------------------------------------

    def _annuncio(self, v: Voce_) -> str:
        if v.livello:
            return _("{name}, heading level {level}").format(name=v.nome, level=v.livello)
        if v.rif:
            quale = _riferimento(v.rif, v.aria)
            return ", ".join(p for p in (v.nome, quale, _("landmark")) if p)
        if v.tipo in _CON_STATO:
            try:  # una domanda al browser (5-30 ms): il valore e la spunta sono quelli di adesso
                return self.frase(eventi.descrivi(v.el.BuildUpdatedCache(eventi.cache())))
            except Exception:
                pass
        if v.tipo == _TABELLA:
            try:
                righe, colonne = v.el.GetCurrentPropertyValue(30062), v.el.GetCurrentPropertyValue(30063)
                if righe and colonne:
                    if colonne == 1:
                        detto = ngettext("{name}, table, {n} row, 1 column", "{name}, table, {n} rows, 1 column", righe)
                    else:
                        detto = ngettext("{name}, table, {n} row, {columns} columns",
                                         "{name}, table, {n} rows, {columns} columns", righe)
                    return detto.format(name=v.nome, n=righe, columns=colonne).lstrip(", ")
            except Exception:
                pass
        return ", ".join(p for p in (v.nome, self.ruoli.get(v.tipo, "")) if p) or _("unnamed item")

    def _arriva(self, pos: int, t: float, testo: str | None = None) -> None:
        v = self.indice.voci[pos]
        self.cursore = pos
        self.voce.di(testo or self._annuncio(v), da=t)
        # Dopo la voce, non prima: il focus segue il cursore (così Tab riparte da qui e la pagina
        # scorre), ma è una domanda al browser e non deve ritardare il suono.
        try:
            if v.tab:
                self._mio = (v.rid, time.perf_counter())
                v.el.SetFocus()
            else:
                from comtypes.gen.UIAutomationClient import IUIAutomationScrollItemPattern

                scorri = v.el.GetCurrentPattern(10017)
                if scorri:
                    scorri.QueryInterface(IUIAutomationScrollItemPattern).ScrollIntoView()
        except Exception as e:
            log.debug("Focus non spostato su «%s»: %s", v.nome[:40], e)

    def _cerca(self, vale: Callable[[int], bool], indietro: bool) -> int | None:
        n = len(self.indice.voci)
        giro = range(self.cursore - 1, -1, -1) if indietro else range(self.cursore + 1, n)
        return next((i for i in giro if vale(i)), None)

    def rapido(self, ctrl_alt: bool, maiusc: bool, vk: int, t: float) -> object | None:
        """Un tasto preso dal lettore dentro una pagina. Restituisce l'elemento da attivare, se il
        tasto era Invio o Spazio: l'attivazione e il suo esito li dice il lettore."""
        self._sospeso = self._continua = None  # un tasto nuovo prende il posto di quello in attesa
        indice = self._davanti()
        if indice is None:
            return None
        if vk == _ESC:
            self.scrittura, self._a_mano = False, False
            self._tasti()
            self.voce.di(_("browse mode"), da=t)
            return None
        if self._cambiata(indice, t):
            return None
        voci = indice.voci
        da_attivare = None
        if ctrl_alt:
            self._tabella(vk, t)
        elif vk in (_INVIO, _SPAZIO):
            v = voci[self.cursore] if 0 <= self.cursore < len(voci) else None
            if v is not None and v.tipo in (_CAMPO, _COMBINATA):
                self.scrittura, self._a_mano = True, False
                self._tasti()
                self._mio = (v.rid, time.perf_counter())
                try:
                    v.el.SetFocus()
                except Exception:
                    pass
                self.voce.di(_("typing mode"), da=t)
            else:
                da_attivare = v.el if v is not None else eventi.elemento_focus()
        elif vk in (_SU, _GIU):
            pos = self._cerca(lambda i: _leggibile(voci, i), vk == _SU)
            if pos is not None:
                self._arriva(pos, t)
            elif vk == _GIU and not indice.completo:
                self._aspetta(indice, t, lambda: self.rapido(ctrl_alt, maiusc, vk, t))
            else:
                self.voce.di(_("Start of page") if vk == _SU else _("End of page"), da=t)
        elif vk in QUALI:
            self.vai_tipo(vk, maiusc, t)
        self._se_vecchio(indice)
        return da_attivare

    # I controlli di rapido, che valgono anche per il rotore (dal_rotore).
    def _davanti(self) -> Indice | None:
        """L'indice, se è della finestra in primo piano; altrimenti si esce dalla pagina."""
        indice = self.indice
        if indice is None or user32.GetForegroundWindow() != indice.hwnd:
            self.fuori()
            return None
        return indice

    def _cambiata(self, indice: Indice, t: float) -> bool:
        """Il titolo della finestra è cambiato (si è andati a un'altra pagina): l'indice non vale più."""
        if titolo_finestra(indice.hwnd) == indice.titolo:
            return False
        self.voce.di(_("Page loading"), da=t)
        self.indice, self.cursore = None, -1
        self.fuori()
        self._richiedi(indice.hwnd)
        return True

    def _se_vecchio(self, indice: Indice) -> None:
        if time.perf_counter() - indice.quando > VECCHIO:
            self._richiedi(indice.hwnd)

    def dal_rotore(self, vk_tipo: int, indietro: bool, t: float) -> None:
        """Il rotore su un tipo (titoli, collegamenti...): come il tasto, con gli stessi controlli della pagina."""
        self._sospeso = self._continua = None
        indice = self._davanti()
        if indice is None or self._cambiata(indice, t):
            return
        self.vai_tipo(vk_tipo, indietro, t)
        self._se_vecchio(indice)

    def vai_tipo(self, vk_tipo: int, indietro: bool, t: float) -> None:
        """Al prossimo (o al precedente) elemento di un tipo: il tasto di QUALI (H, K, ...), o il rotore.
        In avanti, oltre la parte della pagina già letta, aspetta il resto invece di dire «non ci sono»."""
        self._sospeso = self._continua = None
        indice = self.indice
        altri, vale = QUALI[vk_tipo]
        pos = self._cerca(lambda i: vale(indice.voci[i]), indietro)
        if pos is not None:
            self._arriva(pos, t)
        elif not indietro and not indice.completo:
            self._aspetta(indice, t, lambda: self.vai_tipo(vk_tipo, indietro, t))
        else:
            self.voce.di(_("There are no {things} {where}").format(
                things=altri(), where=_("above") if indietro else _("below")), da=t)

    def _aspetta(self, indice: Indice, t: float, rifai: Callable[[], object]) -> None:
        """Si è arrivati in fondo all'indice parziale: all'indietro c'è tutto (l'indice parziale è
        l'inizio della pagina), in avanti il resto deve ancora arrivare. Il tasto si rifà allora
        quando arriva (vedi pronto), invece di dire «non ce ne sono altri»."""
        self._sospeso = (indice, t, rifai)
        self.voce.di(_("Reading the rest of the page"), da=t)
        self._richiedi(indice.hwnd)  # di solito la lettura è già in corso, e allora non fa niente

    def cambia(self) -> None:
        """Tasto Grillo + Spazio: da navigazione a scrittura e ritorno, a mano."""
        if not self.dentro:
            self.voce.di(_("There is no web page here"))
            return
        self._sospeso = self._continua = None
        self.scrittura, self._a_mano = not self.scrittura, True
        self._tasti()
        self.voce.di(_("typing mode") if self.scrittura else _("browse mode"))

    def _detto(self, v: Voce_) -> str:
        """Come _annuncio, ma senza domande al browser: per leggere o mandare via tutta la pagina."""
        if v.livello or v.rif:
            return self._annuncio(v)
        return ", ".join(p for p in (v.nome, self.ruoli.get(v.tipo, "")) if p)

    def testo(self, hwnd: int) -> str:
        """Il testo della pagina di quella finestra, un elemento per riga. Vuoto se non è stata letta
        tutta: con solo l'inizio, chi chiede (capire.py) fa meglio a prendere il testo per altre vie."""
        indice = self.indice
        if indice is None or indice.hwnd != hwnd or not indice.completo:
            return ""
        return "\n".join(self._detto(indice.voci[i]) for i in range(len(indice.voci)) if _leggibile(indice.voci, i))

    def leggi_da_qui(self) -> bool:
        """Legge la pagina dal cursore in poi. False se non si è in navigazione: decide il lettore."""
        if not self.dentro or self.scrittura or self.indice is None:
            return False
        self._sospeso = self._continua = None
        indice, quanti = self.indice, 500
        voci = indice.voci
        da_dire = [i for i in range(max(self.cursore, 0), len(voci)) if _leggibile(voci, i)][:quanti]
        if not da_dire:
            if indice.completo:
                self.voce.di(_("End of page"))
            else:  # con solo l'inizio della pagina, si ricomincia quando arriva il resto
                self._aspetta(indice, time.perf_counter(), self.leggi_da_qui)
            return True
        for n, i in enumerate(da_dire):
            self.voce.di(self._detto(voci[i]), interrompi=n == 0)
        if not indice.completo and len(da_dire) < quanti:
            # Con solo l'inizio della pagina, il resto si mette in coda quando arriva, se intanto la
            # lettura non è stata interrotta (vedi pronto).
            self._continua = (voci[da_dire[-1]].rid, quanti - len(da_dire))
        return True

    # --- tabelle: Ctrl+Alt+frecce --------------------------------------------------------------

    def _tabella(self, vk: int, t: float) -> None:
        from comtypes.gen import UIAutomationClient as U

        voci = self.indice.voci
        if not 0 <= self.cursore < len(voci):
            self.voce.di(_("You are not in a table"), da=t)
            return
        u, el = eventi.uia(), voci[self.cursore].el
        try:
            if voci[self.cursore].tipo == _TABELLA:
                griglia = el.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
                riga, colonna, mossa = 0, 0, (0, 0)
            else:
                cella = None
                for __ in range(6):  # la cella è l'elemento stesso o uno dei suoi contenitori
                    if el is None:
                        break
                    schema = el.GetCurrentPattern(10007)
                    if schema:
                        cella = schema.QueryInterface(U.IUIAutomationGridItemPattern)
                        break
                    el = u.ControlViewWalker.GetParentElement(el)
                if cella is None:
                    self.voce.di(_("You are not in a table"), da=t)
                    return
                riga, colonna = cella.CurrentRow, cella.CurrentColumn
                griglia = cella.CurrentContainingGrid.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
                mossa = {_SU: (-1, 0), _GIU: (1, 0), _SINISTRA: (0, -1), _DESTRA: (0, 1)}[vk]
            riga, colonna = riga + mossa[0], colonna + mossa[1]
            if not (0 <= riga < griglia.CurrentRowCount and 0 <= colonna < griglia.CurrentColumnCount):
                self.voce.di(_("Table edge"), da=t)
                return
            nuova = griglia.GetItem(riga, colonna)
            parti = []
            if mossa[1] and riga > 0:  # cambiando colonna si dice prima di che colonna si tratta
                testa = griglia.GetItem(0, colonna)
                if testa and (testa.CurrentAriaRole or "") == "columnheader":
                    parti.append(self._testo(testa))
            parti.append(self._testo(nuova) or _("empty cell"))
            parti.append(_("column {number}").format(number=colonna + 1) if mossa[1]
                         else _("row {number}").format(number=riga + 1) if mossa[0]
                         else _("row {row}, column {column}").format(row=riga + 1, column=colonna + 1))
            pos = self.indice.per_rid.get(_rid(nuova.GetRuntimeId()))
            if pos is not None:
                self.cursore = pos
            self.voce.di(", ".join(p for p in parti if p), da=t)
        except Exception as e:
            log.info("Tabella non letta: %s", e)
            self.voce.di(_("I can't read the table"), da=t)

    @staticmethod
    def _testo(el) -> str:
        nome = " ".join((el.CurrentName or "").split())
        if nome:
            return nome
        dentro = el.FindAll(4, eventi.uia().CreateTrueCondition())
        pezzi = [" ".join((dentro.GetElement(i).CurrentName or "").split()) for i in range(min(dentro.Length, 20))]
        return " ".join(dict.fromkeys(p for p in pezzi if p))
