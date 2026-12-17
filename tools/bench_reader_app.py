# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live test of the reader on real applications: Notepad, File Explorer, web pages.

    .venv\\Scripts\\python tools\\bench_reader_app.py              all, mute
    .venv\\Scripts\\python tools\\bench_reader_app.py blocconote   just one
    .venv\\Scripts\\python tools\\bench_reader_app.py web-edge web-chrome   navigation in the pages
    .venv\\Scripts\\python tools\\bench_reader_app.py --play      with the real voice
    ... --outcome FILE                                          also writes the outcome per step (JSON)

The test window of bench_reader.py says whether the reader works; this one says whether it works
with what real applications expose. It opens a temporary file and folder, sends them real
keys and closes them again. For a couple of minutes it holds keyboard and foreground: it must not be launched while
you are working. It stops by itself if the window loses the foreground.
"""

import argparse

from cliflags import add_flag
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

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

import win32gui  # noqa: E402

from bench_reader import CTRL, RIGHT, DOWN, INS, SHIFT, in_foreground, key  # noqa: E402
from grillo import events  # noqa: E402
from grillo.dictionary import Pronunciation  # noqa: E402
from grillo.reader import Reader  # noqa: E402
from grillo.reader_start import reader_present  # noqa: E402
from grillo.speech import Speaker  # noqa: E402

user32 = ctypes.windll.user32
HOME, END, W = 0x24, 0x23, 0x57
PAUSE = 0.7
LINES = ("Prima riga", "Seconda riga qui", "Terza")


def grillo(*keys: int) -> None:
    """A command: Grillo key held down, plus the others."""
    key(INS, up=False)
    for vk in keys[:-1]:
        key(vk, up=False)
    key(keys[-1])
    for vk in reversed(keys[:-1]):
        key(vk, down=False)
    key(INS, down=False)


def with_(modifier: int, vk: int) -> None:
    key(modifier, up=False)
    key(vk)
    key(modifier, down=False)


def locate(chunk: str, seconds: float = 15.0) -> int:
    """The visible window whose title contains the fragment."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found: list[int] = []

        def look(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and chunk.lower() in win32gui.GetWindowText(hwnd).lower():
                found.append(hwnd)

        win32gui.EnumWindows(look, None)
        if found:
            return found[0]
        time.sleep(0.1)
    return 0


def _says(spoken: str, expected: str) -> bool:
    """«=text» wants the exact sentence: needed when the expected text sits inside its opposite
    («selezionata» ("selected") in «non selezionata» ("not selected"))."""
    if expected.startswith("="):
        return spoken.strip().lower() == expected[1:].lower()
    return expected.lower() in spoken.lower()


class Check:
    def __init__(self, name: str, reader: Reader, hwnd: int):
        self.name, self.reader, self.hwnd, self.steps = name, reader, hwnd, []

    def in_front(self) -> None:
        if user32.GetForegroundWindow() != self.hwnd:
            in_front = user32.GetForegroundWindow()
            if win32gui.GetClassName(in_front) == "Windows.UI.Core.CoreWindow":
                # A Windows notification that appeared on its own: wait for it to go away. Any
                # other window instead is someone using the PC, and there we stop.
                end = time.monotonic() + 10
                while time.monotonic() < end and user32.GetForegroundWindow() == in_front:
                    time.sleep(0.2)
                if in_foreground(self.hwnd):
                    self.reader.voice.wait_for(4)
                    return
            last = self.steps[-1] if self.steps else {}
            raise RuntimeError(f"the window lost the foreground: test interrupted. In front: "
                               f"«{win32gui.GetWindowText(in_front)}» ({win32gui.GetClassName(in_front)}), after "
                               f"{len(self.steps)} steps; last «{last.get('passo')}», said {last.get('detto')}")

    def step(self, name: str, action, expected: str, within: float = 0.0, until: float = 0.0) -> None:
        """entro: for the model's answers, which arrive after seconds. It waits up to that many
        seconds for the expected sentence to be said, and the time is counted apart from the keys'.
        fino: the expected sentence is at the end of a long reading, which the voice prepares one piece
        at a time: it waits for it to get there, but the time that counts stays that of the first sound."""
        voice = self.reader.voice
        voice.wait_for(4)
        self.in_front()
        n_spoken, n_measures = len(voice.spoken), len(voice.measures)
        t0 = time.perf_counter()
        action()
        time.sleep(PAUSE)
        seconds = None
        while time.perf_counter() - t0 < max(within, until):
            if any(_says(d, a) for d in list(voice.spoken)[n_spoken:] for a in expected.split("|")):
                seconds = time.perf_counter() - t0 if within else None
                break
            time.sleep(0.05)
        spoken = list(voice.spoken)[n_spoken:]
        ms = [m for _, m in list(voice.measures)[n_measures:]]
        f = events.focus_now() or {}
        self.steps.append({"passo": name, "atteso": expected, "detto": spoken, "ms": ms[0] if ms else None,
                           "secondi": seconds, "lento": bool(within),
                           "focus": f"{f.get('nome', '')[:40]!r} tipo {f.get('tipo')} classe {f.get('classe')} "
                                    f"valore {str(f.get('valore') or '')[:30]!r}",
                           "ok": any(_says(d, a) for d in spoken for a in expected.split("|"))})


def notepad(reader: Reader, folder: str) -> Check | str:
    file = os.path.join(folder, "grillo prova.txt")
    with open(file, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES))
    subprocess.Popen(["notepad.exe", file])
    hwnd = locate("grillo prova")
    if not hwnd or not in_foreground(hwnd):
        return "Notepad did not open in the foreground"
    p = Check("Blocco note", reader, hwnd)
    try:
        time.sleep(0.5)
        p.step("Ctrl+Inizio: prima riga", lambda: with_(CTRL, HOME), LINES[0])
        p.step("Giù: riga", lambda: key(DOWN), LINES[1])
        p.step("Destra: carattere", lambda: key(RIGHT), "e")
        p.step("Ctrl+Destra: parola", lambda: with_(CTRL, RIGHT), "riga")
        p.step("Maiusc+Destra: selezione", lambda: with_(SHIFT, RIGHT), "selezionato r")
        p.step("Grillo+L: riga", lambda: grillo(ord("L")), LINES[1])
        p.step("Grillo+T: titolo", lambda: grillo(ord("T")), "grillo prova")
        p.step("Grillo+Tab: focus", lambda: grillo(0x09), "documento")
        p.step("Grillo+A: da qui", lambda: grillo(ord("A")), LINES[2], until=6)
    finally:
        reader.voice.silence()
        # Notepad may have other tabs of the user's: only the test one is closed, and only
        # if it is still the one in front. The file was not modified, so it asks nothing.
        if user32.GetForegroundWindow() == hwnd and "grillo prova" in win32gui.GetWindowText(hwnd).lower():
            with_(CTRL, W)
            time.sleep(0.5)
    return p


def explorer(reader: Reader, folder: str) -> Check | str:
    name = "grillo cartella di prova"
    where = os.path.join(folder, name)
    os.mkdir(where)
    for f in ("alfa.txt", "beta.txt", "gamma.txt"):
        open(os.path.join(where, f), "w").close()
    subprocess.Popen(["explorer.exe", where])
    hwnd = locate(name)
    if not hwnd or not in_foreground(hwnd):
        return "File Explorer did not open in the foreground"
    p = Check("Esplora file", reader, hwnd)
    try:
        time.sleep(1.5)  # the folder finishes loading
        # File Explorer opens the folder with the first file already focused.
        p.step("Giù: secondo file", lambda: key(DOWN), "beta.txt, 2 di 3")
        p.step("Giù: terzo file", lambda: key(DOWN), "gamma.txt, 3 di 3")
        p.step("Inizio: primo file", lambda: key(HOME), "alfa.txt, 1 di 3")
        p.step("Grillo+T: titolo", lambda: grillo(ord("T")), name)
        p.step("Grillo+Tab: focus", lambda: grillo(0x09), "alfa")
        p.step("Grillo+Fine: barra di stato", lambda: grillo(END), "3 elementi")
    finally:
        reader.voice.silence()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE to that window only
        time.sleep(0.5)
    return p


def calculator(reader: Reader, folder: str) -> Check | str:
    """Calculator says the result with a notification for screen readers."""
    if locate("Calcolatrice", 0.3) or locate("Calculator", 0.3):
        return "Calculator is already open: leaving it alone"
    subprocess.Popen(["calc.exe"])
    hwnd = locate("Calcolatrice", 8) or locate("Calculator", 2)
    time.sleep(1.5)
    if not hwnd or not in_foreground(hwnd):
        return "Calculator did not open in the foreground"
    p = Check("Calcolatrice (notifiche dell'app)", reader, hwnd)
    try:
        p.step("2", lambda: key(0x32), "Display is 2|Il display è 2|visualizzato è 2")
        key(0x6B)
        time.sleep(0.4)
        key(0x33)
        time.sleep(0.4)
        p.step("Invio: risultato", lambda: key(0x0D), "Display is 5|Il display è 5|visualizzato è 5")
    finally:
        reader.voice.silence()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
    return p


PAGE = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Grillo aree vive</title></head>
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


def page(reader: Reader, folder: str) -> Check | str:
    """Live areas in a web page: a "polite" zone and an alert, updated by pressing a button."""
    edge = next((e for e in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(e)), "")
    if not edge:
        return "Edge not found"
    file = os.path.join(folder, "aree.html")
    with open(file, "w", encoding="utf-8") as f:
        f.write(PAGE)
    # A window of its own with a temporary profile: it touches neither the user's tabs nor profile.
    child = subprocess.Popen([edge, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(folder, "profilo"), "--no-first-run"])
    hwnd = locate("Grillo aree vive")
    time.sleep(2.0)
    if not hwnd or not in_foreground(hwnd):
        child.kill()
        return "the test page did not open in the foreground"
    p = Check("Pagina web (aree vive)", reader, hwnd)
    try:
        p.step("Grillo+Tab: focus", lambda: grillo(0x09), "Aggiorna, pulsante")
        p.step("Spazio: area viva", lambda: key(0x20), "Messaggio uno arrivato")
        p.step("Spazio: allarme", lambda: key(0x20), "Attenzione errore di prova")
    finally:
        reader.voice.silence()
        win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
        child.kill()
    return p


BROWSER = {
    "edge": (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    "chrome": (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
}

WEB_PAGE = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Grillo pagina di prova</title></head>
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


def big_page(sections: int = 400) -> str:
    """About 2000 elements: used to measure how much it costs to read a real page."""
    chunks = [f"<h2>Sezione {i}</h2><p>Testo della sezione {i}.</p><a href='#s{i}'>Collegamento {i}</a> "
             f"<button type='button'>Pulsante {i}</button> <input type='text' aria-label='Campo {i}'>"
             for i in range(sections)]
    return ("<!doctype html><html lang='it'><head><meta charset='utf-8'><title>Grillo pagina grande</title></head>"
            "<body><main><h1>Pagina grande</h1>" + "".join(chunks) + "</main></body></html>")


def open_page(exe: str, folder: str, name: str, html: str, title: str):
    """A window of its own with a temporary profile: it touches neither the user's tabs nor profile."""
    file = os.path.join(folder, name)
    with open(file, "w", encoding="utf-8") as f:
        f.write(html)
    child = subprocess.Popen([exe, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(folder, "profilo"), "--no-first-run",
                               "--no-default-browser-check"])
    return child, locate(title)


def _page_read(reader: Reader, hwnd: int, seconds: float = 12.0) -> bool:
    """Waits for the reader to have read the page and feel inside it (the quick keys are its own)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        index = reader.web.index
        if index and index.hwnd == hwnd and reader.web.inside and reader.keys.quick_ones:
            return True
        time.sleep(0.05)
    return False


def web(which_one: str):
    """Navigation in the pages (phase C) in a browser: single-letter keys, form, table, and
    how long it takes to read a large page."""
    ALT, UP, ESC, ENTER, SPACE = 0x12, 0x26, 0x1B, 0x0D, 0x20

    def with_2(vk: int) -> None:
        key(CTRL, up=False), key(ALT, up=False)
        key(vk)
        key(ALT, down=False), key(CTRL, down=False)

    def letter(c: str):
        return lambda: key(ord(c))

    def back(c: str):
        return lambda: with_(SHIFT, ord(c))

    def trial(reader: Reader, folder: str) -> Check | str:
        exe = next((e for e in BROWSER[which_one] if os.path.exists(e)), "")
        if not exe:
            return f"{which_one} not found"
        folder = os.path.join(folder, which_one)
        os.mkdir(folder)
        child, hwnd = open_page(exe, folder, "pagina.html", WEB_PAGE, "Grillo pagina di prova")
        p = Check(f"Pagina web in {which_one} (navigazione)", reader, hwnd)
        try:
            time.sleep(1.5)
            if not hwnd or not in_foreground(hwnd):
                return "the test page did not open in the foreground"
            if not _page_read(reader, hwnd):
                f = events.focus_now() or {}
                return (f"the reader did not enter the page (index {bool(reader.web.index)}, inside "
                        f"{reader.web.inside}, focus {f.get('nome', '')[:30]!r} type {f.get('tipo')})")
            p.name += f": {len(reader.web.index.voices)} elementi letti in {reader.web.index.ms:.0f} ms"
            p.step("D: punto di riferimento", letter("D"), "Principale, navigazione, punto di riferimento")
            p.step("K: collegamento", letter("K"), "Home, collegamento")
            p.step("K: collegamento", letter("K"), "Contatti, collegamento")
            p.step("H: titolo", letter("H"), "Listino di prova, titolo di livello 1")
            p.step("Giù: elemento dopo", lambda: key(DOWN), "Primo paragrafo della pagina")
            p.step("2: titolo di livello 2", letter("2"), "Ordine, titolo di livello 2")
            p.step("F: campo", letter("F"), "Nome, campo di testo, vuoto")
            p.step("X: casella", letter("X"), "Urgente, casella di controllo, non selezionata")
            p.step("Spazio: spunta", lambda: key(SPACE), "=selezionata")
            p.step("C: combinata", letter("C"), "Reparto, casella combinata, compresso, Vendite")
            p.step("B: pulsante", letter("B"), "Invia ordine, pulsante")
            p.step("Maiusc+E: campo prima", back("E"), "Nome, campo di testo")
            p.step("Invio: scrittura", lambda: key(ENTER), "modalità scrittura")
            p.step("Lettera nel campo", letter("C"), "=c")
            p.step("Esc: navigazione", lambda: key(ESC), "modalità navigazione")
            p.step("T: tabella", letter("T"), "Prezzi del mese, tabella, 3 righe, 3 colonne")
            p.step("Ctrl+Alt+Giù: prima cella", lambda: with_2(DOWN), "Articolo, riga 1, colonna 1")
            p.step("Ctrl+Alt+Giù: cella sotto", lambda: with_2(DOWN), "Vite, riga 2")
            p.step("Ctrl+Alt+Destra: cella", lambda: with_2(RIGHT), "Prezzo, 2 euro, colonna 2")
            p.step("Ctrl+Alt+Giù: cella sotto", lambda: with_2(DOWN), "3 euro, riga 3")
            p.step("Ctrl+Alt+Giù: bordo", lambda: with_2(DOWN), "Bordo della tabella")
            p.step("3: titolo di livello 3", letter("3"), "Note, titolo di livello 3")
            p.step("G: immagine", letter("G"), "Logo di prova, immagine")
            p.step("Maiusc+H: titolo prima", back("H"), "Note, titolo di livello 3")
            p.step("K: non ce ne sono", letter("K"), "Non ci sono altri collegamenti più avanti")
            p.step("Su: elemento prima", lambda: key(UP), "=40")
            p.step("Grillo+A: da qui", lambda: grillo(ord("A")), "Piede della pagina", until=6)
            p.step("Grillo+Spazio: scrittura", lambda: grillo(SPACE), "modalità scrittura")
            p.step("Grillo+Spazio: navigazione", lambda: grillo(SPACE), "modalità navigazione")
        finally:
            reader.voice.silence()
            if hwnd:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
            time.sleep(0.8)
            child.kill()
        # The large page: how long the reader takes to read it, and the keys once it is read.
        child, hwnd = open_page(exe, folder, "grande.html", big_page(), "Grillo pagina grande")
        p.hwnd = hwnd
        try:
            time.sleep(1.5)
            if not hwnd or not in_foreground(hwnd) or not _page_read(reader, hwnd, 20):
                p.steps.append({"passo": "Pagina grande", "nome_esito": "Pagina grande: lettura", "atteso": "letta",
                                "detto": [], "ms": None, "focus": "", "ok": False})
                return p
            # Since 18/11/2026 the page is read in two steps (web.py): index.ms is when the keys work,
            # ms_total the whole reading, which arrives later in the background. That one is awaited to count.
            end = time.monotonic() + 8
            while not getattr(reader.web.index, "complete", True) and time.monotonic() < end:
                time.sleep(0.05)
            index = reader.web.index
            everything = getattr(index, "ms_total", index.ms)
            p.steps.append({"passo": f"Pagina grande: {len(index.voices)} elementi",
                            "nome_esito": "Pagina grande: lettura",  # the number of elements changes
                            "atteso": "tasti pronti in meno di 1 s",
                            "detto": [f"tasti pronti in {index.ms:.0f} ms, tutta in {everything:.0f} ms"], "ms": None,
                            "focus": "", "ok": index.ms < 1000, "lettura": index.ms})
            p.step("H: titolo", letter("H"), "Pagina grande, titolo di livello 1")
            p.step("K: collegamento", letter("K"), "Collegamento 0, collegamento")
            p.step("B: pulsante", letter("B"), "Pulsante 0, pulsante")
            p.step("E: campo", letter("E"), "Campo 0, campo di testo")
            p.step("2: titolo", letter("2"), "Sezione 1, titolo di livello 2")
        finally:
            reader.voice.silence()
            if hwnd:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
            time.sleep(0.8)
            child.kill()
        return p

    return trial


def write(text: str) -> None:
    for c in text.upper():
        key(0x20 if c == " " else ord(c))
        time.sleep(0.08)


def understand(reader: Reader, folder: str) -> Check | str:
    """The functions with the model (phase D) on the test page. The model's answers change
    every round: it is checked that they say the right thing, not the words. It makes three calls to the
    model."""
    exe = next((e for e in BROWSER["edge"] if os.path.exists(e)), "")
    if not exe:
        return "Edge not found"
    folder = os.path.join(folder, "capire")
    os.mkdir(folder)
    child, hwnd = open_page(exe, folder, "pagina.html", WEB_PAGE, "Grillo pagina di prova")
    p = Check("Funzioni con il modello", reader, hwnd)
    try:
        time.sleep(1.5)
        if not hwnd or not in_foreground(hwnd) or not _page_read(reader, hwnd):
            return "the test page did not open, or the reader did not read it"
        p.step("Grillo+R: subito", lambda: grillo(ord("R")), "Riassumo")
        p.step("Grillo+R: riassunto", lambda: None, "prezz|listino|ordine", within=60)
        p.step("Grillo+G: domanda", lambda: grillo(ord("G")), "Domanda sulla schermata")

        def question():
            write("quanto costa il dado")
            key(0x0D)

        p.step("Domanda: risposta", question, "3 euro|tre euro", within=60)
        p.step("Grillo+D: subito", lambda: grillo(ord("D")), "Guardo la schermata")
        p.step("Grillo+D: descrizione", lambda: None, "tabella|modulo|prezzi|listino", within=90)
    finally:
        reader.voice.silence()
        if hwnd:
            win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        time.sleep(0.8)
        child.kill()
    return p


CANVAS = ("import tkinter as t; r=t.Tk(); r.title('Grillo tela di prova'); "
        "c=t.Canvas(r,width=640,height=300,bg='white'); c.pack(); "
        "c.create_text(40,60,anchor='w',text='Fattura numero 4521',font=('Segoe UI',22)); "
        "c.create_text(40,130,anchor='w',text='Cliente Rossi Mario',font=('Segoe UI',22)); "
        "c.create_text(40,200,anchor='w',text='Totale 300 euro',font=('Segoe UI',22)); r.focus_force(); r.mainloop()")


def ocr(reader: Reader, folder: str) -> Check | str:
    """Grillo's OCR on a window that UI Automation cannot see inside. It does not use the model."""
    child = subprocess.Popen([sys.executable, "-c", CANVAS])
    hwnd = locate("Grillo tela di prova")
    p = Check("OCR", reader, hwnd)
    try:
        time.sleep(1.0)
        if not hwnd or not in_foreground(hwnd):
            p.steps.append({"passo": "Tela", "atteso": "aperta", "detto": [], "ms": None, "focus": "", "ok": False})
            return p
        p.step("Grillo+B: finestra vuota, OCR", lambda: grillo(ord("B")), "Fattura numero 4521", within=20)
        p.step("Grillo+Maiusc+B: OCR", lambda: grillo(SHIFT, ord("B")), "Totale 300 euro", within=20)
    finally:
        reader.voice.silence()
        # The virtual environment's Python is a launcher: closing only it leaves the window alive.
        subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True)
    return p


def notification(reader: Reader, folder: str) -> Check | str:
    """A Windows notification, sent in the name of PowerShell."""
    command = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]"
        " | Out-Null; [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]"
        " | Out-Null; $x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml('<toast><visual><binding "
        "template=\"ToastGeneric\"><text>Grillo prova</text><text>Notifica di prova del lettore</text></binding>"
        "</visual></toast>'); $t = New-Object Windows.UI.Notifications.ToastNotification $x; "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($t)")
    p = Check("Notifica di Windows", reader, user32.GetForegroundWindow())
    p.step("Notifica", lambda: (subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True),
                                 time.sleep(1.5)), "Notifica di prova del lettore")
    return p


CHECKS = {"blocconote": notepad, "esplora": explorer, "calcolatrice": calculator, "pagina": page,
         "notifica": notification, "web-edge": web("edge"), "web-chrome": web("chrome"), "capire": understand, "ocr": ocr}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("which", nargs="*", choices=[*CHECKS, []], help="which tests (default: all)")
    add_flag(parser, "--play", "--suona", action="store_true", help="with the real voice instead of muted", dest='play')
    add_flag(parser, "--details", "--dettagli", action="store_true", help="for each step: everything said and who has the focus", dest='details')
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    args = parser.parse_args()
    steps: list[dict] = []
    try:
        turn(args, steps)
    except BaseException as e:
        code = outcome.write(args.outcome, "app", outcome.unique_names(steps), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # ended halfway: it did not succeed
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "app", outcome.unique_names(steps)))


def by_outcome(name: str, result: Check | str) -> list[dict]:
    """The steps of a test as they go into the outcome. A test that did not succeed is the «avvio» ("start") step."""
    if isinstance(result, str):
        return [{"nome": f"{name}: avvio", "ok": False, "detto": result}]
    if not result.steps:  # a test that checked nothing did not succeed
        return [{"nome": f"{name}: nessun passo", "ok": False, "detto": "la prova è finita senza passi"}]
    return [{"nome": f"{name}: {p.get('nome_esito', p['passo'])}", "ok": bool(p["ok"]),
             "detto": " | ".join(map(str, p["detto"]))} for p in result.steps]


def turn(args: argparse.Namespace, steps: list[dict]) -> None:
    """The chosen tests, one after the other. In steps is collected what goes into the outcome."""
    logging.basicConfig(level=logging.WARNING)
    if args.details:
        logging.getLogger("grillo.web").setLevel(logging.INFO)
    sys.stdout.reconfigure(line_buffering=True)  # the results are seen even if the test hangs afterwards
    voice = Speaker(mute=not args.play)
    voice.pronunciation = Pronunciation([])  # the expected sentences are the written ones: no rewritten English words
    reader = Reader(voice=voice, also_injected=True, with_receivers=False)
    if not reader.ready_flag():
        sys.exit("The reader did not start")
    before = reader_present(True)  # as the real reader does at startup; the finally below puts it back
    folder = tempfile.mkdtemp(prefix="grillo_prova_")
    times, slow, correct_total, total = [], [], 0, 0
    try:
        for name in args.which or list(CHECKS):
            # Never leave the keyboard hooked: if a test hangs, after three minutes it writes
            # where it was stuck and closes everything. The count restarts at every test.
            faulthandler.dump_traceback_later(180, exit=True)
            try:
                result = CHECKS[name](reader, folder)
            except Exception as e:
                result = repr(e)
            steps += by_outcome(name, result)
            if isinstance(result, str):
                print(f"\n== {name}: failed, {result}")
                continue
            print(f"\n== {result.name}")
            for p in result.steps:
                ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
                if p.get("secondi") is not None:
                    ms = f"{p['secondi']:.1f} s"
                    slow.append(p["secondi"])
                print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo']:28s} {ms:>7s}  expected «{p['atteso']}»"
                      + ("" if p["ok"] and "lettura" not in p else f"  said {p['detto']}"))
                if args.details:
                    print(f"        said {p['detto']}\n        focus {p['focus']}")
                total += 1
                correct_total += p["ok"]
                if p["ms"] is not None and not p.get("lento"):
                    times.append(p["ms"])
    finally:
        reader_present(before)
        reader.keys.close()
        time.sleep(0.5)
        shutil.rmtree(folder, ignore_errors=True)
    if slow:
        print(f"\nSlow answers (model and OCR): from {min(slow):.1f} to {max(slow):.1f} s")
    if times:
        print(f"\n{correct_total}/{total} steps right. From key to first sound: median {statistics.median(times):.0f} ms, "
              f"p95 {sorted(times)[max(0, round(len(times) * 0.95) - 1)]:.0f} ms, maximum {max(times):.0f} ms")


if __name__ == "__main__":
    main()
