# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le impostazioni di Grillo, per il lettore e per l'assistente (fase 1 di PIANO_APPLICAZIONE_UNICA.md).

Uno schema solo (SCHEMA) dice di ogni impostazione tipo, predefinito, limiti, etichetta e aiuto in
italiano, quale processo la usa e se si potrà applicare senza riavviare. Lo usano il controllo dei
valori, l'importazione del .env, l'elenco per la documentazione (python -m grillo.impostazioni
--schema) e, con la fase 5, la finestra delle impostazioni.

Da dove viene un valore, dal più forte al più debole:

1. i criteri bloccati dell'IT («bloccate» in criteri.json);
2. le variabili d'ambiente, per lo sviluppo e i banchi di prova (in sviluppo anche il .env);
3. il file dell'utente, %APPDATA%\\Grillo\\impostazioni.json;
4. i criteri predefiniti («predefinite» in criteri.json);
5. il predefinito dello schema.

I criteri stanno in due file: criteri.json accanto al programma (quelli del pacchetto) e
%PROGRAMDATA%\\Grillo\\criteri.json (quelli della macchina, che vincono). Un valore che non va bene
(tipo sbagliato, scelta che non esiste) si salta e vale il livello sotto; un numero fuori dai limiti
si porta al limite. In tutti e due i casi resta scritto in `problemi`.

Le chiavi dei servizi (tipo «segreto») non vanno mai nei file: stanno nella Gestione credenziali di
Windows, alla voce «Grillo:<chiave>» (per esempio «Grillo:servizi.openai.chiave»). Le variabili
d'ambiente valgono anche per loro.

In sviluppo (accanto al codice c'è .git) il .env si carica nelle variabili d'ambiente come prima, e
vince sul file dell'utente. Installato, il .env del pacchetto si importa al primo avvio (e di nuovo
se cambia): i valori nel file dell'utente, le chiavi nelle credenziali. Poi non si legge più.

Leggero apposta: lo importa il lettore all'avvio. Niente Qt né openai; win32cred solo quando serve
una chiave.

Per le prove: GRILLO_IMPOSTAZIONI e GRILLO_CRITERI indicano un altro file (o «nessuno»).
"""

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .i18n import N_, _
from .languages import all_profiles

log = logging.getLogger("grillo.impostazioni")

ROOT = Path(__file__).resolve().parent.parent
SVILUPPO = (ROOT / ".git").exists()
VERSIONE = 1

# I servizi dei motori. Tutti parlano l'API «chat completions» di OpenAI (vedi provider.py).
# url: indirizzo dell'API; modello: quello predefinito, se ce n'è uno solo sensato;
# locale: gira sul PC e non vuole una chiave. nome: come lo legge l'utente (con nome_servizio()).
SERVIZI: dict[str, dict] = {
    "openai": {"url": "https://api.openai.com/v1", "nome": "OpenAI"},
    "openrouter": {"url": "https://openrouter.ai/api/v1", "nome": "OpenRouter"},
    "deepseek": {"url": "https://api.deepseek.com", "nome": "DeepSeek"},
    "groq": {"url": "https://api.groq.com/openai/v1", "nome": "Groq"},
    "mistral": {"url": "https://api.mistral.ai/v1", "nome": "Mistral"},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/", "nome": "Gemini"},
    "ollama": {"url": "http://127.0.0.1:11434/v1", "locale": True, "nome": N_("Ollama, on the PC")},
    "lmstudio": {"url": "http://127.0.0.1:1234/v1", "locale": True, "nome": N_("LM Studio, on the PC")},
    "compatibile": {"nome": N_("Other service compatible with OpenAI")},  # serve l'indirizzo
}
RUOLI = {"cervello": "LLM", "decisore": "DECIDER", "vista": "VISION"}  # ruolo -> prefisso delle variabili

# Le categorie della finestra, come le legge l'utente: con nome_categoria().
CATEGORIE = {
    "generale": N_("General"),
    "voce_lettore": N_("Reader voice"),
    "voce_assistente": N_("Assistant voice"),
    "audio": N_("Audio"),
    "tastiera": N_("Keyboard"),
    "presentazione": N_("Object presentation"),
    "web": N_("Web pages"),
    "braille": N_("Braille"),
    "motori": N_("Assistant engines"),
    "decisore": N_("Decider"),
    "ascolto": N_("Listening"),
    "intelligenti": N_("Smart features"),
    "sicurezza": N_("Security and privacy"),
    "aggiornamenti": N_("Updates"),
    "aspetto": N_("Appearance"),
    "scheda": N_("Board"),
    "avanzate": N_("Advanced"),
}
ORIGINI = ("bloccata", "ambiente", "utente", "criteri", "predefinita", "credenziali", "manca")

# Il sì e il no scritti nel file: 1 e 0, e le parole di tutte le lingue (grillo/languages), perché un file
# scritto in una lingua deve valere anche dopo che si è cambiata la lingua di Grillo.
_SI = {"1"}.union(*(p.yes_words for p in all_profiles()))
_NO = {"0"}.union(*(p.no_words for p in all_profiles()))
_SI_NO_VUOTO = {**{s: "si" for s in _SI}, **{s: "no" for s in _NO}}


def nome_servizio(servizio: str) -> str:
    """Il nome di un servizio come lo legge l'utente, nella lingua di Grillo."""
    nome = SERVIZI[servizio]["nome"]  # già segnato con N_(): qui solo tradotto
    return _(nome)


def nome_categoria(categoria: str) -> str:
    """Il nome di una categoria come lo legge l'utente, nella lingua di Grillo."""
    return _(CATEGORIE[categoria])


class Bloccata(Exception):
    """L'impostazione è fissata dai criteri dell'IT: l'utente non la può cambiare."""


@dataclass(frozen=True, eq=False)
class Impostazione:
    """etichetta, aiuto e nomi_scelte sono i testi inglesi segnati con N_(): si leggono tradotti con
    testo_etichetta(), testo_aiuto() e testi_scelte(), quando servono (all'import la lingua può non
    essere ancora decisa). campi: i {segnaposto} di etichetta e aiuto, tradotti anche loro."""
    chiave: str
    tipo: str                    # testo | intero | decimale | si_no | segreto
    predefinito: Any
    etichetta: str
    categoria: str
    aiuto: str = ""
    processo: str = "assistente"  # lettore | assistente | interfaccia | supervisore | tutti
    subito: bool = False         # vale senza riavviare: il processo la rilegge quando cambia
    env: tuple[str, ...] = ()    # le variabili d'ambiente di prima, che valgono ancora
    scelte: tuple[str, ...] = ()
    nomi_scelte: tuple[str, ...] = ()  # come l'interfaccia legge le scelte, nello stesso ordine
    alias: Mapping[str, str] = field(default_factory=dict)  # altri modi di scrivere una scelta
    minimo: float | None = None
    massimo: float | None = None
    formato: str = ""            # espressione regolare per un testo libero
    normalizza: Callable[[str], str] | None = None
    avanzata: bool = False       # nell'interfaccia va sotto «Avanzate» della sua categoria
    campi: Mapping[str, str] = field(default_factory=dict)

    def _traduci(self, testo: str) -> str:
        if not testo:
            return testo  # _("") darebbe l'intestazione del catalogo
        t = _(testo)
        if self.campi:
            t = t.format(**{k: _(v) if v else v for k, v in self.campi.items()})
        return t

    def testo_etichetta(self) -> str:
        """L'etichetta come la legge l'utente, nella lingua di Grillo."""
        return self._traduci(self.etichetta)

    def testo_aiuto(self) -> str:
        """L'aiuto come lo legge l'utente, nella lingua di Grillo («» se non c'è)."""
        return self._traduci(self.aiuto)

    def testi_scelte(self) -> tuple[str, ...]:
        """I nomi delle scelte come li legge l'utente, nella lingua di Grillo."""
        return tuple(_(n) if n else n for n in self.nomi_scelte)

    def converti(self, grezzo: Any) -> tuple[Any, str]:
        """(valore nel tipo giusto, avviso). ValueError se il valore non si può usare; un numero
        fuori dai limiti si porta al limite, con l'avviso."""
        if self.tipo in ("testo", "segreto"):
            v = "" if grezzo is None else str(grezzo).strip()
            if self.scelte or self.alias:
                v = v.lower()
                v = self.alias.get(v, v)
                if self.scelte and v not in self.scelte:
                    possibili = ", ".join(s or _("(empty)") for s in self.scelte)
                    raise ValueError(_("«{value}» is not one of the possible choices ({choices})").format(
                        value=grezzo, choices=possibili))
            if self.normalizza and v:
                v = self.normalizza(v)
            if self.formato and v and not re.fullmatch(self.formato, v):
                raise ValueError(_("«{value}» does not have the right form").format(value=grezzo))
            return v, ""
        if self.tipo == "si_no":
            if isinstance(grezzo, bool):
                return grezzo, ""
            s = str(grezzo).strip().lower()
            if s in _SI:
                return True, ""
            if s in _NO:
                return False, ""
            raise ValueError(_("«{value}» is neither yes nor no").format(value=grezzo))
        if self.tipo in ("intero", "decimale"):
            if isinstance(grezzo, bool):
                raise ValueError(_("«{value}» is not a number").format(value=grezzo))
            try:
                n = float(str(grezzo).strip().replace(",", "."))
            except ValueError:
                raise ValueError(_("«{value}» is not a number").format(value=grezzo)) from None
            if n != n or n in (float("inf"), float("-inf")):
                raise ValueError(_("«{value}» is not a number").format(value=grezzo))
            if self.tipo == "intero":
                if n != int(n):
                    raise ValueError(_("«{value}» is not a whole number").format(value=grezzo))
                n = int(n)
            avviso = ""
            if self.minimo is not None and n < self.minimo:
                n, avviso = type(n)(self.minimo), _("{value} is below the minimum: using {minimum}").format(
                    value=grezzo, minimum=f"{self.minimo:g}")
            if self.massimo is not None and n > self.massimo:
                n, avviso = type(n)(self.massimo), _("{value} is above the maximum: using {maximum}").format(
                    value=grezzo, maximum=f"{self.massimo:g}")
            return n, avviso
        raise ValueError(f"unknown type: {self.tipo}")  # un errore di programma, mai detto


def _porta(v: str) -> str:
    return v.lower() if v.lower() in ("auto", "off") else v.upper()


def _schema() -> dict[str, Impostazione]:
    """Etichette, aiuti e nomi delle scelte solo segnati con N_(): qui la lingua può non essere ancora
    decisa (vedi grillo/i18n.py). Si traducono quando si leggono (Impostazione.testo_etichetta() ...)."""
    s: list[Impostazione] = []

    def add(*args, **kw) -> None:
        s.append(Impostazione(*args, **kw))

    # --- Generale -------------------------------------------------------------------------------
    add("aggiornamenti.modo", "testo", "chiedi", N_("Grillo updates"), "aggiornamenti",
        N_("Every day Grillo checks whether GitHub has a new version (an anonymous request, with no data about "
           "you). Ask: it tells you and waits for you to press Grillo key plus U. Notify only: it tells you and "
           "that is all. Off: it does not check."),
        processo="supervisore", scelte=("chiedi", "avvisa", "spento"),
        nomi_scelte=(N_("Ask"), N_("Notify only"), N_("Off")))
    # «English» e «Italiano»: i nomi delle lingue, ognuno nella sua lingua, non si traducono.
    add("general.language", "testo", "auto", N_("Grillo language"), "generale",
        N_("The language Grillo speaks and writes. Automatic: Italian if Windows is in Italian, otherwise "
           "English. The change applies the next time Grillo starts."), processo="supervisore",
        scelte=("auto", "en", "it"), nomi_scelte=(N_("Automatic (Windows language)"), "English", "Italiano"))
    add("generale.avvisa_altri_lettori", "si_no", True, N_("Warn if another screen reader is open"),
        "generale", N_("When it starts, Grillo tells you if NVDA, JAWS or Narrator are open too: the two voices "
                       "would overlap."), processo="lettore")
    add("lettore.ricevi_nvda", "si_no", True, N_("Receive the messages meant for NVDA"), "generale",
        N_("Some applications do not describe to Windows what happens: they tell NVDA directly. When on, "
           "Grillo receives those messages and reads them. If NVDA is open, Grillo steps aside."),
        processo="lettore")
    add("lettore.ricevi_jaws", "si_no", True, N_("Receive the messages meant for JAWS"), "generale",
        N_("As above, for the applications that talk to JAWS. If JAWS is installed or open, Grillo steps "
           "aside."), processo="lettore")
    add("generale.avvia_lettore", "si_no", True, N_("Start the screen reader"), "generale",
        N_("When off, Grillo is only the assistant: it does not read the screen while you move with the "
           "keyboard."),
        processo="supervisore")
    add("generale.avvia_assistente", "si_no", True, N_("Start the assistant"), "generale",
        N_("When off, Grillo is only the screen reader: no model, no microphone, no network."),
        processo="supervisore")
    add("generale.avvio_con_windows", "si_no", True, N_("Start Grillo when you sign in to Windows"), "generale",
        processo="interfaccia", subito=True)
    add("generale.suoni", "si_no", True, N_("Grillo sounds"), "generale",
        N_("A short sound when the assistant listens, thinks or fails, instead of words."),
        processo="lettore", subito=True)
    add("generale.guida_fatta", "si_no", False, N_("First start wizard already done"), "generale",
        processo="interfaccia", avanzata=True)

    # --- Voce del lettore -----------------------------------------------------------------------
    add("lettore.motore", "testo", "piper", N_("Voice engine"), "voce_lettore",
        N_("Piper: neural voice on the PC, the most natural. Windows OneCore: the modern Windows voices, the "
           "most responsive. Windows SAPI5: the Microsoft «Desktop» voices. Custom SAPI5: those installed by "
           "other programs, like Eloquence or Vocalizer. If the chosen engine has no voices, or Piper is "
           "missing, Windows OneCore is used."), processo="lettore", env=("LETTORE_MOTORE",),
        scelte=("piper", "onecore", "sapi5", "sapi5_altre"),
        nomi_scelte=("Piper", "Windows OneCore", "Windows SAPI5", N_("Custom SAPI5")),
        alias={"windows": "onecore", "sapi": "sapi5", "sapi5_custom": "sapi5_altre", "personalizzate": "sapi5_altre"})
    add("lettore.voce_piper", "testo", "", N_("Piper voice"), "voce_lettore",
        N_("Choose among the voices in modelli\\piper: the package has the voices of your language."),
        processo="lettore", env=("LETTORE_PIPER",))
    add("lettore.voce_onecore", "testo", "", N_("Windows OneCore voice"), "voce_lettore",
        N_("Choose among the modern voices installed in Windows. Default: the first voice in your language."),
        processo="lettore", env=("LETTORE_VOCE",))
    add("lettore.voce_sapi5", "testo", "", N_("Windows SAPI5 voice"), "voce_lettore",
        N_("Choose among the Microsoft SAPI5 voices installed. Default: the first voice in your language."),
        processo="lettore")
    add("lettore.voce_sapi5_altre", "testo", "", N_("Custom SAPI5 voice"), "voce_lettore",
        N_("Choose among the 64-bit SAPI5 voices installed by other programs. Default: the first voice in "
           "your language."), processo="lettore")
    add("lettore.parole_inglesi", "si_no", True, N_("Common English words said well"), "voce_lettore",
        N_("Grillo knows the English words most used in programs, like download and browser, and has the "
           "Italian voice say them well. It also applies to the assistant voice. The words in your "
           "pronunciation dictionary always win."), processo="tutti", subito=True)
    add("lettore.velocita", "intero", 3, N_("Rate"), "voce_lettore", N_("From -10 to 10."), processo="lettore",
        subito=True, env=("LETTORE_VELOCITA",), minimo=-10, massimo=10)
    add("lettore.volume", "intero", 100, N_("Volume"), "voce_lettore", N_("From 10 to 100."), processo="lettore",
        subito=True, env=("LETTORE_VOLUME",), minimo=10, massimo=100)  # col silenzio non si torna indietro a voce
    add("lettore.fili_piper", "intero", 0, N_("Piper threads"), "voce_lettore",
        N_("Applies with the Piper engine. How many cores it uses to synthesize; 0: all. On an idle PC all is "
           "faster (measured on 18/11/2026: 70 ms against 95 with 2 for «Send, button»); with few, the rest of "
           "the processor is left to the app being read."), processo="lettore", minimo=0, massimo=16,
        avanzata=True)

    # --- Voce dell'assistente -------------------------------------------------------------------
    # Voce e trascrizione solo sul PC (decisione del 20/11/2026): niente audio verso servizi in rete.
    add("assistente.motore_voce", "testo", "kokoro", N_("Voice engine"), "voce_assistente",
        N_("All on the PC: Kokoro is the most natural, Piper starts sooner, «the reader voice» answers with "
           "the engine and voice chosen for the reader (Windows OneCore or SAPI5 too), and starts at once."),
        env=("TTS_BACKEND",), scelte=("kokoro", "piper", "lettore"),
        nomi_scelte=("Kokoro", "Piper", N_("The reader voice")),
        alias={"windows": "lettore"})  # la voce di Windows dell'assistente la diceva comunque il lettore
    # Voci e tabella braille: «» è la predefinita della lingua di Grillo (grillo/languages), decisa quando
    # si usa e non qui: quando si importa questo modulo la lingua può non essere ancora decisa.
    add("assistente.voce_kokoro", "testo", "", N_("Kokoro voice"), "voce_assistente",
        N_("The Kokoro voices of your language. Default: the first one."), env=("KOKORO_VOICE",))
    add("assistente.voce_piper", "testo", "", N_("Piper voice"), "voce_assistente",
        N_("Choose among the voices in modelli\\piper. It is also needed when Kokoro does not start, and by "
           "the reader when its Piper voice is «same as the assistant»."), env=("PIPER_VOICE",))

    # --- Tastiera -------------------------------------------------------------------------------
    add("tastiera.tasto_grillo", "testo", "entrambi", N_("Grillo key"), "tastiera",
        N_("The key to hold down for the screen reader commands, like in NVDA."), processo="lettore",
        subito=True, scelte=("entrambi", "ins", "blocmaiusc", "applicazioni", "bloccscorr"),
        nomi_scelte=(N_("Insert and Caps Lock"), N_("Insert"), N_("Caps Lock"), N_("The Applications key"),
                     N_("Scroll Lock")))
    add("tastiera.eco_caratteri", "si_no", True, N_("Speak typed characters"), "tastiera",
        N_("Says each character you type. You can also change it with Grillo+2."), processo="lettore",
        subito=True)
    add("tastiera.eco_parole", "si_no", True, N_("Speak typed words"), "tastiera",
        N_("Says each word you finish. You can also change it with Grillo+3."), processo="lettore", subito=True)

    # --- Pagine web -----------------------------------------------------------------------------
    add("web.rileggi_dopo", "decimale", 5.0, N_("Read the page again after (seconds)"), "web",
        N_("At a key press, if the reading of the page is older than this, it is done again in the background."),
        processo="lettore", subito=True, minimo=1, massimo=60, avanzata=True)

    # --- Braille --------------------------------------------------------------------------------
    add("braille.attivo", "si_no", True, N_("Use a braille display"), "braille",
        N_("When on, Grillo looks for an HID braille display (Orbit Reader, Mantis Q40, Focus 40, Brailliant in "
           "OpenBraille mode and the others of the standard) and connects it by itself, even if you plug it in "
           "later. It tells you when the display connects and when it disconnects."),
        processo="lettore", subito=True)
    add("braille.produttori", "si_no", True, N_("Manufacturer drivers (experimental)"), "braille",
        N_("When on, Grillo also recognizes by itself the displays with the manufacturer protocol, over USB and "
           "over Bluetooth (if they are paired in Windows): Help Tech (Handy Tech), Eurobraille, Baum and Orbit, "
           "HumanWare Brailliant. It only tries the devices it recognizes by make and model. They are ported "
           "from NVDA but not yet tested with a real display: if your display is one of these and something "
           "goes wrong, send the log from Diagnostics."),
        processo="lettore", subito=True)
    add("braille.driver", "testo", "auto", N_("Display type"), "braille",
        N_("Automatic: Grillo looks for it by itself among the HID displays and, with the experimental drivers "
           "on, among the manufacturer ones. Choose the family for a display it does not find by itself, for "
           "example one connected over Bluetooth: then you also need the port below."),
        processo="lettore", subito=True,
        scelte=("auto", "hid", "handytech", "eurobraille", "baum", "brailliant", "brltty"),
        nomi_scelte=(N_("Automatic"), N_("Standard HID"), "Help Tech (Handy Tech)", "Eurobraille",
                     N_("Baum and Orbit"), "HumanWare Brailliant", N_("Through BRLTTY")))
    add("braille.brltty", "si_no", True, N_("Use BRLTTY if it is there"), "braille",
        N_("If BRLTTY runs on the PC (the free program that knows almost every display) and Grillo does not "
           "find the display by itself, it uses it through BRLTTY: this way displays that Grillo cannot use "
           "directly work too. Experimental."), processo="lettore", subito=True)
    add("braille.porta", "testo", "auto", N_("Display port"), "braille",
        N_("For a Help Tech, Eurobraille, Baum or Brailliant display connected over Bluetooth or with a serial "
           "cable: the COM port that Windows gives it (in Windows Settings, Bluetooth & devices, More Bluetooth "
           "settings, COM Ports). auto: Grillo looks for it by itself among the USB ones."),
        processo="lettore", subito=True, formato=r"auto|COM\d{1,3}", normalizza=_porta)
    add("braille.tabella", "testo", "", N_("Braille table"), "braille",
        N_("How text is written in braille. The liblouis tables are the ones of NVDA; the fallback one is used "
           "if liblouis is missing, and it does one character per cell."), processo="lettore", subito=True,
        scelte=("", "it-it-comp6", "it-it-comp8", "en-ueb-g1", "en-us-comp8", "grillo8"),
        nomi_scelte=(N_("Language default"), N_("Italian 6 dot"), N_("Italian 8 dot computer braille"),
                     N_("English UEB grade 1"), N_("English (U.S.) 8 dot computer braille"),
                     N_("Italian 8 dot, fallback")))
    add("braille.tempo_messaggi", "decimale", 4.0, N_("Message timeout (seconds)"), "braille",
        N_("How long a message stays on the display before what was there comes back. A routing key closes it "
           "sooner."), processo="lettore", subito=True, minimo=1, massimo=30)
    add("braille.formattazione", "si_no", False, N_("Formatting on dots 7 and 8"), "braille",
        N_("When on, in documents bold, italic or underlined text has dots 7 and 8, like the selection (like the "
           "attributes of JAWS). It costs one more question to the application at each line."),
        processo="lettore", subito=True)
    add("braille.cursore_lampeggia", "si_no", True, N_("Blink cursor"), "braille",
        N_("The cursor is dots 7 and 8 of its cell. When on it blinks, when off it stays still."),
        processo="lettore", subito=True)

    # --- Motori dell'assistente: un servizio per ruolo... ---------------------------------------
    nomi_servizi = tuple(v["nome"] for v in SERVIZI.values())
    # L'etichetta del servizio di ogni ruolo, una frase intera; il ruolo nelle altre («Modello (cervello)»).
    servizio_del_ruolo = {"cervello": N_("Brain service"), "decisore": N_("Decider service"),
                          "vista": N_("Vision service")}
    nome_ruolo = {"cervello": N_("brain"), "decisore": N_("decider"), "vista": N_("vision")}
    for ruolo, pre in RUOLI.items():
        primo = ruolo == "cervello"
        add(f"motori.{ruolo}.servizio", "testo", "openai" if primo else "", servizio_del_ruolo[ruolo],
            "motori", N_("Who answers.") if primo else N_("Empty: the same as the brain."),
            env=(f"{pre}_PROVIDER",), scelte=(() if primo else ("",)) + tuple(SERVIZI),
            nomi_scelte=(() if primo else (N_("Same as the brain"),)) + nomi_servizi)
        campi = {"role": nome_ruolo[ruolo]}
        add(f"motori.{ruolo}.modello", "testo", "", N_("Model ({role})"), "motori",
            N_("Empty: the model of the service."), env=(f"{pre}_MODEL",), campi=campi)
        add(f"motori.{ruolo}.indirizzo", "testo", "", N_("Address ({role})"), "motori",
            N_("Empty: the known address of the service. Needed for «compatible»."), env=(f"{pre}_BASE_URL",),
            avanzata=True, campi=campi)
        add(f"motori.{ruolo}.chiave", "segreto", "", N_("Key ({role})"), "motori",
            N_("Empty: the key of the service."), env=(f"{pre}_API_KEY",), avanzata=True, campi=campi)
        add(f"motori.{ruolo}.ragionamento", "testo", "", N_("Reasoning ({role})"), "motori",
            N_("Empty: like the service; no for the models that do not accept it."), env=(f"{pre}_REASONING",),
            scelte=("", "si", "no"), nomi_scelte=(N_("Same as the service"), N_("Yes"), N_("No")),
            alias=_SI_NO_VUOTO, avanzata=True, campi=campi)
    # ...e una chiave (più indirizzo e modello, se servono) per servizio, condivisa dai ruoli.
    for nome, info in SERVIZI.items():
        sigla = nome.upper()
        campi = {"service": info["nome"], "url": info.get("url", ""), "model": info.get("modello", "")}
        add(f"servizi.{nome}.chiave", "segreto", "", N_("Key for {service}"), "motori",
            env=(f"{sigla}_API_KEY",), campi=campi)
        add(f"servizi.{nome}.indirizzo", "testo", "", N_("Address of {service}"), "motori",
            N_("Empty: {url}.") if info.get("url") else "", env=(f"{sigla}_BASE_URL",), avanzata=True,
            campi=campi)
        add(f"servizi.{nome}.modello", "testo", "", N_("Model of {service}"), "motori",
            N_("Empty: {model}.") if info.get("modello") else "", env=(f"{sigla}_MODEL",),
            avanzata=True, campi=campi)
        add(f"servizi.{nome}.ragionamento", "testo", "", N_("Reasoning with {service}"), "motori",
            env=(f"{sigla}_REASONING",), scelte=("", "si", "no"),
            nomi_scelte=(N_("Default"), N_("Yes"), N_("No")), alias=_SI_NO_VUOTO, avanzata=True, campi=campi)

    # --- Decisore -------------------------------------------------------------------------------
    # Il decisore sceglie quale controllo cliccare. Di base sul PC (decisione del 20/11/2026): il testo
    # dello schermo non esce, e quando non è sicuro decide il cervello.
    add("decisore.motore", "testo", "locale", N_("Decider engine"), "decisore",
        N_("On the PC: a local model, no network (when it is not sure, the brain chooses). The decider engine: "
           "the service of the decider role. JEV: TypeSafe over the network."), env=("DECIDER",),
        scelte=("locale", "llm", "jev"),
        nomi_scelte=(N_("On the PC"), N_("The decider engine"), N_("JEV by TypeSafe")))
    add("decisore.modello_locale", "testo", "mmarco-mMiniLMv2-L12", N_("Decider model on the PC"), "decisore",
        N_("In modelli\\decisore. Chosen with tools/bench_decisore_locale.py on 20/11/2026."),
        env=("DECIDER_LOCAL_MODEL",), avanzata=True)
    add("decisore.attesa", "decimale", 30.0, N_("Maximum wait (seconds)"), "decisore",
        N_("For the network engines."), env=("DECIDER_TIMEOUT",), minimo=1, massimo=300)
    add("decisore.typesafe_indirizzo", "testo", "https://api.typesafe.ai", N_("TypeSafe address"),
        "decisore", env=("TYPESAFE_URL",), avanzata=True)
    add("decisore.typesafe_chiave", "segreto", "", N_("TypeSafe key"), "decisore", env=("TYPESAFE_API_KEY",))
    add("decisore.jev_modello", "testo", "jev-latest", N_("JEV model"), "decisore", env=("JEV_MODEL",),
        avanzata=True)

    # --- Ascolto --------------------------------------------------------------------------------
    # La trascrizione è sempre sul PC, con Whisper (decisione del 20/11/2026).
    add("ascolto.whisper", "testo", "small", N_("Whisper model"), "ascolto",
        N_("Transcription is always on the PC. base is fast, small is the compromise, medium is more accurate "
           "and slower."), env=("WHISPER_MODEL",))
    add("ascolto.microfono", "testo", "", N_("Microphone"), "ascolto",
        N_("The name or the number of the device. Empty: the Windows default one."), env=("MIC_DEVICE",))

    # --- Funzioni intelligenti ------------------------------------------------------------------
    add("intelligenti.ocr", "testo", "windows", N_("OCR engine"), "intelligenti",
        N_("Windows is fast; RapidOCR reads small text better but is slower."), processo="tutti",
        env=("OCR_ENGINE",), scelte=("windows", "rapidocr"), nomi_scelte=("Windows", "RapidOCR"))

    add("intelligenti.classificatore", "si_no", True, N_("Understand screen reader commands said in your own words"),
        "intelligenti", N_("«Which window am I in?» becomes Grillo+T without going through the model. When in "
                           "doubt the sentence goes to the assistant. When off, only the exact sentences work "
                           "(«read the title»)."))
    add("intelligenti.scelta_locale", "si_no", True, N_("Choose on the PC the control to click"), "intelligenti",
        N_("When the assistant describes a control in words and only one has those words, Grillo chooses it at "
           "once, without asking the model. When in doubt the model decides."), env=("GRILLO_SCELTA_LOCALE",))
    add("intelligenti.contesto_lettore", "si_no", False, N_("Give the assistant what the screen reader knows"),
        "intelligenti", N_("The contesto_lettore tool: window, focus and page headings taken from the screen "
                           "reader. Off by default: on the test suite the model used it in 4 tasks out of 30 "
                           "without saving screen readings, and it costs 115 tokens for each question "
                           "(tools/bench_unico.py, 18/11/2026)."), avanzata=True)
    # 0.85 come instrada.SOGLIA, il valore misurato con tools/bench_instrada.py (45 parafrasi su 55, 0 falsi).
    add("intelligenti.soglia_comandi", "decimale", 0.85, N_("Spoken command threshold"), "intelligenti",
        N_("How much a sentence must resemble a screen reader command to become one: the higher, the more "
           "sentences go to the assistant."), minimo=0.80, massimo=0.99, avanzata=True)

    # --- Sicurezza e riservatezza ---------------------------------------------------------------
    add("sicurezza.attesa_conferma", "intero", 30, N_("Confirmation wait (seconds)"), "sicurezza",
        N_("How long Grillo waits for your yes before cancelling a risky action. Confirmations cannot be "
           "turned off."), minimo=10, massimo=120)
    add("sicurezza.powershell", "si_no", True, N_("Allow PowerShell commands"), "sicurezza",
        N_("When off, the assistant cannot run PowerShell commands, not even with a confirmation."))
    add("sicurezza.memoria_app", "si_no", True, N_("Remember how apps are made"), "sicurezza",
        N_("The assistant notes the screens and the actions that worked in memoria\\ to be faster the next "
           "time."))
    add("sicurezza.cronologia", "si_no", False, N_("Save the conversation history"), "sicurezza",
        N_("When on, questions and answers stay even after Grillo closes, in the settings folder. When off, "
           "the history is there only while Grillo is open."), processo="interfaccia", subito=True)

    # --- Aspetto --------------------------------------------------------------------------------
    add("aspetto.overlay", "si_no", False, N_("Show the glass overlay"), "aspetto",
        N_("The panel at the bottom right with the state of the assistant, the microphone and the "
           "confirmations. It is for those who see the screen; it also opens from the Grillo menu."),
        processo="interfaccia", subito=True)
    add("aspetto.tema", "testo", "sistema", N_("Overlay theme"), "aspetto", processo="interfaccia",
        env=("GRILLO_OVERLAY_TEMA",), scelte=("sistema", "chiaro", "scuro"),
        nomi_scelte=(N_("Same as Windows"), N_("Light"), N_("Dark")))

    # --- Scheda ---------------------------------------------------------------------------------
    add("scheda.porta", "testo", "auto", N_("Board port"), "scheda",
        N_("auto finds it by itself, off turns it off, or a port like COM7."), env=("SERIAL_PORT",),
        formato=r"auto|off|COM\d{1,3}", normalizza=_porta)

    return {i.chiave: i for i in s}


SCHEMA = _schema()
_PER_VARIABILE = {nome: i for i in SCHEMA.values() for nome in i.env}


# --- Gestione credenziali di Windows ------------------------------------------------------------

class Credenziali:
    """Le chiavi come «credenziali generiche» di Windows, una per impostazione, solo per questo
    utente su questo PC (non seguono il profilo in rete)."""

    def __init__(self, prefisso: str = "Grillo:"):
        self.prefisso = prefisso

    def _nome(self, chiave: str) -> str:
        return self.prefisso + chiave

    def leggi(self, chiave: str) -> str:
        import pywintypes
        import win32cred

        try:
            c = win32cred.CredRead(self._nome(chiave), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:  # ERROR_NOT_FOUND
                log.warning("Cannot read %s from the credentials: %s", self._nome(chiave), e.strerror)
            return ""
        blob = c.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)

    def scrivi(self, chiave: str, valore: str) -> None:
        import win32cred

        if not valore:
            self.cancella(chiave)
            return
        etichetta = SCHEMA[chiave].testo_etichetta() if chiave in SCHEMA else chiave
        win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": self._nome(chiave),
                             "UserName": "Grillo", "CredentialBlob": valore, "Comment": f"Grillo: {etichetta}",
                             "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)

    def cancella(self, chiave: str) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredDelete(self._nome(chiave), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:
                raise


# --- Le impostazioni ----------------------------------------------------------------------------

class Impostazioni:
    def __init__(self, file_utente: Path | None, file_criteri: list[Path],
                 ambiente: Mapping[str, str] | None = None, credenziali: Credenziali | None = None):
        """file_criteri: dal più debole al più forte (il pacchetto, poi la macchina)."""
        self.file_utente = file_utente
        self.file_criteri = list(file_criteri)
        self.ambiente = os.environ if ambiente is None else ambiente
        self.credenziali = credenziali or Credenziali()
        self.problemi: dict[str, str] = {}   # chiave (o «_file», «_criteri») -> cosa non va
        self.note: list[str] = []            # cose da scrivere nel diario quando c'è (in inglese, come il diario)
        self._lock = threading.RLock()
        self._utente: dict[str, Any] = {}    # come sono nel file: si controllano a ogni lettura
        self._altro: dict[str, Any] = {}     # il resto del file (l'importazione), da non perdere
        self._predefinite: dict[str, Any] = {}
        self._bloccate: dict[str, Any] = {}
        self._detti: set = set()
        self.ricarica()

    # --- lettura ------------------------------------------------------------------------------

    def valore(self, chiave: str) -> Any:
        return self._risolvi(chiave)[0]

    def origine(self, chiave: str) -> str:
        """Da dove viene il valore: una di ORIGINI."""
        return self._risolvi(chiave)[1]

    def bloccata(self, chiave: str) -> bool:
        return chiave in self._bloccate and SCHEMA[chiave].tipo != "segreto"

    def utente_grezzo(self, chiave: str) -> Any:
        """Il valore com'è scritto nel file dell'utente, anche per una chiave che non è più nello schema."""
        with self._lock:
            return self._utente.get(chiave)

    def chiavi_utente(self) -> list[str]:
        with self._lock:
            return list(self._utente)

    def dimentica(self, chiave: str) -> None:
        """Toglie dal file dell'utente una chiave, anche una che non è più nello schema (migrazioni)."""
        with self._lock:
            if self._utente.pop(chiave, None) is not None:
                self._salva()
        self.problemi.pop(chiave, None)

    def tutte(self) -> dict[str, Any]:
        return {k: self.valore(k) for k in SCHEMA}

    def _risolvi(self, chiave: str) -> tuple[Any, str]:
        imp = SCHEMA[chiave]
        if imp.tipo == "segreto":
            for nome in imp.env:
                if (v := str(self.ambiente.get(nome) or "").strip()):
                    return v, "ambiente"
            v = self.credenziali.leggi(chiave)
            return (v, "credenziali") if v else ("", "manca")
        with self._lock:
            livelli = [("bloccata", self._bloccate.get(chiave))]
            livelli += [("ambiente", self.ambiente.get(nome)) for nome in imp.env]
            livelli += [("utente", self._utente.get(chiave)), ("criteri", self._predefinite.get(chiave))]
        for origine, grezzo in livelli:
            # Una variabile vuota (KEY= nel .env) vale come non messa.
            if grezzo is None or (isinstance(grezzo, str) and not grezzo.strip() and origine == "ambiente"):
                continue
            try:
                v, avviso = imp.converti(grezzo)
            except ValueError as e:
                self._problema(chiave, origine, str(e))
                continue
            if avviso:
                self._problema(chiave, origine, avviso)
            return v, origine
        return imp.predefinito, "predefinita"

    def _problema(self, chiave: str, origine: str, testo: str) -> None:
        dove = {"bloccata": _("in the locked policies"),
                "ambiente": _("in the environment variables (or in the .env)"),
                "utente": _("in the user's file"), "criteri": _("in the default policies")}[origine]
        self.problemi[chiave] = _("{label} ({key}) {where}: {problem}").format(
            label=SCHEMA[chiave].testo_etichetta(), key=chiave, where=dove, problem=testo)
        if (chiave, origine, testo) not in self._detti:
            self._detti.add((chiave, origine, testo))
            log.warning("Setting %s (from %s): %s", chiave, origine, testo)

    # --- scrittura (l'interfaccia, l'importazione) ---------------------------------------------

    def imposta(self, chiave: str, valore: Any) -> Any:
        """Scrive nel file dell'utente (le chiavi nelle credenziali) e restituisce il valore come è
        stato salvato. ValueError se non va bene, Bloccata se lo fissano i criteri."""
        imp = SCHEMA[chiave]
        if imp.tipo == "segreto":
            self.credenziali.scrivi(chiave, str(valore or "").strip())
            return ""
        if self.bloccata(chiave):
            raise Bloccata(_("{label}: set by the IT policies").format(label=imp.testo_etichetta()))
        v, __ = imp.converti(valore)
        with self._lock:
            self._rileggi_utente()
            self._utente[chiave] = v
            self._salva()
        self.problemi.pop(chiave, None)
        return v

    def ripristina(self, chiave: str) -> None:
        """Torna al predefinito (dei criteri o dello schema)."""
        if SCHEMA[chiave].tipo == "segreto":
            self.credenziali.cancella(chiave)
            return
        with self._lock:
            self._rileggi_utente()
            if self._utente.pop(chiave, None) is not None:
                self._salva()
        self.problemi.pop(chiave, None)

    def _rileggi_utente(self) -> None:
        """Prima di salvare: il file com'è adesso. L'altro processo (il lettore o l'interfaccia) può averlo
        cambiato, e quello che ha scritto non va riscritto col valore vecchio."""
        if self.file_utente is None:
            return
        try:
            with open(self.file_utente, "rb"):
                pass
        except FileNotFoundError:
            pass
        except OSError as e:
            # Non si apre adesso (l'altro processo lo sta sostituendo?): meglio quello che si sa che un file vuoto.
            log.warning("Settings file not read again before saving (%s)", e)
            return
        self._utente, self._altro = self._leggi_utente()

    def _salva(self) -> None:
        if self.file_utente is None:
            raise RuntimeError("No user file: the settings cannot be saved")  # mai detto
        dati = {"versione": VERSIONE, **self._altro, "valori": dict(sorted(self._utente.items()))}
        self.file_utente.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file_utente.with_name(self.file_utente.name + ".tmp")
        tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.file_utente)  # chi legge trova il file vecchio o quello nuovo, mai metà

    # --- file ---------------------------------------------------------------------------------

    def ricarica(self) -> None:
        with self._lock:
            self.problemi.clear()
            self._detti.clear()
            self._utente, self._altro = self._leggi_utente()
            self._predefinite, self._bloccate = {}, {}
            for f in self.file_criteri:  # l'ultimo vince
                predefinite, bloccate = self._leggi_criteri(f)
                self._predefinite.update(predefinite)
                self._bloccate.update(bloccate)

    def _leggi_json(self, f: Path, cosa: str) -> dict | None:
        try:
            dati = json.loads(f.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            self.problemi["_" + cosa] = _("{file} cannot be read ({kind}: {error})").format(
                file=f, kind=type(e).__name__, error=e)
            log.warning("%s cannot be read (%s: %s)", f, type(e).__name__, e)
            if isinstance(e, ValueError) and cosa == "file":
                # Rovinato: si mette da parte (non si perde) e si riparte dai predefiniti.
                rotto = f.with_name(f"{f.name}.rotto-{time.strftime('%Y%m%d-%H%M%S')}")
                try:
                    os.replace(f, rotto)
                    self.note.append(f"The settings file was damaged: moved to {rotto}")
                except OSError:
                    pass
            return None
        if not isinstance(dati, dict):
            self.problemi["_" + cosa] = _("{file}: not a JSON object").format(file=f)
            return None
        return dati

    def _leggi_utente(self) -> tuple[dict, dict]:
        if self.file_utente is None:
            return {}, {}
        dati = self._leggi_json(self.file_utente, "file") or {}
        valori = dati.pop("valori", {})
        dati.pop("versione", None)
        if not isinstance(valori, dict):
            self.problemi["_file"] = _("{file}: «valori» is not an object").format(file=self.file_utente)
            valori = {}
        for k in list(valori):
            if k in SCHEMA and SCHEMA[k].tipo == "segreto":
                self.problemi[k] = _("{key}: keys do not go in the file, I ignored it (use the credentials)").format(
                    key=k)
                del valori[k]
            elif k not in SCHEMA:
                log.info("Unknown setting in the user's file, left as it is: %s", k)
        return valori, dati

    def _leggi_criteri(self, f: Path) -> tuple[dict, dict]:
        dati = self._leggi_json(f, "criteri") or {}
        parti = []
        for parte in ("predefinite", "bloccate"):
            valori = dati.get(parte, {})
            if not isinstance(valori, dict):
                self.problemi["_criteri"] = _("{file}: «{part}» is not an object").format(file=f, part=parte)
                valori = {}
            buoni = {}
            for k, v in valori.items():
                if k not in SCHEMA:
                    self.problemi["_criteri"] = _("{file}: unknown setting «{key}»").format(file=f, key=k)
                elif SCHEMA[k].tipo == "segreto":
                    self.problemi["_criteri"] = _("{file}: keys do not go in the policies («{key}»)").format(
                        file=f, key=k)
                else:
                    buoni[k] = v
            parti.append(buoni)
        return parti[0], parti[1]

    # --- importazione del .env ------------------------------------------------------------------

    def da_importare(self, env: Path) -> bool:
        """Il .env non è mai stato importato, o è cambiato dall'ultima volta."""
        fatto = self._altro.get("importato") or {}
        return fatto.get("impronta") != _impronta(env)

    def importa_env(self, env: Path) -> dict[str, list[str]]:
        """I valori del .env nel file dell'utente, le chiavi nelle credenziali (rilette per
        controllo). Le variabili che Grillo non usa più (per esempio RIZZO_URL) si ignorano."""
        from dotenv import dotenv_values

        esito: dict[str, list[str]] = {"importate": [], "chiavi": [], "ignorate": [], "scartate": []}
        for nome, grezzo in dotenv_values(env).items():
            if grezzo is None or not grezzo.strip():
                continue
            imp = _PER_VARIABILE.get(nome)
            if imp is None:
                esito["ignorate"].append(nome)
            elif imp.tipo == "segreto":
                self.credenziali.scrivi(imp.chiave, grezzo.strip())
                if self.credenziali.leggi(imp.chiave) != grezzo.strip():
                    raise RuntimeError(f"The key {nome} cannot be read back from the credentials")
                esito["chiavi"].append(nome)
            else:
                try:
                    v, __ = imp.converti(grezzo)
                except ValueError as e:
                    esito["scartate"].append(f"{nome}: {e}")
                    continue
                with self._lock:
                    self._utente[imp.chiave] = v
                esito["importate"].append(nome)
        with self._lock:
            self._altro["importato"] = {"da": str(env), "impronta": _impronta(env),
                                        "quando": time.strftime("%Y-%m-%d %H:%M:%S"),
                                        "ignorate": esito["ignorate"]}
            self._salva()
        return esito


def _impronta(f: Path) -> str:
    import hashlib  # carica OpenSSL (10 ms): solo quando serve

    try:
        return hashlib.sha256(f.read_bytes()).hexdigest()
    except OSError:
        return ""


def _file(variabile: str, normale: Path) -> Path | None:
    v = os.environ.get(variabile, "").strip()
    if not v:
        return normale
    return None if v.lower() == "nessuno" else Path(v)


def _apri(credenziali: Credenziali | None = None) -> Impostazioni:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
    utente = _file("GRILLO_IMPOSTAZIONI", appdata / "Grillo" / "impostazioni.json")
    macchina = _file("GRILLO_CRITERI", programdata / "Grillo" / "criteri.json")
    criteri = [ROOT / "criteri.json"] + ([macchina] if macchina else [])
    env = ROOT / ".env"
    if SVILUPPO or utente is None or not env.exists():
        if env.exists():
            from dotenv import load_dotenv

            load_dotenv(env)  # come prima: non sostituisce le variabili già impostate
        return Impostazioni(utente, criteri, credenziali=credenziali)
    imp = Impostazioni(utente, criteri, credenziali=credenziali)
    if imp.da_importare(env):
        try:
            esito = imp.importa_env(env)
            imp.note.append(f"Imported {env}: {len(esito['importate'])} settings, "
                            f"{len(esito['chiavi'])} keys in the Windows credentials"
                            + (f"; ignored {', '.join(esito['ignorate'])}" if esito["ignorate"] else "")
                            + (f"; discarded {'; '.join(esito['scartate'])}" if esito["scartate"] else ""))
        except Exception as e:
            # Meglio partire come prima che non partire: per questa volta vale il .env.
            from dotenv import load_dotenv

            load_dotenv(env)
            imp.note.append(f"Import of {env} failed ({type(e).__name__}: {e}): using the .env")
    return imp


IMPOSTAZIONI = _apri()


def leggi(chiave: str) -> Any:
    return IMPOSTAZIONI.valore(chiave)


def racconta() -> None:
    """Nel diario, appena c'è: da dove vengono le impostazioni e cosa non andava."""
    i = IMPOSTAZIONI
    log.info("Settings: %s%s", i.file_utente or "no user file", " (development: the .env counts too)"
             if SVILUPPO else "")
    for nota in i.note:
        log.info("%s", nota)
    for testo in i.problemi.values():
        log.warning("%s", testo)


# --- python -m grillo.impostazioni ----------------------------------------------------------------

def _mostra(i: Impostazioni, chiave: str) -> str:
    imp = SCHEMA[chiave]
    v = i.valore(chiave)
    if imp.tipo == "segreto":
        return _("set") if v else "-"
    if imp.tipo == "si_no":
        return _("yes") if v else _("no")
    return str(v) if v != "" else _("(empty)")


def main(argv: list[str] | None = None) -> None:
    import argparse

    p = argparse.ArgumentParser(prog="python -m grillo.impostazioni",
                                description=_("Grillo settings: values, origins and problems."))
    p.add_argument("--schema", action="store_true", help=_("the table of the schema, in Markdown"))
    p.add_argument("--importa-env", nargs="?", const=str(ROOT / ".env"), metavar="FILE",
                   help=_("imports a .env into the user's file and the keys into the credentials"))
    a = p.parse_args(argv)
    i = IMPOSTAZIONI
    if a.schema:
        print(_("| Category | Key | Label | Type | Default | Old variable |"))
        print("|---|---|---|---|---|---|")
        for imp in SCHEMA.values():
            tipo = imp.tipo + (f" ({', '.join(s or '«»' for s in imp.scelte)})" if imp.scelte else "")
            if imp.minimo is not None:
                tipo += f" {imp.minimo:g}..{imp.massimo:g}"
            print(f"| {nome_categoria(imp.categoria)} | `{imp.chiave}` | {imp.testo_etichetta()} | {tipo} | "
                  f"{imp.predefinito!r} | {', '.join(imp.env) or '-'} |")
        return
    if a.importa_env:
        esito = i.importa_env(Path(a.importa_env))
        print(_("Imported: {names}").format(names=", ".join(esito["importate"]) or "-"))
        print(_("Keys in the credentials: {names}").format(names=", ".join(esito["chiavi"]) or "-"))
        print(_("Ignored: {names}").format(names=", ".join(esito["ignorate"]) or "-"))
        for s in esito["scartate"]:
            print(_("Discarded: {setting}").format(setting=s))
        return
    print(_("User's file: {file}").format(file=i.file_utente or _("(none)")))
    print(_("Policies: {files}").format(files=", ".join(str(f) for f in i.file_criteri)))
    print(_("Development: {answer}").format(answer=_("yes, the .env counts too") if SVILUPPO else _("no")) + "\n")
    categoria = ""
    for chiave, imp in SCHEMA.items():
        if imp.categoria != categoria:
            categoria = imp.categoria
            print(f"[{nome_categoria(categoria)}]")
        origine = i.origine(chiave)
        if origine == "manca":
            origine = "-"  # nessuna chiave qui: spesso va bene (vale quella del servizio)
        if origine != "predefinita" or not imp.avanzata:
            print(f"  {chiave:34} {_mostra(i, chiave):28} {origine}")
    for testo in i.problemi.values():
        print(_("Problem: {problem}").format(problem=testo))


if __name__ == "__main__":
    main()
