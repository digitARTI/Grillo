# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettore di schermo di Grillo (fase A): dice dove si è mentre ci si sposta con la tastiera.

    python -m grillo --lettore

Non usa nessun modello di linguaggio e funziona senza rete: eventi di Windows e tasti diventano
frasi, e la voce veloce (speech.py) le dice subito. I comandi si danno tenendo premuto il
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

from . import braille, braille_hid, braille_presentation, braille_keys, braille_translate, understand, events, focus, java, menu, review, receivers, touchpad, web
from .dictionary import Pronunciation
from .labels import LABELS
from .app_modules import FIELD, WRITABLE, Registry, programs
from .gestures import Gestures
from . import commands, settings
from .i18n import _, current_language, ngettext, pgettext
from .settings import read
from .speech import SPEED, VOLUME, Speaker, error_signal
from .commands import COMMANDS
from .rotor import Mode, Rotor
from .keys import ALT, CTRL, SHIFT, VK, WIN, TablePerLanguage, Keys

log = logging.getLogger("grillo.reader")
log_bar = logging.getLogger("grillo.barra.lettore")  # finisce anche in logs/braille.log
user32 = ctypes.WinDLL("user32", use_last_error=True)

def _roles() -> dict[int, str]:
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
ROLES = TablePerLanguage(_roles)


def _spoken_states() -> tuple[str, ...]:
    """Gli stati che il lettore dice dopo il nome e il ruolo (vedi stati): si preparano in anticipo."""
    return (_("checked"), _("not checked"), _("half checked"), _("selected"), _("not selected"),
            pgettext("item with a check box", "checked"), pgettext("item with a check box", "not checked"), pgettext("item with a check box", "half checked"), _("pressed"), _("not pressed"), pgettext("switch", "on"),
            pgettext("switch", "off"), _("expanded"), _("collapsed"), _("unavailable"), _("read only"), _("submenu"))
_CHECKBOX, _COMBO_BOX, _RADIO, _TAB = 50002, 50003, 50013, 50019
_MENU_ITEM = 50011
_CELL = 50029
ECHO_NOTICE, ECHO_LONG = 600, 5000   # caratteri: un avviso sulla barra, e al massimo quello che si mette sulla barra                          # DataItem: le celle di Excel, di Word e delle tabelle web
_VOICES = {50007, 50024, 50029}           # voci di elenco, di albero, righe
_FIELD, _WRITABLE = FIELD, WRITABLE  # dove si scrive (vedi moduli.Modulo)
_CONTAINERS = {50032, 50033, 50026, 50008, 50023, 50021, 50018, 50010, 50025, 50037, 50036, 50028}

def _characters() -> dict[str, str]:
    return {" ": _("space"), ".": _("dot"), ",": _("comma"), ";": _("semicolon"), ":": _("colon"),
            "!": _("exclamation mark"), "?": _("question mark"), "-": _("dash"), "_": _("underscore"),
            "'": _("apostrophe"), '"': _("quote"), "(": _("open parenthesis"), ")": _("close parenthesis"),
            "[": _("open bracket"), "]": _("close bracket"), "{": _("open brace"), "}": _("close brace"),
            "/": _("slash"), "\\": _("backslash"), "@": _("at"), "#": _("hash"), "*": _("star"),
            "+": _("plus"), "=": _("equals"), "<": _("less than"), ">": _("greater than"), "&": _("and sign"),
            "%": _("percent"), "€": _("euro"), "$": _("dollar"), "|": _("vertical bar")}


# Come si dice ogni carattere che non è una lettera o una cifra; si traduce quando serve.
CHARACTERS = TablePerLanguage(_characters)


def _days() -> list[str]:
    return [_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"), _("Sunday")]


def _months() -> list[str]:
    return [_("January"), _("February"), _("March"), _("April"), _("May"), _("June"), _("July"), _("August"),
            _("September"), _("October"), _("November"), _("December")]

AFTER_KEY = 0.12  # secondi: rete di sicurezza se dopo un tasto non arriva nessun evento
AFTER_CHANGE = 0.5  # secondi dopo un tasto in cui un «qui è cambiato qualcosa» va guardato
REPEATED = 2.0        # secondi entro cui lo stesso avviso non si ripete
WHILE_APPEARING = 0.6  # secondi in cui lo stesso elemento, se cambia solo posto sullo schermo, non si ripete
NO_ANSWER = 3.0  # secondi in cui si riprova se alla domanda «chi ha il focus?» Windows risponde con la scrivania
PASSING_DELAY = 0.25   # secondi che il focus deve restare su una finestra o un pannello perché si dica (fuoco.py)
AFTER_CHOICE = 0.08  # secondi: un suggerimento scelto si dice se intanto il focus non è andato altrove
AFTER_CURSOR = 0.06  # secondi: se Windows non dice che il cursore si è mosso, si legge lo stesso
CONSOLE_FOLLOW_UP = 10.0  # secondi entro cui un output di console nuovo prende il posto di quello non ancora detto
HEARTBEAT = 2.0         # secondi tra un «vivo» e l'altro al supervisore: se smettono, il lettore è fermo
COL_FOCUS = 0.5       # secondi: quanto aspetta il testo di una finestra di Grillo il focus con cui dirsi

# Tasti che spostano il cursore nel testo -> cosa leggere dopo (con Ctrl, senza Ctrl).
_MOVES = {0x25: (events.WORD, events.CHARACTER), 0x27: (events.WORD, events.CHARACTER),
           0x26: (events.LINE, events.LINE), 0x28: (events.LINE, events.LINE),
           0x21: (events.LINE, events.LINE), 0x22: (events.LINE, events.LINE),
           0x24: (events.LINE, events.CHARACTER), 0x23: (events.LINE, events.CHARACTER),
           0x2E: (events.CHARACTER, events.CHARACTER)}
# The jobs of the reader's queue: (name, *args) -> method
_JOBS = {
    "annuncio": "_announcement",
    "barra": "_bar",
    "barra_avviso": "_bar_notice",
    "barra_tasti": "_bar_keys",
    "braille_da_app": "_braille_from_app",
    "canale": "_channel",
    "cattura": "_capture",
    "comando": "_command",
    "cursore": "_cursor",
    "cursore_barra": "_cursor_to_bar",
    "detto_da_app": "_spoken_from_app",
    "dita": "_fingers",
    "esci": "_exit",
    "esci_touchpad": "_exit_touchpad",
    "finestra_letta": "_window_read",
    "guarda": "_look",
    "impostazioni_cambiate": "_settings_changed",
    "indice": "_index",
    "indietro": "_back",
    "lettura_al_braille": "_reading_to_braille",
    "menu": "_menu",
    "menu_java": "_menu_java",
    "notifica": "_notification",
    "output_console": "_output_console",
    "proposta_nome": "_proposed_name",
    "rapido": "_quick",
    "revisione_pronta": "_review_ready",
    "ricerca_fatta": "_search_done",
    "rilascio": "_release",
    "risposta": "_answer",
    "risposta_assistente": "_assistant_answer",
    "scelta": "_choice",
    "stato": "_state",
    "tastiera_rimessa": "_keyboard_restored",
    "tasto": "_key",
    "tasto_conferma": "_confirm_key",
}
# Lavori del lettore che nascono da un evento di Windows o di UI Automation: l'ultimo campo è quando è arrivato
_FROM_EVENT = {"guarda", "cursore", "menu", "menu_java", "scelta", "annuncio", "notifica"}
_ARROWS = {0x25, 0x26, 0x27, 0x28, 0x21, 0x22, 0x23, 0x24}  # frecce, pagina su e giù, inizio e fine
_SELECTION = -1  # al posto dell'unità di testo: dopo Maiuscolo + freccia si legge la selezione
_DELETED = -2  # dopo Backspace: si dice il carattere che è sparito dalla riga

# Il rotore (Grillo+Alt+frecce): cosa fanno su e giù in ogni modo (le chiavi di rotore.MODI).
_ROTOR_WEB = {"titoli": VK["h"], "collegamenti": VK["k"], "campi": VK["f"], "pulsanti": VK["b"],
               "riferimenti": VK["d"]}  # come il tasto nella pagina: su con Maiuscolo, giù senza
# (tasto su, tasto giù), con Ctrl, cosa leggere dopo
_ROTOR_TEXT = {"caratteri": ((0x25, 0x27), False, events.CHARACTER),
                 "parole": ((0x25, 0x27), True, events.WORD),
                 "righe": ((0x26, 0x28), False, events.LINE)}
# (comando per su, comando per giù): giù abbassa, come in VoiceOver; l'eco su e giù lo cambiano
# The echo attributes, by the key of their setting (tastiera.eco_*) and rotor mode
_ECHO_ATTRIBUTES = {
    "eco_caratteri": "character_echo",
    "eco_parole": "word_echo",
}
_ROTOR_SETTINGS = {"velocita": ("piu_veloce", "piu_lento"), "volume": ("piu_forte", "piu_piano"),
                        "eco_caratteri": ("cambia_eco_caratteri",) * 2, "eco_parole": ("cambia_eco_parole",) * 2}
# I gesti della modalità touchpad (gesti.py): sempre, solo in una pagina in navigazione, altrove.
_ROTOR_GESTURES = {"gira+": "rotore_destra", "gira-": "rotore_sinistra", "su": "rotore_su", "giu": "rotore_giu"}
_PAGE_GESTURES = {"destra": VK["giu"], "sinistra": VK["su"], "doppio_tocco": VK["invio"]}
_OBJECT_GESTURES = {"destra": "oggetto_successivo", "sinistra": "oggetto_precedente", "doppio_tocco": "oggetto_attiva"}
_NEUTRAL = 0xFF  # un codice che non è nessun tasto (come in tasti.py): Alt lasciato dopo non apre il menu
_EXTENDED, _KEY_UP = 1, 2  # KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP


def _deleted(before: tuple[str, int] | None, after: tuple[str, int] | None) -> str | None:
    """Il carattere tolto da Backspace, se la riga di adesso è quella di prima senza esattamente il
    carattere prima del cursore. Altrimenti None: meglio tacere che dire un carattere sbagliato."""
    if not before or not after:
        return None
    (r0, p0), (r1, p1) = before, after
    if p0 >= 1 and p1 == p0 - 1 and r1 == r0[:p0 - 1] + r0[p0:]:
        return r0[p0 - 1]
    return None
_PHRASES = re.compile(r"(?<=[.!?;:])\s+|[\r\n]+")


def _toggle(d: dict) -> bool:
    """Gli interruttori delle finestre moderne (Impostazioni di Windows): per UI Automation sono pulsanti."""
    return bool(d.get("ha_spunta")) and str(d.get("classe") or "").endswith("ToggleSwitch")


def states(d: dict) -> list[str]:
    """Lo stato di un elemento, a parole: è quello che si ripete quando cambia (una spunta, un valore)."""
    kind, out = d.get("tipo"), []
    if d.get("ha_spunta") and kind == _RADIO:
        # Un pulsante di opzione è «selezionato» o no. Firefox ne espone anche la spunta: una volta basta.
        if not d.get("ha_selezione"):
            out.append(_("selected") if d.get("spunta") == 1 else _("not selected"))
    elif d.get("ha_spunta"):
        s = d.get("spunta")
        if kind == _CHECKBOX:
            out.append({0: _("not checked"), 1: _("checked")}.get(s, _("half checked")))
        elif _toggle(d):
            out.append(pgettext("switch", "on") if s == 1 else pgettext("switch", "off"))
        elif kind in _VOICES:  # una voce d'albero o d'elenco con la sua casella (Opzioni cartella)
            out.append({0: pgettext("item with a check box", "not checked"), 1: pgettext("item with a check box", "checked")}.get(s, pgettext("item with a check box", "half checked")))
        else:
            out.append(_("pressed") if s == 1 else _("not pressed"))
    if d.get("ha_selezione"):
        if kind in (_TAB, _RADIO):
            out.append(_("selected") if d.get("selezionato") else _("not selected"))
        elif kind in _VOICES and not d.get("selezionato"):
            out.append(_("not selected"))
    if d.get("ha_espansione") and d.get("espansione") in (0, 1):
        # Una voce di menu che si apre è un «sottomenu», aperto o chiuso: così non cambia stato mentre
        # il menu si apre e si chiude, e non si sente «espanso» e subito dopo «compresso».
        out.append(_("submenu") if kind == _MENU_ITEM else _("expanded") if d["espansione"] == 1 else _("collapsed"))
    if d.get("password"):
        out.append(_("password"))
    elif kind in (_FIELD, _COMBO_BOX) and d.get("ha_valore"):
        # Di un documento no: il «valore» è tutto il testo, e arrivandoci si sentirebbe l'inizio
        # della pagina a ogni cambio di finestra. Il testo si legge con le frecce e con i comandi.
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else _("empty"))
    elif d.get("cella") and d.get("ha_valore"):  # una cella di un foglio (moduli/libreoffice.py): il contenuto
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else pgettext("spreadsheet cell", "empty"))
    elif d.get("ha_intervallo") and isinstance(d.get("intervallo"), (int, float)):
        number = f"{d['intervallo']:g}"
        out.append(number.replace(".", ",") if current_language() == "it" else number)  # la virgola dei decimali
    if kind in _WRITABLE and d.get("sola_lettura") and d.get("ha_valore"):
        out.append(_("read only"))
    out += d.get("di_menu") or []  # di una voce di menu classico: spuntata, sottomenu, la scorciatoia
    if d.get("abilitato") is False:
        out.append(_("unavailable"))
    return out


def changes(d: dict, new_ones: list[str], arrow: bool) -> list[str]:
    """Quali cambi di stato dire dopo un tasto. Una voce d'elenco che perde la selezione perché con una
    freccia ci si è spostati sulla successiva non si dice: subito dopo arriva la voce nuova."""
    if arrow and d.get("tipo") in _VOICES and new_ones == [_("not selected")]:
        return []
    return new_ones


def parts(d: dict) -> list[tuple[str, str]]:
    """Di che cosa è fatto l'annuncio di un elemento, pezzo per pezzo: (campo, testo), con campo
    «nome», «ruolo», «stato» o «posizione». La voce le unisce in una frase (frase), il braille le
    abbrevia (braille.abbrevia). Un'etichetta imparata (Grillo+E) vale come nome."""
    name = LABELS.name(d) or d.get("nome") or ""
    out = [("nome", name)]
    role = _("switch") if _toggle(d) else ROLES.get(d.get("tipo"))
    if role:
        out.append(("ruolo", role))
    elif not name:
        out.append(("ruolo", str(d.get("tipo_locale") or _("element"))))
    out += [("stato", s) for s in states(d)]
    try:
        if int(d.get("posizione") or 0) > 0 and int(d.get("quanti") or 0) > 0:
            out.append(("posizione", _("{position} of {total}").format(position=int(d["posizione"]), total=int(d["quanti"]))))
    except (TypeError, ValueError):
        pass
    return [(field, text) for field, text in out if text]


def phrase(d: dict) -> str:
    """Come si annuncia un elemento: nome, tipo, stato, posizione. Es. «Invia, pulsante»."""
    return ", ".join(text for __, text in parts(d))


def same(a: dict | None, b: dict | None, rectangle: bool = True) -> bool:
    keys = ("tipo", "nome", "rect", "hwnd", "pid") if rectangle else ("tipo", "nome", "hwnd", "pid")
    return bool(a and b) and all(a.get(k) == b.get(k) for k in keys)


def character(c: str) -> str:
    if c in CHARACTERS:
        return CHARACTERS[c]
    return _("capital {letter}").format(letter=c) if c.isupper() else c


def hour() -> str:
    n = dt.datetime.now()
    return _("It is {hour}:{minute:02d}, {weekday} {month} {day}").format(
        hour=n.hour, minute=n.minute, weekday=_days()[n.weekday()], day=n.day, month=_months()[n.month - 1])


def _review_kind(e) -> str:
    """Che cosa è un elemento della revisione, a parole: il ruolo dalle regole, se no se è una scritta, un'icona
    o un riquadro (le chiavi di review.py restano in italiano)."""
    if e.role:
        from .roles import spoken_role

        return spoken_role(e.role)
    return {"scritta": _("caption"), "icona": _("icon"), "riquadro": _("box")}.get(e.kind, e.kind)


def _title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    class_name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, class_name, 64)
    return focus.title_to_say(buf.value.strip(), class_name.value)


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def front_processes() -> set[int]:
    """I processi della finestra in primo piano e di quelle che ospita. Il contenuto di un'app moderna
    (CalculatorApp dentro ApplicationFrameHost) o di una pagina WebView2 (nuovo Teams, nuovo Outlook,
    WhatsApp) è di un altro processo: i suoi avvisi valgono come quelli della finestra."""
    hwnd = user32.GetForegroundWindow()
    pids: set[int] = set()
    if not hwnd:
        return pids

    def add(h, __=None) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value:
            pids.add(pid.value)
        return True

    add(hwnd)
    user32.EnumChildWindows(hwnd, _WNDENUMPROC(add), 0)
    return pids


class Reader:
    def __init__(self, voice: Speaker | None = None, also_injected: bool = False, with_receivers: bool = True):
        self.voice = voice or Speaker()
        if self.voice.pronunciation is None:
            self.voice.pronunciation = Pronunciation()
        # Pronti in anticipo, quando la voce è libera: prima lettere, cifre e simboli (l'eco dei caratteri
        # non aspetta la sintesi), poi gli stati e i ruoli, che sono pezzi interi delle frasi del focus
        # («Ricordami, casella di controllo, non selezionata»): una spunta cambiata si dice subito. Un
        # ruolo a metà frase tiene la virgola, che per la voce è un altro pezzo (cambia l'intonazione).
        roles = list(dict.fromkeys(ROLES.values()))
        self.voice.prepare([character(c) for c in "abcdefghijklmnopqrstuvwxyz0123456789"]
                          + list(CHARACTERS.values()) + [_("empty"), _("end"), _("new line"), _("star")]
                          + list(_spoken_states()) + [r + "," for r in roles] + roles)
        self._state()
        self.signals = events.Signals(self._on_signal, lambda d, t: self._q.put(("menu", d, t)),
                                      lambda name, role, t: self._q.put(("scelta", name, role, t)),
                                      lambda: time.perf_counter() - self._key_at < AFTER_CHANGE)
        # I programmi Java (Swing): Windows ne vede solo la cornice, il resto si chiede a Java (java.py).
        self.java = java.Bridge(lambda t: self._q.put(("guarda", t)), lambda d, t: self._q.put(("menu_java", d, t)))
        self.announcements = events.Announcements(lambda text, pid, t: self._q.put(("annuncio", text, pid, t)),
                                      lambda t: self._q.put(("guarda", t)),
                                      lambda text, pid, att, t: self._q.put(("notifica", text, pid, att, t)))
        # Quello che le applicazioni dicono direttamente a NVDA e a JAWS (Sonarpad, per esempio).
        # con_ricevitori falso (banchi e prove del lettore): restano spenti, e il PC di prova non si
        # ritrova il servizio di NVDA aperto e il nome di JAWS registrato.
        self.receivers = receivers.Receivers(
            self._q.put, lambda channel: with_receivers and read(f"lettore.ricevi_{channel}"),
            each=receivers.EVERY if with_receivers else 0)
        self.intake = self.receivers.intake
        self.keys = Keys(self._on_key, self._on_command, also_injected,
                           lambda ca, m, vk: self._q.put(("rapido", ca, m, vk, time.perf_counter())))
        self.web = web.Page(self.voice, self.keys, phrase, ROLES, self._q.put)
        # Che cosa va sulla barra braille (braille.py), e chi cerca e tiene collegata la barra (braille_hid.py).
        translate, how = braille_translate.choose(read("braille.tabella"))
        log_bar.info("Braille: %s", how)
        self.braille = braille.Braille(None, translate=translate, message_duration=read("braille.tempo_messaggi"),
                                       empty_one=0)
        self.braille.presentation = braille_presentation.Presentation.from_file(_file_braille())
        if read("braille.attivo"):
            self.bars = braille_hid.Finder(self._q.put, read("braille.cursore_lampeggia"),
                                                 vendors=read("braille.produttori"),
                                                 exclude={read("scheda.porta")}, driver=read("braille.driver"),
                                                 port=read("braille.porta"), brltty=read("braille.brltty"))
        self.keys.on_release = lambda vk: self._q.put(("rilascio", vk, time.perf_counter()))
        self.keys.on_restored = lambda: self._q.put(("tastiera_rimessa",))
        # Quello che Grillo dice per un comando va anche sulla barra (vedi _con_eco): la voce si avvolge qui.
        real_say = self.voice.say

        def say_with_echo(text, *a, **k):
            real_say(text, *a, **k)
            if self._eco is not None and text and threading.current_thread() is self._thread:
                self._eco.append(str(text))

        self.voice.say = say_with_echo
        self._thread = threading.Thread(target=self._run, name="lettore", daemon=True)
        self._thread.start()

    @classmethod
    def for_tests(cls, voice, window_name: Callable[[int], str] = lambda hwnd: "") -> "Reader":
        """Il lettore con tutto il suo stato ma senza avviare niente: niente thread, ganci, voce vera, ponte
        di Java, pagina web, ricevitori né barre (sono None: chi prova li sostituisce con i suoi finti).
        nome_finestra: il programma in primo piano per il registro dei moduli (di base nessuno)."""
        l = cls.__new__(cls)
        l.voice = voice
        l.signals = l.java = l.announcements = l.receivers = l.intake = l.keys = l.web = None
        l._state(window_name)
        return l

    def _state(self, window_name: Callable[[int], str] | None = None) -> None:
        """I campi del lettore che non avviano niente (vedi per_prove). nome_finestra: per il registro dei
        moduli; senza, il programma vero della finestra in primo piano."""
        self.character_echo = read("tastiera.eco_caratteri")
        self.word_echo = read("tastiera.eco_parole")
        self.commands = commands.active_ones()    # i tasti di base con quelli scelti dall'utente (tasti.json)
        # Con Grillo intero (nucleo.py): il canale verso gli altri processi, e se l'assistente c'è.
        self.channel = None
        self.assistant_alive = False
        self.ui_alive = False
        self._speaking = False                # Grillo+V tenuto: l'assistente sta ascoltando
        self._confirm_asked: float | None = None  # quando è stata chiesta la conferma che aspetta un tasto
        self._line: tuple[str, int] | None = None  # la riga del cursore e la sua posizione, per Backspace
        self._lines: tuple[float, bool] | None = None  # (tasto, il campo va a capo): vedi _piu_righe
        self._to_label: dict | None = None   # l'elemento a cui si sta dando un nome (Grillo+E)
        self._proposal: tuple[dict, str] | None = None  # il nome proposto dalla vista (Grillo+Maiuscolo+E)
        self._rev = None                   # revisione dello schermo: (finestra, rettangolo, elementi, righe)
        self._rev_i = 0                    # l'elemento della revisione dove si è arrivati
        self._exit_at = 0.0                 # il primo Grillo+Q: al secondo si chiude
        self.closed = threading.Event()
        self.closing = threading.Event()  # la chiusura è cominciata (chiuso arriva dopo, a voce finita)
        self._q: queue.Queue = queue.Queue()
        self._last_element: dict | None = None   # l'elemento annunciato per ultimo
        self._last_at = 0.0
        self._window = 0
        self._word = ""
        self._key_at = 0.0                # quando è stato premuto l'ultimo tasto
        self._vk = 0                       # e quale
        self._mute_since = 0.0                # da quando alla domanda «chi ha il focus?» non arriva risposta
        self._verify = 0.0               # quando riguardare il focus (0: non serve)
        self._looked_at = 0.0               # quando si è guardato il focus l'ultima volta
        self._deferred: tuple[dict, float] | None = None  # un elemento di passaggio, e da quando lo si vede
        self._read: tuple[int, float] | None = None  # dopo una freccia nel testo: (unità, quando)
        self._nav = None                   # oggetto della navigazione a oggetti (None: il focus)
        self._active: tuple[float, list[str]] | None = None  # oggetto appena attivato: (quando, stato di prima)
        self._found: list = []           # risultati dell'ultima ricerca
        self._console_a = -CONSOLE_FOLLOW_UP  # quando è arrivato l'ultimo output di una console
        self._heartbeat_at = 0.0              # l'ultimo «vivo» mandato al supervisore (Grillo intero)
        self._window_generation = 0             # la generazione della voce quando è stata chiesta la finestra intera
        self._found_index = 0
        self._find = ""
        self._silent = False                # l'ultima attivazione non vuole «Fatto» (viene da una pagina web)
        self._typing_for = "cerca"             # a cosa serve quello che si sta scrivendo al lettore
        self._open_request = 0                # l'ultima cosa chiesta al modello: le risposte vecchie si buttano
        self._spoken_choice: tuple[str, float] | None = None  # un suggerimento scelto: si dice se il focus non si muove
        self._tab: tuple[str, float] | None = None       # la scheda appena scelta: la dice il prossimo focus
        self._col_focus: tuple[str, float] | None = None    # il testo di una pagina di Grillo: lo dice il prossimo focus
        self._bar_cursor = False        # un evento del cursore per la barra è già in coda
        self.braille = braille.Braille(None)  # quello vero lo mette __init__, con la tabella delle impostazioni
        self.bars: braille_hid.Finder | None = None
        self._announced: dict[str, float] = {}  # testo -> quando è stato detto, per non ripeterlo
        self._spoken_by_apps: dict[str, float] = {}  # lo stesso per quello che le app dicono a NVDA o a JAWS
        self._backlog = receivers.Backlog()  # quanta voce delle app aspetta ancora (solo dal thread del lettore)
        # I moduli per programma (moduli/): leggono i motori qui sopra (self.java, self.web) dal lettore.
        self.app_modules = Registry.stock(self, window_name)
        self.module = self.app_modules.default  # il modulo del focus annunciato
        self.rotor = Rotor()
        self._bar_map = braille_keys.key_map(_file_braille("braille_tasti.json"), _command_methods())
        self._typing = braille_keys.Writing(self._back)   # la parola scritta dalla tastiera braille
        self._studio = False               # modalità studio: un tasto di instradamento dice il carattere
        self._header = ""            # l'intestazione di colonna mostrata per ultima sulla barra
        self._assistant: tuple[str, float] = ("", 0.0)  # la risposta dell'assistente sulla barra, e quando
        self._formatting = read("braille.formattazione")
        self._formats: tuple[str, list] | None = None   # la formattazione chiesta per l'ultima riga
        self.touchpad: touchpad.Touchpad | None = None  # la modalità touchpad, se accesa
        self._gestures: Gestures | None = None
        self._eco: list[str] | None = None  # quello che dice un comando, per la barra (vedi _con_eco)
        self._thread: threading.Thread | None = None  # il thread del lettore (None: non avviato)

    def ready_flag(self, seconds: float = 15.0) -> bool:
        return all(e.wait(seconds) for e in (self.voice._ready, self.signals.ready_flag, self.announcements.ready_flag,
                                             self.keys.ready_flag))

    def _on_signal(self, kind: str, t: float) -> None:
        # I «cambi» arrivano a raffica da tutto il desktop: contano solo subito dopo un tasto.
        if kind == "cursore":
            if self._read:
                self._q.put(("cursore", t))
            elif self.braille.display is not None and not self._bar_cursor:
                # Con la barra il cursore si segue sempre, anche quando lo sposta il mouse o l'app: una
                # volta per raffica (il flag si spegne quando il lettore lo prende).
                self._bar_cursor = True
                self._q.put(("cursore_barra", t))
        elif kind == "focus" or t - self._key_at < AFTER_CHANGE:
            self._q.put(("guarda", t))

    # --- tastiera (thread del hook: solo cose immediate) ------------------------------------

    def _on_command(self, ctrl: bool, shift: bool, vk: int, alt: bool) -> None:
        t = time.perf_counter()
        tp = self.touchpad
        if tp is not None and self.commands.get(commands.key(ctrl, shift, vk, alt), ("",))[0] == "modalita_touchpad":
            # Esce dalla modalità touchpad: il mouse si sblocca subito, anche se il thread del lettore è fermo
            # su un'applicazione che non risponde. Il resto (gesti di Windows, voce) lo fa il comando dalla coda.
            tp.active = False
        self._q.put(("comando", ctrl, shift, vk, t, alt))

    def _on_key(self, vk: int, ch: str) -> None:
        if vk in SHIFT | ALT | WIN:
            return  # da soli non dicono niente e non interrompono: servono a comporre altri tasti
        self.voice.silence()
        self._q.put(("tasto", vk, ch, time.perf_counter(), bool(self.keys._down & CTRL),
                     bool(self.keys._down & SHIFT)))

    # --- il lavoro -------------------------------------------------------------------------

    def _run(self) -> None:
        while not self.closed.is_set():
            now = time.perf_counter()
            if self.channel and now - self._heartbeat_at >= HEARTBEAT:
                # Da questo thread, non da un altro: dice che il lettore lavora, non solo che il processo c'è.
                self._heartbeat_at = now
                self.channel.send({"t": "vivo", "a": "supervisore"})
            deadlines = [s for s in (self._verify, self._read[1] + AFTER_CURSOR if self._read else 0.0,
                                    self._active[0] + AFTER_KEY if self._active else 0.0,
                                    self._spoken_choice[1] + AFTER_CHOICE if self._spoken_choice else 0.0,
                                    self._col_focus[1] + COL_FOCUS if self._col_focus else 0.0,
                                    (self._gestures.deadline() or 0.0) if self._gestures else 0.0,
                                    self.braille.deadline() or 0.0) if s]
            try:
                ev = self._q.get(timeout=max(0.0, min(deadlines) - now) if deadlines else 1.0)
            except queue.Empty:
                now = time.perf_counter()
                self.voice.mark(now)
                try:
                    if self._read and now >= self._read[1] + AFTER_CURSOR:
                        self._cursor(now)
                    if self._active and now >= self._active[0] + AFTER_KEY:
                        self._activated()
                    if self._spoken_choice and now >= self._spoken_choice[1] + AFTER_CHOICE:
                        self._suggestion()
                    if self._verify and now >= self._verify:
                        self._verify = 0.0
                        self._look_again()
                    if self._col_focus and now >= self._col_focus[1] + COL_FOCUS:
                        self._without_focus()
                    if self._gestures:
                        self._gestures.timestamp(now)
                    self.braille.timestamp(now)
                except Exception:
                    log.exception("Errore del lettore dopo l'attesa")
                continue
            # Per il banco: da quando il lettore ci lavora e, se a svegliarlo è un evento di Windows, quando è arrivato.
            self.voice.mark(time.perf_counter(), ev[-1] if ev[0] in _FROM_EVENT else None)
            try:
                getattr(self, _JOBS[ev[0]])(*ev[1:])
                # Anche quando gli eventi non lasciano mai la coda vuota: un messaggio non resta sulla barra.
                self.braille.timestamp(time.perf_counter())
            except Exception:
                log.exception("Errore del lettore su %s", ev[0])

    def _look(self, t: float) -> None:
        """Windows dice che il focus o l'elemento sono cambiati: si va a vedere, una volta per raffica."""
        if t < self._looked_at:
            return  # segnale più vecchio dell'ultima occhiata: già visto
        self._looked_at = time.perf_counter()
        self._look_again()
        if not self._verify:
            # A volte l'evento arriva un attimo prima che il focus sia davvero sul nuovo elemento.
            self._verify = time.perf_counter() + 0.06

    def _announcement(self, text: str, pid: int, t: float) -> None:
        """Qualcosa che un'applicazione dice da sola: una notifica, un'area che si aggiorna."""
        if not text:
            log.debug("Annuncio senza testo (processo %d)", pid)
            return
        if pid:  # le notifiche di Windows (pid 0) valgono sempre; il resto solo dall'app che si sta usando
            in_front = front_processes()
            if pid not in in_front:
                log.debug("Annuncio da un'app non in primo piano (%d, davanti %s): %s", pid, sorted(in_front),
                          text[:80])
                return
        now = time.perf_counter()
        self._announced = {k: v for k, v in self._announced.items() if now - v < REPEATED}
        if text in self._announced:
            return  # lo stesso avviso arriva spesso da due strade, o due volte di fila
        if now - self._spoken_by_apps.get(receivers.clean(text), -REPEATED) < REPEATED:
            return  # l'app l'ha appena detto anche a NVDA o a JAWS: una volta basta
        self._announced[text] = now
        log.info("Annuncio: %s", text[:120])
        # In coda a quello che sta dicendo: un avviso non deve tagliare la frase che si sta ascoltando.
        self.voice.say(text[:600], interrupt=False, since=t)
        self.braille.message(text[:600], time.perf_counter())

    def _notification(self, text: str, pid: int, activity: str, t: float) -> None:
        """Una notifica di UI Automation, con il testo intatto e la sua attività. Se è dell'app che si sta
        usando, prima la chiede il modulo del focus (l'output di Windows Terminal è del modulo console);
        altrimenti è un avviso come gli altri."""
        if pid and pid not in front_processes():
            log.debug("Notification from an app not in the foreground (%d): %s", pid, text[:80])
            return
        if self.module.notice(text, activity, t):
            return
        self._announcement(" ".join(text.split()), pid, t)

    def _output_console(self, module, lines: list[str], gen: int, t: float) -> None:
        """Le righe nuove di una console (moduli/console.py), già col tetto: in coda, una frase per riga, così
        un tasto le ferma tutte. Se dopo è stato premuto un tasto non si dicono più. Se la voce sta ancora
        dicendo l'output di prima (un comando che non si ferma), quello lascia il posto a questo: la coda
        non cresce più veloce di quanto si ascolta."""
        if gen != module.generation:
            return
        if self.voice.speak() and t - self._console_a < CONSOLE_FOLLOW_UP:
            self.voice.silence_reading()
        self._console_a = t
        for r in lines:
            self.voice.say(r, interrupt=False, written=True, since=t)

    def _spoken_from_app(self, text: str, channel: str, t: float) -> None:
        """Quello che un'applicazione ha detto a NVDA o a JAWS, ricevuto da Grillo (receivers.py).

        Non passa da _annuncio: l'app ha chiesto apposta di parlare, quindi vale anche se non è in
        primo piano e anche se ripete la stessa frase, come farebbe con il lettore a cui si rivolge."""
        self.intake.spoken()
        now = time.perf_counter()
        if any(now - when < REPEATED and receivers.clean(notice) == text
               for notice, when in self._announced.items()):
            return  # appena detto come avviso dell'app: una volta basta
        self._spoken_by_apps = {k: v for k, v in self._spoken_by_apps.items() if now - v < REPEATED}
        self._spoken_by_apps[text] = now
        # Letta una volta sola: se un tasto zittisce la voce a metà dei pezzi, quelli dopo non si dicono.
        generation = self.voice.generation()
        if not self._backlog.accept(text, now, generation, stop=not self.voice.speak()):
            # Un'app che parla più in fretta di quanto si riesca a dire: il resto si perde.
            log.info("Troppa voce in attesa, scartato (%s): %s", channel, text[:80])
            return
        log.info("Detto da un'app (%s): %s", channel, text[:120])
        self.braille.message(text[:600], now)
        for chunk in receivers.in_chunks(text):   # a pezzi: fra uno e l'altro un tasto ferma la voce
            self.voice.say(chunk, interrupt=False, since=t, generation=generation)

    def _braille_from_app(self, text: str, channel: str, t: float) -> None:
        """Un messaggio che un'app ha mandato alla barra di NVDA o di JAWS: sulla barra come avviso, senza voce."""
        self.intake.spoken()
        log_bar.info("Braille da un'app (%s): %s", channel, text[:120])
        self.braille.message(text, time.perf_counter())

    def _more_lines(self, when: float) -> bool:
        """Il campo col focus va a capo (eventi.piu_righe), chiesto una volta sola per tasto: dopo una
        freccia gli eventi del cursore arrivano anche due o tre di fila."""
        if self._lines is None or self._lines[0] != when:
            self._lines = (when, events.more_lines())
        return self._lines[1]

    def _cursor(self, t: float) -> None:
        """Il cursore del testo si è mosso dopo una freccia: si legge quello che c'è lì."""
        if not self._read:
            return
        unit, when = self._read
        if (unit == events.LINE and self._vk in (0x26, 0x28) and (self._last_element or {}).get("tipo") == _FIELD
                and time.perf_counter() < when + AFTER_CURSOR and not self._more_lines(when)):
            # Freccia su o giù in un campo di una riga: se sotto c'è un elenco di suggerimenti, tra un
            # attimo arriva la voce scelta (vedi _scelta), e la riga del campo, che non è cambiata, non serve.
            # Un campo che va a capo non ha suggerimenti: lì la riga si legge subito, senza aspettare
            # (misurato con tools/bench_lettore.py: erano 60 ms in più a ogni riga).
            return
        self._read = None
        if unit == _SELECTION:
            chosen = self.module.selection(self._last_element or {})
            if not chosen:
                spoken = _("no selection")
            elif len(chosen) <= 200:
                spoken = _("selected {text}").format(text=chosen)
            else:
                spoken = ngettext("{n} character selected", "{n} characters selected", len(chosen)).format(n=len(chosen))
            self.voice.say(spoken, since=when, written=True)
            self._line_and_selection_to_braille()
            return
        if unit == _DELETED:
            before, self._line = self._line, self.module.line_and_position(self._last_element or {})
            self._line_to_braille()
            deleted = _deleted(before, self._line)
            if deleted:
                self.voice.say(_("new line") if deleted in "\r\n" else character(deleted), since=when)
            return
        text = self.module.text_at_cursor(self._last_element or {}, unit)
        if text is None:
            return  # l'elemento non espone il testo: non c'è niente da leggere
        if unit == events.CHARACTER:
            spoken = _("new line") if text in ("\r", "\n", "\r\n") else character(text) if text else _("end")
        else:
            spoken = text.strip() or _("empty")
        self.voice.say(spoken, since=when, written=True)
        self._line = self.module.line_and_position(self._last_element or {})  # dopo aver parlato: per l'eco di Backspace
        if self._line:
            self._formats_of(self._line[0])   # la riga nuova: la sua formattazione, una volta
        self._line_to_braille()

    def _cursor_to_bar(self, t: float) -> None:
        """Il cursore si è mosso senza un tasto (mouse, l'app, una sostituzione): la riga sulla barra."""
        self._bar_cursor = False
        u = self._last_element or {}
        if not self.module.follows_bar_cursor(u):
            return
        self._line_and_selection_to_braille()

    def _line_and_selection_to_braille(self) -> None:
        """La riga del cursore sulla barra con la parte selezionata sui punti 7 e 8 (solo con la barra
        collegata: costa una domanda in più all'applicazione)."""
        if self.braille.display is None or (self._last_element or {}).get("password"):
            return
        r = self.module.line_with_selection(self._last_element or {})
        if r:
            self._line = (r[0], r[1])
            self.braille.text(*r, formats=self._formats_of(r[0]))

    # --- la barra braille (braille.py, braille_hid.py) ------------------------------------------

    def _bar(self, bar: "braille_hid.Bar | None") -> None:
        """Una barra si è collegata, o si è staccata (None)."""
        if bar is not None and (self.bars is None or bar is not self.bars.bar):
            bar.close()   # di una ricerca già fermata (cambio di impostazioni): non è più quella giusta
            return
        if bar is not None and not self._line_to_braille() and self._last_element:
            self._element_to_braille(self._last_element)  # subito dove si è, senza aspettare un tasto
        self.braille.connect(bar)
        if bar is not None:
            lines = getattr(bar, "lines", 1)
            cells = bar.cells // lines
            measure = (_("{rows} rows of {cells} cells").format(rows=lines, cells=cells) if lines > 1
                      else ngettext("{n} cell", "{n} cells", bar.cells).format(n=bar.cells))
            log_bar.info("Barra braille collegata: %s, %s", bar.name, measure)
            self.voice.say(_("Braille display connected: {name}, {size}").format(name=bar.name, size=measure),
                         interrupt=False)
        else:
            self.voice.say(_("Braille display disconnected"), interrupt=False)

    def _bar_notice(self, text: str) -> None:
        log_bar.info("Barra: %s", text)
        self.voice.say(text, interrupt=False)

    def _back(self, cells: list[int]) -> str:
        """Dalle celle al testo con la tabella di adesso (liblouis o quella di riserva)."""
        back = getattr(self.braille.translate, "back", None) or braille_translate.back_8_dots
        try:
            return back(cells)
        except Exception:
            log_bar.exception("Traduzione dalle celle non riuscita: uso la tabella di riserva")
            return braille_translate.back_8_dots(cells)

    def _bar_keys(self, g: "braille_hid.Gesture", t: float) -> None:
        """Un gesto della barra: la mappa (braille_keys.py), poi la scrittura dalla tastiera braille e i tasti
        di instradamento."""
        log_bar.info("Tasti della barra: %s", g)
        self.voice.origin = t
        # Barre con lo spazio sinistro e destro: per i comandi e per scrivere valgono come lo spazio.
        keys = frozenset("spazio" if k in ("spazio_sinistro", "spazio_destro") else k for k in g.keys)
        if keys != g.keys:
            g = braille_hid.Gesture(keys, g.cells)
        if self._confirm_asked is not None:
            self._bar_confirm(g)
            return
        if g.keys not in ({"avanti"}, {"indietro"}):
            self.voice.silence()   # come un tasto della tastiera; scorrere no: si segue la lettura con il dito
        if g.cells and not g.keys:
            self._typing.end()
            if self._studio:
                self._bar_study(g.cells[0])
            else:
                self._bar_route(g.cells[0])
            return
        if len(g.keys) == 1 and next(iter(g.keys)).startswith("carattere:"):
            # Un carattere già tradotto da BRLTTY con la sua tabella: si scrive com'è.
            self._typing.end()
            self._bar_write(0, next(iter(g.keys))[len("carattere:"):])
            return
        action = self._bar_map.get(braille_keys.key(g.keys))
        if action == "tasti:backspace" and self._typing.cells:
            self._bar_write(*self._typing.delete())   # punto 7 dentro una parola: via l'ultima cella
        elif action:
            self._typing.end()
            self._bar_action(action)
        elif braille_keys.only_dots(g.keys):
            self._bar_write(*self._typing.cell(braille_keys.dots(g.keys)))
        elif g.keys == {"spazio"}:
            self._typing.end()
            self._bar_write(0, " ")
        else:
            log_bar.info("Tasti della barra senza comando: %s", g)

    def _bar_action(self, action: str) -> None:
        kind, what = action.split(":", 1)
        if kind == "barra" and what == "avanti":
            # Solo in un campo che va a capo: in uno di una riga (indirizzi, ricerca) giù sceglierebbe un suggerimento.
            if not self.braille.forward() and self.braille.with_cursor() and self._more_lines(time.perf_counter()):
                # In fondo alla riga di un campo si passa alla riga dopo, dall'inizio (come in NVDA).
                self._bar_arrow(0x28)
                self._bar_arrow(0x24)
        elif kind == "barra" and what == "indietro":
            if not self.braille.back() and self.braille.with_cursor() and self._more_lines(time.perf_counter()):
                # All'inizio della riga di un campo si torna alla fine della riga prima.
                self._bar_arrow(0x26)
                self._bar_arrow(0x23)
        elif kind == "barra" and what == "studio":
            self._studio = not self._studio
            spoken = (_("Study mode: the routing keys say the character") if self._studio
                     else _("Study mode off"))
            self.voice.say(spoken, force=True)
            self.braille.message(_("study") if self._studio else _("study off"), time.perf_counter())
        elif kind == "tasti":
            codes = braille_keys.combination(what) or []
            if len(codes) == 1 and (codes[0][0] in _MOVES or codes[0][0] == 0x0D):
                self._bar_arrow(codes[0][0], speak=True)
            else:
                braille_keys.press(what)
                t = time.perf_counter()
                if len(codes) == 1:
                    self._key(codes[0][0], "", t, from_bar=True)   # Backspace, Tab, Esc: come dall'hook
                self._key_at, self._verify = t, t + AFTER_KEY
        elif kind == "comando":
            self._with_echo(getattr(self, commands.method(what)))

    def _bar_write(self, delete: int, text: str) -> None:
        """Scrive nell'applicazione quello che arriva dalla tastiera braille. L'hook non vede i tasti mandati da
        Grillo: l'eco e la copia della riga si aggiornano qui, come per un tasto vero."""
        if not delete and not text:
            return
        if not braille_keys.write(text, delete):
            self._typing.end()
            log_bar.warning("Scrittura dalla barra rifiutata dalla finestra (forse aperta come amministratore)")
            self.voice.say(_("This window does not accept typing from the display"), force=True)
            return
        t = time.perf_counter()
        for __ in range(delete):
            if self._line is not None and self._line[1] > 0:
                r, p = self._line
                if self.character_echo:
                    self.voice.say(character(r[p - 1]), since=t)
                self._line = (r[:p - 1] + r[p:], p - 1)
            self._word = self._word[:-1]
        for ch in text:
            self._key(0, ch, t, from_bar=True)
        self._line_to_braille()

    def _bar_study(self, cell: int) -> None:
        """Modalità studio: il carattere sotto la cella, detto. Il cursore non si sposta."""
        ch = self.braille.char_at_cell(cell)
        self.voice.say(_("empty") if ch is None else character(ch), force=True)

    def _bar_confirm(self, g: "braille_hid.Gesture") -> None:
        """Una domanda dell'assistente in attesa: s o n scritte sulla tastiera braille rispondono. La risposta
        viene da chi ha davanti la barra, quindi da chi ha letto la domanda (channel.py)."""
        if g.keys == {"avanti"}:
            self.braille.forward()      # una domanda più lunga della barra si legge scorrendo
            return
        if g.keys == {"indietro"}:
            self.braille.back()
            return
        if self._bar_map.get(braille_keys.key(g.keys)) == "tasti:esc":
            self._confirm_key(VK["esc"], time.perf_counter())
            return
        if braille_keys.only_dots(g.keys):
            letter = self._back([braille_keys.dots(g.keys)]).lower()
        elif len(g.keys) == 1 and next(iter(g.keys)).startswith("carattere:"):
            letter = next(iter(g.keys))[len("carattere:"):].lower()   # già tradotta da BRLTTY
        else:
            letter = ""
        vk = {"s": VK["s"], "y": VK["y"], "n": VK["n"]}.get(letter, 0)  # sì o yes: la S e la Y valgono uguale
        self._confirm_key(vk, time.perf_counter())

    def _bar_arrow(self, vk: int, speak: bool = False) -> None:
        """Manda un tasto all'applicazione come fa il rotore. Con parla, nel testo si legge dove si arriva."""
        t = time.perf_counter()
        if vk in (0x25, 0x26, 0x27, 0x28, 0x0D) and self.rotor_context() == "web":
            self._quick(False, False, vk, t)   # in una pagina in navigazione le frecce e Invio sono di Grillo
            return
        self._key_at, self._vk, self._word = t, vk, ""
        if vk == 0x0D:
            self._line = None   # Invio: la riga non è più quella (come dalla tastiera)
        writable = self.module.reads_at_cursor(self._last_element or {})
        self._read = (_MOVES[vk][1], t) if speak and writable and vk in _MOVES else None
        if vk == 0x0D:  # Invio non è un tasto esteso (lo sarebbe quello del tastierino)
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, 0, 0)
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, _KEY_UP, 0)
        else:
            self._rotor_arrow(vk, False)
        self._verify = t + AFTER_KEY

    def _bar_route(self, cell: int) -> None:
        """Un tasto di instradamento: chiude un messaggio, nel testo porta il cursore su quel carattere."""
        if self.braille.has_message():
            self.braille.route(cell)
            return
        where = self.braille.route(cell)
        if where is None or not self._line:
            log_bar.info("Instradamento sulla cella %d: niente da fare qui", cell + 1)
            return
        steps = where - self._line[1]
        vk = 0x27 if steps > 0 else 0x25
        for __ in range(min(abs(steps), 400)):
            self._rotor_arrow(vk, False)
        self._key_at, self._vk, self._word = time.perf_counter(), vk, ""

    def _braille_settings(self, keys: set[str]) -> None:
        """Le impostazioni del braille cambiate dall'interfaccia: valgono subito (thread del lettore)."""
        self.braille.presentation = braille_presentation.Presentation.from_file(_file_braille())
        self._bar_map = braille_keys.key_map(_file_braille("braille_tasti.json"), _command_methods())
        if "braille.tabella" in keys:
            translate, how = braille_translate.choose(read("braille.tabella"))
            log_bar.info("Braille: %s", how)
            self.braille.change_translator(translate)
        if "braille.formattazione" in keys:
            self._formatting, self._formats = read("braille.formattazione"), None
        if "braille.tempo_messaggi" in keys:
            self.braille.message_duration = read("braille.tempo_messaggi")
        if "braille.cursore_lampeggia" in keys:
            if self.bars:
                self.bars.blinks = read("braille.cursore_lampeggia")
            if self.braille.display is not None:
                self.braille.display.blinks = read("braille.cursore_lampeggia")
        if keys & {"braille.produttori", "braille.driver", "braille.porta", "braille.brltty"} and self.bars is not None:
            # Un'altra famiglia o un'altra porta: si ricomincia a cercare da capo.
            self.bars.stop()
            self.bars = None
            self.braille.connect(None)
            keys = keys | {"braille.attivo"}
        if "braille.attivo" in keys:
            if read("braille.attivo") and self.bars is None:
                self.bars = braille_hid.Finder(self._q.put, read("braille.cursore_lampeggia"),
                                                 vendors=read("braille.produttori"),
                                                 exclude={read("scheda.porta")}, driver=read("braille.driver"),
                                                 port=read("braille.porta"), brltty=read("braille.brltty"))
            elif not read("braille.attivo") and self.bars is not None:
                self.bars.stop()
                self.bars = None
                self.braille.connect(None)

    def _element_to_braille(self, d: dict, with_header: bool = False, context: str = "") -> None:
        """Un elemento sulla barra, come vuole la presentazione (anche quella per programma). In una cella di
        tabella, l'intestazione della colonna quando cambia colonna (come in NVDA)."""
        chunks = parts(d)
        if with_header and self.braille.display is not None and d.get("tipo") == _CELL:
            head = events.column_header()
            if head and head != self._header:
                chunks.append(("intestazione", head))
            self._header = head
        else:
            self._header = ""
        if context:   # la finestra appena cambiata, dopo l'elemento (come lo dice la voce, ma in fondo)
            chunks.append(("contesto", context))
        app = ""
        if self.braille.presentation.need_app() and d.get("pid"):
            app = programs.name(int(d["pid"]))
        self.braille.element(chunks, app, str(d.get("tipo_locale") or ""))

    def _with_echo(self, do, reading: bool = False) -> None:
        """Fa `fai` e, se ha parlato senza toccare la barra, mette sulla barra quello che ha detto: un avviso
        (che dura secondo quanto è lungo), o con lettura un testo che resta finché non arriva altro. Così chi
        usa solo il braille riceve anche il titolo, l'ora, la barra di stato, l'OCR, la revisione."""
        if self._eco is not None:   # dentro un altro: raccoglie quello di fuori
            do()
            return
        self._eco, before = [], self.braille.version
        try:
            do()
        finally:
            spoken, self._eco = self._eco, None
            if spoken and self.braille.version == before:
                text = " ".join(" ".join(spoken).split())[:ECHO_LONG]
                if reading or len(text) > ECHO_NOTICE:
                    # Lungo (leggi da qui in una pagina, una finestra intera): da leggere scorrendo, non un avviso
                    # che copre tutto per minuti.
                    self.braille.reading(text)
                else:
                    duration = min(60.0, max(self.braille.message_duration, len(text) / 8))
                    self.braille.message(text, time.perf_counter(), duration)

    def _assistant_answer(self, text: str) -> None:
        """Il testo di una risposta dell'assistente, che arriva a frasi mentre la voce la dice: sulla barra
        tutta la risposta fino a qui, senza spostare chi sta già leggendo."""
        now = time.perf_counter()
        text = " ".join(str(text).split())[:5000]
        if not text:
            return
        if self._assistant[0] and now - self._assistant[1] < 15:
            text = f"{self._assistant[0]} {text}"[:20000]
        self._assistant = (text, now)
        self.braille.reading(text, resume=True)

    def _line_to_braille(self) -> bool:
        """La riga del cursore (self._riga) sulla barra, se c'è. Di una password no: resta l'elemento."""
        if not self._line or (self._last_element or {}).get("password"):
            return False
        self.braille.text(*self._line, formats=self._formats_of(self._line[0], ask=False))
        return True

    def _formats_of(self, line: str, ask: bool = True) -> list[tuple[int, int]] | None:
        """Grassetto, corsivo e sottolineato della riga del cursore, con «braille.formattazione» accesa e la
        barra collegata. chiedi=False (mentre si scrive): solo quelli già chiesti per questa stessa riga."""
        if self.braille.display is None or not self._formatting:
            return None
        if ask and (self._formats is None or self._formats[0] != line):
            self._formats = (line, events.line_formatting())
        return self._formats[1] if self._formats and self._formats[0] == line else None

    def _choice(self, name: str, role: int, t: float) -> None:
        """Windows dice che qualcosa è stato scelto, subito dopo un tasto (vedi fuoco.cosa_e_la_scelta)."""
        what = focus.what_is_the_choice(role, (self._last_element or {}).get("tipo"))
        if what == "scheda":
            self._tab = (name, t)
        elif what == "voce":
            self._spoken_choice, self._read = (name, t), None  # al posto della riga del campo

    def _suggestion(self) -> None:
        """Il suggerimento scelto con le frecce sotto un campo: il focus è rimasto nel campo, lo si dice."""
        (name, t), self._spoken_choice = self._spoken_choice, None
        log.info("Scelta: %s", name)
        self.voice.say(name, since=self._key_at if t - self._key_at < 1.0 else t)

    def _focus(self, d: dict, t: float) -> None:
        self._verify = 0.0
        self._typing.end()  # la parola scritta dalla tastiera braille finisce dove era
        self._formats = None    # un altro elemento: la formattazione si richiede
        self._spoken_choice = None  # il focus si è mosso: la voce scelta la dice lui
        self._nav = None  # la navigazione a oggetti riparte da dove va il focus
        self._focus_module(d)
        if self.module.on_focus(d, user32.GetForegroundWindow()):
            self._last_element, self._last_at = d, t
            return  # il focus l'ha spostato il lettore navigando nella pagina: l'ha già detto
        if d.get("tipo") == 50010 or (d.get("tipo") == 50032 and d.get("classe") == "Popup"):
            return  # la barra dei menu, o la finestra che ospita un menu moderno: subito dopo arriva la voce
        if same(d, self._last_element) and t - self._last_at < 0.3 and states(d) == states(self._last_element):
            return  # lo stesso evento arrivato due volte
        if (same(d, self._last_element, rectangle=False) and states(d) == states(self._last_element)
                and d.get("posizione") == self._last_element.get("posizione")
                and (t - self._last_at < WHILE_APPEARING or focus.same_element(d, self._last_element))):
            # Lo stesso elemento che si sposta: un menu che compare con un'animazione, un pannello che
            # si chiude scorrendo (le impostazioni rapide). Non è un elemento nuovo.
            self._last_element = d
            return
        since = self._key_at if t - self._key_at < 1.0 else t
        window = user32.GetForegroundWindow()
        text = phrase(d)
        if self._col_focus:  # la pagina di Grillo appena comparsa: prima di che cosa ha il focus
            page, self._col_focus = self._col_focus[0], None
            # Il focus sull'etichetta della pagina, che si chiama come il titolo: già detto, non si ripete.
            text = page if page.startswith(f"{text}. ") else f"{page.rstrip('. ')}. {text}"
        context = ""
        if window != self._window:
            self._window = window
            title = _title(window)
            if title and title != d.get("nome"):
                text = f"{title}. {text}"
                context = title
        tab, self._tab = self._tab, None
        if (tab and t - tab[1] < AFTER_CHANGE and d.get("tipo") != _TAB and tab[0] != d.get("nome")):
            text = _("tab {name}. {text}").format(name=tab[0], text=text)  # Ctrl+Tab: in quale pagina si è finiti
        self._last_element, self._last_at = d, t
        log.info("Focus: %s", text)
        self.voice.say(text, since=since)
        # Dopo aver parlato: la riga dove sta il cursore, per dire che cosa cancella Backspace.
        self._line = self.module.line_and_position(d) if self.module.follows_bar_cursor(d) else None
        # Sulla barra: in un campo la riga col cursore, altrimenti l'elemento.
        if not self._line_to_braille():
            self._element_to_braille(d, with_header=True, context=context)

    def _menu(self, d: dict, t: float) -> None:
        """Una voce di un menu classico (vedi menu.py): arriva già descritta dall'evento di Windows."""
        self._verify = 0.0
        self._nav = None
        u = self._last_element
        if (u and u.get("menu") and t - self._last_at < 0.3
                and all(u.get(k) == d.get(k) for k in ("nome", "posizione", "hwnd", "di_menu", "abilitato"))):
            return  # lo stesso evento arrivato due volte
        since = self._key_at if t - self._key_at < 1.0 else t
        self._last_element, self._last_at, self._line = d, t, None
        text = phrase(d)
        log.info("Menu: %s", text)
        self.voice.say(text, since=since)
        self._element_to_braille(d)

    def _key(self, vk: int, ch: str, t: float, ctrl: bool = False, shift: bool = False,
               from_bar: bool = False) -> None:
        if not from_bar:
            self._typing.end()   # la tastiera del PC: la parola della tastiera braille è finita
        if ctrl and vk in (0x42, 0x49, 0x55):
            self._formats = None     # Ctrl+B, I, U: la formattazione della riga cambia, il testo no
        self._key_at, self._vk = t, vk
        self._read = None
        if not ch and vk in _MOVES and self._last_element and self.module.reads_at_cursor(self._last_element):
            # Con Maiuscolo le frecce selezionano: si dice la selezione, non quello che c'è al cursore.
            self._read = (_SELECTION if shift and vk != 0x2E else _MOVES[vk][0 if ctrl else 1], t)
        self.module.key(vk, self._read[0] if self._read else None)
        if vk in CTRL:
            return  # Ctrl da solo è «taci», già fatto
        # (anche in un paragrafo di LibreOffice si scrive, anche se per UI Automation non è un campo: vedi Modulo.si_scrive)
        writes = bool(self._last_element) and self.module.can_write(self._last_element)
        if ch:
            if self._last_element and self._last_element.get("password"):
                self.voice.say("asterisco", since=t)
            elif ch.isalnum():
                self._word += ch
                if self.character_echo:
                    self.voice.say(character(ch), since=t)
            else:
                word, self._word = self._word, ""
                if word and self.word_echo:
                    self.voice.say(word, since=t, written=True)
                elif self.character_echo:
                    self.voice.say(character(ch), since=t)
            if writes:
                if self._line is not None:  # la copia della riga segue quello che si scrive
                    r, p = self._line
                    self._line = (r[:p] + ch + r[p:], p + 1)
                    self._line_to_braille()
                return  # in un campo il valore cambia a ogni lettera: non va riletto
        elif vk == 0x08:
            # Backspace. Leggere il carattere dal documento prima che sparisca vorrebbe dire fermare il
            # tasto finché l'app non risponde. Se lo si è appena scritto si sa già; se no, dopo il tasto si
            # confronta la riga con la copia di prima (vedi _cursore e _cancellato).
            password = bool(self._last_element) and self._last_element.get("password")
            if self._word and writes and self.character_echo and not password:
                self.voice.say(character(self._word[-1]), since=t)
                if self._line is not None and self._line[1] > 0:
                    r, p = self._line
                    self._line = (r[:p - 1] + r[p:], p - 1)
                    self._line_to_braille()
            elif writes and self.character_echo and not password and self._line is not None:
                self._read = (_DELETED, t)
            self._word = self._word[:-1]
        else:
            self._word = ""
            if vk not in _MOVES:
                self._line = None  # Invio, Tab, incolla...: la copia della riga non vale più
        self._verify = t + AFTER_KEY

    def _focus_now(self) -> dict | None:
        """L'elemento che ha il focus: quello che dice UI Automation, raffinato dal modulo del suo programma
        (di una finestra Java Windows dà solo la cornice: il modulo Java lo chiede al ponte)."""
        d = events.focus_now()
        if not d:
            return d
        window = user32.GetForegroundWindow()
        return self.app_modules.for_device(d, window).focus_now(d, window)

    def _focus_module(self, d: dict) -> None:
        """Il focus annunciato è d: il suo modulo diventa quello del lettore, e quello di prima, se è un altro,
        sa che il focus l'ha lasciato (la pagina web esce dalla modalità navigazione). Solo qui e solo per il
        focus annunciato: un comando che chiede il focus per leggerlo non cambia modulo."""
        m = self.app_modules.for_device(d, user32.GetForegroundWindow())
        if m is not self.module:
            self.module.released()
            self.module = m

    def _menu_java(self, d: dict, t: float) -> None:
        """Una voce di un menu di Java: arriva già descritta dal ponte (vedi java.py)."""
        self._focus(d, t)

    def _look_again(self) -> None:
        """Dopo un tasto senza cambio di focus: una spunta, un valore o una voce possono essere cambiati."""
        if self.module.menu_open(self._last_element):
            return  # con un menu aperto UI Automation resta su barra o casella (o Java dov'era): vale la voce detta
        d = self._focus_now()
        if not d:
            # L'applicazione non risponde (sta partendo, è occupata): si riprova per un po', invece di
            # tacere finché non arriva un altro evento.
            now = time.perf_counter()
            self._mute_since = self._mute_since or now
            if now - self._mute_since < NO_ANSWER:
                self._verify = now + 0.1
            return
        self._mute_since = 0.0
        u = self._last_element
        if (u and u.get("classe_menu") == menu.DROPDOWN and d.get("tipo") == _COMBO_BOX
                and " ".join(str(d.get("valore") or "").split()) == u.get("nome")):
            self._last_element = d  # la voce scelta è già stata detta: la casella, che ora ha quel valore, non si rilegge
            return
        if (d.get("paragrafo") and u and u.get("paragrafo") and d.get("rid") and d.get("rid") == u.get("rid")):
            self._last_element = d  # lo stesso paragrafo, cambiato scrivendo o cancellando: non si rilegge
            return
        if not same(d, self._last_element):
            now = time.perf_counter()
            # Elementi che di solito non restano: una finestra che si apre o si chiude, la casella tra una
            # voce e l'altra della sua tendina aperta (vedi fuoco.py). Si dicono solo se il focus resta lì;
            # la scrivania intera mai, ma si torna a guardare finché Windows non sa rispondere meglio.
            desktop = focus.root(d)
            if desktop or focus.is_passing(d) or focus.is_returning(self._last_element, d):
                if not (self._deferred and same(d, self._deferred[0])):
                    self._deferred = (d, now)
                since = now - self._deferred[1]
                if desktop:
                    if since < NO_ANSWER:
                        self._verify = now + 0.1
                    return
                if since < PASSING_DELAY:
                    self._verify = self._deferred[1] + PASSING_DELAY
                    return
            self._deferred = None
            self._focus(d, now)
            return
        self._deferred = None
        # Anche se l'elemento è lo stesso: una finestra del browser arriva in primo piano dopo che
        # il suo focus è già stato annunciato, e la pagina va agganciata lo stesso.
        self._focus_module(d)
        self.module.on_focus(d, user32.GetForegroundWindow())
        before = states(self._last_element) if not self.module.reads_at_cursor(d) else states(d)
        new_ones = changes(d, [s for s in states(d) if s not in before], self._vk in _ARROWS)
        self._last_element = d
        if new_ones:
            log.info("Cambiato: %s", new_ones)
            self.voice.say(", ".join(new_ones), since=self._key_at)
            if not self.braille.with_cursor():
                self._element_to_braille(d)  # la spunta o il valore nuovi anche sulla barra

    # --- pagine web (web.py) ------------------------------------------------------------------

    def _index(self, hwnd: int, index) -> None:
        self.web.ready_flag(hwnd, index, events.focus_now())

    def _quick(self, ctrl_alt: bool, shift: bool, vk: int, t: float) -> None:
        """Un tasto senza tasto Grillo che in una pagina web va al lettore (H, K, frecce, Invio...). Quello che
        si dice va anche sulla barra, come riga da leggere: è dove si è arrivati nella pagina."""
        self._with_echo(lambda: self._quick_web(ctrl_alt, shift, vk, t), reading=True)

    def _quick_web(self, ctrl_alt: bool, shift: bool, vk: int, t: float) -> None:
        self._key_at, self._read, self._word = t, None, ""
        self.voice.origin = t
        to_activate = self.web.quick(ctrl_alt, shift, vk, t)
        if to_activate is not None:
            self._nav = to_activate
            self.object_activate()
            # In una pagina la conferma è quello che la pagina fa (si apre un collegamento, compare
            # un messaggio): «Fatto» si direbbe sopra, e coprirebbe proprio quel messaggio.
            self._silent = True

    def change_mode(self) -> None:
        self.web.change()

    # --- il rotore (Grillo+Alt+frecce; i modi sono in rotore.py) -------------------------------

    def rotor_context(self) -> str:
        """«web» in una pagina in modalità navigazione, «testo» dove si scrive, altrimenti «altro»."""
        return self.module.rotor_context(self._last_element or {}, user32.GetForegroundWindow())

    def rotor_right(self) -> None:
        self._rotor_turn(+1)

    def rotor_left(self) -> None:
        self._rotor_turn(-1)

    def rotor_up(self) -> None:
        self._rotor_move(True)

    def rotor_down(self) -> None:
        self._rotor_move(False)

    def _rotor_turn(self, step: int) -> None:
        self.rotor.context(self.rotor_context())
        mode = self.rotor.run(step)
        value = self._rotor_value(mode)
        self.voice.say(f"{mode.name}, {value}" if value else mode.name)
        self._rotor_show(value)

    def _rotor_move(self, up: bool) -> None:
        """Su e giù nel modo scelto. Le impostazioni dicono il valore nuovo (o il blocco, e basta);
        nella pagina e nel testo si dice solo quello a cui si arriva."""
        self.rotor.context(self.rotor_context())
        mode = self.rotor.chosen()
        t = time.perf_counter()
        if mode.key in _ROTOR_SETTINGS:
            getattr(self, commands.method(_ROTOR_SETTINGS[mode.key][0 if up else 1]))()
            self._rotor_show(self._rotor_value(mode))
        elif mode.key in _ROTOR_WEB:
            self._key_at, self._read, self._word = t, None, ""
            self.web.from_rotor(_ROTOR_WEB[mode.key], up, t)
            self._rotor_show()
        else:
            arrows, ctrl, unit = _ROTOR_TEXT[mode.key]
            vk = arrows[0 if up else 1]
            # Il tasto mandato è «finto» e il lettore non lo vede: qui si fa quello che _tasto fa per una
            # freccia vera, prima di mandarlo (l'evento del cursore può arrivare subito), compreso dire al
            # modulo che tasto è (in LibreOffice decide che cosa dire se il cursore cambia paragrafo).
            self._key_at, self._vk, self._word = t, vk, ""
            self._read = (unit, t) if self.module.reads_at_cursor(self._last_element or {}) else None
            self.module.key(vk, self._read[0] if self._read else None)
            self._rotor_arrow(vk, ctrl)
            self._rotor_show()

    def _rotor_arrow(self, vk: int, ctrl: bool) -> None:
        """Manda una freccia all'applicazione. Se l'utente tiene ancora Alt (Grillo+Alt+freccia), prima Alt su,
        preceduto da un tasto neutro perché l'applicazione non apra la barra dei menu; dai gesti del touchpad
        Alt non c'è e la freccia va da sola. Tutti tasti «finti»: il hook li lascia passare senza contarli
        (vedi tasti.Tasti._tasto)."""
        def press(vk: int, flag: int = 0) -> None:  # con il codice di scansione, come un tasto vero
            user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, flag, 0)

        down = self.keys._down
        if any(a in down for a in ALT):  # Alt dell'utente, come lo vede il hook
            press(_NEUTRAL)
            press(_NEUTRAL, _KEY_UP)
            press(0x12, _KEY_UP)
        if ctrl:
            press(0x11)
        press(vk, _EXTENDED)
        press(vk, _EXTENDED | _KEY_UP)
        if ctrl:
            press(0x11, _KEY_UP)

    def _rotor_value(self, mode: Mode) -> str:
        """Il valore di adesso di un modo che è un'impostazione («3», «100», «attivo»); "" per gli altri."""
        if mode.key == "velocita":
            return str(self.voice.speed)
        if mode.key == "volume":
            return str(self.voice.volume)
        if mode.setting:
            return _("on") if getattr(self, _ECHO_ATTRIBUTES.get(mode.key, mode.key)) else _("off")
        return ""

    def _rotor_show(self, value: str = "") -> None:
        """Il disco dell'interfaccia: i modi del contesto, quello scelto e il suo valore."""
        if self.channel:
            valid = self.rotor.valid()
            self.channel.send({"t": "rotore", "a": "interfaccia", "modi": [m.name for m in valid],
                               "scelto": valid.index(self.rotor.chosen()), "valore": value})

    # --- la modalità touchpad (Grillo+Maiuscolo+T; touchpad.py e gesti.py) -------------------

    def touchpad_mode(self) -> None:
        """Entra o esce. Le dita arrivano dal thread del touchpad in coda (_dita) e i gesti si fanno qui."""
        if self.touchpad is not None:
            self._exit_touchpad()
            return
        why = touchpad.available()
        if why:
            self.voice.say(why)
            return
        # Gli eventi portano con sé il loro touchpad: uno vecchio (di una volta già finita) non spegne quello nuovo.
        tp = touchpad.Touchpad(lambda d, t: self._q.put(("dita", d, t)),
                               lambda: self._q.put(("esci_touchpad", tp)))
        try:
            tp.turn_on()
        except Exception:
            log.exception("Touchpad mode did not start")
            self.voice.say(_("Touchpad mode did not start"))
            return
        self.touchpad, self._gestures = tp, Gestures(self._gesture)
        self.keys.on_esc = lambda: self._esc_touchpad(tp)
        self._touchpad_show(True)
        self.voice.say(_("Rotor on the touchpad, the mouse is frozen too. Esc to leave"))
        if read("generale.suoni"):
            self.voice.sound("rotore")

    def _esc_touchpad(self, tp: "touchpad.Touchpad") -> None:
        """Esc nella modalità touchpad, dal thread del hook: il mouse si sblocca subito (anche se il thread del
        lettore è fermo su un'applicazione che non risponde), il resto passa dalla coda."""
        tp.active = False
        self._q.put(("esci_touchpad", tp))

    def _turn_off_touchpad(self) -> bool:
        """Spegne la modalità touchpad se è accesa (tasto, Esc, caduta del suo thread, chiusura)."""
        tp, self.touchpad, self._gestures = self.touchpad, None, None
        self.keys.on_esc = None
        if tp is None:
            return False
        tp.turn_off()
        self._touchpad_show(False)
        return True

    def _touchpad_show(self, active: bool) -> None:
        """L'interfaccia tiene l'etichetta «Rotore» finché la modalità touchpad è accesa."""
        if self.channel:
            self.channel.send({"t": "touchpad", "a": "interfaccia", "attivo": active})

    def _exit_touchpad(self, tp: "touchpad.Touchpad | None" = None) -> None:
        if tp is not None and tp is not self.touchpad:
            return  # un Esc o una caduta di una modalità touchpad già finita
        if self._turn_off_touchpad():
            self.voice.say(_("Normal touchpad"))

    def _fingers(self, fingers: dict, t: float) -> None:
        g = self._gestures  # una volta sola: la modalità può spegnersi intanto
        if g:
            g.frame(fingers, t)

    def _gesture(self, name: str) -> None:
        """Un gesto riconosciuto (gestures.py): fa quello che fanno i tasti, come in VoiceOver."""
        t = time.perf_counter()
        self.voice.origin = t
        log.info("Gesto: %s", name)
        if name == "tocco_due":
            self.voice.silence()  # come Ctrl da solo
        elif name in _ROTOR_GESTURES:
            self._with_echo(getattr(self, commands.method(_ROTOR_GESTURES[name])))
        elif name in _PAGE_GESTURES and self.rotor_context() == "web":
            self._quick(False, False, _PAGE_GESTURES[name], t)  # come il tasto vero nella pagina
        elif name in _OBJECT_GESTURES:
            self._with_echo(getattr(self, commands.method(_OBJECT_GESTURES[name])))

    # --- comandi (tasto Grillo + ...) --------------------------------------------------------

    def _command(self, ctrl: bool, shift: bool, vk: int, t: float, alt: bool = False) -> None:
        name = self.commands.get(commands.key(ctrl, shift, vk, alt))
        if name:
            self.voice.origin = t  # il ritardo si conta dal tasto, non da quando la frase è pronta
            log.info("Comando: %s", name[0])
            self._with_echo(getattr(self, commands.method(name[0])))

    def read_focus(self) -> None:
        d = self._focus_now()
        self._last_element = d or self._last_element
        self.voice.say(phrase(d) if d else _("No element has focus"))

    def read_title(self) -> None:
        self.voice.say(_title(user32.GetForegroundWindow()) or _("Untitled window"))

    def where_am_i(self) -> None:
        d = self._focus_now()
        title = _title(user32.GetForegroundWindow()) or _("untitled window")
        self.voice.say(f"{title}. {phrase(d)}" if d else title)

    def read_window(self) -> None:
        window = user32.GetForegroundWindow()
        self.voice.say(_title(window) or _("Untitled window"))
        self._window_generation = self.voice.generation()  # un tasto premuto intanto zittisce anche il resto
        # In sottofondo: con migliaia di elementi (una cartella piena) leggerli tutti chiede dei secondi, e
        # intanto il lettore deve continuare a rispondere ai tasti.
        self._in_background(lambda hwnd: (hwnd, _window_phrases(hwnd)), window, event="finestra_letta")

    def _window_read(self, n: int, was_read: tuple[int, list[str]] | str, t: float) -> None:
        if n != self._open_request:
            return  # nel frattempo è stato chiesto altro
        # Come se fosse ancora il comando: quello che si dice va anche sulla barra, da leggere scorrendo.
        self._with_echo(lambda: self._say_window(was_read), reading=True)

    def _say_window(self, was_read: tuple[int, list[str]] | str) -> None:
        if isinstance(was_read, str):  # la lettura non è riuscita: lo dice
            self.voice.say(was_read, interrupt=False)
            return
        window, texts = was_read
        for text in texts:
            self.voice.say(text, interrupt=False, generation=self._window_generation)
        if len(texts) < understand.TOO_FEW:
            # La finestra non espone niente (un'app remota, un programma disegnato a mano): invece
            # del silenzio si leggono le scritte dai pixel.
            self._ocr(window)

    def read_ocr(self) -> None:
        self.voice.say(_("Reading from the screen"))
        self._ocr(user32.GetForegroundWindow())

    def _ocr(self, window: int) -> None:
        def work(hwnd: int) -> str:
            try:
                lines = understand.ocr_text(hwnd)
            except Exception as e:
                log.warning("OCR failed: %s", e)
                return _("I can't read the screen.")
            return "\n".join(lines) or _("I can't see any text on the screen.")

        self._in_background(work, window)

    # --- funzioni intelligenti (capire.py): lente, in un thread a parte ---------------------------

    def _in_background(self, work, window: int, t: float | None = None, event: str = "risposta") -> None:
        """lavoro(finestra) in un thread a parte; il risultato torna nel thread del lettore come
        (evento, numero della richiesta, risultato, istante). Solo l'ultima richiesta vale."""
        self._open_request += 1
        n, t = self._open_request, t or self.voice.origin or time.perf_counter()

        def run() -> None:
            try:
                answer = work(window)
            except Exception:
                log.exception("Error in a background job")
                answer = _("Something went wrong.")
            self._q.put((event, n, answer, t))

        threading.Thread(target=run, name="capire", daemon=True).start()

    def _answer(self, n: int, text: str, t: float) -> None:
        if n != self._open_request:
            return  # nel frattempo è stato chiesto altro
        # In coda, non sopra quello che si sta ascoltando; a frasi, così Ctrl le ferma subito.
        for f in (f.strip() for f in _PHRASES.split(text)):
            if f:
                self.voice.say(f, interrupt=False, since=t)
        self.braille.reading(" ".join(text.split()) or _("empty"))   # una descrizione, l'OCR: da leggere scorrendo

    def describe_screen(self) -> None:
        self.voice.say(_("Looking at the screen"))
        if self.assistant_alive:
            return self._understand_remote("descrivi")
        self._in_background(lambda hwnd: understand.describe(hwnd, self.web), user32.GetForegroundWindow())

    def summarize(self) -> None:
        self.voice.say(_("Summarizing"))
        if self.assistant_alive:
            return self._understand_remote("riassumi")
        self._in_background(lambda hwnd: understand.summarize(hwnd, self.web), user32.GetForegroundWindow())

    def _understand_remote(self, kind: str) -> None:
        """Con Grillo intero: il materiale lo raccoglie il lettore, al modello chiede l'assistente."""
        def work(hwnd: int) -> str:
            if kind == "descrivi":
                data = {"titolo": understand.title(hwnd), "immagine": understand._image(hwnd)}
            else:
                written, __ = understand.text(hwnd, self.web)
                if not written.strip():
                    return _("There is no text here to summarize.")
                data = {"titolo": understand.title(hwnd), "testo": written}
            r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": kind, **data}, wait=200)
            return (r or {}).get("testo") or _("The assistant did not answer.")

        self._in_background(work, user32.GetForegroundWindow())

    def ask(self) -> None:
        self._find, self._typing_for = "", "domanda"
        self.keys.capture = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        if self.assistant_alive:
            self.voice.say(_("Question for the assistant. Type and press Enter."))
        else:
            self.voice.say(_("Question about the screen. Type and press Enter."))

    # --- l'assistente, con Grillo intero (nucleo.py) -------------------------------------------

    def _has_assistant(self) -> bool:
        if self.channel and self.assistant_alive:
            return True
        self.voice.say(_("The assistant is not on"))
        return False

    def talk_to_assistant(self) -> None:
        """Grillo+V tenuto: l'assistente ascolta finché non si lascia V."""
        if not self._has_assistant():
            return
        self.voice.silence()  # il microfono non deve sentire la voce di Grillo
        self._speaking = True
        self._assistant = ("", 0.0)   # una domanda nuova: la risposta che arriva è nuova, non il seguito
        self.channel.send({"t": "talk", "a": "assistente", "s": "down"})

    def _release(self, vk: int, t: float) -> None:
        if vk == VK["v"] and self._speaking:
            self._speaking = False
            self.channel.send({"t": "talk", "a": "assistente", "s": "up"})

    def repeat_answer(self) -> None:
        if self._has_assistant():
            self.channel.send({"t": "ripeti", "a": "assistente"})

    def cancel(self) -> None:
        if self._has_assistant():
            self.voice.silence()
            self.channel.send({"t": "cancel", "a": "assistente"})
            self.voice.say(_("Stopping the assistant"))

    def aggiorna(self) -> None:
        if not (self.channel and self.ui_alive):
            self.voice.say(_("Updates only work when Grillo is started normally"))
            return
        if self._confirm_asked is not None:
            self.voice.say(_("A question is waiting: answer it first, then try again"), force=True)
            return
        self.voice.say(_("Checking for updates"))
        self.channel.send({"t": "aggiorna", "a": "supervisore"})

    def menu(self) -> None:
        if not (self.channel and self.ui_alive):
            self.voice.say(_("The Grillo menu is not available"))
            return
        self.channel.send({"t": "apri", "a": "interfaccia", "cosa": "menu"})

    def _speak_with_focus(self, text: str) -> None:
        """Il testo di una pagina di Grillo che compare (la procedura guidata). Detto da solo, il focus che
        arriva subito dopo sulla pagina nuova lo zittirebbe: lo dice il focus, prima dell'elemento. Se il
        focus non si muove (resta su Avanti), lo si dice da solo dopo COL_FOCUS."""
        text = " ".join(str(text).split())
        if not text:
            return
        if self._col_focus:
            self._without_focus()  # la pagina di prima non ha avuto il suo focus: si dice adesso
        self._col_focus = (text, time.perf_counter())
        self._announced[text] = time.perf_counter()  # lo stesso testo arriva anche come annuncio di Qt

    def _without_focus(self) -> None:
        text, self._col_focus = self._col_focus[0], None
        log.info("Pagina: %s", text)
        self.voice.say(text, interrupt=False)

    def _channel(self, msg: dict) -> None:
        """Un messaggio del canale che tocca lo schermo o i tasti: arriva nel thread del lettore."""
        t = msg.get("t")
        if t == "parla_col_focus":
            self._speak_with_focus(msg.get("testo", ""))
        elif t == "conferma":
            self._ask_confirm(msg.get("testo", ""))
        elif t == "conferma_chiusa":
            if self._confirm_asked is not None:
                self._confirm_asked = None
                self.keys.capture = None
                self.braille.close_message()
                self.voice.say(_("Confirmed") if msg.get("ok") else _("Time is up, I did nothing")
                             if msg.get("scaduta") else _("Cancelled"), force=True)
        elif t == "contesto?":
            self.channel.reply(msg, **self.context())
        elif t == "comando":
            name = msg.get("nome", "")
            if name in {c[0] for c in COMMANDS.values()} and name not in ("chiudi", "parla_assistente"):
                self.voice.origin = time.perf_counter()
                getattr(self, commands.method(name))()

    def _ask_confirm(self, text: str) -> None:
        """Un'azione rischiosa dell'assistente: la domanda si dice subito e si aspetta S o N."""
        self._confirm_asked = time.perf_counter()
        self._confirm_text = text
        self.keys.capture = lambda vk, ch: self._q.put(("tasto_conferma", vk, time.perf_counter()))
        self.voice.say(_("Confirmation needed. {question}. Press Y for yes, N for no.").format(question=text),
                     force=True)
        # Anche sulla barra, finché non si risponde (s o n anche dalla tastiera braille).
        self.braille.message(_("{question} y/n").format(question=text), time.perf_counter(), duration=0)

    def _confirm_key(self, vk: int, t: float) -> None:
        if self._confirm_asked is None:
            return
        if t - self._confirm_asked < 0.4:
            return  # premuto prima di aver sentito la domanda: non vale
        if vk in (VK["s"], VK["y"]):  # la S dell'italiano e la Y dell'inglese valgono uguale
            ok = True
        elif vk in (VK["n"], VK["esc"]):
            ok = False
        else:
            self.voice.say(_("{question}. Press Y for yes, N for no.").format(
                question=getattr(self, "_confirm_text", "")), force=True)  # ripete la domanda
            return
        self._confirm_asked = None
        self.keys.capture = None
        self.braille.close_message()
        self.voice.say(_("Confirmed") if ok else _("Cancelled"), force=True)
        self.channel.send({"t": "confirm", "a": "assistente", "v": ok, "src": "nucleo"})

    def context(self) -> dict:
        """Quello che il lettore sa già: finestra, focus e, in una pagina web, i titoli e dove si è."""
        window = user32.GetForegroundWindow()
        d = self._focus_now()
        out = {"finestra": _title(window), "focus": phrase(d) if d else ""}
        p, index = self.web, self.web.index
        if index is not None and index.hwnd == window:
            voices = index.voices
            out["pagina"] = {"titolo": index.title, "modalita": "scrittura" if p.typing else "navigazione",
                             "titoli": [p._spoken(v) for v in voices if v.level][:40],
                             "qui": p._spoken(voices[p.cursor]) if 0 <= p.cursor < len(voices) else ""}
        return out

    def read_status_bar(self) -> None:
        self.voice.say(events.status_bar(user32.GetForegroundWindow()) or _("No status bar"))

    def read_selection(self) -> None:
        text = self.module.selection(self._last_element or {})
        self.voice.say(_("Selected: {text}").format(text=text) if text else _("No selection"), written=True)

    def read_line(self) -> None:
        text = self.module.text_at_cursor(self._last_element or {}, events.LINE)
        self.voice.say(_("There is no text to read here") if text is None else text.strip() or _("empty"), written=True)

    def read_from_here(self) -> None:
        if self.module.read_from_here():
            return  # per esempio in una pagina web: si legge dall'elemento dove si è arrivati
        text = events.text_from_here()
        if text is None:
            return self.read_window()  # senza testo vero, «tutto» è la finestra
        phrases = [f.strip() for f in _PHRASES.split(text) if f.strip()]
        # Sulla barra va la frase che la voce sta dicendo, quando comincia a dirla (lettura continua sincronizzata).
        if not self.voice.activate:
            # Voce spenta (Grillo+S): sulla barra tutto il testo, da leggere scorrendo.
            self.braille.reading(" ".join(phrases) or _("empty"))
            return
        gen = self.voice.generation()
        on_start = ((lambda f: lambda: self._q.put(("lettura_al_braille", f, gen))) if self.braille.display
                  else (lambda f: None))
        if phrases:
            self.braille.reading(phrases[0])
        self.voice.say(phrases[0] if phrases else _("empty"), written=True)
        for f in phrases[1:]:
            self.voice.say(f, interrupt=False, written=True, on_start=on_start(f))

    def _reading_to_braille(self, phrase: str, gen: int) -> None:
        if gen == self.voice.generation():   # la lettura nel frattempo non è stata interrotta
            self.braille.reading(phrase)

    # navigazione a oggetti: Maiuscolo + frecce, senza spostare il focus

    def _object(self):
        if self._nav is None:
            self._nav = events.focus_element()
        return self._nav

    def _go(self, toward: str, nothing: str) -> None:
        here = self._object()
        new = events.walk(here, toward) if here is not None else None
        if new is None:
            self.voice.say(nothing)
            return
        self._nav = new
        d = events.describe(new)
        self.voice.say(phrase(d))
        self._element_to_braille(d)

    def object_next(self) -> None:
        self._go("dx", _("No next element"))

    def object_previous(self) -> None:
        self._go("sx", _("No previous element"))

    def object_parent(self) -> None:
        self._go("su", _("No container"))

    def object_first_child(self) -> None:
        self._go("giu", _("Nothing inside"))

    def object_current(self) -> None:
        here = self._object()
        if here is None:
            self.voice.say(_("No element"))
            return
        d = events.describe(here)
        self.voice.say(phrase(d))
        self._element_to_braille(d)

    def object_activate(self) -> None:
        here = self._object()
        if here is None or not events.activate(here):
            self.voice.say(_("I can't activate it"))
            return
        # Il risultato si dice tra un attimo (_attivato): la spunta deve avere il tempo di cambiare,
        # e se attivando il focus si sposta lì, lo annuncia già il focus.
        self._active = (time.perf_counter(), states(events.describe(here)))
        self._silent = False
        # Vale come un tasto: se il focus si sposta sul posto prima che lo stato cambi, il cambio
        # che arriva subito dopo va detto lo stesso.
        self._key_at = self._active[0]
        self._verify = self._key_at + AFTER_KEY

    def _activated(self) -> None:
        (when, before), self._active = self._active, None
        if self._last_at > when or self._nav is None:
            return
        self._nav = events.aggiorna(self._nav)
        d = events.describe(self._nav)
        after = states(d)
        if same(d, self._last_element):
            # Ha anche il focus, quindi il cambio lo vede pure il controllo dopo il tasto: lo dice
            # chi arriva per primo, una volta sola.
            spoken = after != before and states(self._last_element) == after
            self._last_element = d
            if spoken:
                return
        changed = ", ".join(s for s in after if s not in before)
        if not changed and self._silent:
            return
        # In coda: se nel frattempo l'applicazione ha annunciato qualcosa, non va tagliato.
        self.voice.say(changed or _("Done"), interrupt=False, since=when)

    # etichette imparate e immagini (fase D)

    def _element_here(self) -> dict | None:
        """L'elemento dove si è arrivati (navigazione a oggetti, se no il focus), descritto."""
        here = self._object()
        return events.describe(here) if here is not None else None

    def label(self) -> None:
        d = self._element_here()
        if not d:
            self.voice.say(_("No element"))
            return
        self._to_label = d
        self._find, self._typing_for = "", "etichetta"
        self.keys.capture = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        current = LABELS.name(d)
        self.voice.say(_("Name for {element}.").format(element=phrase(d)) + " " + (
            _("Type the new name, or just Enter to remove the current one.") if current
            else _("Type and press Enter.")))

    def vision_label(self) -> None:
        d = self._element_here()
        if not d or len(d.get("rect") or ()) != 4:
            self.voice.say(_("No element to look at"))
            return
        self.voice.say(_("Asking the model for the name"))
        role = ROLES.get(d.get("tipo"), "")
        self._open_request += 1
        n = self._open_request

        def run() -> None:
            try:
                image = understand.region_image(d["rect"])
                if self.assistant_alive and self.channel:
                    r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": "nome", "ruolo": role,
                                            "immagine": image}, wait=120)
                    name = (r or {}).get("testo", "")
                else:
                    name = understand.name_from(role, image)
            except Exception:
                log.exception("Name from vision failed")
                name = ""
            self._q.put(("proposta_nome", n, d, name))

        threading.Thread(target=run, name="capire", daemon=True).start()

    def _proposed_name(self, n: int, d: dict, name: str) -> None:
        if n != self._open_request:
            return
        if not name:
            self.voice.say(_("The model does not know what it is. Press Grillo plus E to type the name yourself."))
            return
        self._proposal, self._typing_for = (d, name), "proposta"
        self.keys.capture = lambda vk, c: self._q.put(("cattura", vk, c, time.perf_counter()))
        self.voice.say(_("Suggested name: {name}. Enter to save it, Esc to leave it.").format(name=name))

    def describe_image(self) -> None:
        d = self._element_here()
        if not d or len(d.get("rect") or ()) != 4:
            self.voice.say(_("No element to look at"))
            return
        self.voice.say(_("Looking at the image"))
        window = user32.GetForegroundWindow()

        def work(hwnd: int) -> str:
            image, title = understand.region_image(d["rect"]), understand.title(hwnd)
            if self.assistant_alive and self.channel:
                r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": "immagine", "titolo": title,
                                        "immagine": image}, wait=200)
                return (r or {}).get("testo") or _("The assistant did not answer.")
            return understand.describe_image_from(title, image)

        self._in_background(work, window)

    # revisione dello schermo: le finestre fatte solo di pixel, rese navigabili (revisione.py)

    def review(self) -> None:
        window = user32.GetForegroundWindow()
        self.voice.say(_("Reviewing the screen"))
        self._open_request += 1
        n = self._open_request

        def run() -> None:
            try:
                rect = review.area(window)
                elements = review.read(rect, with_roles=True)
            except Exception:
                log.exception("Screen review failed")
                rect, elements = None, None
            self._q.put(("revisione_pronta", n, window, rect, elements))

        threading.Thread(target=run, name="revisione", daemon=True).start()

    def _review_ready(self, n: int, window: int, rect, elements) -> None:
        if n != self._open_request:
            return
        if elements is None:
            self.voice.say(_("I can't read the screen"))
            return
        if not elements:
            self.voice.say(_("I can't find anything on the screen"))
            return
        if user32.GetForegroundWindow() != window:
            self.voice.say(_("The window has changed: screen review cancelled"))
            return
        self._rev = (window, rect, elements, review.lines(elements))
        self._rev_i = 0
        self._find, self._typing_for = "", "revisione"
        self.keys.capture = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        self.voice.say(ngettext("Screen review, {n} element. Arrow keys to move, Enter to click, Esc to leave.",
                              "Screen review, {n} elements. Arrow keys to move, Enter to click, Esc to leave.",
                              len(elements)).format(n=len(elements)))
        self.voice.say(self._review_phrase(0), interrupt=False)

    def _review_phrase(self, i: int) -> str:
        __, rect, elements, __ = self._rev
        e = elements[i]
        if e.text:
            # Il ruolo dalle regole (ruoli.py), quando ne è sicura una; il testo semplice non lo dice.
            if not e.role or e.role == "testo":
                return e.text
            from .roles import spoken_role, spoken_state

            return ", ".join(p for p in (e.text, spoken_role(e.role), spoken_state(e.state) if e.state else "") if p)
        # Un'icona si riconosce meglio dalla scritta che le sta accanto che dalla posizione.
        cx, cy = e.center
        h = e.rect[3] - e.rect[1]
        near = [s for s in elements if s.text and abs(s.center[1] - cy) <= max(h, s.rect[3] - s.rect[1])
                  and min(abs(s.rect[0] - e.rect[2]), abs(e.rect[0] - s.rect[2])) <= 3 * max(h, 16)]
        if near:
            s = min(near, key=lambda s: abs(s.center[0] - cx))
            order = _("{kind}, before {text}") if s.center[0] > cx else _("{kind}, after {text}")
            return order.format(kind=_review_kind(e), text=s.text)
        return f"{_review_kind(e)}, {review.zone(e.rect, rect)}"

    def _go_review(self, i: int, nothing: str = "") -> None:
        __, __, elements, __ = self._rev
        if not 0 <= i < len(elements):
            self.voice.say(nothing or (_("Start") if i < 0 else _("End")))
            return
        self._rev_i = i
        self.voice.say(self._review_phrase(i))

    def _exit_review(self, spoken: str = "") -> None:
        self.keys.capture = None
        self._rev = None
        if spoken:
            self.voice.say(spoken)

    def _review_key(self, vk: int, ch: str) -> None:
        window, __, elements, line = self._rev
        if vk == 0x1B:
            return self._exit_review(_("Screen review closed"))
        if user32.GetForegroundWindow() != window:
            return self._exit_review(_("The window has changed: screen review closed"))
        i = self._rev_i
        shift, ctrl = bool(self.keys._down & SHIFT), bool(self.keys._down & CTRL)
        if vk in (VK["giu"], VK["destra"]) or (vk == VK["tab"] and not shift):
            self._go_review(i + 1)
        elif vk in (VK["su"], VK["sinistra"]) or vk == VK["tab"]:
            self._go_review(i - 1)
        elif vk == VK["inizio"]:
            self._go_review(0)
        elif vk == VK["fine"]:
            self._go_review(len(elements) - 1)
        elif vk == VK["paggiu"]:  # la prima cosa della riga dopo
            self._go_review(next((j for j in range(i, len(elements)) if line[j] > line[i]), len(elements)),
                          _("Last line"))
        elif vk == VK["pagsu"]:  # la prima cosa della riga prima (o di questa, se non si è all'inizio)
            r = line[i] - 1 if i == 0 or line[i - 1] != line[i] else line[i]
            self._go_review(next((j for j in range(len(elements)) if line[j] == r), -1), _("First line"))
        elif vk in (VK["invio"], 0x5D):  # Invio: clic; Maiuscolo+Invio: doppio clic; tasto menu: destro
            e = elements[i]
            why = review.click(e, window, how_many=2 if shift else 1, right=vk == 0x5D)
            if why:
                return self.voice.say(why)
            # Si esce: dopo il clic si scrive nell'app (un campo) o la schermata cambia.
            mouse_click = _("Double click on") if shift else _("Right click on") if vk == 0x5D else _("Click on")
            self._exit_review(f"{mouse_click} {self._review_phrase(i)}")
        elif vk == VK["spazio"] and not ctrl:  # solo il mouse sopra: per i suggerimenti che compaiono
            user32.SetCursorPos(*elements[i].center)
            self.voice.say(_("Mouse moved here"))
        elif ch and ch.strip():  # una lettera: la prossima scritta che comincia così
            c = ch.lower()
            n = len(elements)
            j = next((k % n for k in range(i + 1, i + 1 + n) if elements[k % n].text.lower().startswith(c)), None)
            if j is None:
                self.voice.say(_("Nothing starts with {letter}").format(letter=character(ch)))
            else:
                self._go_review(j)

    # ricerca a voce: si scrive al lettore, non nel documento

    def find(self) -> None:
        self._find, self._typing_for = "", "cerca"
        self.keys.capture = lambda vk, ch: self._q.put(("cattura", vk, ch, time.perf_counter()))
        self.voice.say(_("Search. Type and press Enter."))

    def _capture(self, vk: int, ch: str, t: float) -> None:
        self.voice.origin = t
        if self._typing_for == "revisione":
            if self._rev:
                self._review_key(vk, ch)
            else:
                self.keys.capture = None
            return
        if self._typing_for == "proposta":  # la vista ha proposto un nome: Invio lo salva, Esc no
            if vk in (0x0D, 0x1B):
                self.keys.capture = None
                d, name = self._proposal
                if vk == 0x0D and LABELS.set(d, name):
                    self.voice.say(_("Label saved: {name}").format(name=name))
                else:
                    self.voice.say(_("Label not saved"))
            return
        if vk == 0x1B:
            self.keys.capture = None
            self.voice.say({"cerca": _("Search cancelled"), "etichetta": _("Label cancelled")}.get(
                self._typing_for, _("Question cancelled")))
        elif vk == 0x0D and self._typing_for == "etichetta":
            self.keys.capture = None
            name = self._find.strip()
            if not LABELS.set(self._to_label, name):
                self.voice.say(_("I can't recognize this element: label not saved"))
            else:
                self.voice.say(_("Label saved: {name}").format(name=name) if name else _("Label removed"))
        elif vk == 0x0D and self._typing_for == "domanda":
            self.keys.capture = None
            question = self._find.strip()
            if not question:
                self.voice.say(_("Question cancelled"))
                return
            if self.assistant_alive and self.channel:
                # Con Grillo intero la domanda va all'assistente, che può anche agire (con conferma).
                self.voice.say(_("Asking the assistant"))
                self.channel.send({"t": "typed", "a": "assistente", "msg": question})
                return
            self.voice.say(_("Looking for the answer"))
            self._in_background(lambda hwnd: understand.reply(hwnd, question, self.web), user32.GetForegroundWindow(), t)
        elif vk == 0x0D:
            self.keys.capture = None
            if not self._find:
                self.voice.say(_("Search cancelled"))
                return
            text = self._find
            # In sottofondo, come leggi_finestra: la ricerca guarda tutti gli elementi della finestra.
            self._in_background(lambda hwnd: events.find(hwnd, text), user32.GetForegroundWindow(), t,
                                event="ricerca_fatta")
        elif vk == 0x08:
            self._find = self._find[:-1]
            self.voice.say(self._find or _("empty"))
        elif ch:
            self._find += ch
            self.voice.say(character(ch))

    def _search_done(self, n: int, found_ones: list | str, t: float) -> None:
        if n != self._open_request:
            return
        self._with_echo(lambda: self._say_search(found_ones))  # il risultato anche sulla barra, come un comando

    def _say_search(self, found_ones: list | str) -> None:
        if isinstance(found_ones, str):
            self.voice.say(found_ones)
            return
        self._found, self._found_index = found_ones, -1
        if found_ones:
            self.find_next()
        else:
            self.voice.say(_("No element with {text}").format(text=self._find))

    def _result(self, step: int) -> None:
        if not self._found:
            self.voice.say(_("No search made"))
            return
        self._found_index = (self._found_index + step) % len(self._found)
        self._nav = self._found[self._found_index]
        self.voice.say(_("{item}, {number} of {total}").format(
            item=phrase(events.describe(self._nav)), number=self._found_index + 1, total=len(self._found)))

    def find_next(self) -> None:
        self._result(+1)

    def find_previous(self) -> None:
        self._result(-1)

    def read_time(self) -> None:
        self.voice.say(hour())

    def apply_setting(self, key: str, value) -> None:
        """Mette in pratica il valore di un'impostazione del lettore: la usano questo modulo (tasti e rotore)
        e il nucleo (quando la cambia l'interfaccia)."""
        if key == "lettore.velocita":
            self.voice.speed = value
            self.voice.change_speed(0)  # rifà le frasi brevi alla nuova velocità
        elif key == "lettore.volume":
            self.voice.volume = value
        elif key == "tastiera.eco_caratteri":
            self.character_echo = value
        elif key == "tastiera.eco_parole":
            self.word_echo = value

    def _settings_changed(self, keys: set[str]) -> None:
        """L'interfaccia ha cambiato delle impostazioni (Grillo intero, dal nucleo): applica subito quelle
        che lo permettono. Nel thread del lettore, come ogni altra cosa che tocca il suo stato."""
        settings.SETTINGS.reload()
        for key in ("lettore.velocita", "lettore.volume", "tastiera.eco_caratteri", "tastiera.eco_parole"):
            if key in keys:
                self.apply_setting(key, read(key))
        if "tastiera.tasto_grillo" in keys:
            self.keys.change_key(read("tastiera.tasto_grillo"))
        if "web.rileggi_dopo" in keys:
            web.OLD_VALUE = read("web.rileggi_dopo")
        if keys & {"dizionario", "lettore.parole_inglesi"} and self.voice.pronunciation is not None:
            self.voice.pronunciation.load()
        if "tasti" in keys:
            self.commands = commands.active_ones()
        if any(k.startswith("braille.") for k in keys):
            self._braille_settings({k for k in keys if k.startswith("braille.")})
        if "etichette" in keys:
            LABELS.load()
        log.info("Impostazioni applicate: %s", ", ".join(sorted(keys)) or "-")

    def read_again(self, unit: int, t: float) -> None:
        """Chiede di leggere al cursore (carattere, parola, riga, la selezione) come dopo una freccia: per i
        moduli, quando il cursore è arrivato dove il lettore non se l'aspettava (un altro paragrafo)."""
        self._read = (unit, t)

    def _keyboard_restored(self) -> None:
        """Windows aveva staccato il gancio della tastiera e la guardia l'ha rimesso (key_guard.py)."""
        self.voice.say(_("Keyboard hook restored."), interrupt=False, force=True)

    def _exit(self) -> None:
        """«esci» dal supervisore (Grillo intero), preso dalla coda."""
        self.close(from_outside=True)

    def change_setting(self, key: str, value):
        """Salva un'impostazione che si cambia dai tasti o dal rotore, la applica e avvisa l'interfaccia.
        Restituisce il valore salvato; None se la fissano i criteri dell'IT (e lo dice).
        Senza file dell'utente (--lettore in prova) la applica e basta."""
        try:
            v = settings.SETTINGS.set(key, value)
        except settings.Locked as e:
            self.voice.say(str(e))
            return None
        except RuntimeError:
            v = settings.SCHEMA[key].convert(value)[0]
        self.apply_setting(key, v)
        if self.channel:
            self.channel.send({"t": "impostazioni_cambiate", "a": "interfaccia", "chiavi": [key]})
        return v

    def speed_of(self, step: int) -> int | None:
        """Cambia la velocità (da -10 a 10) e la salva; restituisce quella di adesso, None se bloccata."""
        lo, hi = SPEED
        return self.change_setting("lettore.velocita", max(lo, min(hi, self.voice.speed + step)))

    def volume_of(self, step: int) -> int | None:
        """Cambia il volume (da 10 a 100) e lo salva; restituisce quello di adesso, None se bloccato."""
        lo, hi = VOLUME
        return self.change_setting("lettore.volume", max(lo, min(hi, self.voice.volume + step)))

    def eco(self, which_one: str, on: bool | None = None) -> bool | None:
        """L'eco dei «caratteri» o delle «parole»: lo accende o spegne (senza argomento, lo inverte) e lo salva.
        Restituisce com'è adesso, None se bloccato."""
        if on is None:
            on = not getattr(self, _ECHO_ATTRIBUTES[f"eco_{which_one}"])
        return self.change_setting(f"tastiera.eco_{which_one}", on)

    def faster(self) -> None:
        if (v := self.speed_of(+1)) is not None:
            self.voice.say(_("Speed {value}").format(value=v))

    def slower(self) -> None:
        if (v := self.speed_of(-1)) is not None:
            self.voice.say(_("Speed {value}").format(value=v))

    def louder(self) -> None:
        if (v := self.volume_of(+10)) is not None:
            self.voice.say(_("Volume {value}").format(value=v))

    def quieter(self) -> None:
        if (v := self.volume_of(-10)) is not None:
            self.voice.say(_("Volume {value}").format(value=v))

    def change_character_echo(self) -> None:
        if (v := self.eco("caratteri")) is not None:
            self.voice.say(_("Character echo on") if v else _("Character echo off"))

    def change_word_echo(self) -> None:
        if (v := self.eco("parole")) is not None:
            self.voice.say(_("Word echo on") if v else _("Word echo off"))

    def change_voice(self) -> None:
        if self.voice.activate:
            self.voice.say(_("Speech off"))
            self.voice.wait_for(3)
        self.voice.activate = not self.voice.activate
        if self.voice.activate:
            self.voice.say(_("Speech on"))

    def help(self) -> None:
        """Apre la finestra dei comandi, divisi per argomento e con i tasti da cambiare. Senza interfaccia
        (solo il lettore, o l'interfaccia caduta) li dice a voce, uno dopo l'altro."""
        if self.channel and self.ui_alive:
            self.channel.send({"t": "apri", "a": "interfaccia", "cosa": "comandi"})
            return
        self.voice.say(_("Reader commands, with the Grillo key held down."))
        for method, key, what in self.commands.values():
            if key and method != "aiuto":  # i doppioni (lo stesso comando su un secondo tasto) non si ripetono
                self.voice.say(f"{key}: {what}.", interrupt=False)
        for argument, where, listing, __ in commands.WITHOUT_GRILLO:
            self.voice.say(f"{argument}. {where}", interrupt=False)
            for keys, what in listing:
                self.voice.say(f"{keys}: {what}.", interrupt=False)

    def close(self, from_outside: bool = False) -> None:
        if self.channel and not from_outside:
            # Grillo intero: si chiude tutto, e per sbaglio sarebbe grave (è l'unico lettore di schermo
            # acceso). Serve un secondo Grillo+Q entro 3 secondi.
            now = time.monotonic()
            if now - self._exit_at > 3:
                self._exit_at = now
                self.voice.say(_("To close Grillo, press Grillo plus Q again"))
                return
            self.channel.send({"t": "esci", "a": "supervisore"})  # il supervisore ci rimanda «esci»
            return
        if self.closing.is_set():
            return  # già in corso (dalla coda, e dal nucleo se il thread del lettore sembrava fermo)
        self.closing.set()
        # Lascia liberi il servizio di NVDA e il nome di JAWS. In un thread suo: se un ricevitore sta
        # partendo proprio ora la chiusura aspetterebbe, e il supervisore dà 3 secondi in tutto.
        threading.Thread(target=self.receivers.close, name="ricevitori-chiudi", daemon=True).start()
        self._turn_off_touchpad()  # prima di tutto: il mouse non resta mai fermo
        if self.bars:
            self.bars.stop()  # la barra resta libera per un altro lettore
        self.voice.say(_("Grillo closed") if self.channel else _("Reader closed"))
        self.voice.wait_for(2 if self.channel else 3)  # il supervisore dà 3 secondi a tutti per chiudersi
        self.keys.close()
        self.closed.set()


def _window_phrases(window: int) -> list[str]:
    """Le frasi di tutta la finestra, in ordine, senza ripetere due volte di fila la stessa (in sottofondo)."""
    out: list[str] = []
    for d in events.descendants(window):
        # Senza nome per UI Automation ma con un'etichetta imparata (Grillo+E): si legge lo stesso.
        if not (d["nome"] or LABELS.name(d)) or d.get("tipo") in _CONTAINERS:
            continue
        text = phrase(d)
        if not out or text != out[-1]:
            out.append(text)
    return out


def _file_braille(name: str = "braille.json"):
    """I file del braille dell'utente, accanto alle impostazioni: braille.json (braille_presentation.py) e
    braille_tasti.json (braille_keys.py)."""
    f = settings.SETTINGS.user_file
    return f.parent / name if f else None


def _command_methods() -> set[str]:
    """I comandi di Grillo che un tasto della barra può fare (i metodi di comandi.COMANDI)."""
    return {method for method, __, __ in COMMANDS.values()}


def reader_present(yes: bool) -> bool:
    """Dice a Windows se c'è un lettore di schermo acceso, e restituisce com'era prima.

    Alcune applicazioni (i browser, Office) espongono tutto il loro contenuto solo se lo sanno.
    È un'impostazione di sistema che resta anche dopo la chiusura: chi la accende deve rimetterla
    com'era (potrebbe essere già accesa per un altro lettore)."""
    before = wintypes.BOOL()
    user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(before), 0)
    user32.SystemParametersInfoW(0x0047, int(yes), None, 2)
    return bool(before.value)


def _other_readers() -> list[str]:
    import psutil

    known = {"nvda.exe": "NVDA", "narrator.exe": _("Narrator"), "jfw.exe": "JAWS"}
    return sorted({known[p.info["name"].lower()] for p in psutil.process_iter(["name"])
                   if (p.info["name"] or "").lower() in known})


def main(with_channel: bool = False) -> None:
    """Il lettore da solo (python -m grillo --lettore: non servono chiavi né rete), oppure il nucleo
    di Grillo intero (con_canale: lo avvia il supervisore, vedi core.py)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = kernel32.CreateMutexW(None, False, "Local\\GrilloLettore")  # vive quanto il processo
    if ctypes.get_last_error() == 183:
        print(_("The Grillo reader is already open."))
        return
    before = reader_present(True)
    try:
        receivers.remove_registration()  # i resti di una caduta: il nome di JAWS senza nessuno dietro
    except Exception:
        log.exception("The JAWS registration left from before was not removed")
    try:
        touchpad.reset_if_needed()  # Grillo caduto in modalità touchpad: i gesti di Windows tornano
    except Exception:
        log.exception("The touchpad gestures left from before were not restored")
    reader = Reader()
    core = None
    if with_channel:
        from .core import Core

        core = Core(reader)
    ready_flag, end = False, time.monotonic() + 15
    while not reader.closed.is_set() and time.monotonic() < end:  # anche «esci» mentre si prepara
        if reader.ready_flag(0.2):
            ready_flag = True
            break
    if not ready_flag and not reader.closed.is_set():
        log.error("The reader did not start fully: see the log")
        error_signal()
    if core:
        core.ready_flag()
    if reader.closed.is_set():
        reader_present(before)
        return
    others = _other_readers() if read("generale.avvisa_altri_lettori") else []
    if not with_channel:
        greeting = _("Grillo reader on. Press Grillo plus 1 for commands.")
    elif os.environ.get("GRILLO_RIAVVIO"):
        greeting = _("The Grillo reader has restarted.")
    else:
        greeting = _("Grillo is on. Press Grillo plus 1 for commands, plus N for the menu.")
    if not getattr(reader.keys, "ok", True):
        greeting = _("Warning: the Grillo keyboard is not working. Close Grillo and open it again.")
    if others:
        greeting += " " + ngettext("{names} is also open: two voices will overlap.",
                                 "{names} are also open: two voices will overlap.",
                                 len(others)).format(names=_(" and ").join(others))
    reader.voice.say(greeting)
    print(_("Grillo reader on. Grillo key ({key}) + 1: commands; + Q: close.").format(key=reader.keys.grillo_name))
    try:
        known, last = set(others), time.monotonic()
        while not reader.closed.wait(0.5):
            if time.monotonic() - last > 30 and read("generale.avvisa_altri_lettori"):
                last = time.monotonic()
                try:  # un altro lettore aperto dopo Grillo: lo si dice una volta, non a ogni giro
                    new_ones = set(_other_readers()) - known
                    if new_ones:
                        known |= new_ones
                        reader.voice.say(ngettext(
                            "{names} has also been opened: two voices will overlap.",
                            "{names} have also been opened: two voices will overlap.",
                            len(new_ones)).format(names=_(" and ").join(sorted(new_ones))), force=True)
                except Exception:
                    log.debug("Check for other readers failed", exc_info=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            reader._turn_off_touchpad()
        except Exception:
            log.exception("Touchpad mode not turned off")
        last = threading.Thread(target=reader.receivers.close, name="ricevitori-chiudi", daemon=True)
        last.start()
        last.join(1.0)  # di solito è già fatto da chiudi(); comunque non si resta appesi qui
        reader_present(before)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    main()
