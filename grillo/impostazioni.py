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

from .languages import all_profiles

log = logging.getLogger("grillo.impostazioni")

ROOT = Path(__file__).resolve().parent.parent
SVILUPPO = (ROOT / ".git").exists()
VERSIONE = 1

# I servizi dei motori. Tutti parlano l'API «chat completions» di OpenAI (vedi provider.py).
# url: indirizzo dell'API; modello: quello predefinito, se ce n'è uno solo sensato;
# locale: gira sul PC e non vuole una chiave.
SERVIZI: dict[str, dict] = {
    "openai": {"url": "https://api.openai.com/v1", "nome": "OpenAI"},
    "openrouter": {"url": "https://openrouter.ai/api/v1", "nome": "OpenRouter"},
    "deepseek": {"url": "https://api.deepseek.com", "nome": "DeepSeek"},
    "groq": {"url": "https://api.groq.com/openai/v1", "nome": "Groq"},
    "mistral": {"url": "https://api.mistral.ai/v1", "nome": "Mistral"},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/", "nome": "Gemini"},
    "ollama": {"url": "http://127.0.0.1:11434/v1", "locale": True, "nome": "Ollama, sul PC"},
    "lmstudio": {"url": "http://127.0.0.1:1234/v1", "locale": True, "nome": "LM Studio, sul PC"},
    "compatibile": {"nome": "Altro servizio compatibile con OpenAI"},  # serve l'indirizzo
}
RUOLI = {"cervello": "LLM", "decisore": "DECIDER", "vista": "VISION"}  # ruolo -> prefisso delle variabili

CATEGORIE = {
    "generale": "Generale",
    "voce_lettore": "Voce del lettore",
    "voce_assistente": "Voce dell'assistente",
    "audio": "Audio",
    "tastiera": "Tastiera",
    "presentazione": "Presentazione degli elementi",
    "web": "Pagine web",
    "braille": "Braille",
    "motori": "Motori dell'assistente",
    "decisore": "Decisore",
    "ascolto": "Ascolto",
    "intelligenti": "Funzioni intelligenti",
    "sicurezza": "Sicurezza e riservatezza",
    "aggiornamenti": "Aggiornamenti",
    "aspetto": "Aspetto",
    "scheda": "Scheda",
    "avanzate": "Avanzate",
}
ORIGINI = ("bloccata", "ambiente", "utente", "criteri", "predefinita", "credenziali", "manca")

# Il sì e il no scritti nel file: 1 e 0, e le parole di tutte le lingue (grillo/languages), perché un file
# scritto in una lingua deve valere anche dopo che si è cambiata la lingua di Grillo.
_SI = {"1"}.union(*(p.yes_words for p in all_profiles()))
_NO = {"0"}.union(*(p.no_words for p in all_profiles()))
_SI_NO_VUOTO = {**{s: "si" for s in _SI}, **{s: "no" for s in _NO}}


class Bloccata(Exception):
    """L'impostazione è fissata dai criteri dell'IT: l'utente non la può cambiare."""


@dataclass(frozen=True, eq=False)
class Impostazione:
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

    def converti(self, grezzo: Any) -> tuple[Any, str]:
        """(valore nel tipo giusto, avviso). ValueError se il valore non si può usare; un numero
        fuori dai limiti si porta al limite, con l'avviso."""
        if self.tipo in ("testo", "segreto"):
            v = "" if grezzo is None else str(grezzo).strip()
            if self.scelte or self.alias:
                v = v.lower()
                v = self.alias.get(v, v)
                if self.scelte and v not in self.scelte:
                    possibili = ", ".join(s or "(vuoto)" for s in self.scelte)
                    raise ValueError(f"«{grezzo}» non è tra le scelte possibili ({possibili})")
            if self.normalizza and v:
                v = self.normalizza(v)
            if self.formato and v and not re.fullmatch(self.formato, v):
                raise ValueError(f"«{grezzo}» non ha la forma giusta")
            return v, ""
        if self.tipo == "si_no":
            if isinstance(grezzo, bool):
                return grezzo, ""
            s = str(grezzo).strip().lower()
            if s in _SI:
                return True, ""
            if s in _NO:
                return False, ""
            raise ValueError(f"«{grezzo}» non è né sì né no")
        if self.tipo in ("intero", "decimale"):
            if isinstance(grezzo, bool):
                raise ValueError(f"«{grezzo}» non è un numero")
            try:
                n = float(str(grezzo).strip().replace(",", "."))
            except ValueError:
                raise ValueError(f"«{grezzo}» non è un numero") from None
            if n != n or n in (float("inf"), float("-inf")):
                raise ValueError(f"«{grezzo}» non è un numero")
            if self.tipo == "intero":
                if n != int(n):
                    raise ValueError(f"«{grezzo}» non è un numero intero")
                n = int(n)
            avviso = ""
            if self.minimo is not None and n < self.minimo:
                n, avviso = type(n)(self.minimo), f"{grezzo} è sotto il minimo: uso {self.minimo:g}"
            if self.massimo is not None and n > self.massimo:
                n, avviso = type(n)(self.massimo), f"{grezzo} è sopra il massimo: uso {self.massimo:g}"
            return n, avviso
        raise ValueError(f"tipo sconosciuto: {self.tipo}")


def _porta(v: str) -> str:
    return v.lower() if v.lower() in ("auto", "off") else v.upper()


def _schema() -> dict[str, Impostazione]:
    s: list[Impostazione] = []

    def add(*args, **kw) -> None:
        s.append(Impostazione(*args, **kw))

    # --- Generale -------------------------------------------------------------------------------
    add("aggiornamenti.modo", "testo", "chiedi", "Aggiornamenti di Grillo", "aggiornamenti",
        "Grillo controlla ogni giorno se su GitHub c'è una versione nuova (una richiesta anonima, senza dati su di te). "
        "Chiedi: lo dice e aspetta che premi tasto Grillo più U. Avvisa: lo dice e basta. Spento: non controlla.",
        processo="supervisore", scelte=("chiedi", "avvisa", "spento"), nomi_scelte=("Chiedi", "Solo avviso", "Spento"))
    add("general.language", "testo", "auto", "Lingua di Grillo", "generale",
        "La lingua in cui Grillo parla e scrive. Automatica: italiano se Windows è in italiano, altrimenti "
        "inglese. Vale dal prossimo avvio di Grillo.", processo="supervisore",
        scelte=("auto", "en", "it"), nomi_scelte=("Automatica (lingua di Windows)", "English", "Italiano"))
    add("generale.avvisa_altri_lettori", "si_no", True, "Avvisa se è aperto un altro lettore di schermo",
        "generale", "All'avvio Grillo dice se sono aperti anche NVDA, JAWS o l'Assistente vocale: le due voci "
        "si sovrapporrebbero.", processo="lettore")
    add("lettore.ricevi_nvda", "si_no", True, "Ricevi i messaggi destinati a NVDA", "generale",
        "Alcune applicazioni non descrivono a Windows quello che succede: lo dicono direttamente a NVDA. "
        "Acceso, Grillo riceve quei messaggi e li legge. Se NVDA è aperto Grillo si fa da parte.",
        processo="lettore")
    add("lettore.ricevi_jaws", "si_no", True, "Ricevi i messaggi destinati a JAWS", "generale",
        "Come sopra, per le applicazioni che parlano a JAWS. Se JAWS è installato o aperto Grillo si fa "
        "da parte.", processo="lettore")
    add("generale.avvia_lettore", "si_no", True, "Avvia il lettore di schermo", "generale",
        "Spento, Grillo è solo l'assistente: non legge lo schermo mentre ti sposti con la tastiera.",
        processo="supervisore")
    add("generale.avvia_assistente", "si_no", True, "Avvia l'assistente", "generale",
        "Spento, Grillo è solo il lettore: niente modello, niente microfono, niente rete.",
        processo="supervisore")
    add("generale.avvio_con_windows", "si_no", True, "Avvia Grillo all'accesso a Windows", "generale",
        processo="interfaccia", subito=True)
    add("generale.suoni", "si_no", True, "Suoni di Grillo", "generale",
        "Un suono breve quando l'assistente ascolta, pensa o non riesce, al posto delle parole.",
        processo="lettore", subito=True)
    add("generale.guida_fatta", "si_no", False, "Procedura del primo avvio già fatta", "generale",
        processo="interfaccia", avanzata=True)

    # --- Voce del lettore -----------------------------------------------------------------------
    add("lettore.motore", "testo", "piper", "Motore della voce", "voce_lettore",
        "Piper: voce neurale sul PC, la più naturale. Windows OneCore: le voci moderne di Windows, le più "
        "pronte. Windows SAPI5: le voci «Desktop» di Microsoft. SAPI5 personalizzate: quelle installate da "
        "altri programmi, come Eloquence o Vocalizer. Se il motore scelto non ha voci, o Piper non c'è, si usa "
        "Windows OneCore.", processo="lettore", env=("LETTORE_MOTORE",),
        scelte=("piper", "onecore", "sapi5", "sapi5_altre"),
        nomi_scelte=("Piper", "Windows OneCore", "Windows SAPI5", "SAPI5 personalizzate"),
        alias={"windows": "onecore", "sapi": "sapi5", "sapi5_custom": "sapi5_altre", "personalizzate": "sapi5_altre"})
    add("lettore.voce_piper", "testo", "", "Voce Piper", "voce_lettore",
        "Si sceglie tra le voci che ci sono in modelli\\piper: Paola, Serena e Ugo stanno nel pacchetto.",
        processo="lettore", env=("LETTORE_PIPER",))
    add("lettore.voce_onecore", "testo", "", "Voce Windows OneCore", "voce_lettore",
        "Si sceglie tra le voci moderne installate in Windows. Predefinita: la prima voce italiana.",
        processo="lettore", env=("LETTORE_VOCE",))
    add("lettore.voce_sapi5", "testo", "", "Voce Windows SAPI5", "voce_lettore",
        "Si sceglie tra le voci SAPI5 di Microsoft installate. Predefinita: la prima voce italiana.",
        processo="lettore")
    add("lettore.voce_sapi5_altre", "testo", "", "Voce SAPI5 personalizzata", "voce_lettore",
        "Si sceglie tra le voci SAPI5 a 64 bit installate da altri programmi. Predefinita: la prima voce "
        "italiana.", processo="lettore")
    add("lettore.parole_inglesi", "si_no", True, "Parole inglesi comuni dette bene", "voce_lettore",
        "Grillo conosce le parole inglesi più usate nei programmi, come download e browser, e le fa dire bene "
        "alla voce italiana. Vale anche per la voce dell'assistente. Le parole del tuo dizionario di pronuncia "
        "vincono sempre.", processo="tutti", subito=True)
    add("lettore.velocita", "intero", 3, "Velocità", "voce_lettore", "Da -10 a 10.", processo="lettore",
        subito=True, env=("LETTORE_VELOCITA",), minimo=-10, massimo=10)
    add("lettore.volume", "intero", 100, "Volume", "voce_lettore", "Da 10 a 100.", processo="lettore",
        subito=True, env=("LETTORE_VOLUME",), minimo=10, massimo=100)  # col silenzio non si torna indietro a voce
    add("lettore.fili_piper", "intero", 0, "Thread di Piper", "voce_lettore",
        "Vale con il motore Piper. Quanti core usa per sintetizzare; 0: tutti. A PC tranquillo tutti è più veloce (misurato il "
        "18/11/2026: 70 ms contro 95 con 2 per «Invia, pulsante»); con poche, il resto del processore resta "
        "all'app che si sta leggendo.", processo="lettore", minimo=0, massimo=16, avanzata=True)

    # --- Voce dell'assistente -------------------------------------------------------------------
    # Voce e trascrizione solo sul PC (decisione del 20/11/2026): niente audio verso servizi in rete.
    add("assistente.motore_voce", "testo", "kokoro", "Motore della voce", "voce_assistente",
        "Tutte sul PC: Kokoro è la più naturale, Piper parte prima, «la voce del lettore» risponde con il "
        "motore e la voce scelti per il lettore (anche Windows OneCore o SAPI5), e parte subito.",
        env=("TTS_BACKEND",), scelte=("kokoro", "piper", "lettore"),
        nomi_scelte=("Kokoro", "Piper", "La voce del lettore"),
        alias={"windows": "lettore"})  # la voce di Windows dell'assistente la diceva comunque il lettore
    # Voci e tabella braille: «» è la predefinita della lingua di Grillo (grillo/languages), decisa quando
    # si usa e non qui: quando si importa questo modulo la lingua può non essere ancora decisa.
    add("assistente.voce_kokoro", "testo", "", "Voce Kokoro", "voce_assistente",
        "Le voci italiane di Kokoro: Sara o Nicola.", env=("KOKORO_VOICE",))
    add("assistente.voce_piper", "testo", "", "Voce Piper", "voce_assistente",
        "Si sceglie tra le voci che ci sono in modelli\\piper. Serve anche quando Kokoro non parte, e al "
        "lettore quando la sua voce Piper è «come l'assistente».", env=("PIPER_VOICE",))

    # --- Tastiera -------------------------------------------------------------------------------
    add("tastiera.tasto_grillo", "testo", "entrambi", "Tasto Grillo", "tastiera",
        "Il tasto da tenere premuto per i comandi del lettore, come in NVDA.", processo="lettore", subito=True,
        scelte=("entrambi", "ins", "blocmaiusc", "applicazioni", "bloccscorr"),
        nomi_scelte=("Ins e Bloc Maiusc", "Ins", "Bloc Maiusc", "Il tasto Applicazioni", "Bloc Scorr"))
    add("tastiera.eco_caratteri", "si_no", True, "Eco dei caratteri", "tastiera",
        "Dice ogni carattere scritto. Si cambia anche con Grillo+2.", processo="lettore", subito=True)
    add("tastiera.eco_parole", "si_no", True, "Eco delle parole", "tastiera",
        "Dice ogni parola finita. Si cambia anche con Grillo+3.", processo="lettore", subito=True)

    # --- Pagine web -----------------------------------------------------------------------------
    add("web.rileggi_dopo", "decimale", 5.0, "Rileggi la pagina dopo (secondi)", "web",
        "A un tasto, se la lettura della pagina è più vecchia di così, si rifà in sottofondo.",
        processo="lettore", subito=True, minimo=1, massimo=60, avanzata=True)

    # --- Braille --------------------------------------------------------------------------------
    add("braille.attivo", "si_no", True, "Usa una barra braille", "braille",
        "Acceso, Grillo cerca una barra braille HID (Orbit Reader, Mantis Q40, Focus 40, Brailliant in modalità "
        "OpenBraille e le altre dello standard) e la collega da sola, anche se la attacchi dopo. Dice quando la "
        "barra si collega e quando si stacca.", processo="lettore", subito=True)
    add("braille.produttori", "si_no", True, "Driver dei produttori (sperimentali)", "braille",
        "Acceso, Grillo riconosce da solo anche le barre con il protocollo del produttore, via USB e via Bluetooth "
        "(se sono abbinate in Windows): Help Tech (Handy Tech), Eurobraille, Baum e Orbit, HumanWare Brailliant. "
        "Prova solo i dispositivi che riconosce per marca e modello. Sono portati da NVDA ma non ancora provati con "
        "una barra vera: se la tua barra è una di queste e qualcosa non va, manda il diario dalla Diagnostica.",
        processo="lettore", subito=True)
    add("braille.driver", "testo", "auto", "Tipo di barra", "braille",
        "Automatico: Grillo la cerca da solo tra le barre HID e, con i driver sperimentali accesi, tra quelle dei "
        "produttori. Scegli la famiglia per una barra che non trova da sola, per esempio collegata via Bluetooth: "
        "allora serve anche la porta qui sotto.", processo="lettore", subito=True,
        scelte=("auto", "hid", "handytech", "eurobraille", "baum", "brailliant", "brltty"),
        nomi_scelte=("Automatico", "Standard HID", "Help Tech (Handy Tech)", "Eurobraille", "Baum e Orbit",
                     "HumanWare Brailliant", "Attraverso BRLTTY"))
    add("braille.brltty", "si_no", True, "Usa BRLTTY se c'è", "braille",
        "Se sul PC gira BRLTTY (il programma libero che conosce quasi tutte le barre) e Grillo non trova la barra da "
        "solo, la usa attraverso BRLTTY: così funzionano anche barre che Grillo non sa usare direttamente. "
        "Sperimentale.", processo="lettore", subito=True)
    add("braille.porta", "testo", "auto", "Porta della barra", "braille",
        "Per una barra Help Tech, Eurobraille, Baum o Brailliant collegata via Bluetooth o con un cavo seriale: la "
        "porta COM che Windows le dà (in Impostazioni di Windows, Bluetooth e dispositivi, Altre impostazioni "
        "Bluetooth, Porte COM). auto: Grillo la cerca da solo tra quelle USB.", processo="lettore", subito=True,
        formato=r"auto|COM\d{1,3}", normalizza=_porta)
    add("braille.tabella", "testo", "", "Tabella braille", "braille",
        "Come si scrive il testo in braille. Le tabelle di liblouis sono quelle di NVDA; quella di riserva serve "
        "se liblouis manca e fa un carattere per cella.", processo="lettore", subito=True,
        scelte=("", "it-it-comp6", "it-it-comp8", "en-ueb-g1", "en-us-comp8", "grillo8"),
        nomi_scelte=("Predefinita della lingua", "Italiano 6 punti", "Italiano 8 punti, braille informatico",
                     "Inglese UEB, grado 1", "Inglese americano 8 punti, braille informatico",
                     "Italiano 8 punti, di riserva"))
    add("braille.tempo_messaggi", "decimale", 4.0, "Durata dei messaggi (secondi)", "braille",
        "Quanto resta sulla barra un avviso, prima che torni quello che c'era. Un tasto di instradamento lo "
        "chiude prima.", processo="lettore", subito=True, minimo=1, massimo=30)
    add("braille.formattazione", "si_no", False, "Formattazione sui punti 7 e 8", "braille",
        "Acceso, nei documenti il testo in grassetto, corsivo o sottolineato ha i punti 7 e 8, come la selezione "
        "(come gli attributi di JAWS). Costa una domanda in più all'applicazione a ogni riga.",
        processo="lettore", subito=True)
    add("braille.cursore_lampeggia", "si_no", True, "Il cursore lampeggia", "braille",
        "Il cursore sono i punti 7 e 8 della sua cella. Acceso lampeggia, spento resta fisso.",
        processo="lettore", subito=True)

    # --- Motori dell'assistente: un servizio per ruolo... ---------------------------------------
    nomi_servizi = tuple(v["nome"] for v in SERVIZI.values())
    del_ruolo = {"cervello": "del cervello", "decisore": "del decisore", "vista": "della vista"}
    for ruolo, pre in RUOLI.items():
        primo = ruolo == "cervello"
        add(f"motori.{ruolo}.servizio", "testo", "openai" if primo else "", f"Servizio {del_ruolo[ruolo]}",
            "motori", "Chi risponde." if primo else "Vuoto: lo stesso del cervello.", env=(f"{pre}_PROVIDER",),
            scelte=(() if primo else ("",)) + tuple(SERVIZI),
            nomi_scelte=(() if primo else ("Come il cervello",)) + nomi_servizi)
        add(f"motori.{ruolo}.modello", "testo", "", f"Modello ({ruolo})", "motori",
            "Vuoto: quello del servizio.", env=(f"{pre}_MODEL",))
        add(f"motori.{ruolo}.indirizzo", "testo", "", f"Indirizzo ({ruolo})", "motori",
            "Vuoto: quello noto del servizio. Serve per «compatibile».", env=(f"{pre}_BASE_URL",),
            avanzata=True)
        add(f"motori.{ruolo}.chiave", "segreto", "", f"Chiave ({ruolo})", "motori",
            "Vuota: quella del servizio.", env=(f"{pre}_API_KEY",), avanzata=True)
        add(f"motori.{ruolo}.ragionamento", "testo", "", f"Ragionamento ({ruolo})", "motori",
            "Vuoto: come il servizio; no per i modelli che non lo accettano.", env=(f"{pre}_REASONING",),
            scelte=("", "si", "no"), nomi_scelte=("Come il servizio", "Sì", "No"), alias=_SI_NO_VUOTO,
            avanzata=True)
    # ...e una chiave (più indirizzo e modello, se servono) per servizio, condivisa dai ruoli.
    for nome, info in SERVIZI.items():
        sigla = nome.upper()
        add(f"servizi.{nome}.chiave", "segreto", "", f"Chiave di {info['nome']}", "motori",
            env=(f"{sigla}_API_KEY",))
        add(f"servizi.{nome}.indirizzo", "testo", "", f"Indirizzo di {info['nome']}", "motori",
            f"Vuoto: {info['url']}." if info.get("url") else "", env=(f"{sigla}_BASE_URL",), avanzata=True)
        add(f"servizi.{nome}.modello", "testo", "", f"Modello di {info['nome']}", "motori",
            f"Vuoto: {info['modello']}." if info.get("modello") else "", env=(f"{sigla}_MODEL",),
            avanzata=True)
        add(f"servizi.{nome}.ragionamento", "testo", "", f"Ragionamento con {info['nome']}", "motori",
            env=(f"{sigla}_REASONING",), scelte=("", "si", "no"), nomi_scelte=("Predefinito", "Sì", "No"),
            alias=_SI_NO_VUOTO, avanzata=True)

    # --- Decisore -------------------------------------------------------------------------------
    # Il decisore sceglie quale controllo cliccare. Di base sul PC (decisione del 20/11/2026): il testo
    # dello schermo non esce, e quando non è sicuro decide il cervello.
    add("decisore.motore", "testo", "locale", "Motore del decisore", "decisore",
        "Sul PC: un modello locale, niente rete (se non è sicuro sceglie il cervello). Il motore del decisore: "
        "il servizio del ruolo decisore. JEV: TypeSafe in rete.", env=("DECIDER",),
        scelte=("locale", "llm", "jev"), nomi_scelte=("Sul PC", "Il motore del decisore", "JEV di TypeSafe"))
    add("decisore.modello_locale", "testo", "mmarco-mMiniLMv2-L12", "Modello del decisore sul PC", "decisore",
        "In modelli\\decisore. Scelto con tools/bench_decisore_locale.py il 20/11/2026.",
        env=("DECIDER_LOCAL_MODEL",), avanzata=True)
    add("decisore.attesa", "decimale", 30.0, "Attesa massima (secondi)", "decisore",
        "Per i motori in rete.", env=("DECIDER_TIMEOUT",), minimo=1, massimo=300)
    add("decisore.typesafe_indirizzo", "testo", "https://api.typesafe.ai", "Indirizzo di TypeSafe",
        "decisore", env=("TYPESAFE_URL",), avanzata=True)
    add("decisore.typesafe_chiave", "segreto", "", "Chiave di TypeSafe", "decisore", env=("TYPESAFE_API_KEY",))
    add("decisore.jev_modello", "testo", "jev-latest", "Modello JEV", "decisore", env=("JEV_MODEL",),
        avanzata=True)

    # --- Ascolto --------------------------------------------------------------------------------
    # La trascrizione è sempre sul PC, con Whisper (decisione del 20/11/2026).
    add("ascolto.whisper", "testo", "small", "Modello Whisper", "ascolto",
        "La trascrizione è sempre sul PC. base è veloce, small è il compromesso, medium è più preciso e più "
        "lento.", env=("WHISPER_MODEL",))
    add("ascolto.microfono", "testo", "", "Microfono", "ascolto",
        "Il nome o il numero del dispositivo. Vuoto: quello predefinito di Windows.", env=("MIC_DEVICE",))

    # --- Funzioni intelligenti ------------------------------------------------------------------
    add("intelligenti.ocr", "testo", "windows", "Motore dell'OCR", "intelligenti",
        "Windows è veloce; RapidOCR legge meglio le scritte piccole ma è più lento.", processo="tutti",
        env=("OCR_ENGINE",), scelte=("windows", "rapidocr"), nomi_scelte=("Windows", "RapidOCR"))

    add("intelligenti.classificatore", "si_no", True, "Capisci i comandi del lettore detti con parole tue",
        "intelligenti", "«Mi dici in che finestra sono?» diventa Grillo+T senza passare dal modello. Nel dubbio la "
        "frase va all'assistente. Spento, valgono solo le frasi esatte («leggi il titolo»).")
    add("intelligenti.scelta_locale", "si_no", True, "Scegli sul PC il controllo da cliccare", "intelligenti",
        "Quando l'assistente descrive un controllo a parole e uno solo ha quelle parole, Grillo lo sceglie subito, "
        "senza chiedere al modello. Nel dubbio decide il modello.", env=("GRILLO_SCELTA_LOCALE",))
    add("intelligenti.contesto_lettore", "si_no", False, "Dai all'assistente quello che sa il lettore",
        "intelligenti", "Lo strumento contesto_lettore: finestra, focus e titoli della pagina presi dal lettore. Spento "
        "di base: sulla suite di prova il modello lo usava in 4 compiti su 30 senza risparmiare letture dello schermo, "
        "e costa 115 token a ogni domanda (tools/bench_unico.py, 18/11/2026).", avanzata=True)
    # 0.85 come instrada.SOGLIA, il valore misurato con tools/bench_instrada.py (45 parafrasi su 55, 0 falsi).
    add("intelligenti.soglia_comandi", "decimale", 0.85, "Soglia dei comandi detti", "intelligenti",
        "Quanto una frase deve somigliare a un comando del lettore per diventarlo: più alta, più frasi vanno "
        "all'assistente.", minimo=0.80, massimo=0.99, avanzata=True)

    # --- Sicurezza e riservatezza ---------------------------------------------------------------
    add("sicurezza.attesa_conferma", "intero", 30, "Attesa della conferma (secondi)", "sicurezza",
        "Quanto Grillo aspetta il sì prima di annullare un'azione rischiosa. Le conferme non si spengono.",
        minimo=10, massimo=120)
    add("sicurezza.powershell", "si_no", True, "Permetti i comandi PowerShell", "sicurezza",
        "Spento, l'assistente non può eseguire comandi PowerShell, neanche con la conferma.")
    add("sicurezza.memoria_app", "si_no", True, "Ricorda come sono fatte le app", "sicurezza",
        "L'assistente si annota le schermate e le azioni riuscite in memoria\\ per fare prima la volta dopo.")
    add("sicurezza.cronologia", "si_no", False, "Salva la cronologia delle conversazioni", "sicurezza",
        "Acceso, le domande e le risposte restano anche dopo la chiusura di Grillo, nella cartella delle "
        "impostazioni. Spento, la cronologia c'è solo finché Grillo è aperto.", processo="interfaccia", subito=True)

    # --- Aspetto --------------------------------------------------------------------------------
    add("aspetto.overlay", "si_no", False, "Mostra l'overlay di vetro", "aspetto",
        "La scheda in basso a destra con lo stato dell'assistente, il microfono e le conferme. Serve a chi vede "
        "lo schermo; si apre anche dal menu di Grillo.", processo="interfaccia", subito=True)
    add("aspetto.tema", "testo", "sistema", "Tema dell'overlay", "aspetto", processo="interfaccia",
        env=("GRILLO_OVERLAY_TEMA",), scelte=("sistema", "chiaro", "scuro"),
        nomi_scelte=("Come Windows", "Chiaro", "Scuro"))

    # --- Scheda ---------------------------------------------------------------------------------
    add("scheda.porta", "testo", "auto", "Porta della scheda", "scheda",
        "auto la cerca da sola, off la spegne, oppure una porta come COM7.", env=("SERIAL_PORT",),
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
                log.warning("Non riesco a leggere %s dalle credenziali: %s", self._nome(chiave), e.strerror)
            return ""
        blob = c.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)

    def scrivi(self, chiave: str, valore: str) -> None:
        import win32cred

        if not valore:
            self.cancella(chiave)
            return
        etichetta = SCHEMA[chiave].etichetta if chiave in SCHEMA else chiave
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
        self.note: list[str] = []            # cose da scrivere nel diario quando c'è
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
        dove = {"bloccata": "nei criteri bloccati", "ambiente": "nelle variabili d'ambiente (o nel .env)",
                "utente": "nel file dell'utente", "criteri": "nei criteri predefiniti"}[origine]
        self.problemi[chiave] = f"{SCHEMA[chiave].etichetta} ({chiave}) {dove}: {testo}"
        if (chiave, origine, testo) not in self._detti:
            self._detti.add((chiave, origine, testo))
            log.warning("Impostazione %s %s: %s", chiave, dove, testo)

    # --- scrittura (l'interfaccia, l'importazione) ---------------------------------------------

    def imposta(self, chiave: str, valore: Any) -> Any:
        """Scrive nel file dell'utente (le chiavi nelle credenziali) e restituisce il valore come è
        stato salvato. ValueError se non va bene, Bloccata se lo fissano i criteri."""
        imp = SCHEMA[chiave]
        if imp.tipo == "segreto":
            self.credenziali.scrivi(chiave, str(valore or "").strip())
            return ""
        if self.bloccata(chiave):
            raise Bloccata(f"{imp.etichetta}: la fissano i criteri dell'IT")
        v, _ = imp.converti(valore)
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
            log.warning("File delle impostazioni non riletto prima di salvare (%s)", e)
            return
        self._utente, self._altro = self._leggi_utente()

    def _salva(self) -> None:
        if self.file_utente is None:
            raise RuntimeError("Nessun file dell'utente: le impostazioni non si possono salvare")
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
            self.problemi["_" + cosa] = f"{f} non si legge ({type(e).__name__}: {e})"
            log.warning("%s", self.problemi["_" + cosa])
            if isinstance(e, ValueError) and cosa == "file":
                # Rovinato: si mette da parte (non si perde) e si riparte dai predefiniti.
                rotto = f.with_name(f"{f.name}.rotto-{time.strftime('%Y%m%d-%H%M%S')}")
                try:
                    os.replace(f, rotto)
                    self.note.append(f"Il file delle impostazioni era rovinato: l'ho spostato in {rotto}")
                except OSError:
                    pass
            return None
        if not isinstance(dati, dict):
            self.problemi["_" + cosa] = f"{f}: non è un oggetto JSON"
            return None
        return dati

    def _leggi_utente(self) -> tuple[dict, dict]:
        if self.file_utente is None:
            return {}, {}
        dati = self._leggi_json(self.file_utente, "file") or {}
        valori = dati.pop("valori", {})
        dati.pop("versione", None)
        if not isinstance(valori, dict):
            self.problemi["_file"] = f"{self.file_utente}: «valori» non è un oggetto"
            valori = {}
        for k in list(valori):
            if k in SCHEMA and SCHEMA[k].tipo == "segreto":
                self.problemi[k] = f"{k}: le chiavi non vanno nel file, l'ho ignorata (usa le credenziali)"
                del valori[k]
            elif k not in SCHEMA:
                log.info("Impostazione sconosciuta nel file dell'utente, la lascio com'è: %s", k)
        return valori, dati

    def _leggi_criteri(self, f: Path) -> tuple[dict, dict]:
        dati = self._leggi_json(f, "criteri") or {}
        parti = []
        for parte in ("predefinite", "bloccate"):
            valori = dati.get(parte, {})
            if not isinstance(valori, dict):
                self.problemi["_criteri"] = f"{f}: «{parte}» non è un oggetto"
                valori = {}
            buoni = {}
            for k, v in valori.items():
                if k not in SCHEMA:
                    self.problemi["_criteri"] = f"{f}: impostazione sconosciuta «{k}»"
                elif SCHEMA[k].tipo == "segreto":
                    self.problemi["_criteri"] = f"{f}: le chiavi non vanno nei criteri («{k}»)"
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
                    raise RuntimeError(f"La chiave {nome} non si rilegge dalle credenziali")
                esito["chiavi"].append(nome)
            else:
                try:
                    v, _ = imp.converti(grezzo)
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
            imp.note.append(f"Importato {env}: {len(esito['importate'])} impostazioni, "
                            f"{len(esito['chiavi'])} chiavi nelle credenziali di Windows"
                            + (f"; ignorate {', '.join(esito['ignorate'])}" if esito["ignorate"] else "")
                            + (f"; scartate {'; '.join(esito['scartate'])}" if esito["scartate"] else ""))
        except Exception as e:
            # Meglio partire come prima che non partire: per questa volta vale il .env.
            from dotenv import load_dotenv

            load_dotenv(env)
            imp.note.append(f"Importazione di {env} non riuscita ({type(e).__name__}: {e}): uso il .env")
    return imp


IMPOSTAZIONI = _apri()


def leggi(chiave: str) -> Any:
    return IMPOSTAZIONI.valore(chiave)


def racconta() -> None:
    """Nel diario, appena c'è: da dove vengono le impostazioni e cosa non andava."""
    i = IMPOSTAZIONI
    log.info("Impostazioni: %s%s", i.file_utente or "nessun file dell'utente", " (sviluppo: vale anche il .env)"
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
        return "impostata" if v else "-"
    if imp.tipo == "si_no":
        return "sì" if v else "no"
    return str(v) if v != "" else "(vuoto)"


def main(argv: list[str] | None = None) -> None:
    import argparse

    p = argparse.ArgumentParser(prog="python -m grillo.impostazioni",
                                description="Le impostazioni di Grillo: valori, origini e problemi.")
    p.add_argument("--schema", action="store_true", help="la tabella dello schema, in Markdown")
    p.add_argument("--importa-env", nargs="?", const=str(ROOT / ".env"), metavar="FILE",
                   help="importa un .env nel file dell'utente e le chiavi nelle credenziali")
    a = p.parse_args(argv)
    i = IMPOSTAZIONI
    if a.schema:
        print("| Categoria | Chiave | Etichetta | Tipo | Predefinito | Variabile di prima |")
        print("|---|---|---|---|---|---|")
        for imp in SCHEMA.values():
            tipo = imp.tipo + (f" ({', '.join(s or '«»' for s in imp.scelte)})" if imp.scelte else "")
            if imp.minimo is not None:
                tipo += f" {imp.minimo:g}..{imp.massimo:g}"
            print(f"| {CATEGORIE[imp.categoria]} | `{imp.chiave}` | {imp.etichetta} | {tipo} | "
                  f"{imp.predefinito!r} | {', '.join(imp.env) or '-'} |")
        return
    if a.importa_env:
        esito = i.importa_env(Path(a.importa_env))
        print(f"Importate: {', '.join(esito['importate']) or '-'}")
        print(f"Chiavi nelle credenziali: {', '.join(esito['chiavi']) or '-'}")
        print(f"Ignorate: {', '.join(esito['ignorate']) or '-'}")
        for s in esito["scartate"]:
            print(f"Scartata: {s}")
        return
    print(f"File dell'utente: {i.file_utente or '(nessuno)'}")
    print(f"Criteri: {', '.join(str(f) for f in i.file_criteri)}")
    print(f"Sviluppo: {'sì, vale anche il .env' if SVILUPPO else 'no'}\n")
    categoria = ""
    for chiave, imp in SCHEMA.items():
        if imp.categoria != categoria:
            categoria = imp.categoria
            print(f"[{CATEGORIE[categoria]}]")
        origine = i.origine(chiave)
        if origine == "manca":
            origine = "-"  # nessuna chiave qui: spesso va bene (vale quella del servizio)
        if origine != "predefinita" or not imp.avanzata:
            print(f"  {chiave:34} {_mostra(i, chiave):28} {origine}")
    for testo in i.problemi.values():
        print(f"Problema: {testo}")


if __name__ == "__main__":
    main()
