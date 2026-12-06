# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettore di schermo di Grillo (fase A): dice dove si è mentre ci si sposta con la tastiera.

    python -m grillo --lettore

Non usa nessun modello di linguaggio e funziona senza rete: eventi di Windows e tasti diventano
frasi, e la voce veloce (parlato.py) le dice subito. I comandi si danno tenendo premuto il
tasto Grillo (Ins o Bloc Maiusc) e seguono dove possibile quelli di NVDA, così chi viene da lì
non deve reimparare. L'elenco è in COMANDI; tasto Grillo + 1 lo legge.
"""

import ctypes
import datetime as dt
import logging
import os
import queue
import re
import threading
import time
from ctypes import wintypes
from typing import Callable

from . import braille, braille_hid, braille_presentazione, braille_tasti, braille_traduci, capire, eventi, fuoco, java, menu, revisione, ricevitori, touchpad, web
from .dizionario import Pronuncia
from .etichette import ETICHETTE
from .moduli import CAMPO, SCRIVIBILI, Registro, programmi
from .gesti import Gesti
from . import comandi, impostazioni
from .i18n import _, current_language, ngettext, pgettext
from .impostazioni import leggi
from .parlato import VELOCITA, VOLUME, Voce, segnale_errore
from .comandi import COMANDI
from .rotore import Modo, Rotore
from .tasti import ALT, CTRL, MAIUSC, VK, WIN, TabellaPerLingua, Tasti

log = logging.getLogger("grillo.lettore")
log_barra = logging.getLogger("grillo.barra.lettore")  # finisce anche in logs/braille.log
user32 = ctypes.WinDLL("user32", use_last_error=True)

def _ruoli() -> dict[int, str]:
    return {50000: _("button"), 50001: _("calendar"), 50002: _("check box"), 50003: _("combo box"),
            50004: _("edit"), 50005: _("link"), 50006: _("image"), 50008: _("list"), 50009: _("menu"),
            50010: _("menu bar"), 50012: _("progress bar"), 50013: _("radio button"),
            50014: _("scroll bar"), 50015: _("slider"), 50016: _("spin box"), 50017: _("status bar"),
            50018: _("tab control"), 50019: _("tab"), 50021: _("tool bar"), 50022: _("tool tip"),
            50023: _("tree view"), 50026: _("group"), 50028: _("grid"), 50030: _("document"),
            50031: _("menu button"), 50032: _("window"), 50034: _("header"), 50035: _("header"),
            50036: _("table"), 50037: _("title bar")}


# Come si chiama ad alta voce ogni tipo di controllo. Quelli che mancano non si dicono: di una
# voce d'elenco o di un testo basta il nome. Si traduce quando serve, non all'importazione.
RUOLI = TabellaPerLingua(_ruoli)


def _stati_detti() -> tuple[str, ...]:
    """Gli stati che il lettore dice dopo il nome e il ruolo (vedi stati): si preparano in anticipo."""
    return (_("checked"), _("not checked"), _("half checked"), _("selected"), _("not selected"),
            pgettext("item with a check box", "checked"), pgettext("item with a check box", "not checked"), pgettext("item with a check box", "half checked"), _("pressed"), _("not pressed"), pgettext("switch", "on"),
            pgettext("switch", "off"), _("expanded"), _("collapsed"), _("unavailable"), _("read only"), _("submenu"))
_CASELLA, _COMBINATA, _OPZIONE, _SCHEDA = 50002, 50003, 50013, 50019
_VOCE_DI_MENU = 50011
_CELLA = 50029
ECO_AVVISO, ECO_LUNGO = 600, 5000   # caratteri: un avviso sulla barra, e al massimo quello che si mette sulla barra                          # DataItem: le celle di Excel, di Word e delle tabelle web
_VOCI = {50007, 50024, 50029}           # voci di elenco, di albero, righe
_CAMPO, _SCRIVIBILI = CAMPO, SCRIVIBILI  # dove si scrive (vedi moduli.Modulo)
_CONTENITORI = {50032, 50033, 50026, 50008, 50023, 50021, 50018, 50010, 50025, 50037, 50036, 50028}

def _caratteri() -> dict[str, str]:
    return {" ": _("space"), ".": _("dot"), ",": _("comma"), ";": _("semicolon"), ":": _("colon"),
            "!": _("exclamation mark"), "?": _("question mark"), "-": _("dash"), "_": _("underscore"),
            "'": _("apostrophe"), '"': _("quote"), "(": _("open parenthesis"), ")": _("close parenthesis"),
            "[": _("open bracket"), "]": _("close bracket"), "{": _("open brace"), "}": _("close brace"),
            "/": _("slash"), "\\": _("backslash"), "@": _("at"), "#": _("hash"), "*": _("star"),
            "+": _("plus"), "=": _("equals"), "<": _("less than"), ">": _("greater than"), "&": _("and sign"),
            "%": _("percent"), "€": _("euro"), "$": _("dollar"), "|": _("vertical bar")}


# Come si dice ogni carattere che non è una lettera o una cifra; si traduce quando serve.
CARATTERI = TabellaPerLingua(_caratteri)


def _giorni() -> list[str]:
    return [_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"), _("Sunday")]


def _mesi() -> list[str]:
    return [_("January"), _("February"), _("March"), _("April"), _("May"), _("June"), _("July"), _("August"),
            _("September"), _("October"), _("November"), _("December")]

DOPO_IL_TASTO = 0.12  # secondi: rete di sicurezza se dopo un tasto non arriva nessun evento
DOPO_UN_CAMBIO = 0.5  # secondi dopo un tasto in cui un «qui è cambiato qualcosa» va guardato
RIPETUTO = 2.0        # secondi entro cui lo stesso avviso non si ripete
MENTRE_COMPARE = 0.6  # secondi in cui lo stesso elemento, se cambia solo posto sullo schermo, non si ripete
SENZA_RISPOSTA = 3.0  # secondi in cui si riprova se alla domanda «chi ha il focus?» Windows risponde con la scrivania
DI_PASSAGGIO = 0.25   # secondi che il focus deve restare su una finestra o un pannello perché si dica (fuoco.py)
DOPO_LA_SCELTA = 0.08  # secondi: un suggerimento scelto si dice se intanto il focus non è andato altrove
DOPO_IL_CURSORE = 0.06  # secondi: se Windows non dice che il cursore si è mosso, si legge lo stesso
SEGUITO_CONSOLE = 10.0  # secondi entro cui un output di console nuovo prende il posto di quello non ancora detto
BATTITO = 2.0         # secondi tra un «vivo» e l'altro al supervisore: se smettono, il lettore è fermo
COL_FOCUS = 0.5       # secondi: quanto aspetta il testo di una finestra di Grillo il focus con cui dirsi

# Tasti che spostano il cursore nel testo -> cosa leggere dopo (con Ctrl, senza Ctrl).
_SPOSTA = {0x25: (eventi.PAROLA, eventi.CARATTERE), 0x27: (eventi.PAROLA, eventi.CARATTERE),
           0x26: (eventi.RIGA, eventi.RIGA), 0x28: (eventi.RIGA, eventi.RIGA),
           0x21: (eventi.RIGA, eventi.RIGA), 0x22: (eventi.RIGA, eventi.RIGA),
           0x24: (eventi.RIGA, eventi.CARATTERE), 0x23: (eventi.RIGA, eventi.CARATTERE),
           0x2E: (eventi.CARATTERE, eventi.CARATTERE)}
# Lavori del lettore che nascono da un evento di Windows o di UI Automation: l'ultimo campo è quando è arrivato
_DA_EVENTO = {"guarda", "cursore", "menu", "menu_java", "scelta", "annuncio", "notifica"}
_FRECCE = {0x25, 0x26, 0x27, 0x28, 0x21, 0x22, 0x23, 0x24}  # frecce, pagina su e giù, inizio e fine
_SELEZIONE = -1  # al posto dell'unità di testo: dopo Maiuscolo + freccia si legge la selezione
_CANCELLATO = -2  # dopo Backspace: si dice il carattere che è sparito dalla riga

# Il rotore (Grillo+Alt+frecce): cosa fanno su e giù in ogni modo (le chiavi di rotore.MODI).
_ROTORE_WEB = {"titoli": VK["h"], "collegamenti": VK["k"], "campi": VK["f"], "pulsanti": VK["b"],
               "riferimenti": VK["d"]}  # come il tasto nella pagina: su con Maiuscolo, giù senza
# (tasto su, tasto giù), con Ctrl, cosa leggere dopo
_ROTORE_TESTO = {"caratteri": ((0x25, 0x27), False, eventi.CARATTERE),
                 "parole": ((0x25, 0x27), True, eventi.PAROLA),
                 "righe": ((0x26, 0x28), False, eventi.RIGA)}
# (comando per su, comando per giù): giù abbassa, come in VoiceOver; l'eco su e giù lo cambiano
_ROTORE_IMPOSTAZIONI = {"velocita": ("piu_veloce", "piu_lento"), "volume": ("piu_forte", "piu_piano"),
                        "eco_caratteri": ("cambia_eco_caratteri",) * 2, "eco_parole": ("cambia_eco_parole",) * 2}
# I gesti della modalità touchpad (gesti.py): sempre, solo in una pagina in navigazione, altrove.
_GESTI_ROTORE = {"gira+": "rotore_destra", "gira-": "rotore_sinistra", "su": "rotore_su", "giu": "rotore_giu"}
_GESTI_PAGINA = {"destra": VK["giu"], "sinistra": VK["su"], "doppio_tocco": VK["invio"]}
_GESTI_OGGETTI = {"destra": "oggetto_successivo", "sinistra": "oggetto_precedente", "doppio_tocco": "oggetto_attiva"}
_NEUTRO = 0xFF  # un codice che non è nessun tasto (come in tasti.py): Alt lasciato dopo non apre il menu
_ESTESO, _SU_TASTO = 1, 2  # KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP


def _cancellato(prima: tuple[str, int] | None, dopo: tuple[str, int] | None) -> str | None:
    """Il carattere tolto da Backspace, se la riga di adesso è quella di prima senza esattamente il
    carattere prima del cursore. Altrimenti None: meglio tacere che dire un carattere sbagliato."""
    if not prima or not dopo:
        return None
    (r0, p0), (r1, p1) = prima, dopo
    if p0 >= 1 and p1 == p0 - 1 and r1 == r0[:p0 - 1] + r0[p0:]:
        return r0[p0 - 1]
    return None
_FRASI = re.compile(r"(?<=[.!?;:])\s+|[\r\n]+")


def _interruttore(d: dict) -> bool:
    """Gli interruttori delle finestre moderne (Impostazioni di Windows): per UI Automation sono pulsanti."""
    return bool(d.get("ha_spunta")) and str(d.get("classe") or "").endswith("ToggleSwitch")


def stati(d: dict) -> list[str]:
    """Lo stato di un elemento, a parole: è quello che si ripete quando cambia (una spunta, un valore)."""
    tipo, out = d.get("tipo"), []
    if d.get("ha_spunta") and tipo == _OPZIONE:
        # Un pulsante di opzione è «selezionato» o no. Firefox ne espone anche la spunta: una volta basta.
        if not d.get("ha_selezione"):
            out.append(_("selected") if d.get("spunta") == 1 else _("not selected"))
    elif d.get("ha_spunta"):
        s = d.get("spunta")
        if tipo == _CASELLA:
            out.append({0: _("not checked"), 1: _("checked")}.get(s, _("half checked")))
        elif _interruttore(d):
            out.append(pgettext("switch", "on") if s == 1 else pgettext("switch", "off"))
        elif tipo in _VOCI:  # una voce d'albero o d'elenco con la sua casella (Opzioni cartella)
            out.append({0: pgettext("item with a check box", "not checked"), 1: pgettext("item with a check box", "checked")}.get(s, pgettext("item with a check box", "half checked")))
        else:
            out.append(_("pressed") if s == 1 else _("not pressed"))
    if d.get("ha_selezione"):
        if tipo in (_SCHEDA, _OPZIONE):
            out.append(_("selected") if d.get("selezionato") else _("not selected"))
        elif tipo in _VOCI and not d.get("selezionato"):
            out.append(_("not selected"))
    if d.get("ha_espansione") and d.get("espansione") in (0, 1):
        # Una voce di menu che si apre è un «sottomenu», aperto o chiuso: così non cambia stato mentre
        # il menu si apre e si chiude, e non si sente «espanso» e subito dopo «compresso».
        out.append(_("submenu") if tipo == _VOCE_DI_MENU else _("expanded") if d["espansione"] == 1 else _("collapsed"))
    if d.get("password"):
        out.append(_("password"))
    elif tipo in (_CAMPO, _COMBINATA) and d.get("ha_valore"):
        # Di un documento no: il «valore» è tutto il testo, e arrivandoci si sentirebbe l'inizio
        # della pagina a ogni cambio di finestra. Il testo si legge con le frecce e con i comandi.
        valore = " ".join(str(d.get("valore") or "").split())
        out.append(valore[:200] if valore else _("empty"))
    elif d.get("ha_intervallo") and isinstance(d.get("intervallo"), (int, float)):
        numero = f"{d['intervallo']:g}"
        out.append(numero.replace(".", ",") if current_language() == "it" else numero)  # la virgola dei decimali
    if tipo in _SCRIVIBILI and d.get("sola_lettura") and d.get("ha_valore"):
        out.append(_("read only"))
    out += d.get("di_menu") or []  # di una voce di menu classico: spuntata, sottomenu, la scorciatoia
    if d.get("abilitato") is False:
        out.append(_("unavailable"))
    return out


def cambi(d: dict, nuovi: list[str], freccia: bool) -> list[str]:
    """Quali cambi di stato dire dopo un tasto. Una voce d'elenco che perde la selezione perché con una
    freccia ci si è spostati sulla successiva non si dice: subito dopo arriva la voce nuova."""
    if freccia and d.get("tipo") in _VOCI and nuovi == [_("not selected")]:
        return []
    return nuovi


def parti(d: dict) -> list[tuple[str, str]]:
    """Di che cosa è fatto l'annuncio di un elemento, pezzo per pezzo: (campo, testo), con campo
    «nome», «ruolo», «stato» o «posizione». La voce le unisce in una frase (frase), il braille le
    abbrevia (braille.abbrevia). Un'etichetta imparata (Grillo+E) vale come nome."""
    nome = ETICHETTE.nome(d) or d.get("nome") or ""
    out = [("nome", nome)]
    ruolo = _("switch") if _interruttore(d) else RUOLI.get(d.get("tipo"))
    if ruolo:
        out.append(("ruolo", ruolo))
    elif not nome:
        out.append(("ruolo", str(d.get("tipo_locale") or _("element"))))
    out += [("stato", s) for s in stati(d)]
    try:
        if int(d.get("posizione") or 0) > 0 and int(d.get("quanti") or 0) > 0:
            out.append(("posizione", _("{position} of {total}").format(position=int(d["posizione"]), total=int(d["quanti"]))))
    except (TypeError, ValueError):
        pass
    return [(campo, testo) for campo, testo in out if testo]


def frase(d: dict) -> str:
    """Come si annuncia un elemento: nome, tipo, stato, posizione. Es. «Invia, pulsante»."""
    return ", ".join(testo for __, testo in parti(d))


def stesso(a: dict | None, b: dict | None, rettangolo: bool = True) -> bool:
    chiavi = ("tipo", "nome", "rect", "hwnd", "pid") if rettangolo else ("tipo", "nome", "hwnd", "pid")
    return bool(a and b) and all(a.get(k) == b.get(k) for k in chiavi)


def carattere(c: str) -> str:
    if c in CARATTERI:
        return CARATTERI[c]
    return _("capital {letter}").format(letter=c) if c.isupper() else c


def ora() -> str:
    n = dt.datetime.now()
    return _("It is {hour}:{minute:02d}, {weekday} {month} {day}").format(
        hour=n.hour, minute=n.minute, weekday=_giorni()[n.weekday()], day=n.day, month=_mesi()[n.month - 1])


def _genere_rev(e) -> str:
    """Che cosa è un elemento della revisione, a parole: il ruolo dalle regole, se no se è una scritta, un'icona
    o un riquadro (le chiavi di revisione.py restano in italiano)."""
    if e.ruolo:
        from .ruoli import ruolo_detto

        return ruolo_detto(e.ruolo)
    return {"scritta": _("caption"), "icona": _("icon"), "riquadro": _("box")}.get(e.tipo, e.tipo)


def _titolo(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    classe = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, classe, 64)
    return fuoco.titolo_da_dire(buf.value.strip(), classe.value)


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def processi_davanti() -> set[int]:
    """I processi della finestra in primo piano e di quelle che ospita. Il contenuto di un'app moderna
    (CalculatorApp dentro ApplicationFrameHost) o di una pagina WebView2 (nuovo Teams, nuovo Outlook,
    WhatsApp) è di un altro processo: i suoi avvisi valgono come quelli della finestra."""
    hwnd = user32.GetForegroundWindow()
    pids: set[int] = set()
    if not hwnd:
        return pids

    def aggiungi(h, __=None) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value:
            pids.add(pid.value)
        return True

    aggiungi(hwnd)
    user32.EnumChildWindows(hwnd, _WNDENUMPROC(aggiungi), 0)
    return pids


class Lettore:
    def __init__(self, voce: Voce | None = None, anche_finti: bool = False, con_ricevitori: bool = True):
        self.voce = voce or Voce()
        if self.voce.pronuncia is None:
            self.voce.pronuncia = Pronuncia()
        # Pronti in anticipo, quando la voce è libera: prima lettere, cifre e simboli (l'eco dei caratteri
        # non aspetta la sintesi), poi gli stati e i ruoli, che sono pezzi interi delle frasi del focus
        # («Ricordami, casella di controllo, non selezionata»): una spunta cambiata si dice subito. Un
        # ruolo a metà frase tiene la virgola, che per la voce è un altro pezzo (cambia l'intonazione).
        ruoli = list(dict.fromkeys(RUOLI.values()))
        self.voce.prepara([carattere(c) for c in "abcdefghijklmnopqrstuvwxyz0123456789"]
                          + list(CARATTERI.values()) + [_("empty"), _("end"), _("new line"), _("star")]
                          + list(_stati_detti()) + [r + "," for r in ruoli] + ruoli)
        self._stato()
        self.segnali = eventi.Segnali(self._su_segnale, lambda d, t: self._q.put(("menu", d, t)),
                                      lambda nome, ruolo, t: self._q.put(("scelta", nome, ruolo, t)),
                                      lambda: time.perf_counter() - self._tasto_a < DOPO_UN_CAMBIO)
        # I programmi Java (Swing): Windows ne vede solo la cornice, il resto si chiede a Java (java.py).
        self.java = java.Ponte(lambda t: self._q.put(("guarda", t)), lambda d, t: self._q.put(("menu_java", d, t)))
        self.annunci = eventi.Annunci(lambda testo, pid, t: self._q.put(("annuncio", testo, pid, t)),
                                      lambda t: self._q.put(("guarda", t)),
                                      lambda testo, pid, att, t: self._q.put(("notifica", testo, pid, att, t)))
        # Quello che le applicazioni dicono direttamente a NVDA e a JAWS (Sonarpad, per esempio).
        # con_ricevitori falso (banchi e prove del lettore): restano spenti, e il PC di prova non si
        # ritrova il servizio di NVDA aperto e il nome di JAWS registrato.
        self.ricevitori = ricevitori.Ricevitori(
            self._q.put, lambda canale: con_ricevitori and leggi(f"lettore.ricevi_{canale}"),
            ogni=ricevitori.OGNI if con_ricevitori else 0)
        self.ingresso = self.ricevitori.ingresso
        self.tasti = Tasti(self._su_tasto, self._su_comando, anche_finti,
                           lambda ca, m, vk: self._q.put(("rapido", ca, m, vk, time.perf_counter())))
        self.web = web.Pagina(self.voce, self.tasti, frase, RUOLI, self._q.put)
        # Che cosa va sulla barra braille (braille.py), e chi cerca e tiene collegata la barra (braille_hid.py).
        traduci, come = braille_traduci.scegli(leggi("braille.tabella"))
        log_barra.info("Braille: %s", come)
        self.braille = braille.Braille(None, traduci=traduci, durata_messaggi=leggi("braille.tempo_messaggi"),
                                       vuota=0)
        self.braille.presentazione = braille_presentazione.Presentazione.da_file(_file_braille())
        if leggi("braille.attivo"):
            self.barre = braille_hid.Cercatore(self._q.put, leggi("braille.cursore_lampeggia"),
                                                 produttori=leggi("braille.produttori"),
                                                 escludi={leggi("scheda.porta")}, driver=leggi("braille.driver"),
                                                 porta=leggi("braille.porta"), brltty=leggi("braille.brltty"))
        self.tasti.su_rilascio = lambda vk: self._q.put(("rilascio", vk, time.perf_counter()))
        self.tasti.su_rimesso = lambda: self._q.put(("tastiera_rimessa",))
        # Quello che Grillo dice per un comando va anche sulla barra (vedi _con_eco): la voce si avvolge qui.
        di_vera = self.voce.di

        def di_con_eco(testo, *a, **k):
            di_vera(testo, *a, **k)
            if self._eco is not None and testo and threading.current_thread() is self._filo:
                self._eco.append(str(testo))

        self.voce.di = di_con_eco
        self._filo = threading.Thread(target=self._gira, name="lettore", daemon=True)
        self._filo.start()

    @classmethod
    def per_prove(cls, voce, nome_finestra: Callable[[int], str] = lambda hwnd: "") -> "Lettore":
        """Il lettore con tutto il suo stato ma senza avviare niente: niente thread, ganci, voce vera, ponte
        di Java, pagina web, ricevitori né barre (sono None: chi prova li sostituisce con i suoi finti).
        nome_finestra: il programma in primo piano per il registro dei moduli (di base nessuno)."""
        l = cls.__new__(cls)
        l.voce = voce
        l.segnali = l.java = l.annunci = l.ricevitori = l.ingresso = l.tasti = l.web = None
        l._stato(nome_finestra)
        return l

    def _stato(self, nome_finestra: Callable[[int], str] | None = None) -> None:
        """I campi del lettore che non avviano niente (vedi per_prove). nome_finestra: per il registro dei
        moduli; senza, il programma vero della finestra in primo piano."""
        self.eco_caratteri = leggi("tastiera.eco_caratteri")
        self.eco_parole = leggi("tastiera.eco_parole")
        self.comandi = comandi.attivi()    # i tasti di base con quelli scelti dall'utente (tasti.json)
        # Con Grillo intero (nucleo.py): il canale verso gli altri processi, e se l'assistente c'è.
        self.canale = None
        self.assistente_vivo = False
        self.interfaccia_viva = False
        self._parlo = False                # Grillo+V tenuto: l'assistente sta ascoltando
        self._conferma: float | None = None  # quando è stata chiesta la conferma che aspetta un tasto
        self._riga: tuple[str, int] | None = None  # la riga del cursore e la sua posizione, per Backspace
        self._righe: tuple[float, bool] | None = None  # (tasto, il campo va a capo): vedi _piu_righe
        self._da_etichettare: dict | None = None   # l'elemento a cui si sta dando un nome (Grillo+E)
        self._proposta: tuple[dict, str] | None = None  # il nome proposto dalla vista (Grillo+Maiuscolo+E)
        self._rev = None                   # revisione dello schermo: (finestra, rettangolo, elementi, righe)
        self._rev_i = 0                    # l'elemento della revisione dove si è arrivati
        self._esci_a = 0.0                 # il primo Grillo+Q: al secondo si chiude
        self.chiuso = threading.Event()
        self.chiudendo = threading.Event()  # la chiusura è cominciata (chiuso arriva dopo, a voce finita)
        self._q: queue.Queue = queue.Queue()
        self._ultimo: dict | None = None   # l'elemento annunciato per ultimo
        self._ultimo_a = 0.0
        self._finestra = 0
        self._parola = ""
        self._tasto_a = 0.0                # quando è stato premuto l'ultimo tasto
        self._vk = 0                       # e quale
        self._muto_da = 0.0                # da quando alla domanda «chi ha il focus?» non arriva risposta
        self._verifica = 0.0               # quando riguardare il focus (0: non serve)
        self._guardato = 0.0               # quando si è guardato il focus l'ultima volta
        self._rimandato: tuple[dict, float] | None = None  # un elemento di passaggio, e da quando lo si vede
        self._leggi: tuple[int, float] | None = None  # dopo una freccia nel testo: (unità, quando)
        self._nav = None                   # oggetto della navigazione a oggetti (None: il focus)
        self._attivo: tuple[float, list[str]] | None = None  # oggetto appena attivato: (quando, stato di prima)
        self._trovati: list = []           # risultati dell'ultima ricerca
        self._console_a = -SEGUITO_CONSOLE  # quando è arrivato l'ultimo output di una console
        self._battito_a = 0.0              # l'ultimo «vivo» mandato al supervisore (Grillo intero)
        self._gen_finestra = 0             # la generazione della voce quando è stata chiesta la finestra intera
        self._trovato = 0
        self._cerca = ""
        self._zitto = False                # l'ultima attivazione non vuole «Fatto» (viene da una pagina web)
        self._scrivo = "cerca"             # a cosa serve quello che si sta scrivendo al lettore
        self._richiesta = 0                # l'ultima cosa chiesta al modello: le risposte vecchie si buttano
        self._scelta_detta: tuple[str, float] | None = None  # un suggerimento scelto: si dice se il focus non si muove
        self._scheda: tuple[str, float] | None = None       # la scheda appena scelta: la dice il prossimo focus
        self._col_focus: tuple[str, float] | None = None    # il testo di una pagina di Grillo: lo dice il prossimo focus
        self._barra_cursore = False        # un evento del cursore per la barra è già in coda
        self.braille = braille.Braille(None)  # quello vero lo mette __init__, con la tabella delle impostazioni
        self.barre: braille_hid.Cercatore | None = None
        self._annunciati: dict[str, float] = {}  # testo -> quando è stato detto, per non ripeterlo
        self._detti_da_app: dict[str, float] = {}  # lo stesso per quello che le app dicono a NVDA o a JAWS
        self._arretrato = ricevitori.Arretrato()  # quanta voce delle app aspetta ancora (solo dal thread del lettore)
        # I moduli per programma (moduli/): leggono i motori qui sopra (self.java, self.web) dal lettore.
        self.moduli = Registro.di_serie(self, nome_finestra)
        self.modulo = self.moduli.predefinito  # il modulo del focus annunciato
        self.rotore = Rotore()
        self._mappa_barra = braille_tasti.mappa(_file_braille("braille_tasti.json"), _metodi_comandi())
        self._scrittura = braille_tasti.Scrittura(self._indietro)   # la parola scritta dalla tastiera braille
        self._studio = False               # modalità studio: un tasto di instradamento dice il carattere
        self._intestazione = ""            # l'intestazione di colonna mostrata per ultima sulla barra
        self._assistente: tuple[str, float] = ("", 0.0)  # la risposta dell'assistente sulla barra, e quando
        self._formattazione = leggi("braille.formattazione")
        self._formati: tuple[str, list] | None = None   # la formattazione chiesta per l'ultima riga
        self.touchpad: touchpad.Touchpad | None = None  # la modalità touchpad, se accesa
        self._gesti: Gesti | None = None
        self._eco: list[str] | None = None  # quello che dice un comando, per la barra (vedi _con_eco)
        self._filo: threading.Thread | None = None  # il thread del lettore (None: non avviato)

    def pronto(self, secondi: float = 15.0) -> bool:
        return all(e.wait(secondi) for e in (self.voce._pronta, self.segnali.pronto, self.annunci.pronto,
                                             self.tasti.pronto))

    def _su_segnale(self, tipo: str, t: float) -> None:
        # I «cambi» arrivano a raffica da tutto il desktop: contano solo subito dopo un tasto.
        if tipo == "cursore":
            if self._leggi:
                self._q.put(("cursore", t))
            elif self.braille.display is not None and not self._barra_cursore:
                # Con la barra il cursore si segue sempre, anche quando lo sposta il mouse o l'app: una
                # volta per raffica (il flag si spegne quando il lettore lo prende).
                self._barra_cursore = True
                self._q.put(("cursore_barra", t))
        elif tipo == "focus" or t - self._tasto_a < DOPO_UN_CAMBIO:
            self._q.put(("guarda", t))

    # --- tastiera (thread del hook: solo cose immediate) ------------------------------------

    def _su_comando(self, ctrl: bool, maiusc: bool, vk: int, alt: bool) -> None:
        t = time.perf_counter()
        tp = self.touchpad
        if tp is not None and self.comandi.get(comandi.chiave(ctrl, maiusc, vk, alt), ("",))[0] == "modalita_touchpad":
            # Esce dalla modalità touchpad: il mouse si sblocca subito, anche se il thread del lettore è fermo
            # su un'applicazione che non risponde. Il resto (gesti di Windows, voce) lo fa il comando dalla coda.
            tp.attivo = False
        self._q.put(("comando", ctrl, maiusc, vk, t, alt))

    def _su_tasto(self, vk: int, ch: str) -> None:
        if vk in MAIUSC | ALT | WIN:
            return  # da soli non dicono niente e non interrompono: servono a comporre altri tasti
        self.voce.taci()
        self._q.put(("tasto", vk, ch, time.perf_counter(), bool(self.tasti._giu & CTRL),
                     bool(self.tasti._giu & MAIUSC)))

    # --- il lavoro -------------------------------------------------------------------------

    def _gira(self) -> None:
        while not self.chiuso.is_set():
            adesso = time.perf_counter()
            if self.canale and adesso - self._battito_a >= BATTITO:
                # Da questo thread, non da un altro: dice che il lettore lavora, non solo che il processo c'è.
                self._battito_a = adesso
                self.canale.invia({"t": "vivo", "a": "supervisore"})
            scadenze = [s for s in (self._verifica, self._leggi[1] + DOPO_IL_CURSORE if self._leggi else 0.0,
                                    self._attivo[0] + DOPO_IL_TASTO if self._attivo else 0.0,
                                    self._scelta_detta[1] + DOPO_LA_SCELTA if self._scelta_detta else 0.0,
                                    self._col_focus[1] + COL_FOCUS if self._col_focus else 0.0,
                                    (self._gesti.scadenza() or 0.0) if self._gesti else 0.0,
                                    self.braille.scadenza() or 0.0) if s]
            try:
                ev = self._q.get(timeout=max(0.0, min(scadenze) - adesso) if scadenze else 1.0)
            except queue.Empty:
                adesso = time.perf_counter()
                self.voce.segna(adesso)
                try:
                    if self._leggi and adesso >= self._leggi[1] + DOPO_IL_CURSORE:
                        self._cursore(adesso)
                    if self._attivo and adesso >= self._attivo[0] + DOPO_IL_TASTO:
                        self._attivato()
                    if self._scelta_detta and adesso >= self._scelta_detta[1] + DOPO_LA_SCELTA:
                        self._suggerimento()
                    if self._verifica and adesso >= self._verifica:
                        self._verifica = 0.0
                        self._riguarda()
                    if self._col_focus and adesso >= self._col_focus[1] + COL_FOCUS:
                        self._senza_focus()
                    if self._gesti:
                        self._gesti.tempo(adesso)
                    self.braille.tempo(adesso)
                except Exception:
                    log.exception("Errore del lettore dopo l'attesa")
                continue
            # Per il banco: da quando il lettore ci lavora e, se a svegliarlo è un evento di Windows, quando è arrivato.
            self.voce.segna(time.perf_counter(), ev[-1] if ev[0] in _DA_EVENTO else None)
            try:
                getattr(self, "_" + ev[0])(*ev[1:])
                # Anche quando gli eventi non lasciano mai la coda vuota: un messaggio non resta sulla barra.
                self.braille.tempo(time.perf_counter())
            except Exception:
                log.exception("Errore del lettore su %s", ev[0])

    def _guarda(self, t: float) -> None:
        """Windows dice che il focus o l'elemento sono cambiati: si va a vedere, una volta per raffica."""
        if t < self._guardato:
            return  # segnale più vecchio dell'ultima occhiata: già visto
        self._guardato = time.perf_counter()
        self._riguarda()
        if not self._verifica:
            # A volte l'evento arriva un attimo prima che il focus sia davvero sul nuovo elemento.
            self._verifica = time.perf_counter() + 0.06

    def _annuncio(self, testo: str, pid: int, t: float) -> None:
        """Qualcosa che un'applicazione dice da sola: una notifica, un'area che si aggiorna."""
        if not testo:
            log.debug("Annuncio senza testo (processo %d)", pid)
            return
        if pid:  # le notifiche di Windows (pid 0) valgono sempre; il resto solo dall'app che si sta usando
            davanti = processi_davanti()
            if pid not in davanti:
                log.debug("Annuncio da un'app non in primo piano (%d, davanti %s): %s", pid, sorted(davanti),
                          testo[:80])
                return
        adesso = time.perf_counter()
        self._annunciati = {k: v for k, v in self._annunciati.items() if adesso - v < RIPETUTO}
        if testo in self._annunciati:
            return  # lo stesso avviso arriva spesso da due strade, o due volte di fila
        if adesso - self._detti_da_app.get(ricevitori.pulisci(testo), -RIPETUTO) < RIPETUTO:
            return  # l'app l'ha appena detto anche a NVDA o a JAWS: una volta basta
        self._annunciati[testo] = adesso
        log.info("Annuncio: %s", testo[:120])
        # In coda a quello che sta dicendo: un avviso non deve tagliare la frase che si sta ascoltando.
        self.voce.di(testo[:600], interrompi=False, da=t)
        self.braille.messaggio(testo[:600], time.perf_counter())

    def _notifica(self, testo: str, pid: int, attivita: str, t: float) -> None:
        """Una notifica di UI Automation, con il testo intatto e la sua attività. Se è dell'app che si sta
        usando, prima la chiede il modulo del focus (l'output di Windows Terminal è del modulo console);
        altrimenti è un avviso come gli altri."""
        if pid and pid not in processi_davanti():
            log.debug("Notification from an app not in the foreground (%d): %s", pid, testo[:80])
            return
        if self.modulo.avviso(testo, attivita, t):
            return
        self._annuncio(" ".join(testo.split()), pid, t)

    def _output_console(self, modulo, righe: list[str], gen: int, t: float) -> None:
        """Le righe nuove di una console (moduli/console.py), già col tetto: in coda, una frase per riga, così
        un tasto le ferma tutte. Se dopo è stato premuto un tasto non si dicono più. Se la voce sta ancora
        dicendo l'output di prima (un comando che non si ferma), quello lascia il posto a questo: la coda
        non cresce più veloce di quanto si ascolta."""
        if gen != modulo.generazione:
            return
        if self.voce.parla() and t - self._console_a < SEGUITO_CONSOLE:
            self.voce.taci_lettura()
        self._console_a = t
        for r in righe:
            self.voce.di(r, interrompi=False, scritto=True, da=t)

    def _detto_da_app(self, testo: str, canale: str, t: float) -> None:
        """Quello che un'applicazione ha detto a NVDA o a JAWS, ricevuto da Grillo (ricevitori.py).

        Non passa da _annuncio: l'app ha chiesto apposta di parlare, quindi vale anche se non è in
        primo piano e anche se ripete la stessa frase, come farebbe con il lettore a cui si rivolge."""
        self.ingresso.detto()
        adesso = time.perf_counter()
        if any(adesso - quando < RIPETUTO and ricevitori.pulisci(avviso) == testo
               for avviso, quando in self._annunciati.items()):
            return  # appena detto come avviso dell'app: una volta basta
        self._detti_da_app = {k: v for k, v in self._detti_da_app.items() if adesso - v < RIPETUTO}
        self._detti_da_app[testo] = adesso
        # Letta una volta sola: se un tasto zittisce la voce a metà dei pezzi, quelli dopo non si dicono.
        generazione = self.voce.generazione()
        if not self._arretrato.accetta(testo, adesso, generazione, ferma=not self.voce.parla()):
            # Un'app che parla più in fretta di quanto si riesca a dire: il resto si perde.
            log.info("Troppa voce in attesa, scartato (%s): %s", canale, testo[:80])
            return
        log.info("Detto da un'app (%s): %s", canale, testo[:120])
        self.braille.messaggio(testo[:600], adesso)
        for pezzo in ricevitori.a_pezzi(testo):   # a pezzi: fra uno e l'altro un tasto ferma la voce
            self.voce.di(pezzo, interrompi=False, da=t, generazione=generazione)

    def _braille_da_app(self, testo: str, canale: str, t: float) -> None:
        """Un messaggio che un'app ha mandato alla barra di NVDA o di JAWS: sulla barra come avviso, senza voce."""
        self.ingresso.detto()
        log_barra.info("Braille da un'app (%s): %s", canale, testo[:120])
        self.braille.messaggio(testo, time.perf_counter())

    def _piu_righe(self, quando: float) -> bool:
        """Il campo col focus va a capo (eventi.piu_righe), chiesto una volta sola per tasto: dopo una
        freccia gli eventi del cursore arrivano anche due o tre di fila."""
        if self._righe is None or self._righe[0] != quando:
            self._righe = (quando, eventi.piu_righe())
        return self._righe[1]

    def _cursore(self, t: float) -> None:
        """Il cursore del testo si è mosso dopo una freccia: si legge quello che c'è lì."""
        if not self._leggi:
            return
        unita, quando = self._leggi
        if (unita == eventi.RIGA and self._vk in (0x26, 0x28) and (self._ultimo or {}).get("tipo") == _CAMPO
                and time.perf_counter() < quando + DOPO_IL_CURSORE and not self._piu_righe(quando)):
            # Freccia su o giù in un campo di una riga: se sotto c'è un elenco di suggerimenti, tra un
            # attimo arriva la voce scelta (vedi _scelta), e la riga del campo, che non è cambiata, non serve.
            # Un campo che va a capo non ha suggerimenti: lì la riga si legge subito, senza aspettare
            # (misurato con tools/bench_lettore.py: erano 60 ms in più a ogni riga).
            return
        self._leggi = None
        if unita == _SELEZIONE:
            scelto = eventi.selezione()
            if not scelto:
                detto = _("no selection")
            elif len(scelto) <= 200:
                detto = _("selected {text}").format(text=scelto)
            else:
                detto = ngettext("{n} character selected", "{n} characters selected", len(scelto)).format(n=len(scelto))
            self.voce.di(detto, da=quando, scritto=True)
            self._riga_e_selezione_al_braille()
            return
        if unita == _CANCELLATO:
            prima, self._riga = self._riga, eventi.riga_e_posizione()
            self._riga_al_braille()
            deleted = _cancellato(prima, self._riga)
            if deleted:
                self.voce.di(_("new line") if deleted in "\r\n" else carattere(deleted), da=quando)
            return
        testo = self.modulo.testo_al_cursore(self._ultimo or {}, unita)
        if testo is None:
            return  # l'elemento non espone il testo: non c'è niente da leggere
        if unita == eventi.CARATTERE:
            detto = _("new line") if testo in ("\r", "\n", "\r\n") else carattere(testo) if testo else _("end")
        else:
            detto = testo.strip() or _("empty")
        self.voce.di(detto, da=quando, scritto=True)
        self._riga = eventi.riga_e_posizione()  # dopo aver parlato: la copia per l'eco di Backspace
        if self._riga:
            self._formati_della(self._riga[0])   # la riga nuova: la sua formattazione, una volta
        self._riga_al_braille()

    def _cursore_barra(self, t: float) -> None:
        """Il cursore si è mosso senza un tasto (mouse, l'app, una sostituzione): la riga sulla barra."""
        self._barra_cursore = False
        u = self._ultimo or {}
        if not self.modulo.segue_cursore_barra(u):
            return
        self._riga_e_selezione_al_braille()

    def _riga_e_selezione_al_braille(self) -> None:
        """La riga del cursore sulla barra con la parte selezionata sui punti 7 e 8 (solo con la barra
        collegata: costa una domanda in più all'applicazione)."""
        if self.braille.display is None or (self._ultimo or {}).get("password"):
            return
        r = eventi.riga_con_selezione()
        if r:
            self._riga = (r[0], r[1])
            self.braille.testo(*r, formati=self._formati_della(r[0]))

    # --- la barra braille (braille.py, braille_hid.py) ------------------------------------------

    def _barra(self, barra: "braille_hid.Barra | None") -> None:
        """Una barra si è collegata, o si è staccata (None)."""
        if barra is not None and (self.barre is None or barra is not self.barre.barra):
            barra.chiudi()   # di una ricerca già fermata (cambio di impostazioni): non è più quella giusta
            return
        if barra is not None and not self._riga_al_braille() and self._ultimo:
            self._elemento_al_braille(self._ultimo)  # subito dove si è, senza aspettare un tasto
        self.braille.collega(barra)
        if barra is not None:
            righe = getattr(barra, "righe", 1)
            celle = barra.celle // righe
            misura = (_("{rows} rows of {cells} cells").format(rows=righe, cells=celle) if righe > 1
                      else ngettext("{n} cell", "{n} cells", barra.celle).format(n=barra.celle))
            log_barra.info("Barra braille collegata: %s, %s", barra.nome, misura)
            self.voce.di(_("Braille display connected: {name}, {size}").format(name=barra.nome, size=misura),
                         interrompi=False)
        else:
            self.voce.di(_("Braille display disconnected"), interrompi=False)

    def _barra_avviso(self, testo: str) -> None:
        log_barra.info("Barra: %s", testo)
        self.voce.di(testo, interrompi=False)

    def _indietro(self, celle: list[int]) -> str:
        """Dalle celle al testo con la tabella di adesso (liblouis o quella di riserva)."""
        indietro = getattr(self.braille.traduci, "indietro", None) or braille_traduci.indietro_8_punti
        try:
            return indietro(celle)
        except Exception:
            log_barra.exception("Traduzione dalle celle non riuscita: uso la tabella di riserva")
            return braille_traduci.indietro_8_punti(celle)

    def _barra_tasti(self, g: "braille_hid.Gesto", t: float) -> None:
        """Un gesto della barra: la mappa (braille_tasti.py), poi la scrittura dalla tastiera braille e i tasti
        di instradamento."""
        log_barra.info("Tasti della barra: %s", g)
        self.voce.origine = t
        # Barre con lo spazio sinistro e destro: per i comandi e per scrivere valgono come lo spazio.
        tasti = frozenset("spazio" if k in ("spazio_sinistro", "spazio_destro") else k for k in g.tasti)
        if tasti != g.tasti:
            g = braille_hid.Gesto(tasti, g.celle)
        if self._conferma is not None:
            self._barra_conferma(g)
            return
        if g.tasti not in ({"avanti"}, {"indietro"}):
            self.voce.taci()   # come un tasto della tastiera; scorrere no: si segue la lettura con il dito
        if g.celle and not g.tasti:
            self._scrittura.fine()
            if self._studio:
                self._barra_studia(g.celle[0])
            else:
                self._barra_instrada(g.celle[0])
            return
        if len(g.tasti) == 1 and next(iter(g.tasti)).startswith("carattere:"):
            # Un carattere già tradotto da BRLTTY con la sua tabella: si scrive com'è.
            self._scrittura.fine()
            self._barra_scrivi(0, next(iter(g.tasti))[len("carattere:"):])
            return
        azione = self._mappa_barra.get(braille_tasti.chiave(g.tasti))
        if azione == "tasti:backspace" and self._scrittura.celle:
            self._barra_scrivi(*self._scrittura.cancella())   # punto 7 dentro una parola: via l'ultima cella
        elif azione:
            self._scrittura.fine()
            self._barra_azione(azione)
        elif braille_tasti.solo_punti(g.tasti):
            self._barra_scrivi(*self._scrittura.cella(braille_tasti.punti(g.tasti)))
        elif g.tasti == {"spazio"}:
            self._scrittura.fine()
            self._barra_scrivi(0, " ")
        else:
            log_barra.info("Tasti della barra senza comando: %s", g)

    def _barra_azione(self, azione: str) -> None:
        tipo, cosa = azione.split(":", 1)
        if tipo == "barra" and cosa == "avanti":
            # Solo in un campo che va a capo: in uno di una riga (indirizzi, ricerca) giù sceglierebbe un suggerimento.
            if not self.braille.avanti() and self.braille.con_cursore() and self._piu_righe(time.perf_counter()):
                # In fondo alla riga di un campo si passa alla riga dopo, dall'inizio (come in NVDA).
                self._barra_freccia(0x28)
                self._barra_freccia(0x24)
        elif tipo == "barra" and cosa == "indietro":
            if not self.braille.indietro() and self.braille.con_cursore() and self._piu_righe(time.perf_counter()):
                # All'inizio della riga di un campo si torna alla fine della riga prima.
                self._barra_freccia(0x26)
                self._barra_freccia(0x23)
        elif tipo == "barra" and cosa == "studio":
            self._studio = not self._studio
            detto = (_("Study mode: the routing keys say the character") if self._studio
                     else _("Study mode off"))
            self.voce.di(detto, forza=True)
            self.braille.messaggio(_("study") if self._studio else _("study off"), time.perf_counter())
        elif tipo == "tasti":
            codici = braille_tasti.combinazione(cosa) or []
            if len(codici) == 1 and (codici[0][0] in _SPOSTA or codici[0][0] == 0x0D):
                self._barra_freccia(codici[0][0], parla=True)
            else:
                braille_tasti.premi(cosa)
                t = time.perf_counter()
                if len(codici) == 1:
                    self._tasto(codici[0][0], "", t, da_barra=True)   # Backspace, Tab, Esc: come dall'hook
                self._tasto_a, self._verifica = t, t + DOPO_IL_TASTO
        elif tipo == "comando":
            self._con_eco(getattr(self, cosa))

    def _barra_scrivi(self, cancella: int, testo: str) -> None:
        """Scrive nell'applicazione quello che arriva dalla tastiera braille. L'hook non vede i tasti mandati da
        Grillo: l'eco e la copia della riga si aggiornano qui, come per un tasto vero."""
        if not cancella and not testo:
            return
        if not braille_tasti.scrivi(testo, cancella):
            self._scrittura.fine()
            log_barra.warning("Scrittura dalla barra rifiutata dalla finestra (forse aperta come amministratore)")
            self.voce.di(_("This window does not accept typing from the display"), forza=True)
            return
        t = time.perf_counter()
        for __ in range(cancella):
            if self._riga is not None and self._riga[1] > 0:
                r, p = self._riga
                if self.eco_caratteri:
                    self.voce.di(carattere(r[p - 1]), da=t)
                self._riga = (r[:p - 1] + r[p:], p - 1)
            self._parola = self._parola[:-1]
        for ch in testo:
            self._tasto(0, ch, t, da_barra=True)
        self._riga_al_braille()

    def _barra_studia(self, cella: int) -> None:
        """Modalità studio: il carattere sotto la cella, detto. Il cursore non si sposta."""
        ch = self.braille.carattere_alla_cella(cella)
        self.voce.di(_("empty") if ch is None else carattere(ch), forza=True)

    def _barra_conferma(self, g: "braille_hid.Gesto") -> None:
        """Una domanda dell'assistente in attesa: s o n scritte sulla tastiera braille rispondono. La risposta
        viene da chi ha davanti la barra, quindi da chi ha letto la domanda (canale.py)."""
        if g.tasti == {"avanti"}:
            self.braille.avanti()      # una domanda più lunga della barra si legge scorrendo
            return
        if g.tasti == {"indietro"}:
            self.braille.indietro()
            return
        if self._mappa_barra.get(braille_tasti.chiave(g.tasti)) == "tasti:esc":
            self._tasto_conferma(VK["esc"], time.perf_counter())
            return
        if braille_tasti.solo_punti(g.tasti):
            lettera = self._indietro([braille_tasti.punti(g.tasti)]).lower()
        elif len(g.tasti) == 1 and next(iter(g.tasti)).startswith("carattere:"):
            lettera = next(iter(g.tasti))[len("carattere:"):].lower()   # già tradotta da BRLTTY
        else:
            lettera = ""
        vk = {"s": VK["s"], "y": VK["y"], "n": VK["n"]}.get(lettera, 0)  # sì o yes: la S e la Y valgono uguale
        self._tasto_conferma(vk, time.perf_counter())

    def _barra_freccia(self, vk: int, parla: bool = False) -> None:
        """Manda un tasto all'applicazione come fa il rotore. Con parla, nel testo si legge dove si arriva."""
        t = time.perf_counter()
        if vk in (0x25, 0x26, 0x27, 0x28, 0x0D) and self.contesto_rotore() == "web":
            self._rapido(False, False, vk, t)   # in una pagina in navigazione le frecce e Invio sono di Grillo
            return
        self._tasto_a, self._vk, self._parola = t, vk, ""
        if vk == 0x0D:
            self._riga = None   # Invio: la riga non è più quella (come dalla tastiera)
        scrivibile = self.modulo.legge_al_cursore(self._ultimo or {})
        self._leggi = (_SPOSTA[vk][1], t) if parla and scrivibile and vk in _SPOSTA else None
        if vk == 0x0D:  # Invio non è un tasto esteso (lo sarebbe quello del tastierino)
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, 0, 0)
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, _SU_TASTO, 0)
        else:
            self._rotore_freccia(vk, False)
        self._verifica = t + DOPO_IL_TASTO

    def _barra_instrada(self, cella: int) -> None:
        """Un tasto di instradamento: chiude un messaggio, nel testo porta il cursore su quel carattere."""
        if self.braille.ha_messaggio():
            self.braille.instrada(cella)
            return
        dove = self.braille.instrada(cella)
        if dove is None or not self._riga:
            log_barra.info("Instradamento sulla cella %d: niente da fare qui", cella + 1)
            return
        passi = dove - self._riga[1]
        vk = 0x27 if passi > 0 else 0x25
        for __ in range(min(abs(passi), 400)):
            self._rotore_freccia(vk, False)
        self._tasto_a, self._vk, self._parola = time.perf_counter(), vk, ""

    def _braille_impostazioni(self, chiavi: set[str]) -> None:
        """Le impostazioni del braille cambiate dall'interfaccia: valgono subito (thread del lettore)."""
        self.braille.presentazione = braille_presentazione.Presentazione.da_file(_file_braille())
        self._mappa_barra = braille_tasti.mappa(_file_braille("braille_tasti.json"), _metodi_comandi())
        if "braille.tabella" in chiavi:
            traduci, come = braille_traduci.scegli(leggi("braille.tabella"))
            log_barra.info("Braille: %s", come)
            self.braille.cambia_traduttore(traduci)
        if "braille.formattazione" in chiavi:
            self._formattazione, self._formati = leggi("braille.formattazione"), None
        if "braille.tempo_messaggi" in chiavi:
            self.braille.durata_messaggi = leggi("braille.tempo_messaggi")
        if "braille.cursore_lampeggia" in chiavi:
            if self.barre:
                self.barre.lampeggia = leggi("braille.cursore_lampeggia")
            if self.braille.display is not None:
                self.braille.display.lampeggia = leggi("braille.cursore_lampeggia")
        if chiavi & {"braille.produttori", "braille.driver", "braille.porta", "braille.brltty"} and self.barre is not None:
            # Un'altra famiglia o un'altra porta: si ricomincia a cercare da capo.
            self.barre.ferma()
            self.barre = None
            self.braille.collega(None)
            chiavi = chiavi | {"braille.attivo"}
        if "braille.attivo" in chiavi:
            if leggi("braille.attivo") and self.barre is None:
                self.barre = braille_hid.Cercatore(self._q.put, leggi("braille.cursore_lampeggia"),
                                                 produttori=leggi("braille.produttori"),
                                                 escludi={leggi("scheda.porta")}, driver=leggi("braille.driver"),
                                                 porta=leggi("braille.porta"), brltty=leggi("braille.brltty"))
            elif not leggi("braille.attivo") and self.barre is not None:
                self.barre.ferma()
                self.barre = None
                self.braille.collega(None)

    def _elemento_al_braille(self, d: dict, con_intestazione: bool = False, contesto: str = "") -> None:
        """Un elemento sulla barra, come vuole la presentazione (anche quella per programma). In una cella di
        tabella, l'intestazione della colonna quando cambia colonna (come in NVDA)."""
        pezzi = parti(d)
        if con_intestazione and self.braille.display is not None and d.get("tipo") == _CELLA:
            testa = eventi.intestazione_colonna()
            if testa and testa != self._intestazione:
                pezzi.append(("intestazione", testa))
            self._intestazione = testa
        else:
            self._intestazione = ""
        if contesto:   # la finestra appena cambiata, dopo l'elemento (come lo dice la voce, ma in fondo)
            pezzi.append(("contesto", contesto))
        app = ""
        if self.braille.presentazione.servono_app() and d.get("pid"):
            app = programmi.nome(int(d["pid"]))
        self.braille.elemento(pezzi, app, str(d.get("tipo_locale") or ""))

    def _con_eco(self, fai, lettura: bool = False) -> None:
        """Fa `fai` e, se ha parlato senza toccare la barra, mette sulla barra quello che ha detto: un avviso
        (che dura secondo quanto è lungo), o con lettura un testo che resta finché non arriva altro. Così chi
        usa solo il braille riceve anche il titolo, l'ora, la barra di stato, l'OCR, la revisione."""
        if self._eco is not None:   # dentro un altro: raccoglie quello di fuori
            fai()
            return
        self._eco, prima = [], self.braille.versione
        try:
            fai()
        finally:
            detto, self._eco = self._eco, None
            if detto and self.braille.versione == prima:
                testo = " ".join(" ".join(detto).split())[:ECO_LUNGO]
                if lettura or len(testo) > ECO_AVVISO:
                    # Lungo (leggi da qui in una pagina, una finestra intera): da leggere scorrendo, non un avviso
                    # che copre tutto per minuti.
                    self.braille.lettura(testo)
                else:
                    durata = min(60.0, max(self.braille.durata_messaggi, len(testo) / 8))
                    self.braille.messaggio(testo, time.perf_counter(), durata)

    def _risposta_assistente(self, testo: str) -> None:
        """Il testo di una risposta dell'assistente, che arriva a frasi mentre la voce la dice: sulla barra
        tutta la risposta fino a qui, senza spostare chi sta già leggendo."""
        adesso = time.perf_counter()
        testo = " ".join(str(testo).split())[:5000]
        if not testo:
            return
        if self._assistente[0] and adesso - self._assistente[1] < 15:
            testo = f"{self._assistente[0]} {testo}"[:20000]
        self._assistente = (testo, adesso)
        self.braille.lettura(testo, continua=True)

    def _riga_al_braille(self) -> bool:
        """La riga del cursore (self._riga) sulla barra, se c'è. Di una password no: resta l'elemento."""
        if not self._riga or (self._ultimo or {}).get("password"):
            return False
        self.braille.testo(*self._riga, formati=self._formati_della(self._riga[0], chiedi=False))
        return True

    def _formati_della(self, riga: str, chiedi: bool = True) -> list[tuple[int, int]] | None:
        """Grassetto, corsivo e sottolineato della riga del cursore, con «braille.formattazione» accesa e la
        barra collegata. chiedi=False (mentre si scrive): solo quelli già chiesti per questa stessa riga."""
        if self.braille.display is None or not self._formattazione:
            return None
        if chiedi and (self._formati is None or self._formati[0] != riga):
            self._formati = (riga, eventi.formattazione_riga())
        return self._formati[1] if self._formati and self._formati[0] == riga else None

    def _scelta(self, nome: str, ruolo: int, t: float) -> None:
        """Windows dice che qualcosa è stato scelto, subito dopo un tasto (vedi fuoco.cosa_e_la_scelta)."""
        cosa = fuoco.cosa_e_la_scelta(ruolo, (self._ultimo or {}).get("tipo"))
        if cosa == "scheda":
            self._scheda = (nome, t)
        elif cosa == "voce":
            self._scelta_detta, self._leggi = (nome, t), None  # al posto della riga del campo

    def _suggerimento(self) -> None:
        """Il suggerimento scelto con le frecce sotto un campo: il focus è rimasto nel campo, lo si dice."""
        (nome, t), self._scelta_detta = self._scelta_detta, None
        log.info("Scelta: %s", nome)
        self.voce.di(nome, da=self._tasto_a if t - self._tasto_a < 1.0 else t)

    def _focus(self, d: dict, t: float) -> None:
        self._verifica = 0.0
        self._scrittura.fine()  # la parola scritta dalla tastiera braille finisce dove era
        self._formati = None    # un altro elemento: la formattazione si richiede
        self._scelta_detta = None  # il focus si è mosso: la voce scelta la dice lui
        self._nav = None  # la navigazione a oggetti riparte da dove va il focus
        self._modulo_del_focus(d)
        if self.modulo.su_focus(d, user32.GetForegroundWindow()):
            self._ultimo, self._ultimo_a = d, t
            return  # il focus l'ha spostato il lettore navigando nella pagina: l'ha già detto
        if d.get("tipo") == 50010 or (d.get("tipo") == 50032 and d.get("classe") == "Popup"):
            return  # la barra dei menu, o la finestra che ospita un menu moderno: subito dopo arriva la voce
        if stesso(d, self._ultimo) and t - self._ultimo_a < 0.3 and stati(d) == stati(self._ultimo):
            return  # lo stesso evento arrivato due volte
        if (stesso(d, self._ultimo, rettangolo=False) and stati(d) == stati(self._ultimo)
                and d.get("posizione") == self._ultimo.get("posizione")
                and (t - self._ultimo_a < MENTRE_COMPARE or fuoco.stesso_elemento(d, self._ultimo))):
            # Lo stesso elemento che si sposta: un menu che compare con un'animazione, un pannello che
            # si chiude scorrendo (le impostazioni rapide). Non è un elemento nuovo.
            self._ultimo = d
            return
        da = self._tasto_a if t - self._tasto_a < 1.0 else t
        finestra = user32.GetForegroundWindow()
        testo = frase(d)
        if self._col_focus:  # la pagina di Grillo appena comparsa: prima di che cosa ha il focus
            pagina, self._col_focus = self._col_focus[0], None
            # Il focus sull'etichetta della pagina, che si chiama come il titolo: già detto, non si ripete.
            testo = pagina if pagina.startswith(f"{testo}. ") else f"{pagina.rstrip('. ')}. {testo}"
        contesto = ""
        if finestra != self._finestra:
            self._finestra = finestra
            titolo = _titolo(finestra)
            if titolo and titolo != d.get("nome"):
                testo = f"{titolo}. {testo}"
                contesto = titolo
        scheda, self._scheda = self._scheda, None
        if (scheda and t - scheda[1] < DOPO_UN_CAMBIO and d.get("tipo") != _SCHEDA and scheda[0] != d.get("nome")):
            testo = _("tab {name}. {text}").format(name=scheda[0], text=testo)  # Ctrl+Tab: in quale pagina si è finiti
        self._ultimo, self._ultimo_a = d, t
        log.info("Focus: %s", testo)
        self.voce.di(testo, da=da)
        # Dopo aver parlato: la riga dove sta il cursore, per dire che cosa cancella Backspace.
        self._riga = eventi.riga_e_posizione() if self.modulo.segue_cursore_barra(d) else None
        # Sulla barra: in un campo la riga col cursore, altrimenti l'elemento.
        if not self._riga_al_braille():
            self._elemento_al_braille(d, con_intestazione=True, contesto=contesto)

    def _menu(self, d: dict, t: float) -> None:
        """Una voce di un menu classico (vedi menu.py): arriva già descritta dall'evento di Windows."""
        self._verifica = 0.0
        self._nav = None
        u = self._ultimo
        if (u and u.get("menu") and t - self._ultimo_a < 0.3
                and all(u.get(k) == d.get(k) for k in ("nome", "posizione", "hwnd", "di_menu", "abilitato"))):
            return  # lo stesso evento arrivato due volte
        da = self._tasto_a if t - self._tasto_a < 1.0 else t
        self._ultimo, self._ultimo_a, self._riga = d, t, None
        testo = frase(d)
        log.info("Menu: %s", testo)
        self.voce.di(testo, da=da)
        self._elemento_al_braille(d)

    def _tasto(self, vk: int, ch: str, t: float, ctrl: bool = False, maiusc: bool = False,
               da_barra: bool = False) -> None:
        if not da_barra:
            self._scrittura.fine()   # la tastiera del PC: la parola della tastiera braille è finita
        if ctrl and vk in (0x42, 0x49, 0x55):
            self._formati = None     # Ctrl+B, I, U: la formattazione della riga cambia, il testo no
        self._tasto_a, self._vk = t, vk
        self.modulo.tasto(vk)
        self._leggi = None
        if not ch and vk in _SPOSTA and self._ultimo and self.modulo.legge_al_cursore(self._ultimo):
            # Con Maiuscolo le frecce selezionano: si dice la selezione, non quello che c'è al cursore.
            self._leggi = (_SELEZIONE if maiusc and vk != 0x2E else _SPOSTA[vk][0 if ctrl else 1], t)
        if vk in CTRL:
            return  # Ctrl da solo è «taci», già fatto
        # (anche in un paragrafo di LibreOffice si scrive, anche se per UI Automation non è un campo: vedi Modulo.si_scrive)
        scrive = bool(self._ultimo) and self.modulo.si_scrive(self._ultimo)
        if ch:
            if self._ultimo and self._ultimo.get("password"):
                self.voce.di("asterisco", da=t)
            elif ch.isalnum():
                self._parola += ch
                if self.eco_caratteri:
                    self.voce.di(carattere(ch), da=t)
            else:
                parola, self._parola = self._parola, ""
                if parola and self.eco_parole:
                    self.voce.di(parola, da=t, scritto=True)
                elif self.eco_caratteri:
                    self.voce.di(carattere(ch), da=t)
            if scrive:
                if self._riga is not None:  # la copia della riga segue quello che si scrive
                    r, p = self._riga
                    self._riga = (r[:p] + ch + r[p:], p + 1)
                    self._riga_al_braille()
                return  # in un campo il valore cambia a ogni lettera: non va riletto
        elif vk == 0x08:
            # Backspace. Leggere il carattere dal documento prima che sparisca vorrebbe dire fermare il
            # tasto finché l'app non risponde. Se lo si è appena scritto si sa già; se no, dopo il tasto si
            # confronta la riga con la copia di prima (vedi _cursore e _cancellato).
            password = bool(self._ultimo) and self._ultimo.get("password")
            if self._parola and scrive and self.eco_caratteri and not password:
                self.voce.di(carattere(self._parola[-1]), da=t)
                if self._riga is not None and self._riga[1] > 0:
                    r, p = self._riga
                    self._riga = (r[:p - 1] + r[p:], p - 1)
                    self._riga_al_braille()
            elif scrive and self.eco_caratteri and not password and self._riga is not None:
                self._leggi = (_CANCELLATO, t)
            self._parola = self._parola[:-1]
        else:
            self._parola = ""
            if vk not in _SPOSTA:
                self._riga = None  # Invio, Tab, incolla...: la copia della riga non vale più
        self._verifica = t + DOPO_IL_TASTO

    def _focus_ora(self) -> dict | None:
        """L'elemento che ha il focus: quello che dice UI Automation, raffinato dal modulo del suo programma
        (di una finestra Java Windows dà solo la cornice: il modulo Java lo chiede al ponte)."""
        d = eventi.focus_ora()
        if not d:
            return d
        finestra = user32.GetForegroundWindow()
        return self.moduli.per(d, finestra).focus_ora(d, finestra)

    def _modulo_del_focus(self, d: dict) -> None:
        """Il focus annunciato è d: il suo modulo diventa quello del lettore, e quello di prima, se è un altro,
        sa che il focus l'ha lasciato (la pagina web esce dalla modalità navigazione). Solo qui e solo per il
        focus annunciato: un comando che chiede il focus per leggerlo non cambia modulo."""
        m = self.moduli.per(d, user32.GetForegroundWindow())
        if m is not self.modulo:
            self.modulo.lasciato()
            self.modulo = m

    def _menu_java(self, d: dict, t: float) -> None:
        """Una voce di un menu di Java: arriva già descritta dal ponte (vedi java.py)."""
        self._focus(d, t)

    def _riguarda(self) -> None:
        """Dopo un tasto senza cambio di focus: una spunta, un valore o una voce possono essere cambiati."""
        if self.modulo.menu_aperto(self._ultimo):
            return  # con un menu aperto UI Automation resta su barra o casella (o Java dov'era): vale la voce detta
        d = self._focus_ora()
        if not d:
            # L'applicazione non risponde (sta partendo, è occupata): si riprova per un po', invece di
            # tacere finché non arriva un altro evento.
            adesso = time.perf_counter()
            self._muto_da = self._muto_da or adesso
            if adesso - self._muto_da < SENZA_RISPOSTA:
                self._verifica = adesso + 0.1
            return
        self._muto_da = 0.0
        u = self._ultimo
        if (u and u.get("classe_menu") == menu.TENDINA and d.get("tipo") == _COMBINATA
                and " ".join(str(d.get("valore") or "").split()) == u.get("nome")):
            self._ultimo = d  # la voce scelta è già stata detta: la casella, che ora ha quel valore, non si rilegge
            return
        if (d.get("paragrafo") and u and u.get("paragrafo") and d.get("rid") and d.get("rid") == u.get("rid")):
            self._ultimo = d  # lo stesso paragrafo, cambiato scrivendo o cancellando: non si rilegge
            return
        if not stesso(d, self._ultimo):
            adesso = time.perf_counter()
            # Elementi che di solito non restano: una finestra che si apre o si chiude, la casella tra una
            # voce e l'altra della sua tendina aperta (vedi fuoco.py). Si dicono solo se il focus resta lì;
            # la scrivania intera mai, ma si torna a guardare finché Windows non sa rispondere meglio.
            scrivania = fuoco.radice(d)
            if scrivania or fuoco.di_passaggio(d) or fuoco.di_ritorno(self._ultimo, d):
                if not (self._rimandato and stesso(d, self._rimandato[0])):
                    self._rimandato = (d, adesso)
                da = adesso - self._rimandato[1]
                if scrivania:
                    if da < SENZA_RISPOSTA:
                        self._verifica = adesso + 0.1
                    return
                if da < DI_PASSAGGIO:
                    self._verifica = self._rimandato[1] + DI_PASSAGGIO
                    return
            self._rimandato = None
            self._focus(d, adesso)
            return
        self._rimandato = None
        # Anche se l'elemento è lo stesso: una finestra del browser arriva in primo piano dopo che
        # il suo focus è già stato annunciato, e la pagina va agganciata lo stesso.
        self._modulo_del_focus(d)
        self.modulo.su_focus(d, user32.GetForegroundWindow())
        prima = stati(self._ultimo) if not self.modulo.legge_al_cursore(d) else stati(d)
        nuovi = cambi(d, [s for s in stati(d) if s not in prima], self._vk in _FRECCE)
        self._ultimo = d
        if nuovi:
            log.info("Cambiato: %s", nuovi)
            self.voce.di(", ".join(nuovi), da=self._tasto_a)
            if not self.braille.con_cursore():
                self._elemento_al_braille(d)  # la spunta o il valore nuovi anche sulla barra

    # --- pagine web (web.py) ------------------------------------------------------------------

    def _indice(self, hwnd: int, indice) -> None:
        self.web.pronto(hwnd, indice, eventi.focus_ora())

    def _rapido(self, ctrl_alt: bool, maiusc: bool, vk: int, t: float) -> None:
        """Un tasto senza tasto Grillo che in una pagina web va al lettore (H, K, frecce, Invio...). Quello che
        si dice va anche sulla barra, come riga da leggere: è dove si è arrivati nella pagina."""
        self._con_eco(lambda: self._rapido_web(ctrl_alt, maiusc, vk, t), lettura=True)

    def _rapido_web(self, ctrl_alt: bool, maiusc: bool, vk: int, t: float) -> None:
        self._tasto_a, self._leggi, self._parola = t, None, ""
        self.voce.origine = t
        da_attivare = self.web.rapido(ctrl_alt, maiusc, vk, t)
        if da_attivare is not None:
            self._nav = da_attivare
            self.oggetto_attiva()
            # In una pagina la conferma è quello che la pagina fa (si apre un collegamento, compare
            # un messaggio): «Fatto» si direbbe sopra, e coprirebbe proprio quel messaggio.
            self._zitto = True

    def cambia_modalita(self) -> None:
        self.web.cambia()

    # --- il rotore (Grillo+Alt+frecce; i modi sono in rotore.py) -------------------------------

    def contesto_rotore(self) -> str:
        """«web» in una pagina in modalità navigazione, «testo» dove si scrive, altrimenti «altro»."""
        return self.modulo.contesto_rotore(self._ultimo or {}, user32.GetForegroundWindow())

    def rotore_destra(self) -> None:
        self._rotore_gira(+1)

    def rotore_sinistra(self) -> None:
        self._rotore_gira(-1)

    def rotore_su(self) -> None:
        self._rotore_muovi(True)

    def rotore_giu(self) -> None:
        self._rotore_muovi(False)

    def _rotore_gira(self, passo: int) -> None:
        self.rotore.contesto(self.contesto_rotore())
        modo = self.rotore.gira(passo)
        valore = self._rotore_valore(modo)
        self.voce.di(f"{modo.nome}, {valore}" if valore else modo.nome)
        self._rotore_mostra(valore)

    def _rotore_muovi(self, su: bool) -> None:
        """Su e giù nel modo scelto. Le impostazioni dicono il valore nuovo (o il blocco, e basta);
        nella pagina e nel testo si dice solo quello a cui si arriva."""
        self.rotore.contesto(self.contesto_rotore())
        modo = self.rotore.scelto()
        t = time.perf_counter()
        if modo.chiave in _ROTORE_IMPOSTAZIONI:
            getattr(self, _ROTORE_IMPOSTAZIONI[modo.chiave][0 if su else 1])()
            self._rotore_mostra(self._rotore_valore(modo))
        elif modo.chiave in _ROTORE_WEB:
            self._tasto_a, self._leggi, self._parola = t, None, ""
            self.web.dal_rotore(_ROTORE_WEB[modo.chiave], su, t)
            self._rotore_mostra()
        else:
            frecce, ctrl, unita = _ROTORE_TESTO[modo.chiave]
            vk = frecce[0 if su else 1]
            # Il tasto mandato è «finto» e il lettore non lo vede: qui si fa quello che _tasto fa per una
            # freccia vera, prima di mandarlo (l'evento del cursore può arrivare subito). Come lì, in un
            # paragrafo di LibreOffice non si legge al cursore: lo dice il focus, che passa al paragrafo nuovo.
            self._tasto_a, self._vk, self._parola = t, vk, ""
            self._leggi = (unita, t) if self.modulo.legge_al_cursore(self._ultimo or {}) else None
            self._rotore_freccia(vk, ctrl)
            self._rotore_mostra()

    def _rotore_freccia(self, vk: int, ctrl: bool) -> None:
        """Manda una freccia all'applicazione. Se l'utente tiene ancora Alt (Grillo+Alt+freccia), prima Alt su,
        preceduto da un tasto neutro perché l'applicazione non apra la barra dei menu; dai gesti del touchpad
        Alt non c'è e la freccia va da sola. Tutti tasti «finti»: il hook li lascia passare senza contarli
        (vedi tasti.Tasti._tasto)."""
        def premi(vk: int, flag: int = 0) -> None:  # con il codice di scansione, come un tasto vero
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, flag, 0)

        giu = self.tasti._giu
        if any(a in giu for a in ALT):  # Alt dell'utente, come lo vede il hook
            premi(_NEUTRO)
            premi(_NEUTRO, _SU_TASTO)
            premi(0x12, _SU_TASTO)
        if ctrl:
            premi(0x11)
        premi(vk, _ESTESO)
        premi(vk, _ESTESO | _SU_TASTO)
        if ctrl:
            premi(0x11, _SU_TASTO)

    def _rotore_valore(self, modo: Modo) -> str:
        """Il valore di adesso di un modo che è un'impostazione («3», «100», «attivo»); "" per gli altri."""
        if modo.chiave == "velocita":
            return str(self.voce.velocita)
        if modo.chiave == "volume":
            return str(self.voce.volume)
        if modo.impostazione:
            return _("on") if getattr(self, modo.chiave) else _("off")
        return ""

    def _rotore_mostra(self, valore: str = "") -> None:
        """Il disco dell'interfaccia: i modi del contesto, quello scelto e il suo valore."""
        if self.canale:
            validi = self.rotore.validi()
            self.canale.invia({"t": "rotore", "a": "interfaccia", "modi": [m.nome for m in validi],
                               "scelto": validi.index(self.rotore.scelto()), "valore": valore})

    # --- la modalità touchpad (Grillo+Maiuscolo+T; touchpad.py e gesti.py) -------------------

    def modalita_touchpad(self) -> None:
        """Entra o esce. Le dita arrivano dal thread del touchpad in coda (_dita) e i gesti si fanno qui."""
        if self.touchpad is not None:
            self._esci_touchpad()
            return
        perche = touchpad.disponibile()
        if perche:
            self.voce.di(perche)
            return
        # Gli eventi portano con sé il loro touchpad: uno vecchio (di una volta già finita) non spegne quello nuovo.
        tp = touchpad.Touchpad(lambda d, t: self._q.put(("dita", d, t)),
                               lambda: self._q.put(("esci_touchpad", tp)))
        try:
            tp.accendi()
        except Exception:
            log.exception("Touchpad mode did not start")
            self.voce.di(_("Touchpad mode did not start"))
            return
        self.touchpad, self._gesti = tp, Gesti(self._gesto)
        self.tasti.su_esc = lambda: self._esc_touchpad(tp)
        self._touchpad_mostra(True)
        self.voce.di(_("Rotor on the touchpad, the mouse is frozen too. Esc to leave"))
        if leggi("generale.suoni"):
            self.voce.suono("rotore")

    def _esc_touchpad(self, tp: "touchpad.Touchpad") -> None:
        """Esc nella modalità touchpad, dal thread del hook: il mouse si sblocca subito (anche se il thread del
        lettore è fermo su un'applicazione che non risponde), il resto passa dalla coda."""
        tp.attivo = False
        self._q.put(("esci_touchpad", tp))

    def _spegni_touchpad(self) -> bool:
        """Spegne la modalità touchpad se è accesa (tasto, Esc, caduta del suo thread, chiusura)."""
        tp, self.touchpad, self._gesti = self.touchpad, None, None
        self.tasti.su_esc = None
        if tp is None:
            return False
        tp.spegni()
        self._touchpad_mostra(False)
        return True

    def _touchpad_mostra(self, attivo: bool) -> None:
        """L'interfaccia tiene l'etichetta «Rotore» finché la modalità touchpad è accesa."""
        if self.canale:
            self.canale.invia({"t": "touchpad", "a": "interfaccia", "attivo": attivo})

    def _esci_touchpad(self, tp: "touchpad.Touchpad | None" = None) -> None:
        if tp is not None and tp is not self.touchpad:
            return  # un Esc o una caduta di una modalità touchpad già finita
        if self._spegni_touchpad():
            self.voce.di(_("Normal touchpad"))

    def _dita(self, dita: dict, t: float) -> None:
        g = self._gesti  # una volta sola: la modalità può spegnersi intanto
        if g:
            g.quadro(dita, t)

    def _gesto(self, nome: str) -> None:
        """Un gesto riconosciuto (gesti.py): fa quello che fanno i tasti, come in VoiceOver."""
        t = time.perf_counter()
        self.voce.origine = t
        log.info("Gesto: %s", nome)
        if nome == "tocco_due":
            self.voce.taci()  # come Ctrl da solo
        elif nome in _GESTI_ROTORE:
            self._con_eco(getattr(self, _GESTI_ROTORE[nome]))
        elif nome in _GESTI_PAGINA and self.contesto_rotore() == "web":
            self._rapido(False, False, _GESTI_PAGINA[nome], t)  # come il tasto vero nella pagina
        elif nome in _GESTI_OGGETTI:
            self._con_eco(getattr(self, _GESTI_OGGETTI[nome]))

    # --- comandi (tasto Grillo + ...) --------------------------------------------------------

    def _comando(self, ctrl: bool, maiusc: bool, vk: int, t: float, alt: bool = False) -> None:
        nome = self.comandi.get(comandi.chiave(ctrl, maiusc, vk, alt))
        if nome:
            self.voce.origine = t  # il ritardo si conta dal tasto, non da quando la frase è pronta
            log.info("Comando: %s", nome[0])
            self._con_eco(getattr(self, nome[0]))

    def leggi_focus(self) -> None:
        d = self._focus_ora()
        self._ultimo = d or self._ultimo
        self.voce.di(frase(d) if d else _("No element has focus"))

    def leggi_titolo(self) -> None:
        self.voce.di(_titolo(user32.GetForegroundWindow()) or _("Untitled window"))

    def dove_sono(self) -> None:
        d = self._focus_ora()
        titolo = _titolo(user32.GetForegroundWindow()) or _("untitled window")
        self.voce.di(f"{titolo}. {frase(d)}" if d else titolo)

    def leggi_finestra(self) -> None:
        finestra = user32.GetForegroundWindow()
        self.voce.di(_titolo(finestra) or _("Untitled window"))
        self._gen_finestra = self.voce.generazione()  # un tasto premuto intanto zittisce anche il resto
        # In sottofondo: con migliaia di elementi (una cartella piena) leggerli tutti chiede dei secondi, e
        # intanto il lettore deve continuare a rispondere ai tasti.
        self._in_sottofondo(lambda hwnd: (hwnd, _frasi_finestra(hwnd)), finestra, evento="finestra_letta")

    def _finestra_letta(self, n: int, letta: tuple[int, list[str]] | str, t: float) -> None:
        if n != self._richiesta:
            return  # nel frattempo è stato chiesto altro
        # Come se fosse ancora il comando: quello che si dice va anche sulla barra, da leggere scorrendo.
        self._con_eco(lambda: self._di_finestra(letta), lettura=True)

    def _di_finestra(self, letta: tuple[int, list[str]] | str) -> None:
        if isinstance(letta, str):  # la lettura non è riuscita: lo dice
            self.voce.di(letta, interrompi=False)
            return
        finestra, testi = letta
        for testo in testi:
            self.voce.di(testo, interrompi=False, generazione=self._gen_finestra)
        if len(testi) < capire.POCO:
            # La finestra non espone niente (un'app remota, un programma disegnato a mano): invece
            # del silenzio si leggono le scritte dai pixel.
            self._ocr(finestra)

    def leggi_ocr(self) -> None:
        self.voce.di(_("Reading from the screen"))
        self._ocr(user32.GetForegroundWindow())

    def _ocr(self, finestra: int) -> None:
        def lavoro(hwnd: int) -> str:
            try:
                righe = capire.testo_ocr(hwnd)
            except Exception as e:
                log.warning("OCR failed: %s", e)
                return _("I can't read the screen.")
            return "\n".join(righe) or _("I can't see any text on the screen.")

        self._in_sottofondo(lavoro, finestra)

    # --- funzioni intelligenti (capire.py): lente, in un thread a parte ---------------------------

    def _in_sottofondo(self, lavoro, finestra: int, t: float | None = None, evento: str = "risposta") -> None:
        """lavoro(finestra) in un thread a parte; il risultato torna nel thread del lettore come
        (evento, numero della richiesta, risultato, istante). Solo l'ultima richiesta vale."""
        self._richiesta += 1
        n, t = self._richiesta, t or self.voce.origine or time.perf_counter()

        def gira() -> None:
            try:
                risposta = lavoro(finestra)
            except Exception:
                log.exception("Error in a background job")
                risposta = _("Something went wrong.")
            self._q.put((evento, n, risposta, t))

        threading.Thread(target=gira, name="capire", daemon=True).start()

    def _risposta(self, n: int, testo: str, t: float) -> None:
        if n != self._richiesta:
            return  # nel frattempo è stato chiesto altro
        # In coda, non sopra quello che si sta ascoltando; a frasi, così Ctrl le ferma subito.
        for f in (f.strip() for f in _FRASI.split(testo)):
            if f:
                self.voce.di(f, interrompi=False, da=t)
        self.braille.lettura(" ".join(testo.split()) or _("empty"))   # una descrizione, l'OCR: da leggere scorrendo

    def descrivi_schermata(self) -> None:
        self.voce.di(_("Looking at the screen"))
        if self.assistente_vivo:
            return self._capire_remoto("descrivi")
        self._in_sottofondo(lambda hwnd: capire.descrivi(hwnd, self.web), user32.GetForegroundWindow())

    def riassumi(self) -> None:
        self.voce.di(_("Summarizing"))
        if self.assistente_vivo:
            return self._capire_remoto("riassumi")
        self._in_sottofondo(lambda hwnd: capire.riassumi(hwnd, self.web), user32.GetForegroundWindow())

    def _capire_remoto(self, tipo: str) -> None:
        """Con Grillo intero: il materiale lo raccoglie il lettore, al modello chiede l'assistente."""
        def lavoro(hwnd: int) -> str:
            if tipo == "descrivi":
                dati = {"titolo": capire.titolo(hwnd), "immagine": capire._immagine(hwnd)}
            else:
                scritto, __ = capire.testo(hwnd, self.web)
                if not scritto.strip():
                    return _("There is no text here to summarize.")
                dati = {"titolo": capire.titolo(hwnd), "testo": scritto}
            r = self.canale.chiedi({"t": "capire", "a": "assistente", "tipo": tipo, **dati}, attesa=200)
            return (r or {}).get("testo") or _("The assistant did not answer.")

        self._in_sottofondo(lavoro, user32.GetForegroundWindow())

    def chiedi(self) -> None:
        self._cerca, self._scrivo = "", "domanda"
        self.tasti.cattura = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        if self.assistente_vivo:
            self.voce.di(_("Question for the assistant. Type and press Enter."))
        else:
            self.voce.di(_("Question about the screen. Type and press Enter."))

    # --- l'assistente, con Grillo intero (nucleo.py) -------------------------------------------

    def _c_e_assistente(self) -> bool:
        if self.canale and self.assistente_vivo:
            return True
        self.voce.di(_("The assistant is not on"))
        return False

    def parla_assistente(self) -> None:
        """Grillo+V tenuto: l'assistente ascolta finché non si lascia V."""
        if not self._c_e_assistente():
            return
        self.voce.taci()  # il microfono non deve sentire la voce di Grillo
        self._parlo = True
        self._assistente = ("", 0.0)   # una domanda nuova: la risposta che arriva è nuova, non il seguito
        self.canale.invia({"t": "talk", "a": "assistente", "s": "down"})

    def _rilascio(self, vk: int, t: float) -> None:
        if vk == VK["v"] and self._parlo:
            self._parlo = False
            self.canale.invia({"t": "talk", "a": "assistente", "s": "up"})

    def ripeti_risposta(self) -> None:
        if self._c_e_assistente():
            self.canale.invia({"t": "ripeti", "a": "assistente"})

    def annulla(self) -> None:
        if self._c_e_assistente():
            self.voce.taci()
            self.canale.invia({"t": "cancel", "a": "assistente"})
            self.voce.di(_("Stopping the assistant"))

    def aggiorna(self) -> None:
        if not (self.canale and self.interfaccia_viva):
            self.voce.di(_("Updates only work when Grillo is started normally"))
            return
        if self._conferma is not None:
            self.voce.di(_("A question is waiting: answer it first, then try again"), forza=True)
            return
        self.voce.di(_("Checking for updates"))
        self.canale.invia({"t": "aggiorna", "a": "supervisore"})

    def menu(self) -> None:
        if not (self.canale and self.interfaccia_viva):
            self.voce.di(_("The Grillo menu is not available"))
            return
        self.canale.invia({"t": "apri", "a": "interfaccia", "cosa": "menu"})

    def _parla_col_focus(self, testo: str) -> None:
        """Il testo di una pagina di Grillo che compare (la procedura guidata). Detto da solo, il focus che
        arriva subito dopo sulla pagina nuova lo zittirebbe: lo dice il focus, prima dell'elemento. Se il
        focus non si muove (resta su Avanti), lo si dice da solo dopo COL_FOCUS."""
        testo = " ".join(str(testo).split())
        if not testo:
            return
        if self._col_focus:
            self._senza_focus()  # la pagina di prima non ha avuto il suo focus: si dice adesso
        self._col_focus = (testo, time.perf_counter())
        self._annunciati[testo] = time.perf_counter()  # lo stesso testo arriva anche come annuncio di Qt

    def _senza_focus(self) -> None:
        testo, self._col_focus = self._col_focus[0], None
        log.info("Pagina: %s", testo)
        self.voce.di(testo, interrompi=False)

    def _canale(self, msg: dict) -> None:
        """Un messaggio del canale che tocca lo schermo o i tasti: arriva nel thread del lettore."""
        t = msg.get("t")
        if t == "parla_col_focus":
            self._parla_col_focus(msg.get("testo", ""))
        elif t == "conferma":
            self._chiedi_conferma(msg.get("testo", ""))
        elif t == "conferma_chiusa":
            if self._conferma is not None:
                self._conferma = None
                self.tasti.cattura = None
                self.braille.chiudi_messaggio()
                self.voce.di(_("Confirmed") if msg.get("ok") else _("Time is up, I did nothing")
                             if msg.get("scaduta") else _("Cancelled"), forza=True)
        elif t == "contesto?":
            self.canale.rispondi(msg, **self.contesto())
        elif t == "comando":
            nome = msg.get("nome", "")
            if nome in {c[0] for c in COMANDI.values()} and nome not in ("chiudi", "parla_assistente"):
                self.voce.origine = time.perf_counter()
                getattr(self, nome)()

    def _chiedi_conferma(self, testo: str) -> None:
        """Un'azione rischiosa dell'assistente: la domanda si dice subito e si aspetta S o N."""
        self._conferma = time.perf_counter()
        self._testo_conferma = testo
        self.tasti.cattura = lambda vk, ch: self._q.put(("tasto_conferma", vk, time.perf_counter()))
        self.voce.di(_("Confirmation needed. {question}. Press Y for yes, N for no.").format(question=testo),
                     forza=True)
        # Anche sulla barra, finché non si risponde (s o n anche dalla tastiera braille).
        self.braille.messaggio(_("{question} y/n").format(question=testo), time.perf_counter(), durata=0)

    def _tasto_conferma(self, vk: int, t: float) -> None:
        if self._conferma is None:
            return
        if t - self._conferma < 0.4:
            return  # premuto prima di aver sentito la domanda: non vale
        if vk in (VK["s"], VK["y"]):  # la S dell'italiano e la Y dell'inglese valgono uguale
            ok = True
        elif vk in (VK["n"], VK["esc"]):
            ok = False
        else:
            self.voce.di(_("{question}. Press Y for yes, N for no.").format(
                question=getattr(self, "_testo_conferma", "")), forza=True)  # ripete la domanda
            return
        self._conferma = None
        self.tasti.cattura = None
        self.braille.chiudi_messaggio()
        self.voce.di(_("Confirmed") if ok else _("Cancelled"), forza=True)
        self.canale.invia({"t": "confirm", "a": "assistente", "v": ok, "src": "nucleo"})

    def contesto(self) -> dict:
        """Quello che il lettore sa già: finestra, focus e, in una pagina web, i titoli e dove si è."""
        finestra = user32.GetForegroundWindow()
        d = self._focus_ora()
        out = {"finestra": _titolo(finestra), "focus": frase(d) if d else ""}
        p, indice = self.web, self.web.indice
        if indice is not None and indice.hwnd == finestra:
            voci = indice.voci
            out["pagina"] = {"titolo": indice.titolo, "modalita": "scrittura" if p.scrittura else "navigazione",
                             "titoli": [p._detto(v) for v in voci if v.livello][:40],
                             "qui": p._detto(voci[p.cursore]) if 0 <= p.cursore < len(voci) else ""}
        return out

    def leggi_stato(self) -> None:
        self.voce.di(eventi.barra_di_stato(user32.GetForegroundWindow()) or _("No status bar"))

    def leggi_selezione(self) -> None:
        testo = eventi.selezione()
        self.voce.di(_("Selected: {text}").format(text=testo) if testo else _("No selection"), scritto=True)

    def leggi_riga(self) -> None:
        testo = eventi.testo_al_cursore(eventi.RIGA)
        self.voce.di(_("There is no text to read here") if testo is None else testo.strip() or _("empty"), scritto=True)

    def leggi_da_qui(self) -> None:
        if self.modulo.leggi_da_qui():
            return  # per esempio in una pagina web: si legge dall'elemento dove si è arrivati
        testo = eventi.testo_da_qui()
        if testo is None:
            return self.leggi_finestra()  # senza testo vero, «tutto» è la finestra
        frasi = [f.strip() for f in _FRASI.split(testo) if f.strip()]
        # Sulla barra va la frase che la voce sta dicendo, quando comincia a dirla (lettura continua sincronizzata).
        if not self.voce.attiva:
            # Voce spenta (Grillo+S): sulla barra tutto il testo, da leggere scorrendo.
            self.braille.lettura(" ".join(frasi) or _("empty"))
            return
        gen = self.voce.generazione()
        al_via = ((lambda f: lambda: self._q.put(("lettura_al_braille", f, gen))) if self.braille.display
                  else (lambda f: None))
        if frasi:
            self.braille.lettura(frasi[0])
        self.voce.di(frasi[0] if frasi else _("empty"), scritto=True)
        for f in frasi[1:]:
            self.voce.di(f, interrompi=False, scritto=True, al_via=al_via(f))

    def _lettura_al_braille(self, frase: str, gen: int) -> None:
        if gen == self.voce.generazione():   # la lettura nel frattempo non è stata interrotta
            self.braille.lettura(frase)

    # navigazione a oggetti: Maiuscolo + frecce, senza spostare il focus

    def _oggetto(self):
        if self._nav is None:
            self._nav = eventi.elemento_focus()
        return self._nav

    def _vai(self, verso: str, niente: str) -> None:
        qui = self._oggetto()
        nuovo = eventi.cammina(qui, verso) if qui is not None else None
        if nuovo is None:
            self.voce.di(niente)
            return
        self._nav = nuovo
        d = eventi.descrivi(nuovo)
        self.voce.di(frase(d))
        self._elemento_al_braille(d)

    def oggetto_successivo(self) -> None:
        self._vai("dx", _("No next element"))

    def oggetto_precedente(self) -> None:
        self._vai("sx", _("No previous element"))

    def oggetto_contenitore(self) -> None:
        self._vai("su", _("No container"))

    def oggetto_contenuto(self) -> None:
        self._vai("giu", _("Nothing inside"))

    def oggetto_corrente(self) -> None:
        qui = self._oggetto()
        if qui is None:
            self.voce.di(_("No element"))
            return
        d = eventi.descrivi(qui)
        self.voce.di(frase(d))
        self._elemento_al_braille(d)

    def oggetto_attiva(self) -> None:
        qui = self._oggetto()
        if qui is None or not eventi.attiva(qui):
            self.voce.di(_("I can't activate it"))
            return
        # Il risultato si dice tra un attimo (_attivato): la spunta deve avere il tempo di cambiare,
        # e se attivando il focus si sposta lì, lo annuncia già il focus.
        self._attivo = (time.perf_counter(), stati(eventi.descrivi(qui)))
        self._zitto = False
        # Vale come un tasto: se il focus si sposta sul posto prima che lo stato cambi, il cambio
        # che arriva subito dopo va detto lo stesso.
        self._tasto_a = self._attivo[0]
        self._verifica = self._tasto_a + DOPO_IL_TASTO

    def _attivato(self) -> None:
        (quando, prima), self._attivo = self._attivo, None
        if self._ultimo_a > quando or self._nav is None:
            return
        self._nav = eventi.aggiorna(self._nav)
        d = eventi.descrivi(self._nav)
        dopo = stati(d)
        if stesso(d, self._ultimo):
            # Ha anche il focus, quindi il cambio lo vede pure il controllo dopo il tasto: lo dice
            # chi arriva per primo, una volta sola.
            detto = dopo != prima and stati(self._ultimo) == dopo
            self._ultimo = d
            if detto:
                return
        cambiato = ", ".join(s for s in dopo if s not in prima)
        if not cambiato and self._zitto:
            return
        # In coda: se nel frattempo l'applicazione ha annunciato qualcosa, non va tagliato.
        self.voce.di(cambiato or _("Done"), interrompi=False, da=quando)

    # etichette imparate e immagini (fase D)

    def _elemento_qui(self) -> dict | None:
        """L'elemento dove si è arrivati (navigazione a oggetti, se no il focus), descritto."""
        qui = self._oggetto()
        return eventi.descrivi(qui) if qui is not None else None

    def etichetta(self) -> None:
        d = self._elemento_qui()
        if not d:
            self.voce.di(_("No element"))
            return
        self._da_etichettare = d
        self._cerca, self._scrivo = "", "etichetta"
        self.tasti.cattura = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        attuale = ETICHETTE.nome(d)
        self.voce.di(_("Name for {element}.").format(element=frase(d)) + " " + (
            _("Type the new name, or just Enter to remove the current one.") if attuale
            else _("Type and press Enter.")))

    def etichetta_vista(self) -> None:
        d = self._elemento_qui()
        if not d or len(d.get("rect") or ()) != 4:
            self.voce.di(_("No element to look at"))
            return
        self.voce.di(_("Asking the model for the name"))
        ruolo = RUOLI.get(d.get("tipo"), "")
        self._richiesta += 1
        n = self._richiesta

        def gira() -> None:
            try:
                immagine = capire.immagine_zona(d["rect"])
                if self.assistente_vivo and self.canale:
                    r = self.canale.chiedi({"t": "capire", "a": "assistente", "tipo": "nome", "ruolo": ruolo,
                                            "immagine": immagine}, attesa=120)
                    nome = (r or {}).get("testo", "")
                else:
                    nome = capire.nome_da(ruolo, immagine)
            except Exception:
                log.exception("Name from vision failed")
                nome = ""
            self._q.put(("proposta_nome", n, d, nome))

        threading.Thread(target=gira, name="capire", daemon=True).start()

    def _proposta_nome(self, n: int, d: dict, nome: str) -> None:
        if n != self._richiesta:
            return
        if not nome:
            self.voce.di(_("The model does not know what it is. Press Grillo plus E to type the name yourself."))
            return
        self._proposta, self._scrivo = (d, nome), "proposta"
        self.tasti.cattura = lambda vk, c: self._q.put(("cattura", vk, c, time.perf_counter()))
        self.voce.di(_("Suggested name: {name}. Enter to save it, Esc to leave it.").format(name=nome))

    def descrivi_immagine(self) -> None:
        d = self._elemento_qui()
        if not d or len(d.get("rect") or ()) != 4:
            self.voce.di(_("No element to look at"))
            return
        self.voce.di(_("Looking at the image"))
        finestra = user32.GetForegroundWindow()

        def lavoro(hwnd: int) -> str:
            immagine, titolo = capire.immagine_zona(d["rect"]), capire.titolo(hwnd)
            if self.assistente_vivo and self.canale:
                r = self.canale.chiedi({"t": "capire", "a": "assistente", "tipo": "immagine", "titolo": titolo,
                                        "immagine": immagine}, attesa=200)
                return (r or {}).get("testo") or _("The assistant did not answer.")
            return capire.descrivi_immagine_da(titolo, immagine)

        self._in_sottofondo(lavoro, finestra)

    # revisione dello schermo: le finestre fatte solo di pixel, rese navigabili (revisione.py)

    def revisione(self) -> None:
        finestra = user32.GetForegroundWindow()
        self.voce.di(_("Reviewing the screen"))
        self._richiesta += 1
        n = self._richiesta

        def gira() -> None:
            try:
                rect = revisione.area(finestra)
                elementi = revisione.leggi(rect, con_ruoli=True)
            except Exception:
                log.exception("Screen review failed")
                rect, elementi = None, None
            self._q.put(("revisione_pronta", n, finestra, rect, elementi))

        threading.Thread(target=gira, name="revisione", daemon=True).start()

    def _revisione_pronta(self, n: int, finestra: int, rect, elementi) -> None:
        if n != self._richiesta:
            return
        if elementi is None:
            self.voce.di(_("I can't read the screen"))
            return
        if not elementi:
            self.voce.di(_("I can't find anything on the screen"))
            return
        if user32.GetForegroundWindow() != finestra:
            self.voce.di(_("The window has changed: screen review cancelled"))
            return
        self._rev = (finestra, rect, elementi, revisione.righe(elementi))
        self._rev_i = 0
        self._cerca, self._scrivo = "", "revisione"
        self.tasti.cattura = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        self.voce.di(ngettext("Screen review, {n} element. Arrow keys to move, Enter to click, Esc to leave.",
                              "Screen review, {n} elements. Arrow keys to move, Enter to click, Esc to leave.",
                              len(elementi)).format(n=len(elementi)))
        self.voce.di(self._frase_rev(0), interrompi=False)

    def _frase_rev(self, i: int) -> str:
        __, rect, elementi, __ = self._rev
        e = elementi[i]
        if e.testo:
            # Il ruolo dalle regole (ruoli.py), quando ne è sicura una; il testo semplice non lo dice.
            if not e.ruolo or e.ruolo == "testo":
                return e.testo
            from .ruoli import ruolo_detto, stato_detto

            return ", ".join(p for p in (e.testo, ruolo_detto(e.ruolo), stato_detto(e.stato) if e.stato else "") if p)
        # Un'icona si riconosce meglio dalla scritta che le sta accanto che dalla posizione.
        cx, cy = e.centro
        h = e.rect[3] - e.rect[1]
        vicine = [s for s in elementi if s.testo and abs(s.centro[1] - cy) <= max(h, s.rect[3] - s.rect[1])
                  and min(abs(s.rect[0] - e.rect[2]), abs(e.rect[0] - s.rect[2])) <= 3 * max(h, 16)]
        if vicine:
            s = min(vicine, key=lambda s: abs(s.centro[0] - cx))
            ordine = _("{kind}, before {text}") if s.centro[0] > cx else _("{kind}, after {text}")
            return ordine.format(kind=_genere_rev(e), text=s.testo)
        return f"{_genere_rev(e)}, {revisione.zona(e.rect, rect)}"

    def _vai_rev(self, i: int, niente: str = "") -> None:
        __, __, elementi, __ = self._rev
        if not 0 <= i < len(elementi):
            self.voce.di(niente or (_("Start") if i < 0 else _("End")))
            return
        self._rev_i = i
        self.voce.di(self._frase_rev(i))

    def _esci_rev(self, detto: str = "") -> None:
        self.tasti.cattura = None
        self._rev = None
        if detto:
            self.voce.di(detto)

    def _tasto_rev(self, vk: int, ch: str) -> None:
        finestra, __, elementi, riga = self._rev
        if vk == 0x1B:
            return self._esci_rev(_("Screen review closed"))
        if user32.GetForegroundWindow() != finestra:
            return self._esci_rev(_("The window has changed: screen review closed"))
        i = self._rev_i
        maiusc, ctrl = bool(self.tasti._giu & MAIUSC), bool(self.tasti._giu & CTRL)
        if vk in (VK["giu"], VK["destra"]) or (vk == VK["tab"] and not maiusc):
            self._vai_rev(i + 1)
        elif vk in (VK["su"], VK["sinistra"]) or vk == VK["tab"]:
            self._vai_rev(i - 1)
        elif vk == VK["inizio"]:
            self._vai_rev(0)
        elif vk == VK["fine"]:
            self._vai_rev(len(elementi) - 1)
        elif vk == VK["paggiu"]:  # la prima cosa della riga dopo
            self._vai_rev(next((j for j in range(i, len(elementi)) if riga[j] > riga[i]), len(elementi)),
                          _("Last line"))
        elif vk == VK["pagsu"]:  # la prima cosa della riga prima (o di questa, se non si è all'inizio)
            r = riga[i] - 1 if i == 0 or riga[i - 1] != riga[i] else riga[i]
            self._vai_rev(next((j for j in range(len(elementi)) if riga[j] == r), -1), _("First line"))
        elif vk in (VK["invio"], 0x5D):  # Invio: clic; Maiuscolo+Invio: doppio clic; tasto menu: destro
            e = elementi[i]
            perche = revisione.clicca(e, finestra, quante=2 if maiusc else 1, destro=vk == 0x5D)
            if perche:
                return self.voce.di(perche)
            # Si esce: dopo il clic si scrive nell'app (un campo) o la schermata cambia.
            clic = _("Double click on") if maiusc else _("Right click on") if vk == 0x5D else _("Click on")
            self._esci_rev(f"{clic} {self._frase_rev(i)}")
        elif vk == VK["spazio"] and not ctrl:  # solo il mouse sopra: per i suggerimenti che compaiono
            user32.SetCursorPos(*elementi[i].centro)
            self.voce.di(_("Mouse moved here"))
        elif ch and ch.strip():  # una lettera: la prossima scritta che comincia così
            c = ch.lower()
            n = len(elementi)
            j = next((k % n for k in range(i + 1, i + 1 + n) if elementi[k % n].testo.lower().startswith(c)), None)
            if j is None:
                self.voce.di(_("Nothing starts with {letter}").format(letter=carattere(ch)))
            else:
                self._vai_rev(j)

    # ricerca a voce: si scrive al lettore, non nel documento

    def cerca(self) -> None:
        self._cerca, self._scrivo = "", "cerca"
        self.tasti.cattura = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        self.voce.di(_("Search. Type and press Enter."))

    def _cattura(self, vk: int, ch: str, t: float) -> None:
        self.voce.origine = t
        if self._scrivo == "revisione":
            if self._rev:
                self._tasto_rev(vk, ch)
            else:
                self.tasti.cattura = None
            return
        if self._scrivo == "proposta":  # la vista ha proposto un nome: Invio lo salva, Esc no
            if vk in (0x0D, 0x1B):
                self.tasti.cattura = None
                d, nome = self._proposta
                if vk == 0x0D and ETICHETTE.imposta(d, nome):
                    self.voce.di(_("Label saved: {name}").format(name=nome))
                else:
                    self.voce.di(_("Label not saved"))
            return
        if vk == 0x1B:
            self.tasti.cattura = None
            self.voce.di({"cerca": _("Search cancelled"), "etichetta": _("Label cancelled")}.get(
                self._scrivo, _("Question cancelled")))
        elif vk == 0x0D and self._scrivo == "etichetta":
            self.tasti.cattura = None
            nome = self._cerca.strip()
            if not ETICHETTE.imposta(self._da_etichettare, nome):
                self.voce.di(_("I can't recognize this element: label not saved"))
            else:
                self.voce.di(_("Label saved: {name}").format(name=nome) if nome else _("Label removed"))
        elif vk == 0x0D and self._scrivo == "domanda":
            self.tasti.cattura = None
            domanda = self._cerca.strip()
            if not domanda:
                self.voce.di(_("Question cancelled"))
                return
            if self.assistente_vivo and self.canale:
                # Con Grillo intero la domanda va all'assistente, che può anche agire (con conferma).
                self.voce.di(_("Asking the assistant"))
                self.canale.invia({"t": "typed", "a": "assistente", "msg": domanda})
                return
            self.voce.di(_("Looking for the answer"))
            self._in_sottofondo(lambda hwnd: capire.rispondi(hwnd, domanda, self.web), user32.GetForegroundWindow(), t)
        elif vk == 0x0D:
            self.tasti.cattura = None
            if not self._cerca:
                self.voce.di(_("Search cancelled"))
                return
            testo = self._cerca
            # In sottofondo, come leggi_finestra: la ricerca guarda tutti gli elementi della finestra.
            self._in_sottofondo(lambda hwnd: eventi.cerca(hwnd, testo), user32.GetForegroundWindow(), t,
                                evento="ricerca_fatta")
        elif vk == 0x08:
            self._cerca = self._cerca[:-1]
            self.voce.di(self._cerca or _("empty"))
        elif ch:
            self._cerca += ch
            self.voce.di(carattere(ch))

    def _ricerca_fatta(self, n: int, trovati: list | str, t: float) -> None:
        if n != self._richiesta:
            return
        self._con_eco(lambda: self._di_ricerca(trovati))  # il risultato anche sulla barra, come un comando

    def _di_ricerca(self, trovati: list | str) -> None:
        if isinstance(trovati, str):
            self.voce.di(trovati)
            return
        self._trovati, self._trovato = trovati, -1
        if trovati:
            self.cerca_successivo()
        else:
            self.voce.di(_("No element with {text}").format(text=self._cerca))

    def _risultato(self, passo: int) -> None:
        if not self._trovati:
            self.voce.di(_("No search made"))
            return
        self._trovato = (self._trovato + passo) % len(self._trovati)
        self._nav = self._trovati[self._trovato]
        self.voce.di(_("{item}, {number} of {total}").format(
            item=frase(eventi.descrivi(self._nav)), number=self._trovato + 1, total=len(self._trovati)))

    def cerca_successivo(self) -> None:
        self._risultato(+1)

    def cerca_precedente(self) -> None:
        self._risultato(-1)

    def leggi_ora(self) -> None:
        self.voce.di(ora())

    def applica_impostazione(self, chiave: str, valore) -> None:
        """Mette in pratica il valore di un'impostazione del lettore: la usano questo modulo (tasti e rotore)
        e il nucleo (quando la cambia l'interfaccia)."""
        if chiave == "lettore.velocita":
            self.voce.velocita = valore
            self.voce.cambia_velocita(0)  # rifà le frasi brevi alla nuova velocità
        elif chiave == "lettore.volume":
            self.voce.volume = valore
        elif chiave == "tastiera.eco_caratteri":
            self.eco_caratteri = valore
        elif chiave == "tastiera.eco_parole":
            self.eco_parole = valore

    def _impostazioni_cambiate(self, chiavi: set[str]) -> None:
        """L'interfaccia ha cambiato delle impostazioni (Grillo intero, dal nucleo): applica subito quelle
        che lo permettono. Nel thread del lettore, come ogni altra cosa che tocca il suo stato."""
        impostazioni.IMPOSTAZIONI.ricarica()
        for chiave in ("lettore.velocita", "lettore.volume", "tastiera.eco_caratteri", "tastiera.eco_parole"):
            if chiave in chiavi:
                self.applica_impostazione(chiave, leggi(chiave))
        if "tastiera.tasto_grillo" in chiavi:
            self.tasti.cambia_tasto(leggi("tastiera.tasto_grillo"))
        if "web.rileggi_dopo" in chiavi:
            web.VECCHIO = leggi("web.rileggi_dopo")
        if chiavi & {"dizionario", "lettore.parole_inglesi"} and self.voce.pronuncia is not None:
            self.voce.pronuncia.carica()
        if "tasti" in chiavi:
            self.comandi = comandi.attivi()
        if any(k.startswith("braille.") for k in chiavi):
            self._braille_impostazioni({k for k in chiavi if k.startswith("braille.")})
        if "etichette" in chiavi:
            ETICHETTE.carica()
        log.info("Impostazioni applicate: %s", ", ".join(sorted(chiavi)) or "-")

    def _tastiera_rimessa(self) -> None:
        """Windows aveva staccato il gancio della tastiera e la guardia l'ha rimesso (guardia_tasti.py)."""
        self.voce.di(_("Keyboard hook restored."), interrompi=False, forza=True)

    def _esci(self) -> None:
        """«esci» dal supervisore (Grillo intero), preso dalla coda."""
        self.chiudi(da_fuori=True)

    def cambia_impostazione(self, chiave: str, valore):
        """Salva un'impostazione che si cambia dai tasti o dal rotore, la applica e avvisa l'interfaccia.
        Restituisce il valore salvato; None se la fissano i criteri dell'IT (e lo dice).
        Senza file dell'utente (--lettore in prova) la applica e basta."""
        try:
            v = impostazioni.IMPOSTAZIONI.imposta(chiave, valore)
        except impostazioni.Bloccata as e:
            self.voce.di(str(e))
            return None
        except RuntimeError:
            v = impostazioni.SCHEMA[chiave].converti(valore)[0]
        self.applica_impostazione(chiave, v)
        if self.canale:
            self.canale.invia({"t": "impostazioni_cambiate", "a": "interfaccia", "chiavi": [chiave]})
        return v

    def velocita_di(self, passo: int) -> int | None:
        """Cambia la velocità (da -10 a 10) e la salva; restituisce quella di adesso, None se bloccata."""
        lo, hi = VELOCITA
        return self.cambia_impostazione("lettore.velocita", max(lo, min(hi, self.voce.velocita + passo)))

    def volume_di(self, passo: int) -> int | None:
        """Cambia il volume (da 10 a 100) e lo salva; restituisce quello di adesso, None se bloccato."""
        lo, hi = VOLUME
        return self.cambia_impostazione("lettore.volume", max(lo, min(hi, self.voce.volume + passo)))

    def eco(self, quale: str, acceso: bool | None = None) -> bool | None:
        """L'eco dei «caratteri» o delle «parole»: lo accende o spegne (senza argomento, lo inverte) e lo salva.
        Restituisce com'è adesso, None se bloccato."""
        if acceso is None:
            acceso = not getattr(self, f"eco_{quale}")
        return self.cambia_impostazione(f"tastiera.eco_{quale}", acceso)

    def piu_veloce(self) -> None:
        if (v := self.velocita_di(+1)) is not None:
            self.voce.di(_("Speed {value}").format(value=v))

    def piu_lento(self) -> None:
        if (v := self.velocita_di(-1)) is not None:
            self.voce.di(_("Speed {value}").format(value=v))

    def piu_forte(self) -> None:
        if (v := self.volume_di(+10)) is not None:
            self.voce.di(_("Volume {value}").format(value=v))

    def piu_piano(self) -> None:
        if (v := self.volume_di(-10)) is not None:
            self.voce.di(_("Volume {value}").format(value=v))

    def cambia_eco_caratteri(self) -> None:
        if (v := self.eco("caratteri")) is not None:
            self.voce.di(_("Character echo on") if v else _("Character echo off"))

    def cambia_eco_parole(self) -> None:
        if (v := self.eco("parole")) is not None:
            self.voce.di(_("Word echo on") if v else _("Word echo off"))

    def cambia_voce(self) -> None:
        if self.voce.attiva:
            self.voce.di(_("Speech off"))
            self.voce.aspetta(3)
        self.voce.attiva = not self.voce.attiva
        if self.voce.attiva:
            self.voce.di(_("Speech on"))

    def aiuto(self) -> None:
        """Apre la finestra dei comandi, divisi per argomento e con i tasti da cambiare. Senza interfaccia
        (solo il lettore, o l'interfaccia caduta) li dice a voce, uno dopo l'altro."""
        if self.canale and self.interfaccia_viva:
            self.canale.invia({"t": "apri", "a": "interfaccia", "cosa": "comandi"})
            return
        self.voce.di(_("Reader commands, with the Grillo key held down."))
        for metodo, tasto, cosa in self.comandi.values():
            if tasto and metodo != "aiuto":  # i doppioni (lo stesso comando su un secondo tasto) non si ripetono
                self.voce.di(f"{tasto}: {cosa}.", interrompi=False)
        for argomento, dove, elenco, __ in comandi.SENZA_GRILLO:
            self.voce.di(f"{argomento}. {dove}", interrompi=False)
            for tasti, cosa in elenco:
                self.voce.di(f"{tasti}: {cosa}.", interrompi=False)

    def chiudi(self, da_fuori: bool = False) -> None:
        if self.canale and not da_fuori:
            # Grillo intero: si chiude tutto, e per sbaglio sarebbe grave (è l'unico lettore di schermo
            # acceso). Serve un secondo Grillo+Q entro 3 secondi.
            adesso = time.monotonic()
            if adesso - self._esci_a > 3:
                self._esci_a = adesso
                self.voce.di(_("To close Grillo, press Grillo plus Q again"))
                return
            self.canale.invia({"t": "esci", "a": "supervisore"})  # il supervisore ci rimanda «esci»
            return
        if self.chiudendo.is_set():
            return  # già in corso (dalla coda, e dal nucleo se il thread del lettore sembrava fermo)
        self.chiudendo.set()
        # Lascia liberi il servizio di NVDA e il nome di JAWS. In un thread suo: se un ricevitore sta
        # partendo proprio ora la chiusura aspetterebbe, e il supervisore dà 3 secondi in tutto.
        threading.Thread(target=self.ricevitori.chiudi, name="ricevitori-chiudi", daemon=True).start()
        self._spegni_touchpad()  # prima di tutto: il mouse non resta mai fermo
        if self.barre:
            self.barre.ferma()  # la barra resta libera per un altro lettore
        self.voce.di(_("Grillo closed") if self.canale else _("Reader closed"))
        self.voce.aspetta(2 if self.canale else 3)  # il supervisore dà 3 secondi a tutti per chiudersi
        self.tasti.chiudi()
        self.chiuso.set()


def _frasi_finestra(finestra: int) -> list[str]:
    """Le frasi di tutta la finestra, in ordine, senza ripetere due volte di fila la stessa (in sottofondo)."""
    out: list[str] = []
    for d in eventi.discendenti(finestra):
        # Senza nome per UI Automation ma con un'etichetta imparata (Grillo+E): si legge lo stesso.
        if not (d["nome"] or ETICHETTE.nome(d)) or d.get("tipo") in _CONTENITORI:
            continue
        testo = frase(d)
        if not out or testo != out[-1]:
            out.append(testo)
    return out


def _file_braille(nome: str = "braille.json"):
    """I file del braille dell'utente, accanto alle impostazioni: braille.json (braille_presentazione.py) e
    braille_tasti.json (braille_tasti.py)."""
    f = impostazioni.IMPOSTAZIONI.file_utente
    return f.parent / nome if f else None


def _metodi_comandi() -> set[str]:
    """I comandi di Grillo che un tasto della barra può fare (i metodi di comandi.COMANDI)."""
    return {metodo for metodo, __, __ in COMANDI.values()}


def lettore_presente(si: bool) -> bool:
    """Dice a Windows se c'è un lettore di schermo acceso, e restituisce com'era prima.

    Alcune applicazioni (i browser, Office) espongono tutto il loro contenuto solo se lo sanno.
    È un'impostazione di sistema che resta anche dopo la chiusura: chi la accende deve rimetterla
    com'era (potrebbe essere già accesa per un altro lettore)."""
    prima = wintypes.BOOL()
    user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(prima), 0)
    user32.SystemParametersInfoW(0x0047, int(si), None, 2)
    return bool(prima.value)


def _altri_lettori() -> list[str]:
    import psutil

    noti = {"nvda.exe": "NVDA", "narrator.exe": _("Narrator"), "jfw.exe": "JAWS"}
    return sorted({noti[p.info["name"].lower()] for p in psutil.process_iter(["name"])
                   if (p.info["name"] or "").lower() in noti})


def main(con_canale: bool = False) -> None:
    """Il lettore da solo (python -m grillo --lettore: non servono chiavi né rete), oppure il nucleo
    di Grillo intero (con_canale: lo avvia il supervisore, vedi nucleo.py)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = kernel32.CreateMutexW(None, False, "Local\\GrilloLettore")  # vive quanto il processo
    if ctypes.get_last_error() == 183:
        print(_("The Grillo reader is already open."))
        return
    prima = lettore_presente(True)
    try:
        ricevitori.togli_registrazione()  # i resti di una caduta: il nome di JAWS senza nessuno dietro
    except Exception:
        log.exception("The JAWS registration left from before was not removed")
    try:
        touchpad.ripristina_se_serve()  # Grillo caduto in modalità touchpad: i gesti di Windows tornano
    except Exception:
        log.exception("The touchpad gestures left from before were not restored")
    lettore = Lettore()
    nucleo = None
    if con_canale:
        from .nucleo import Nucleo

        nucleo = Nucleo(lettore)
    pronto, fine = False, time.monotonic() + 15
    while not lettore.chiuso.is_set() and time.monotonic() < fine:  # anche «esci» mentre si prepara
        if lettore.pronto(0.2):
            pronto = True
            break
    if not pronto and not lettore.chiuso.is_set():
        log.error("The reader did not start fully: see the log")
        segnale_errore()
    if nucleo:
        nucleo.pronto()
    if lettore.chiuso.is_set():
        lettore_presente(prima)
        return
    altri = _altri_lettori() if leggi("generale.avvisa_altri_lettori") else []
    if not con_canale:
        saluto = _("Grillo reader on. Press Grillo plus 1 for commands.")
    elif os.environ.get("GRILLO_RIAVVIO"):
        saluto = _("The Grillo reader has restarted.")
    else:
        saluto = _("Grillo is on. Press Grillo plus 1 for commands, plus N for the menu.")
    if not getattr(lettore.tasti, "ok", True):
        saluto = _("Warning: the Grillo keyboard is not working. Close Grillo and open it again.")
    if altri:
        saluto += " " + ngettext("{names} is also open: two voices will overlap.",
                                 "{names} are also open: two voices will overlap.",
                                 len(altri)).format(names=_(" and ").join(altri))
    lettore.voce.di(saluto)
    print(_("Grillo reader on. Grillo key ({key}) + 1: commands; + Q: close.").format(key=lettore.tasti.nome_grillo))
    try:
        noti, ultimo = set(altri), time.monotonic()
        while not lettore.chiuso.wait(0.5):
            if time.monotonic() - ultimo > 30 and leggi("generale.avvisa_altri_lettori"):
                ultimo = time.monotonic()
                try:  # un altro lettore aperto dopo Grillo: lo si dice una volta, non a ogni giro
                    nuovi = set(_altri_lettori()) - noti
                    if nuovi:
                        noti |= nuovi
                        lettore.voce.di(ngettext(
                            "{names} has also been opened: two voices will overlap.",
                            "{names} have also been opened: two voices will overlap.",
                            len(nuovi)).format(names=_(" and ").join(sorted(nuovi))), forza=True)
                except Exception:
                    log.debug("Check for other readers failed", exc_info=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            lettore._spegni_touchpad()
        except Exception:
            log.exception("Touchpad mode not turned off")
        ultimo = threading.Thread(target=lettore.ricevitori.chiudi, name="ricevitori-chiudi", daemon=True)
        ultimo.start()
        ultimo.join(1.0)  # di solito è già fatto da chiudi(); comunque non si resta appesi qui
        lettore_presente(prima)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    main()
