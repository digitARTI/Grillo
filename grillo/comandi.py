# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I comandi del lettore di schermo: tasto Grillo + tasto -> cosa fa.

Stanno qui e non in lettore.py perché li mostra anche l'interfaccia (finestra «Comandi da
tastiera»), che non deve caricare il lettore: il lettore imposta COM in modo multithread e Qt,
nello stesso processo, non potrebbe più usare gli appunti.

I tasti si possono cambiare (fase 5 del piano): le scelte dell'utente stanno in tasti.json accanto
alle impostazioni, come {metodo: [control, maiuscolo, tasto]} (con Alt, un quarto elemento true)
oppure {metodo: null} per un comando senza tasto. attivi() mette insieme i tasti di base e quelli scelti.
"""

import json
import logging
import os
from pathlib import Path

from .tasti import VK

log = logging.getLogger("grillo.comandi")
# (control, maiuscolo, codice del tasto), e un quarto elemento true se c'è anche Alt: senza Alt restano
# tre elementi, così i COMANDI di sempre e i tasti.json di oggi non cambiano.
Tasto = tuple[bool, bool, int] | tuple[bool, bool, int, bool]


def chiave(ctrl: bool, maiusc: bool, vk: int, alt: bool = False) -> Tasto:
    return (ctrl, maiusc, vk, True) if alt else (ctrl, maiusc, vk)


# (ctrl, maiusc, tasto) -> (metodo, come si dice il tasto, cosa fa). Dove esiste, è il tasto di NVDA.
COMANDI = {
    (False, False, VK["tab"]): ("leggi_focus", "Tab", "l'elemento che ha il focus"),
    (False, False, VK["t"]): ("leggi_titolo", "T", "il titolo della finestra"),
    (False, False, VK["b"]): ("leggi_finestra", "B", "tutta la finestra"),
    (False, True, VK["b"]): ("leggi_ocr", "Maiuscolo più B", "le scritte della finestra lette dai pixel"),
    (False, True, VK["r"]): ("revisione", "Maiuscolo più R",
                             "revisione dello schermo: scritte e icone dai pixel, da scorrere e cliccare"),
    (False, False, VK["d"]): ("descrivi_schermata", "D", "descrive la schermata, con il modello"),
    (False, True, VK["d"]): ("descrivi_immagine", "Maiuscolo più D",
                             "descrive l'immagine o l'elemento dove sono arrivato, con il modello"),
    (False, False, VK["u"]): ("aggiorna", "U", "controlla se c'è una versione nuova di Grillo e la installa"),
    (False, False, VK["e"]): ("etichetta", "E", "dai un nome all'elemento dove sono arrivato"),
    (False, True, VK["e"]): ("etichetta_vista", "Maiuscolo più E",
                             "chiede alla vista il nome dell'elemento dove sono arrivato"),
    (False, False, VK["r"]): ("riassumi", "R", "riassume la pagina o il documento, con il modello"),
    (False, False, VK["g"]): ("chiedi", "G", "una domanda sulla schermata, con il modello"),
    (False, False, VK["fine"]): ("leggi_stato", "Fine", "la barra di stato"),
    (False, True, VK["s"]): ("leggi_selezione", "Maiuscolo più S", "il testo selezionato"),
    (False, False, VK["l"]): ("leggi_riga", "L, oppure freccia su", "la riga dove sta il cursore"),
    (False, False, VK["su"]): ("leggi_riga", "", ""),
    (False, False, VK["a"]): ("leggi_da_qui", "A, oppure freccia giù", "tutto il testo da qui in poi"),
    (False, False, VK["giu"]): ("leggi_da_qui", "", ""),
    (False, True, VK["destra"]): ("oggetto_successivo", "Maiuscolo più freccia destra", "l'elemento successivo"),
    (False, True, VK["sinistra"]): ("oggetto_precedente", "Maiuscolo più freccia sinistra", "l'elemento precedente"),
    (False, True, VK["su"]): ("oggetto_contenitore", "Maiuscolo più freccia su", "il contenitore"),
    (False, True, VK["giu"]): ("oggetto_contenuto", "Maiuscolo più freccia giù", "il primo elemento contenuto"),
    (False, True, VK["o"]): ("oggetto_corrente", "Maiuscolo più O", "l'elemento dove sono arrivato"),
    (False, False, VK["invio"]): ("oggetto_attiva", "Invio", "attiva l'elemento dove sono arrivato"),
    (True, False, VK["f"]): ("cerca", "Control più F", "cerca un elemento per nome"),
    (False, False, VK["f3"]): ("cerca_successivo", "F3", "il risultato successivo"),
    (False, True, VK["f3"]): ("cerca_precedente", "Maiuscolo più F3", "il risultato precedente"),
    (False, False, VK["spazio"]): ("cambia_modalita", "Spazio", "nelle pagine web, navigazione o scrittura"),
    (False, False, VK["canc"]): ("dove_sono", "Canc", "dove sono"),
    (False, False, VK["f12"]): ("leggi_ora", "F12", "l'ora e la data"),
    (True, False, VK["su"]): ("piu_veloce", "Control più freccia su", "voce più veloce"),
    (True, False, VK["giu"]): ("piu_lento", "Control più freccia giù", "voce più lenta"),
    (True, False, VK["destra"]): ("piu_forte", "Control più freccia destra", "volume più alto"),
    (True, False, VK["sinistra"]): ("piu_piano", "Control più freccia sinistra", "volume più basso"),
    (False, False, VK["2"]): ("cambia_eco_caratteri", "2", "eco dei caratteri"),
    (False, False, VK["3"]): ("cambia_eco_parole", "3", "eco delle parole"),
    (False, False, VK["s"]): ("cambia_voce", "S", "voce accesa o spenta"),
    (False, False, VK["v"]): ("parla_assistente", "V, tenuto premuto", "parla all'assistente finché lo tieni"),
    (False, False, VK["h"]): ("ripeti_risposta", "H", "ridice l'ultima risposta dell'assistente"),
    (False, False, VK["esc"]): ("annulla", "Esc", "ferma il lavoro dell'assistente"),
    (False, False, VK["n"]): ("menu", "N", "il menu di Grillo: impostazioni, cronologia, uscita"),
    (False, False, VK["1"]): ("aiuto", "1", "la finestra dei comandi"),
    (False, False, VK["q"]): ("chiudi", "Q", "chiude Grillo"),
    (False, False, VK["destra"], True): ("rotore_destra", "Alt più freccia destra", "gira il rotore in avanti"),
    (False, False, VK["sinistra"], True): ("rotore_sinistra", "Alt più freccia sinistra", "gira il rotore indietro"),
    (False, False, VK["su"], True): ("rotore_su", "Alt più freccia su", "va al precedente, secondo il rotore"),
    (False, False, VK["giu"], True): ("rotore_giu", "Alt più freccia giù", "va al successivo, secondo il rotore"),
    (False, True, VK["t"]): ("modalita_touchpad", "Maiuscolo più T", "rotore sul touchpad: entra ed esce"),
}

# Gli argomenti della finestra «Comandi da tastiera», in ordine: ogni comando principale sta in uno.
CATEGORIE: list[tuple[str, list[str]]] = [
    ("Lettura", ["leggi_focus", "leggi_titolo", "leggi_finestra", "leggi_riga", "leggi_da_qui", "leggi_selezione",
                 "leggi_stato", "dove_sono", "leggi_ora"]),
    ("Spostarsi tra gli elementi", ["oggetto_successivo", "oggetto_precedente", "oggetto_contenitore",
                                    "oggetto_contenuto", "oggetto_corrente", "oggetto_attiva", "cambia_modalita"]),
    ("Cercare", ["cerca", "cerca_successivo", "cerca_precedente"]),
    ("Rotore", ["rotore_destra", "rotore_sinistra", "rotore_su", "rotore_giu", "modalita_touchpad"]),
    ("Schermo letto dai pixel ed etichette", ["leggi_ocr", "revisione", "etichetta", "etichetta_vista"]),
    ("Voce ed eco", ["cambia_voce", "piu_veloce", "piu_lento", "piu_forte", "piu_piano", "cambia_eco_caratteri",
                     "cambia_eco_parole"]),
    ("Assistente e modello", ["parla_assistente", "chiedi", "ripeti_risposta", "annulla", "descrivi_schermata",
                              "descrivi_immagine", "riassumi"]),
    ("Grillo", ["aiuto", "menu", "aggiorna", "chiudi"]),
]

# Una spiegazione breve per comando: la finestra la mostra sotto l'elenco e il lettore la dice arrivandoci.
SPIEGAZIONI = {
    "leggi_focus": "Ripete il nome, il tipo e lo stato dell'elemento su cui sei, per esempio un pulsante o un campo.",
    "leggi_titolo": "Dice il titolo della finestra in primo piano: utile per sapere in che programma sei.",
    "leggi_finestra": "Legge di fila tutti gli elementi con un nome della finestra in primo piano.",
    "leggi_riga": "In un campo o in un documento, legge la riga dove sta il cursore.",
    "leggi_da_qui": "In un campo o in un documento, legge tutto il testo dal cursore in poi. Un tasto qualsiasi "
                    "lo ferma.",
    "leggi_selezione": "Legge il testo che hai selezionato, per esempio con Maiuscolo e le frecce.",
    "leggi_stato": "Legge la barra di stato in fondo alla finestra, dove i programmi mostrano pagina, riga o "
                   "avvisi.",
    "dove_sono": "Dice il titolo della finestra e l'elemento su cui sei, insieme.",
    "leggi_ora": "Dice l'ora e la data di oggi.",
    "oggetto_successivo": "Esplora la finestra senza spostare il focus: va all'elemento dopo quello dove sei "
                          "arrivato e lo legge.",
    "oggetto_precedente": "Esplora la finestra senza spostare il focus: va all'elemento prima e lo legge.",
    "oggetto_contenitore": "Esce dall'elemento dove sei arrivato e va a quello che lo contiene, per esempio dal "
                           "pulsante al suo riquadro.",
    "oggetto_contenuto": "Entra nell'elemento dove sei arrivato e va al primo che contiene.",
    "oggetto_corrente": "Rilegge l'elemento dove sei arrivato esplorando, che può essere diverso da quello con il "
                        "focus.",
    "oggetto_attiva": "Attiva l'elemento dove sei arrivato esplorando, come se lo cliccassi.",
    "cambia_modalita": "Nelle pagine web passa dalla navigazione, dove le lettere saltano tra titoli e "
                       "collegamenti, alla scrittura nei campi, e viceversa.",
    "cerca": "Cerca nella finestra un elemento per nome: scrivi una parte del nome e premi Invio.",
    "cerca_successivo": "Dopo una ricerca, va al risultato successivo.",
    "cerca_precedente": "Dopo una ricerca, torna al risultato precedente.",
    "leggi_ocr": "Riconosce le scritte disegnate nella finestra e le legge di fila. Serve quando il programma non "
                 "dice niente al lettore.",
    "revisione": "Trasforma la finestra in un elenco di scritte e icone riconosciute dai pixel, da scorrere con le "
                 "frecce e cliccare con Invio. Esc esce. Tutti i suoi tasti sono nell'argomento «Revisione dello "
                 "schermo, senza tasto Grillo».",
    "etichetta": "Dai un nome a un elemento che non ce l'ha, come un'icona: scrivi il nome e premi Invio. Da lì il "
                 "lettore usa quello.",
    "etichetta_vista": "Come Grillo più E, ma il nome lo propone il modello guardando l'elemento: Invio lo salva.",
    "cambia_voce": "Spegne o riaccende la voce del lettore.",
    "piu_veloce": "La voce parla più in fretta. Resta così anche alla prossima volta.",
    "piu_lento": "La voce parla più lentamente. Resta così anche alla prossima volta.",
    "piu_forte": "Alza il volume della voce. Resta così anche alla prossima volta.",
    "piu_piano": "Abbassa il volume della voce. Resta così anche alla prossima volta.",
    "cambia_eco_caratteri": "Accende o spegne la lettura di ogni carattere mentre scrivi. Resta così anche alla prossima volta.",
    "cambia_eco_parole": "Accende o spegne la lettura di ogni parola quando la finisci di scrivere. Resta così anche alla prossima volta.",
    "parla_assistente": "Tieni premuti il tasto Grillo e V, di' quello che vuoi e lascia: l'assistente ascolta e "
                        "risponde, e può anche agire per te.",
    "chiedi": "Scrivi una domanda o una richiesta all'assistente, che guarda la schermata per rispondere.",
    "ripeti_risposta": "Ridice l'ultima risposta dell'assistente.",
    "annulla": "Ferma quello che l'assistente sta facendo.",
    "descrivi_schermata": "Manda la schermata al modello e ti dice cosa c'è.",
    "descrivi_immagine": "Manda al modello solo l'immagine o l'elemento dove sei arrivato e te lo descrive.",
    "riassumi": "Fa riassumere al modello la pagina o il documento che hai davanti.",
    "aiuto": "Apre questa finestra, con tutti i comandi divisi per argomento.",
    "menu": "Apre il menu di Grillo: impostazioni, comandi, dizionario, cronologia, overlay, voce in pausa, "
            "diagnostica, procedura guidata, aggiornamento, ritorno alla versione precedente, uscita.",
    "aggiorna": "Controlla se c'è una versione nuova di Grillo e, se c'è, la installa.",
    "chiudi": "Chiude Grillo. Chiede di premerlo una seconda volta, per non chiuderlo per sbaglio.",
    "rotore_destra": "Gira il rotore al modo dopo, per esempio da Titoli a Collegamenti, e dice il nome del modo. "
                     "I modi dipendono da dove sei: nelle pagine web titoli, collegamenti, campi, pulsanti e punti "
                     "di riferimento; nei campi di testo caratteri, parole e righe; sempre velocità, volume ed eco. "
                     "Si usa Alt sinistro: Alt destro è AltGr.",
    "rotore_sinistra": "Gira il rotore al modo prima e dice il nome del modo.",
    "rotore_su": "Fa all'indietro quello che dice il rotore: il titolo o il collegamento precedente, il carattere "
                 "prima, oppure alza la velocità o il volume o accende e spegne l'eco. Quello che cambi resta "
                 "salvato.",
    "rotore_giu": "Fa in avanti quello che dice il rotore: il titolo o il collegamento successivo, il carattere "
                  "dopo, oppure abbassa la velocità o il volume o accende e spegne l'eco. Quello che cambi resta "
                  "salvato.",
    "modalita_touchpad": "Accende e spegne il rotore sul touchpad, con i gesti di VoiceOver: i gesti sono "
                         "nell'argomento «Rotore sul touchpad, gesti». Finché è acceso il touchpad e il mouse non "
                         "muovono il puntatore: Esc per uscire. Serve Windows 11 e un touchpad di precisione.",
}


def argomento_di(metodo: str) -> str | None:
    return next((nome for nome, metodi in CATEGORIE if metodo in metodi), None)


# --- tasti scelti dall'utente ---------------------------------------------------------------------

# Come si chiamano a voce i tasti che non sono una lettera o una cifra.
_NOMI = {VK["tab"]: "Tab", VK["invio"]: "Invio", VK["esc"]: "Esc", VK["spazio"]: "Spazio", VK["pagsu"]: "Pagina su",
         VK["paggiu"]: "Pagina giù", VK["fine"]: "Fine", VK["inizio"]: "Inizio", VK["sinistra"]: "freccia sinistra",
         VK["su"]: "freccia su", VK["destra"]: "freccia destra", VK["giu"]: "freccia giù", VK["canc"]: "Canc",
         0x08: "Backspace", 0x2D: "Ins", **{0x70 + i: f"F{i + 1}" for i in range(12)},
         0xBA: "è", 0xBB: "più", 0xBC: "virgola", 0xBD: "meno", 0xBE: "punto", 0xBF: "ù", 0xC0: "ò",
         0xDB: "apostrofo", 0xDC: "barra rovesciata", 0xDD: "ì", 0xDE: "à", 0xE2: "minore"}
NON_ASSEGNABILI = {0x10, 0x11, 0x12, 0x14, 0x2D, 0x5D, 0x91, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}  # modificatori e tasto Grillo


def nome_tasto(tasto: Tasto | None) -> str:
    """Come si dice a voce: «Control più Maiuscolo più K»."""
    if tasto is None:
        return "nessun tasto"
    ctrl, maiusc, vk, *resto = tasto
    nome = _NOMI.get(vk) or (chr(vk) if 0x30 <= vk <= 0x5A else f"tasto {vk}")
    return " più ".join([*(["Control"] if ctrl else []), *(["Maiuscolo"] if maiusc else []),
                         *(["Alt"] if resto and resto[0] else []), nome])


def principali() -> dict[str, Tasto]:
    """Il tasto di base di ogni comando (quello che ha un nome: gli altri sono doppioni)."""
    return {metodo: tasto for tasto, (metodo, detto, _) in COMANDI.items() if detto}


def descrizioni() -> dict[str, str]:
    return {metodo: cosa for metodo, _, cosa in COMANDI.values() if cosa}


def file() -> Path | None:
    from . import impostazioni

    utente = impostazioni.IMPOSTAZIONI.file_utente
    return utente.parent / "tasti.json" if utente else None


def personalizzati(f: Path | None = None) -> dict[str, Tasto | None]:
    f = f or file()
    if f is None:
        return {}
    try:
        dati = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("Tasti personalizzati illeggibili (%s): uso quelli di base", e)
        return {}
    metodi = set(principali())
    out: dict[str, Tasto | None] = {}
    for metodo, t in (dati.items() if isinstance(dati, dict) else ()):
        if metodo not in metodi:
            continue
        if t is None:
            out[metodo] = None
        elif (isinstance(t, list) and len(t) in (3, 4) and isinstance(t[2], int) and t[2] not in NON_ASSEGNABILI
              and (len(t) == 3 or isinstance(t[3], bool))):
            out[metodo] = chiave(bool(t[0]), bool(t[1]), int(t[2]), len(t) == 4 and t[3])
    return out


def salva_personalizzati(scelte: dict[str, Tasto | None], f: Path | None = None) -> None:
    f = f or file()
    if f is None:
        raise RuntimeError("Nessun file dell'utente: i tasti non si possono salvare")
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    dati = {m: (list(t) if t is not None else None) for m, t in sorted(scelte.items())}
    tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def attivi(scelte: dict[str, Tasto | None] | None = None) -> dict[Tasto, tuple[str, str, str]]:
    """La mappa che usa il lettore: i tasti di base, con quelli scelti al posto dei principali. Un tasto
    scelto vince su chi lo aveva (l'interfaccia chiede prima di toglierlo); i doppioni restano."""
    scelte = personalizzati() if scelte is None else scelte
    out = dict(COMANDI)
    for metodo, tasto in scelte.items():
        for t, (m, detto, _) in list(out.items()):
            if m == metodo and detto:
                del out[t]  # il tasto principale di prima
    for metodo, tasto in scelte.items():
        if tasto is None:
            continue
        out.pop(tasto, None)
        out[tasto] = (metodo, nome_tasto(tasto), descrizioni().get(metodo, ""))
    return out


# Nelle pagine web, in modalità di navigazione, senza tasto Grillo (web.py). Con Maiuscolo all'indietro.
TASTI_WEB = [
    ("H", "il titolo successivo"), ("1 … 6", "il titolo di quel livello"), ("K", "il collegamento successivo"),
    ("F", "il campo successivo"), ("E", "il campo di testo successivo"), ("B", "il pulsante successivo"),
    ("X", "la casella di controllo successiva"), ("C", "la casella combinata successiva"),
    ("R", "il pulsante di opzione successivo"), ("T", "la tabella successiva"),
    ("D", "il punto di riferimento successivo"), ("G", "l'immagine successiva"), ("L", "l'elenco successivo"),
    ("Freccia su e giù", "un elemento alla volta"), ("Invio, Spazio", "attiva l'elemento"),
    ("Control più Alt più frecce", "nelle tabelle, una cella alla volta"),
    ("Esc", "dalla modalità di scrittura torna alla navigazione"),
]

# I tasti senza tasto Grillo, che non si cambiano: la finestra dei comandi li mostra in rami solo da leggere,
# dopo gli argomenti, e il lettore senza interfaccia li dice dopo i comandi. Ogni ramo è (argomento, dove valgono,
# tasti con cosa fanno, se Maiuscolo con una lettera va all'indietro).
TASTI_REVISIONE = [
    ("Freccia giù, freccia su", "l'elemento dopo e quello prima (anche Tab e Maiuscolo più Tab)"),
    ("Inizio, Fine", "il primo e l'ultimo elemento"), ("Pagina giù, Pagina su", "la riga dopo e quella prima"),
    ("Una lettera", "la prossima scritta che comincia così"), ("Spazio", "porta solo il mouse sopra l'elemento"),
    ("Invio", "clicca l'elemento"), ("Maiuscolo più Invio", "doppio clic"),
    ("Tasto Applicazioni", "clic destro"), ("Esc", "esce dalla revisione"),
]
GESTI_TOUCHPAD = [
    ("Due dita che ruotano", "girano il rotore, un modo ogni 30 gradi circa: in senso orario in avanti"),
    ("Un dito in su o in giù", "come Grillo più Alt più freccia su o giù"),
    ("Un dito a destra o a sinistra", "l'elemento dopo o prima"), ("Doppio tocco", "attiva l'elemento"),
    ("Tocco con due dita", "fa tacere la voce"), ("Esc", "esce dalla modalità touchpad"),
]
TASTI_SEMPRE = [
    ("Control", "fa tacere la voce (anche ogni altro tasto interrompe la frase)"),
    ("Tasto Grillo due volte", "fa il suo mestiere normale, per esempio Bloc Maiusc"),
    ("Control più Alt più G", "avvia Grillo quando è spento, da qualsiasi punto"),
    ("S, oppure N o Esc", "in una conferma dell'assistente: conferma, oppure annulla"),
    ("Frecce nei campi di testo", "il carattere a destra e sinistra, la riga su e giù, la parola con Control"),
]
SENZA_GRILLO = [
    ("Pagine web, senza tasto Grillo", "Nelle pagine web, in modalità di navigazione.", TASTI_WEB, True),
    ("Revisione dello schermo, senza tasto Grillo", "Dopo Grillo più Maiuscolo più R, finché non esci.",
     TASTI_REVISIONE, False),
    ("Rotore sul touchpad, gesti", "Dopo Grillo più Maiuscolo più T, sul touchpad.", GESTI_TOUCHPAD, False),
    ("Sempre, senza tasto Grillo", "Valgono sempre, con Grillo acceso.", TASTI_SEMPRE, False),
]
