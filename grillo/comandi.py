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
    (False, False, VK["1"]): ("aiuto", "1", "questo elenco"),
    (False, False, VK["q"]): ("chiudi", "Q", "chiude Grillo"),
    (False, False, VK["destra"], True): ("rotore_destra", "Alt più freccia destra", "gira il rotore in avanti"),
    (False, False, VK["sinistra"], True): ("rotore_sinistra", "Alt più freccia sinistra", "gira il rotore indietro"),
    (False, False, VK["su"], True): ("rotore_su", "Alt più freccia su", "va al precedente, secondo il rotore"),
    (False, False, VK["giu"], True): ("rotore_giu", "Alt più freccia giù", "va al successivo, secondo il rotore"),
    (False, True, VK["t"]): ("modalita_touchpad", "Maiuscolo più T", "rotore sul touchpad: entra ed esce"),
}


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
