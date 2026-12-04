# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo del lettore su applicazioni vere: Blocco note, Esplora file, pagine web.

    .venv\\Scripts\\python tools\\bench_lettore_app.py              tutte, muto
    .venv\\Scripts\\python tools\\bench_lettore_app.py blocconote   una sola
    .venv\\Scripts\\python tools\\bench_lettore_app.py web-edge web-chrome   la navigazione nelle pagine
    .venv\\Scripts\\python tools\\bench_lettore_app.py --suona      con la voce vera
    ... --esito FILE                                          in più scrive l'esito per passo (JSON)

La finestra di prova di bench_lettore.py dice se il lettore funziona; questa dice se funziona
con quello che le applicazioni vere espongono. Apre un file e una cartella temporanei, ci manda
tasti veri e li richiude. Per un paio di minuti tiene tastiera e primo piano: non va lanciata mentre
si lavora. Si interrompe da sola se la finestra perde il primo piano.
"""

import argparse
import ctypes
import faulthandler
import logging
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

import win32gui  # noqa: E402

from bench_lettore import CTRL, DESTRA, GIU, INS, MAIUSC, in_primo_piano, tasto  # noqa: E402
from grillo import eventi  # noqa: E402
from grillo.dizionario import Pronuncia  # noqa: E402
from grillo.lettore import Lettore, lettore_presente  # noqa: E402
from grillo.parlato import Voce  # noqa: E402

user32 = ctypes.windll.user32
INIZIO, FINE, W = 0x24, 0x23, 0x57
PAUSA = 0.7
RIGHE = ("Prima riga", "Seconda riga qui", "Terza")


def grillo(*tasti: int) -> None:
    """Un comando: tasto Grillo tenuto premuto, più gli altri."""
    tasto(INS, su=False)
    for vk in tasti[:-1]:
        tasto(vk, su=False)
    tasto(tasti[-1])
    for vk in reversed(tasti[:-1]):
        tasto(vk, giu=False)
    tasto(INS, giu=False)


def con(modificatore: int, vk: int) -> None:
    tasto(modificatore, su=False)
    tasto(vk)
    tasto(modificatore, giu=False)


def trova(pezzo: str, secondi: float = 15.0) -> int:
    """La finestra visibile il cui titolo contiene il pezzo."""
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        trovate: list[int] = []

        def guarda(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and pezzo.lower() in win32gui.GetWindowText(hwnd).lower():
                trovate.append(hwnd)

        win32gui.EnumWindows(guarda, None)
        if trovate:
            return trovate[0]
        time.sleep(0.1)
    return 0


def _dice(detto: str, atteso: str) -> bool:
    """«=testo» vuole la frase esatta: serve quando il testo atteso sta dentro il suo contrario
    («selezionata» in «non selezionata»)."""
    if atteso.startswith("="):
        return detto.strip().lower() == atteso[1:].lower()
    return atteso.lower() in detto.lower()


class Prova:
    def __init__(self, nome: str, lettore: Lettore, hwnd: int):
        self.nome, self.lettore, self.hwnd, self.passi = nome, lettore, hwnd, []

    def davanti(self) -> None:
        if user32.GetForegroundWindow() != self.hwnd:
            davanti = user32.GetForegroundWindow()
            if win32gui.GetClassName(davanti) == "Windows.UI.Core.CoreWindow":
                # Una notifica di Windows comparsa per conto suo: si aspetta che se ne vada. Qualsiasi
                # altra finestra invece è qualcuno che sta usando il PC, e lì ci si ferma.
                fine = time.monotonic() + 10
                while time.monotonic() < fine and user32.GetForegroundWindow() == davanti:
                    time.sleep(0.2)
                if in_primo_piano(self.hwnd):
                    self.lettore.voce.aspetta(4)
                    return
            ultimo = self.passi[-1] if self.passi else {}
            raise RuntimeError(f"la finestra ha perso il primo piano: prova interrotta. Davanti c'è "
                               f"«{win32gui.GetWindowText(davanti)}» ({win32gui.GetClassName(davanti)}), dopo "
                               f"{len(self.passi)} passi; ultimo «{ultimo.get('passo')}», detto {ultimo.get('detto')}")

    def passo(self, nome: str, azione, atteso: str, entro: float = 0.0, fino: float = 0.0) -> None:
        """entro: per le risposte del modello, che arrivano dopo secondi. Si aspetta fino a tanti
        secondi che venga detta la frase attesa, e il tempo si conta a parte da quelli dei tasti.
        fino: la frase attesa è in fondo a una lettura lunga, che la voce prepara un pezzo alla
        volta: si aspetta che ci arrivi, ma il tempo che conta resta quello del primo suono."""
        voce = self.lettore.voce
        voce.aspetta(4)
        self.davanti()
        n_detto, n_misure = len(voce.detto), len(voce.misure)
        t0 = time.perf_counter()
        azione()
        time.sleep(PAUSA)
        secondi = None
        while time.perf_counter() - t0 < max(entro, fino):
            if any(_dice(d, a) for d in list(voce.detto)[n_detto:] for a in atteso.split("|")):
                secondi = time.perf_counter() - t0 if entro else None
                break
            time.sleep(0.05)
        detto = list(voce.detto)[n_detto:]
        ms = [m for _, m in list(voce.misure)[n_misure:]]
        f = eventi.focus_ora() or {}
        self.passi.append({"passo": nome, "atteso": atteso, "detto": detto, "ms": ms[0] if ms else None,
                           "secondi": secondi, "lento": bool(entro),
                           "focus": f"{f.get('nome', '')[:40]!r} tipo {f.get('tipo')} classe {f.get('classe')} "
                                    f"valore {str(f.get('valore') or '')[:30]!r}",
                           "ok": any(_dice(d, a) for d in detto for a in atteso.split("|"))})


def blocconote(lettore: Lettore, cartella: str) -> Prova | str:
    file = os.path.join(cartella, "grillo prova.txt")
    with open(file, "w", encoding="utf-8") as f:
        f.write("\n".join(RIGHE))
    subprocess.Popen(["notepad.exe", file])
    hwnd = trova("grillo prova")
    if not hwnd or not in_primo_piano(hwnd):
        return "il Blocco note non si è aperto in primo piano"
    p = Prova("Blocco note", lettore, hwnd)
    try:
        time.sleep(0.5)
        p.passo("Ctrl+Inizio: prima riga", lambda: con(CTRL, INIZIO), RIGHE[0])
        p.passo("Giù: riga", lambda: tasto(GIU), RIGHE[1])
        p.passo("Destra: carattere", lambda: tasto(DESTRA), "e")
        p.passo("Ctrl+Destra: parola", lambda: con(CTRL, DESTRA), "riga")
        p.passo("Maiusc+Destra: selezione", lambda: con(MAIUSC, DESTRA), "selezionato r")
        p.passo("Grillo+L: riga", lambda: grillo(ord("L")), RIGHE[1])
        p.passo("Grillo+T: titolo", lambda: grillo(ord("T")), "grillo prova")
        p.passo("Grillo+Tab: focus", lambda: grillo(0x09), "documento")
        p.passo("Grillo+A: da qui", lambda: grillo(ord("A")), RIGHE[2], fino=6)
    finally:
        lettore.voce.taci()
        # Il Blocco note può avere altre schede dell'utente: si chiude solo quella di prova, e solo
        # se è ancora lei quella davanti. Il file non è stato modificato, quindi non chiede niente.
        if user32.GetForegroundWindow() == hwnd and "grillo prova" in win32gui.GetWindowText(hwnd).lower():
            con(CTRL, W)
            time.sleep(0.5)
    return p


def esplora(lettore: Lettore, cartella: str) -> Prova | str:
    nome = "grillo cartella di prova"
    dove = os.path.join(cartella, nome)
    os.mkdir(dove)
    for f in ("alfa.txt", "beta.txt", "gamma.txt"):
        open(os.path.join(dove, f), "w").close()
    subprocess.Popen(["explorer.exe", dove])
    hwnd = trova(nome)
    if not hwnd or not in_primo_piano(hwnd):
        return "Esplora file non si è aperto in primo piano"
    p = Prova("Esplora file", lettore, hwnd)
    try:
        time.sleep(1.5)  # la cartella finisce di caricarsi
        # Esplora file apre la cartella con il primo file già a fuoco.
        p.passo("Giù: secondo file", lambda: tasto(GIU), "beta.txt, 2 di 3")
        p.passo("Giù: terzo file", lambda: tasto(GIU), "gamma.txt, 3 di 3")
        p.passo("Inizio: primo file", lambda: tasto(INIZIO), "alfa.txt, 1 di 3")
        p.passo("Grillo+T: titolo", lambda: grillo(ord("T")), nome)
        p.passo("Grillo+Tab: focus", lambda: grillo(0x09), "alfa")
        p.passo("Grillo+Fine: barra di stato", lambda: grillo(FINE), "3 elementi")
    finally:
        lettore.voce.taci()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE a quella sola finestra
        time.sleep(0.5)
    return p


def calcolatrice(lettore: Lettore, cartella: str) -> Prova | str:
    """La Calcolatrice dice il risultato con una notifica per i lettori di schermo."""
    if trova("Calcolatrice", 0.3) or trova("Calculator", 0.3):
        return "la Calcolatrice è già aperta: non la tocco"
    subprocess.Popen(["calc.exe"])
    hwnd = trova("Calcolatrice", 8) or trova("Calculator", 2)
    time.sleep(1.5)
    if not hwnd or not in_primo_piano(hwnd):
        return "la Calcolatrice non si è aperta in primo piano"
    p = Prova("Calcolatrice (notifiche dell'app)", lettore, hwnd)
    try:
        p.passo("2", lambda: tasto(0x32), "Display is 2|Il display è 2|visualizzato è 2")
        tasto(0x6B)
        time.sleep(0.4)
        tasto(0x33)
        time.sleep(0.4)
        p.passo("Invio: risultato", lambda: tasto(0x0D), "Display is 5|Il display è 5|visualizzato è 5")
    finally:
        lettore.voce.taci()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
    return p


PAGINA = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Grillo aree vive</title></head>
<body><h1>Prova</h1><button id="b">Aggiorna</button>
<div id="stato" aria-live="polite"></div><div id="allarme" role="alert"></div>
<script>
let n = 0;
document.getElementById('b').addEventListener('click', () => {
  n += 1;
  if (n == 1) document.getElementById('stato').textContent = 'Messaggio uno arrivato';
  else document.getElementById('allarme').textContent = 'Attenzione errore di prova';
});
document.getElementById('b').focus();
</script></body></html>"""


def pagina(lettore: Lettore, cartella: str) -> Prova | str:
    """Aree vive in una pagina web: una zona «gentile» e un allarme, aggiornate premendo un pulsante."""
    edge = next((e for e in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(e)), "")
    if not edge:
        return "Edge non trovato"
    file = os.path.join(cartella, "aree.html")
    with open(file, "w", encoding="utf-8") as f:
        f.write(PAGINA)
    # Una finestra a sé con un profilo temporaneo: non tocca le schede né il profilo dell'utente.
    figlio = subprocess.Popen([edge, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(cartella, "profilo"), "--no-first-run"])
    hwnd = trova("Grillo aree vive")
    time.sleep(2.0)
    if not hwnd or not in_primo_piano(hwnd):
        figlio.kill()
        return "la pagina di prova non si è aperta in primo piano"
    p = Prova("Pagina web (aree vive)", lettore, hwnd)
    try:
        p.passo("Grillo+Tab: focus", lambda: grillo(0x09), "Aggiorna, pulsante")
        p.passo("Spazio: area viva", lambda: tasto(0x20), "Messaggio uno arrivato")
        p.passo("Spazio: allarme", lambda: tasto(0x20), "Attenzione errore di prova")
    finally:
        lettore.voce.taci()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
        figlio.kill()
    return p


BROWSER = {
    "edge": (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    "chrome": (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
}

PAGINA_WEB = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Grillo pagina di prova</title></head>
<body>
<nav aria-label="Principale"><a href="#uno">Home</a> <a href="#due">Contatti</a></nav>
<main>
<h1>Listino di prova</h1>
<p>Primo paragrafo della pagina, con un <a href="#tre">collegamento nel testo</a> in mezzo.</p>
<h2 id="uno">Ordine</h2>
<form>
<label for="n">Nome</label> <input id="n" type="text">
<label><input type="checkbox"> Urgente</label>
<label for="r">Reparto</label> <select id="r"><option>Vendite</option><option>Acquisti</option></select>
<button type="button">Invia ordine</button>
</form>
<h2 id="due">Prezzi</h2>
<table><caption>Prezzi del mese</caption>
<tr><th>Articolo</th><th>Prezzo</th><th>Scorta</th></tr>
<tr><td>Vite</td><td>2 euro</td><td>100</td></tr>
<tr><td>Dado</td><td>3 euro</td><td>40</td></tr>
</table>
<h3 id="tre">Note</h3>
<p>Ultimo paragrafo.</p>
<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="Logo di prova">
</main>
<footer>Piede della pagina</footer>
</body></html>"""


def pagina_grande(sezioni: int = 400) -> str:
    """Circa 2000 elementi: serve a misurare quanto costa leggere una pagina vera."""
    pezzi = [f"<h2>Sezione {i}</h2><p>Testo della sezione {i}.</p><a href='#s{i}'>Collegamento {i}</a> "
             f"<button type='button'>Pulsante {i}</button> <input type='text' aria-label='Campo {i}'>"
             for i in range(sezioni)]
    return ("<!doctype html><html lang='it'><head><meta charset='utf-8'><title>Grillo pagina grande</title></head>"
            "<body><main><h1>Pagina grande</h1>" + "".join(pezzi) + "</main></body></html>")


def apri_pagina(exe: str, cartella: str, nome: str, html: str, titolo: str):
    """Una finestra a sé con un profilo temporaneo: non tocca le schede né il profilo dell'utente."""
    file = os.path.join(cartella, nome)
    with open(file, "w", encoding="utf-8") as f:
        f.write(html)
    figlio = subprocess.Popen([exe, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(cartella, "profilo"), "--no-first-run",
                               "--no-default-browser-check"])
    return figlio, trova(titolo)


def _pagina_letta(lettore: Lettore, hwnd: int, secondi: float = 12.0) -> bool:
    """Aspetta che il lettore abbia letto la pagina e si senta dentro (i tasti rapidi sono suoi)."""
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        indice = lettore.web.indice
        if indice and indice.hwnd == hwnd and lettore.web.dentro and lettore.tasti.rapidi:
            return True
        time.sleep(0.05)
    return False


def web(quale: str):
    """La navigazione nelle pagine (fase C) in un browser: tasti a una lettera, modulo, tabella, e
    quanto ci vuole a leggere una pagina grande."""
    ALT, SU, ESC, INVIO, SPAZIO = 0x12, 0x26, 0x1B, 0x0D, 0x20

    def con2(vk: int) -> None:
        tasto(CTRL, su=False), tasto(ALT, su=False)
        tasto(vk)
        tasto(ALT, giu=False), tasto(CTRL, giu=False)

    def lettera(c: str):
        return lambda: tasto(ord(c))

    def indietro(c: str):
        return lambda: con(MAIUSC, ord(c))

    def prova(lettore: Lettore, cartella: str) -> Prova | str:
        exe = next((e for e in BROWSER[quale] if os.path.exists(e)), "")
        if not exe:
            return f"{quale} non trovato"
        cartella = os.path.join(cartella, quale)
        os.mkdir(cartella)
        figlio, hwnd = apri_pagina(exe, cartella, "pagina.html", PAGINA_WEB, "Grillo pagina di prova")
        p = Prova(f"Pagina web in {quale} (navigazione)", lettore, hwnd)
        try:
            time.sleep(1.5)
            if not hwnd or not in_primo_piano(hwnd):
                return "la pagina di prova non si è aperta in primo piano"
            if not _pagina_letta(lettore, hwnd):
                f = eventi.focus_ora() or {}
                return (f"il lettore non è entrato nella pagina (indice {bool(lettore.web.indice)}, dentro "
                        f"{lettore.web.dentro}, focus {f.get('nome', '')[:30]!r} tipo {f.get('tipo')})")
            p.nome += f": {len(lettore.web.indice.voci)} elementi letti in {lettore.web.indice.ms:.0f} ms"
            p.passo("D: punto di riferimento", lettera("D"), "Principale, navigazione, punto di riferimento")
            p.passo("K: collegamento", lettera("K"), "Home, collegamento")
            p.passo("K: collegamento", lettera("K"), "Contatti, collegamento")
            p.passo("H: titolo", lettera("H"), "Listino di prova, titolo di livello 1")
            p.passo("Giù: elemento dopo", lambda: tasto(GIU), "Primo paragrafo della pagina")
            p.passo("2: titolo di livello 2", lettera("2"), "Ordine, titolo di livello 2")
            p.passo("F: campo", lettera("F"), "Nome, campo di testo, vuoto")
            p.passo("X: casella", lettera("X"), "Urgente, casella di controllo, non selezionata")
            p.passo("Spazio: spunta", lambda: tasto(SPAZIO), "=selezionata")
            p.passo("C: combinata", lettera("C"), "Reparto, casella combinata, compresso, Vendite")
            p.passo("B: pulsante", lettera("B"), "Invia ordine, pulsante")
            p.passo("Maiusc+E: campo prima", indietro("E"), "Nome, campo di testo")
            p.passo("Invio: scrittura", lambda: tasto(INVIO), "modalità scrittura")
            p.passo("Lettera nel campo", lettera("C"), "=c")
            p.passo("Esc: navigazione", lambda: tasto(ESC), "modalità navigazione")
            p.passo("T: tabella", lettera("T"), "Prezzi del mese, tabella, 3 righe, 3 colonne")
            p.passo("Ctrl+Alt+Giù: prima cella", lambda: con2(GIU), "Articolo, riga 1, colonna 1")
            p.passo("Ctrl+Alt+Giù: cella sotto", lambda: con2(GIU), "Vite, riga 2")
            p.passo("Ctrl+Alt+Destra: cella", lambda: con2(DESTRA), "Prezzo, 2 euro, colonna 2")
            p.passo("Ctrl+Alt+Giù: cella sotto", lambda: con2(GIU), "3 euro, riga 3")
            p.passo("Ctrl+Alt+Giù: bordo", lambda: con2(GIU), "Bordo della tabella")
            p.passo("3: titolo di livello 3", lettera("3"), "Note, titolo di livello 3")
            p.passo("G: immagine", lettera("G"), "Logo di prova, immagine")
            p.passo("Maiusc+H: titolo prima", indietro("H"), "Note, titolo di livello 3")
            p.passo("K: non ce ne sono", lettera("K"), "Non ci sono altri collegamenti più avanti")
            p.passo("Su: elemento prima", lambda: tasto(SU), "=40")
            p.passo("Grillo+A: da qui", lambda: grillo(ord("A")), "Piede della pagina", fino=6)
            p.passo("Grillo+Spazio: scrittura", lambda: grillo(SPAZIO), "modalità scrittura")
            p.passo("Grillo+Spazio: navigazione", lambda: grillo(SPAZIO), "modalità navigazione")
        finally:
            lettore.voce.taci()
            if hwnd:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
            time.sleep(0.8)
            figlio.kill()
        # La pagina grande: quanto ci mette il lettore a leggerla, e i tasti una volta letta.
        figlio, hwnd = apri_pagina(exe, cartella, "grande.html", pagina_grande(), "Grillo pagina grande")
        p.hwnd = hwnd
        try:
            time.sleep(1.5)
            if not hwnd or not in_primo_piano(hwnd) or not _pagina_letta(lettore, hwnd, 20):
                p.passi.append({"passo": "Pagina grande", "nome_esito": "Pagina grande: lettura", "atteso": "letta",
                                "detto": [], "ms": None, "focus": "", "ok": False})
                return p
            # Dal 18/11/2026 la pagina si legge in due tempi (web.py): indice.ms è quando i tasti funzionano,
            # ms_tutto la lettura intera, che arriva dopo in sottofondo. Si aspetta quella per contare.
            fine = time.monotonic() + 8
            while not getattr(lettore.web.indice, "completo", True) and time.monotonic() < fine:
                time.sleep(0.05)
            indice = lettore.web.indice
            tutto = getattr(indice, "ms_tutto", indice.ms)
            p.passi.append({"passo": f"Pagina grande: {len(indice.voci)} elementi",
                            "nome_esito": "Pagina grande: lettura",  # il numero di elementi cambia
                            "atteso": "tasti pronti in meno di 1 s",
                            "detto": [f"tasti pronti in {indice.ms:.0f} ms, tutta in {tutto:.0f} ms"], "ms": None,
                            "focus": "", "ok": indice.ms < 1000, "lettura": indice.ms})
            p.passo("H: titolo", lettera("H"), "Pagina grande, titolo di livello 1")
            p.passo("K: collegamento", lettera("K"), "Collegamento 0, collegamento")
            p.passo("B: pulsante", lettera("B"), "Pulsante 0, pulsante")
            p.passo("E: campo", lettera("E"), "Campo 0, campo di testo")
            p.passo("2: titolo", lettera("2"), "Sezione 1, titolo di livello 2")
        finally:
            lettore.voce.taci()
            if hwnd:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
            time.sleep(0.8)
            figlio.kill()
        return p

    return prova


def scrivi(testo: str) -> None:
    for c in testo.upper():
        tasto(0x20 if c == " " else ord(c))
        time.sleep(0.08)


def capire(lettore: Lettore, cartella: str) -> Prova | str:
    """Le funzioni con il modello (fase D) sulla pagina di prova. Le risposte del modello cambiano
    a ogni giro: si controlla che dicano la cosa giusta, non le parole. Fa tre chiamate al
    modello."""
    exe = next((e for e in BROWSER["edge"] if os.path.exists(e)), "")
    if not exe:
        return "Edge non trovato"
    cartella = os.path.join(cartella, "capire")
    os.mkdir(cartella)
    figlio, hwnd = apri_pagina(exe, cartella, "pagina.html", PAGINA_WEB, "Grillo pagina di prova")
    p = Prova("Funzioni con il modello", lettore, hwnd)
    try:
        time.sleep(1.5)
        if not hwnd or not in_primo_piano(hwnd) or not _pagina_letta(lettore, hwnd):
            return "la pagina di prova non si è aperta, o il lettore non l'ha letta"
        p.passo("Grillo+R: subito", lambda: grillo(ord("R")), "Riassumo")
        p.passo("Grillo+R: riassunto", lambda: None, "prezz|listino|ordine", entro=60)
        p.passo("Grillo+G: domanda", lambda: grillo(ord("G")), "Domanda sulla schermata")

        def domanda():
            scrivi("quanto costa il dado")
            tasto(0x0D)

        p.passo("Domanda: risposta", domanda, "3 euro|tre euro", entro=60)
        p.passo("Grillo+D: subito", lambda: grillo(ord("D")), "Guardo la schermata")
        p.passo("Grillo+D: descrizione", lambda: None, "tabella|modulo|prezzi|listino", entro=90)
    finally:
        lettore.voce.taci()
        if hwnd:
            win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
        figlio.kill()
    return p


TELA = ("import tkinter as t; r=t.Tk(); r.title('Grillo tela di prova'); "
        "c=t.Canvas(r,width=640,height=300,bg='white'); c.pack(); "
        "c.create_text(40,60,anchor='w',text='Fattura numero 4521',font=('Segoe UI',22)); "
        "c.create_text(40,130,anchor='w',text='Cliente Rossi Mario',font=('Segoe UI',22)); "
        "c.create_text(40,200,anchor='w',text='Totale 300 euro',font=('Segoe UI',22)); r.focus_force(); r.mainloop()")


def ocr(lettore: Lettore, cartella: str) -> Prova | str:
    """L'OCR di Grillo su una finestra che UI Automation non vede dentro. Non usa il modello."""
    figlio = subprocess.Popen([sys.executable, "-c", TELA])
    hwnd = trova("Grillo tela di prova")
    p = Prova("OCR", lettore, hwnd)
    try:
        time.sleep(1.0)
        if not hwnd or not in_primo_piano(hwnd):
            p.passi.append({"passo": "Tela", "atteso": "aperta", "detto": [], "ms": None, "focus": "", "ok": False})
            return p
        p.passo("Grillo+B: finestra vuota, OCR", lambda: grillo(ord("B")), "Fattura numero 4521", entro=20)
        p.passo("Grillo+Maiusc+B: OCR", lambda: grillo(MAIUSC, ord("B")), "Totale 300 euro", entro=20)
    finally:
        lettore.voce.taci()
        # Il Python dell'ambiente virtuale è un lanciatore: chiudere solo lui lascia viva la finestra.
        subprocess.run(["taskkill", "/PID", str(figlio.pid), "/T", "/F"], capture_output=True)
    return p


def notifica(lettore: Lettore, cartella: str) -> Prova | str:
    """Una notifica di Windows, mandata a nome di PowerShell."""
    comando = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]"
        " | Out-Null; [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]"
        " | Out-Null; $x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml('<toast><visual><binding "
        "template=\"ToastGeneric\"><text>Grillo prova</text><text>Notifica di prova del lettore</text></binding>"
        "</visual></toast>'); $t = New-Object Windows.UI.Notifications.ToastNotification $x; "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($t)")
    p = Prova("Notifica di Windows", lettore, user32.GetForegroundWindow())
    p.passo("Notifica", lambda: (subprocess.run(["powershell", "-NoProfile", "-Command", comando], capture_output=True),
                                 time.sleep(1.5)), "Notifica di prova del lettore")
    return p


PROVE = {"blocconote": blocconote, "esplora": esplora, "calcolatrice": calcolatrice, "pagina": pagina,
         "notifica": notifica, "web-edge": web("edge"), "web-chrome": web("chrome"), "capire": capire, "ocr": ocr}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("quali", nargs="*", choices=[*PROVE, []], help="quali prove (predefinito: tutte)")
    parser.add_argument("--suona", action="store_true", help="con la voce vera invece che muto")
    parser.add_argument("--dettagli", action="store_true", help="per ogni passo: tutto il detto e chi ha il focus")
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    args = parser.parse_args()
    passi: list[dict] = []
    try:
        giro(args, passi)
    except BaseException as e:
        codice = esito.scrivi(args.esito, "app", esito.nomi_unici(passi), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            sys.exit(codice)
        raise
    sys.exit(esito.scrivi(args.esito, "app", esito.nomi_unici(passi)))


def per_esito(nome: str, risultato: Prova | str) -> list[dict]:
    """I passi di una prova come vanno nell'esito. Una prova non riuscita è il passo «avvio»."""
    if isinstance(risultato, str):
        return [{"nome": f"{nome}: avvio", "ok": False, "detto": risultato}]
    if not risultato.passi:  # una prova che non ha controllato niente non è riuscita
        return [{"nome": f"{nome}: nessun passo", "ok": False, "detto": "la prova è finita senza passi"}]
    return [{"nome": f"{nome}: {p.get('nome_esito', p['passo'])}", "ok": bool(p["ok"]),
             "detto": " | ".join(map(str, p["detto"]))} for p in risultato.passi]


def giro(args: argparse.Namespace, passi: list[dict]) -> None:
    """Le prove scelte, una dopo l'altra. In passi si raccoglie quello che va nell'esito."""
    logging.basicConfig(level=logging.WARNING)
    if args.dettagli:
        logging.getLogger("grillo.web").setLevel(logging.INFO)
    sys.stdout.reconfigure(line_buffering=True)  # i risultati si vedono anche se la prova si pianta dopo
    voce = Voce(muta=not args.suona)
    voce.pronuncia = Pronuncia([])  # le frasi attese sono quelle scritte: niente parole inglesi riscritte
    lettore = Lettore(voce=voce, anche_finti=True, con_ricevitori=False)
    if not lettore.pronto():
        sys.exit("Il lettore non è partito")
    prima = lettore_presente(True)  # come fa il lettore vero all'avvio; il finally qui sotto lo rimette
    cartella = tempfile.mkdtemp(prefix="grillo_prova_")
    tempi, lenti, giusti, totale = [], [], 0, 0
    try:
        for nome in args.quali or list(PROVE):
            # Mai lasciare la tastiera agganciata: se una prova si pianta, dopo tre minuti si scrive
            # dove era ferma e si chiude tutto. Il conto riparte a ogni prova.
            faulthandler.dump_traceback_later(180, exit=True)
            try:
                risultato = PROVE[nome](lettore, cartella)
            except Exception as e:
                risultato = repr(e)
            passi += per_esito(nome, risultato)
            if isinstance(risultato, str):
                print(f"\n== {nome}: non riuscita, {risultato}")
                continue
            print(f"\n== {risultato.nome}")
            for p in risultato.passi:
                ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
                if p.get("secondi") is not None:
                    ms = f"{p['secondi']:.1f} s"
                    lenti.append(p["secondi"])
                print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo']:28s} {ms:>7s}  atteso «{p['atteso']}»"
                      + ("" if p["ok"] and "lettura" not in p else f"  detto {p['detto']}"))
                if args.dettagli:
                    print(f"        detto {p['detto']}\n        focus {p['focus']}")
                totale += 1
                giusti += p["ok"]
                if p["ms"] is not None and not p.get("lento"):
                    tempi.append(p["ms"])
    finally:
        lettore_presente(prima)
        lettore.tasti.chiudi()
        time.sleep(0.5)
        shutil.rmtree(cartella, ignore_errors=True)
    if lenti:
        print(f"\nRisposte lente (modello e OCR): da {min(lenti):.1f} a {max(lenti):.1f} s")
    if tempi:
        print(f"\n{giusti}/{totale} passi giusti. Dal tasto al primo suono: mediana {statistics.median(tempi):.0f} ms, "
              f"p95 {sorted(tempi)[max(0, round(len(tempi) * 0.95) - 1)]:.0f} ms, massimo {max(tempi):.0f} ms")


if __name__ == "__main__":
    main()
