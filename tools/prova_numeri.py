# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Controllo geometrico dei numeri che guarda_schermo disegna sull'immagine per la vista.

Per ogni finestra costruisce l'immagine come la riceverebbe la vista (screen.vision_image, senza
mandarla al modello) e controlla ogni numero:
- non copre e non tocca una scritta, né del suo controllo né di un altro: niente pixel della
  scritta sotto il numero o a 1 px, e il numero non sta sulla riga di mezzo della scritta
  (infilato tra due parole);
- non si sovrappone a un altro numero e resta dentro l'immagine;
- per informazione: quanti sono accanto a un testo sulla stessa riga, staccati dal riquadro,
  dentro il riquadro o sulla riga di un altro controllo (si possono attribuire a quello), nel
  formato piccolo, con la linea, e quante linee attraversano una scritta.

Le scritte le trova l'OCR sull'immagine pulita, quindi in modo indipendente da come screen.py
sceglie i posti: quello di Windows, parola per parola, più RapidOCR dove Windows non vede niente
(le cifre isolate). Ogni rettangolo si stringe poi alla riga di testo che contiene.

    .venv\\Scripts\\python tools\\prova_numeri.py            PC finto e finestre vere
    .venv\\Scripts\\python tools\\prova_numeri.py --finto    solo il PC finto: le prove v- e ogni
                                                          programma finto delle prove di livello 3
    .venv\\Scripts\\python tools\\prova_numeri.py --vere     solo finestre vere di questo PC: Blocco note,
                                                          Esplora file, Calcolatrice, Edge (su una pagina
                                                          di prova con modulo e tabella), Impostazioni
    .venv\\Scripts\\python tools\\prova_numeri.py --rifai CARTELLA
                                                          rimette i numeri sulle catture salvate in
                                                          CARTELLA, senza riaprire niente

Le finestre vere si aprono apposta e alla fine si richiudono. Se un programma ha già una finestra
dell'utente (Blocco note aprirebbe una scheda lì, Impostazioni la riuserebbe) si salta: le finestre
dell'utente non si fotografano, possono contenere qualsiasi cosa. Le immagini (con i numeri, e con
le scritte trovate in blu e i numeri sbagliati in giallo) e le catture per --rifai vanno in
banco/schermate/numeri/<data> (fuori da git). Esce con 1 se un numero copre o tocca una scritta,
se due numeri si sovrappongono o se uno esce dall'immagine.
"""

import argparse
import itertools
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from grillo import ocr, screen  # noqa: E402

CARTELLA = ROOT / "banco" / "schermate" / "numeri"


# --- le scritte e il controllo -------------------------------------------------------------------

def scritte(img: Image.Image, riquadri: list) -> tuple[list[tuple[str, tuple[int, int, int, int]]], np.ndarray]:
    """Le scritte dell'immagine pulita secondo l'OCR, con il rettangolo stretto ai loro pixel, e
    la mappa dei pixel di scritta (solo quelli dentro le scritte trovate). Una scritta ha almeno
    una lettera o una cifra: l'OCR legge come «□» anche una casella di spunta vuota."""
    per_motore = {}
    for motore in ("windows", "rapidocr"):
        try:
            per_motore[motore] = [s for s in ocr.read_image(img, engine=motore) if re.search(r"[^\W_]", s[0])]
        except Exception as e:  # l'OCR di Windows senza pacchetto lingua, per esempio
            print(f"  (OCR {motore} non disponibile: {e})")
            per_motore[motore] = []
    # I rettangoli di Windows sono parola per parola e stretti; quelli di RapidOCR più larghi, a
    # volte con l'icona accanto. Di RapidOCR si tiene solo quello che Windows non ha visto (le
    # cifre isolate, che Windows salta).
    trovate = per_motore["windows"] + [s for s in per_motore["rapidocr"]
                                       if not any(distanza(s[1], w[1]) <= 0 for w in per_motore["windows"])]
    ink = screen.ink_map(img)
    W, H = img.size
    pixel = np.zeros(ink.shape, dtype=bool)
    out = []
    for testo, (x0, y0, x1, y1) in trovate:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W - 1, x1), min(H - 1, y1)
        parte = ink[y0:y1 + 1, x0:x1 + 1]
        # La riga di testo è la fascia di righe con pixel più piena; le altre sono pezzi di quello
        # che il rettangolo dell'OCR prende intorno (bordi, angoli dei pulsanti vicini).
        piene = parte.sum(1)
        fasce, inizio, buchi = [], None, 0
        for i, v in enumerate(list(piene) + [0, 0, 0]):
            if v and inizio is None:
                inizio, buchi = i, 0
            elif not v and inizio is not None:
                buchi += 1
                if buchi > 2:  # due righe vuote dentro una lettera non ci sono
                    fasce.append((inizio, i - buchi))
                    inizio = None
            elif v:
                buchi = 0
        if fasce:  # se non ci sono pixel, si tiene il rettangolo intero: meglio largo che perso
            a, b = max(fasce, key=lambda f: piene[f[0]:f[1] + 1].sum())
            xs = np.nonzero(parte[a:b + 1].any(0))[0]
            x0, y0, x1, y1 = x0 + int(xs.min()), y0 + a, x0 + int(xs.max()), y0 + b
            pixel[y0:y1 + 1, x0:x1 + 1] |= ink[y0:y1 + 1, x0:x1 + 1]
        else:
            pixel[y0:y1 + 1, x0:x1 + 1] = True
        out.append((testo, (x0, y0, x1, y1)))
    return out, pixel


def distanza(a, b) -> int:
    """Pixel liberi tra due rettangoli (estremi compresi): 0 o meno se si sovrappongono, 1 se si
    toccano senza un pixel in mezzo."""
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])


def contiene(a, b) -> bool:
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


def _sovrapposizione_verticale(a, b) -> int:
    return max(0, min(a[3], b[3]) - max(a[1], b[1]) + 1)


def controlla(nome: str, clean: Image.Image, marked: Image.Image, posti: list, uscita: Path) -> bool:
    W, H = clean.size
    testi, pixel = scritte(clean, [p[1] for p in posti])
    alto_normale = _alto_etichetta()
    errori, staccati, ambigui, piccoli, accanto, altrui, con_linea, linee_su_scritte = [], 0, 0, 0, 0, 0, 0, 0
    for i, (n, box, lab, linea) in enumerate(posti):
        if lab[0] < 0 or lab[1] < 0 or lab[2] >= W or lab[3] >= H:
            errori.append((lab, f"[{n}] esce dall'immagine"))
        # Copre: ha sotto un pixel della scritta, o sta sulla sua riga di mezzo (infilato tra due
        # parole). Tocca: ha un pixel della scritta a 1 px dal bordo. Toccare solo l'angolo vuoto
        # del rettangolo di una scritta (tra due righe di una tabella) non conta.
        for testo, t in testi:
            if distanza(lab, t) > 1:
                continue
            sotto = pixel[max(lab[1], t[1]):min(lab[3], t[3]) + 1, max(lab[0], t[0]):min(lab[2], t[2]) + 1]
            vicino = pixel[max(lab[1] - 1, t[1]):min(lab[3] + 1, t[3]) + 1,
                           max(lab[0] - 1, t[0]):min(lab[2] + 1, t[2]) + 1]
            mezzo = (t[1] + t[3]) // 2
            if sotto.any() or (distanza(lab, t) <= 0 and lab[1] <= mezzo <= lab[3]):
                errori.append((lab, f"[{n}] copre «{testo[:40]}»"))
            elif vicino.any():
                errori.append((lab, f"[{n}] tocca «{testo[:40]}»"))
        if linea:
            con_linea += 1
            sx, sy, cx, cy = linea
            passi = max(abs(cx - sx), abs(cy - sy), 1)
            linee_su_scritte += bool(pixel[np.linspace(sy, cy, passi + 1).round().astype(int),
                                           np.linspace(sx, cx, passi + 1).round().astype(int)].any())
        # Sulla stessa riga di un testo e a meno di 4 px: si può leggere come parte del testo.
        accanto += any(lab[1] <= t[3] and t[1] <= lab[3] and 1 < max(t[0] - lab[2], lab[0] - t[2]) <= 4
                       for _, t in testi)
        for m, _, altra, _ in posti[i + 1:]:
            if distanza(lab, altra) <= 0:
                errori.append((lab, f"[{n}] si sovrappone a [{m}]"))
        if distanza(lab, box) > 1 and not contiene(box, lab) and not linea:
            staccati += 1
        if any(distanza(lab, b) <= 0 and not contiene(b, box) and b != box for _, b, _, _ in posti):
            ambigui += 1
        # Sulla riga di un altro controllo, a meno di 40 px, e non sulla propria: si legge come suo.
        meta = (lab[3] - lab[1] + 1) / 2
        if _sovrapposizione_verticale(lab, box) < meta and any(
                b != box and not contiene(b, box) and _sovrapposizione_verticale(lab, b) >= meta
                and max(b[0] - lab[2], lab[0] - b[2], 0) <= 40 for _, b, _, _ in posti):
            altrui += 1
        if lab[3] - lab[1] + 1 < alto_normale:
            piccoli += 1
    nome_file = re.sub(r"[^\w-]+", "_", nome).strip("_")[:60]
    marked.save(uscita / f"{nome_file}.png")
    prova = marked.copy()
    d = ImageDraw.Draw(prova)
    for _, t in testi:
        d.rectangle(t, outline=(0, 90, 255))
    for lab, _ in errori:
        d.rectangle((lab[0] - 2, lab[1] - 2, lab[2] + 2, lab[3] + 2), outline=(255, 200, 0), width=2)
    prova.save(uscita / f"{nome_file}-controllo.png")
    esito = "ok " if not errori else "NO "
    print(f"{esito} {nome}: {len(posti)} numeri, {len(testi)} scritte; sbagliati {len(errori)}, "
          f"accanto a un testo {accanto}, staccati {staccati}, dentro un altro riquadro {ambigui}, "
          f"sulla riga di un altro {altrui}, piccoli {piccoli}, con la linea {con_linea} "
          f"(su una scritta {linee_su_scritte})")
    for _, msg in errori[:15]:
        print("      " + msg)
    return not errori


def _alto_etichetta() -> int:
    font = ImageFont.load_default(size=screen._MARK_FONTS[0])
    left, top, right, bottom = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), "0", font=font)
    return bottom - top + 4


# --- PC finto ------------------------------------------------------------------------------------

def finte():
    """(nome, Snapshot) per le prove v- e per ogni programma finto delle prove di livello 3."""
    from tools import bench_llm
    from tools.banco_llm.pc_finto import PcFinto

    catalogo = bench_llm._catalogo()
    for p in sorted(catalogo.values(), key=lambda p: p.id):
        if p.id.startswith("v-"):
            with PcFinto(p.desktop(), None):
                yield f"finto {p.id}", screen.capture()
    visti = set()
    for p in sorted(catalogo.values(), key=lambda p: p.id):
        if p.livello != 3:
            continue
        with PcFinto(p.desktop(), None) as pc:
            d = pc.desk
            fronte = d.windows.get(d.foreground())
            nomi = [n for n in d.installed if not n.startswith(".") and n not in ("cartella", "web")]
            if fronte and fronte.title not in visti:
                visti.add(fronte.title)
                yield f"finto {p.id} {fronte.title}", screen.capture()
            for nome in nomi:
                try:
                    if not d.launch(nome):
                        continue
                except Exception as e:  # un programma finto che vuole un file da aprire
                    print(f"    (finto {p.id}: {nome} non si apre da solo: {e})")
                    continue
                app = d.windows[d.foreground()]
                if app.title not in visti:
                    visti.add(app.title)
                    yield f"finto {p.id} {app.title}", screen.capture()


# --- finestre vere -------------------------------------------------------------------------------

# Una pagina web di prova per Edge: modulo con valori, tabella fitta, pulsanti piccoli e link.
PAGINA = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Prova numeri</title>
<style>body{font:14px Segoe UI;margin:12px} td,th{border:1px solid #ccc;padding:2px 6px}
table{border-collapse:collapse} button{font-size:12px;padding:2px 4px} label{display:inline-block;width:110px}
</style></head><body>
<div>""" + "".join(f'<button title="Strumento {i}">{c}</button>'
                  for i, c in enumerate("✂⎘⎗B I U ≡ ☰ ⟲ ⟳ ✉ ⚙".split())) + """
</div><h3>Nuova registrazione</h3>
<p><label>N. ticket</label><input value="4512"> <label>Data</label><input value="20/11/2026"></p>
<p><label>Ore lavorate</label><input> <label>Cliente</label><select><option>Impianti Esempio</option></select>
<input type="checkbox" checked> Fatturabile <input type="checkbox"> Urgente</p>
<p><button>Salva</button> <button>Annulla</button> <a href="#">Aiuto</a> <a href="#">Storico</a></p>
<table><tr><th>N.</th><th>Descrizione</th><th>Cliente</th><th>Ore</th><th>Stato</th></tr>
""" + "".join(f"<tr><td><a href='#'>{4500 + i}</a></td><td>Intervento {i} impianto</td><td>Cliente {i}</td>"
              f"<td>{i % 8 + 1}</td><td><a href='#'>{'Aperto' if i % 3 else 'Chiuso'}</a></td></tr>"
              for i in range(14)) + "</table></body></html>"

# (nome, comando per aprirla, titolo o classe della finestra, secondi per disegnarsi)
VERE = [
    ("Blocco note", ["notepad.exe"], r"Blocco note|Notepad", None),
    ("Esplora file", ["explorer.exe"], None, "CabinetWClass"),
    ("Calcolatrice", ["calc.exe"], r"^(Calcolatrice|Calculator)$", None),
    ("Edge", ["cmd", "/c", "start", "", "msedge", "--new-window", "{pagina}"], r"Prova numeri.*Edge", None),
    ("Impostazioni", ["cmd", "/c", "start", "", "ms-settings:"], r"^(Impostazioni|Settings)$", None),
]


def _nascosta(h: int) -> bool:
    """Le app dello Store chiuse restano vive con la finestra «cloaked»: visibile per Windows,
    ma non sullo schermo."""
    import ctypes

    cloaked = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def _finestre() -> dict[int, tuple[str, str]]:
    """Le finestre principali sullo schermo. Non le CoreWindow delle app dello Store: la cornice è
    l'ApplicationFrameWindow che le contiene."""
    import win32gui

    out = {}

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) and not _nascosta(h):
            c = win32gui.GetClassName(h)
            if c != "Windows.UI.Core.CoreWindow":
                out[h] = (win32gui.GetWindowText(h), c)
    win32gui.EnumWindows(cb, None)
    return out


def vere(uscita: Path):
    """(nome, Snapshot) per le finestre vere. Solo finestre aperte qui, poi richiuse: quelle che
    l'utente aveva già aperte non si fotografano (possono contenere qualsiasi cosa)."""
    import win32con
    import win32gui

    from grillo.tools import bring_to_front

    pagina = (uscita / "pagina.html").resolve()
    pagina.write_text(PAGINA, encoding="utf-8")
    for nome, comando, titolo_re, classe in VERE:
        adatta = (lambda t, c, r=titolo_re, k=classe: (k and c == k) or (r and re.search(r, t)))
        prima = _finestre()
        if any(adatta(t, c) for t, c in prima.values()) and classe is None and nome != "Edge":
            # Blocco note aprirebbe una scheda nella finestra che c'è, Impostazioni la riuserebbe.
            print(f"--  {nome}: salto, è già aperta una finestra dell'utente")
            continue
        subprocess.Popen([a.replace("{pagina}", pagina.as_uri()) for a in comando],
                         creationflags=subprocess.CREATE_NO_WINDOW)
        h = None
        for _ in range(80):
            time.sleep(0.25)
            nuove = [x for x, (t, c) in _finestre().items() if x not in prima and adatta(t, c)]
            if nuove:
                h = nuove[0]
                break
        if h is None:
            print(f"NO  {nome}: in 20 s non è comparsa una finestra nuova")
            continue
        try:
            time.sleep(3)  # che finisca di disegnarsi
            bring_to_front(h)
            time.sleep(1)
            if win32gui.GetForegroundWindow() != h:
                print(f"    ({nome}: non è in primo piano, l'immagine può contenere altre finestre)")
            yield f"vera {nome}", screen.capture(h)
        finally:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)


# --- main ----------------------------------------------------------------------------------------

def rifatte(cartella: Path):
    """(nome, pulita, riquadri) dalle catture salvate: per riprovare i posti senza riaprire niente."""
    for f in sorted(cartella.glob("*.cattura.json")):
        dati = json.loads(f.read_text(encoding="utf-8"))
        yield dati["nome"], Image.open(f.with_name(f.name.replace(".cattura.json", "-pulita.png"))).convert("RGB"), \
            [(n, tuple(r)) for n, r in dati["riquadri"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--finto", action="store_true", help="solo il PC finto")
    parser.add_argument("--vere", action="store_true", help="solo le finestre vere di questo PC")
    parser.add_argument("--rifai", metavar="CARTELLA", help="rimette i numeri sulle catture salvate in CARTELLA")
    parser.add_argument("--cartella", help="dove salvare le immagini (predefinito banco/schermate/numeri/<data>)")
    args = parser.parse_args()
    tutte = not args.finto and not args.vere and not args.rifai
    uscita = Path(args.cartella) if args.cartella else CARTELLA / time.strftime("%Y-%m-%d_%H%M%S")
    uscita.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    logging.disable(logging.INFO)  # RapidOCR scrive a ogni immagine quali modelli usa
    screen._next_id = itertools.count(400)  # numeri a tre cifre, come nella suite dopo qualche prova

    def catture():
        """(nome, pulita, con i numeri, posti), salvando la cattura per --rifai."""
        fonti = []
        if args.finto or tutte:
            fonti.append(finte())
        if args.vere or tutte:
            fonti.append(vere(uscita))
        for nome, snap in itertools.chain(*fonti):
            clean, marked, posti = screen.vision_image(snap)
            base = re.sub(r"[^\w-]+", "_", nome).strip("_")[:60]
            clean.save(uscita / f"{base}-pulita.png")
            (uscita / f"{base}.cattura.json").write_text(json.dumps(
                {"nome": nome, "riquadri": [(p[0], p[1]) for p in posti]}, ensure_ascii=False), encoding="utf-8")
            yield nome, clean, marked, posti
        if args.rifai:
            for nome, clean, riquadri in rifatte(Path(args.rifai)):
                marked = clean.copy()
                yield nome, clean, marked, screen._draw_marks(marked, riquadri)

    finestre = sbagliate = 0
    for nome, clean, marked, posti in catture():
        finestre += 1
        if not controlla(nome, clean, marked, posti, uscita):
            sbagliate += 1
    print(f"\n{finestre - sbagliate}/{finestre} finestre senza numeri sulle scritte. Immagini in {uscita}")
    sys.exit(1 if sbagliate else 0)


if __name__ == "__main__":
    main()
