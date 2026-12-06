# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Controllo geometrico dei numeri che look_at_screen disegna sull'immagine per la vista.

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

    .venv\\Scripts\\python tools\\check_numbers.py            PC finto e finestre vere
    .venv\\Scripts\\python tools\\check_numbers.py --finto    solo il PC finto: le prove v- e ogni
                                                          programma finto delle prove di livello 3
    .venv\\Scripts\\python tools\\check_numbers.py --vere     solo finestre vere di questo PC: Blocco note,
                                                          Esplora file, Calcolatrice, Edge (su una pagina
                                                          di prova con modulo e tabella), Impostazioni
    .venv\\Scripts\\python tools\\check_numbers.py --rifai CARTELLA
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

FOLDER = ROOT / "banco" / "schermate" / "numeri"


# --- le scritte e il controllo -------------------------------------------------------------------

def written_ones(img: Image.Image, boxes: list) -> tuple[list[tuple[str, tuple[int, int, int, int]]], np.ndarray]:
    """Le scritte dell'immagine pulita secondo l'OCR, con il rettangolo stretto ai loro pixel, e
    la mappa dei pixel di scritta (solo quelli dentro le scritte trovate). Una scritta ha almeno
    una lettera o una cifra: l'OCR legge come «□» anche una casella di spunta vuota."""
    by_engine = {}
    for engine in ("windows", "rapidocr"):
        try:
            by_engine[engine] = [s for s in ocr.read_image(img, engine=engine) if re.search(r"[^\W_]", s[0])]
        except Exception as e:  # l'OCR di Windows senza pacchetto lingua, per esempio
            print(f"  (OCR {engine} non disponibile: {e})")
            by_engine[engine] = []
    # I rettangoli di Windows sono parola per parola e stretti; quelli di RapidOCR più larghi, a
    # volte con l'icona accanto. Di RapidOCR si tiene solo quello che Windows non ha visto (le
    # cifre isolate, che Windows salta).
    found = by_engine["windows"] + [s for s in by_engine["rapidocr"]
                                       if not any(distance(s[1], w[1]) <= 0 for w in by_engine["windows"])]
    ink = screen.ink_map(img)
    W, H = img.size
    pixel = np.zeros(ink.shape, dtype=bool)
    out = []
    for text, (x0, y0, x1, y1) in found:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W - 1, x1), min(H - 1, y1)
        part = ink[y0:y1 + 1, x0:x1 + 1]
        # La riga di testo è la fascia di righe con pixel più piena; le altre sono pezzi di quello
        # che il rettangolo dell'OCR prende intorno (bordi, angoli dei pulsanti vicini).
        full = part.sum(1)
        bands, begin, holes = [], None, 0
        for i, v in enumerate(list(full) + [0, 0, 0]):
            if v and begin is None:
                begin, holes = i, 0
            elif not v and begin is not None:
                holes += 1
                if holes > 2:  # due righe vuote dentro una lettera non ci sono
                    bands.append((begin, i - holes))
                    begin = None
            elif v:
                holes = 0
        if bands:  # se non ci sono pixel, si tiene il rettangolo intero: meglio largo che perso
            a, b = max(bands, key=lambda f: full[f[0]:f[1] + 1].sum())
            xs = np.nonzero(part[a:b + 1].any(0))[0]
            x0, y0, x1, y1 = x0 + int(xs.min()), y0 + a, x0 + int(xs.max()), y0 + b
            pixel[y0:y1 + 1, x0:x1 + 1] |= ink[y0:y1 + 1, x0:x1 + 1]
        else:
            pixel[y0:y1 + 1, x0:x1 + 1] = True
        out.append((text, (x0, y0, x1, y1)))
    return out, pixel


def distance(a, b) -> int:
    """Pixel liberi tra due rettangoli (estremi compresi): 0 o meno se si sovrappongono, 1 se si
    toccano senza un pixel in mezzo."""
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])


def contains(a, b) -> bool:
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


def _vertical_overlap(a, b) -> int:
    return max(0, min(a[3], b[3]) - max(a[1], b[1]) + 1)


def check(name: str, clean: Image.Image, marked: Image.Image, places: list, output: Path) -> bool:
    W, H = clean.size
    texts, pixel = written_ones(clean, [p[1] for p in places])
    normal_height = _label_height()
    errors, detached, ambiguous, small, beside, foreign, with_line, lines_on_labels = [], 0, 0, 0, 0, 0, 0, 0
    for i, (n, box, lab, line) in enumerate(places):
        if lab[0] < 0 or lab[1] < 0 or lab[2] >= W or lab[3] >= H:
            errors.append((lab, f"[{n}] esce dall'immagine"))
        # Copre: ha sotto un pixel della scritta, o sta sulla sua riga di mezzo (infilato tra due
        # parole). Tocca: ha un pixel della scritta a 1 px dal bordo. Toccare solo l'angolo vuoto
        # del rettangolo di una scritta (tra due righe di una tabella) non conta.
        for text, t in texts:
            if distance(lab, t) > 1:
                continue
            below = pixel[max(lab[1], t[1]):min(lab[3], t[3]) + 1, max(lab[0], t[0]):min(lab[2], t[2]) + 1]
            nearby = pixel[max(lab[1] - 1, t[1]):min(lab[3] + 1, t[3]) + 1,
                           max(lab[0] - 1, t[0]):min(lab[2] + 1, t[2]) + 1]
            middle = (t[1] + t[3]) // 2
            if below.any() or (distance(lab, t) <= 0 and lab[1] <= middle <= lab[3]):
                errors.append((lab, f"[{n}] copre «{text[:40]}»"))
            elif nearby.any():
                errors.append((lab, f"[{n}] tocca «{text[:40]}»"))
        if line:
            with_line += 1
            sx, sy, cx, cy = line
            steps = max(abs(cx - sx), abs(cy - sy), 1)
            lines_on_labels += bool(pixel[np.linspace(sy, cy, steps + 1).round().astype(int),
                                           np.linspace(sx, cx, steps + 1).round().astype(int)].any())
        # Sulla stessa riga di un testo e a meno di 4 px: si può leggere come parte del testo.
        beside += any(lab[1] <= t[3] and t[1] <= lab[3] and 1 < max(t[0] - lab[2], lab[0] - t[2]) <= 4
                       for _, t in texts)
        for m, _, other, _ in places[i + 1:]:
            if distance(lab, other) <= 0:
                errors.append((lab, f"[{n}] si sovrappone a [{m}]"))
        if distance(lab, box) > 1 and not contains(box, lab) and not line:
            detached += 1
        if any(distance(lab, b) <= 0 and not contains(b, box) and b != box for _, b, _, _ in places):
            ambiguous += 1
        # Sulla riga di un altro controllo, a meno di 40 px, e non sulla propria: si legge come suo.
        meta = (lab[3] - lab[1] + 1) / 2
        if _vertical_overlap(lab, box) < meta and any(
                b != box and not contains(b, box) and _vertical_overlap(lab, b) >= meta
                and max(b[0] - lab[2], lab[0] - b[2], 0) <= 40 for _, b, _, _ in places):
            foreign += 1
        if lab[3] - lab[1] + 1 < normal_height:
            small += 1
    file_name = re.sub(r"[^\w-]+", "_", name).strip("_")[:60]
    marked.save(output / f"{file_name}.png")
    trial = marked.copy()
    d = ImageDraw.Draw(trial)
    for _, t in texts:
        d.rectangle(t, outline=(0, 90, 255))
    for lab, _ in errors:
        d.rectangle((lab[0] - 2, lab[1] - 2, lab[2] + 2, lab[3] + 2), outline=(255, 200, 0), width=2)
    trial.save(output / f"{file_name}-controllo.png")
    outcome = "ok " if not errors else "NO "
    print(f"{outcome} {name}: {len(places)} numeri, {len(texts)} scritte; sbagliati {len(errors)}, "
          f"accanto a un testo {beside}, staccati {detached}, dentro un altro riquadro {ambiguous}, "
          f"sulla riga di un altro {foreign}, piccoli {small}, con la linea {with_line} "
          f"(su una scritta {lines_on_labels})")
    for _, msg in errors[:15]:
        print("      " + msg)
    return not errors


def _label_height() -> int:
    font = ImageFont.load_default(size=screen._MARK_FONTS[0])
    left, top, right, bottom = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), "0", font=font)
    return bottom - top + 4


# --- PC finto ------------------------------------------------------------------------------------

def fakes():
    """(nome, Snapshot) per le prove v- e per ogni programma finto delle prove di livello 3."""
    from tools import bench_llm
    from tools.llm_bench.fake_pc import FakePc

    catalog = bench_llm._catalog()
    for p in sorted(catalog.values(), key=lambda p: p.id):
        if p.id.startswith("v-"):
            with FakePc(p.desktop(), None):
                yield f"finto {p.id}", screen.capture()
    seen_ones = set()
    for p in sorted(catalog.values(), key=lambda p: p.id):
        if p.level != 3:
            continue
        with FakePc(p.desktop(), None) as pc:
            d = pc.desk
            front = d.windows.get(d.foreground())
            names = [n for n in d.installed if not n.startswith(".") and n not in ("cartella", "web")]
            if front and front.title not in seen_ones:
                seen_ones.add(front.title)
                yield f"finto {p.id} {front.title}", screen.capture()
            for name in names:
                try:
                    if not d.launch(name):
                        continue
                except Exception as e:  # un programma finto che vuole un file da aprire
                    print(f"    (finto {p.id}: {name} non si apre da solo: {e})")
                    continue
                app = d.windows[d.foreground()]
                if app.title not in seen_ones:
                    seen_ones.add(app.title)
                    yield f"finto {p.id} {app.title}", screen.capture()


# --- finestre vere -------------------------------------------------------------------------------

# Una pagina web di prova per Edge: modulo con valori, tabella fitta, pulsanti piccoli e link.
PAGE = """<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Prova numeri</title>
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
REAL = [
    ("Blocco note", ["notepad.exe"], r"Blocco note|Notepad", None),
    ("Esplora file", ["explorer.exe"], None, "CabinetWClass"),
    ("Calcolatrice", ["calc.exe"], r"^(Calcolatrice|Calculator)$", None),
    ("Edge", ["cmd", "/c", "start", "", "msedge", "--new-window", "{pagina}"], r"Prova numeri.*Edge", None),
    ("Impostazioni", ["cmd", "/c", "start", "", "ms-settings:"], r"^(Impostazioni|Settings)$", None),
]


def _is_hidden(h: int) -> bool:
    """Le app dello Store chiuse restano vive con la finestra «cloaked»: visibile per Windows,
    ma non sullo schermo."""
    import ctypes

    cloaked = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def _windows() -> dict[int, tuple[str, str]]:
    """Le finestre principali sullo schermo. Non le CoreWindow delle app dello Store: la cornice è
    l'ApplicationFrameWindow che le contiene."""
    import win32gui

    out = {}

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) and not _is_hidden(h):
            c = win32gui.GetClassName(h)
            if c != "Windows.UI.Core.CoreWindow":
                out[h] = (win32gui.GetWindowText(h), c)
    win32gui.EnumWindows(cb, None)
    return out


def real(output: Path):
    """(nome, Snapshot) per le finestre vere. Solo finestre aperte qui, poi richiuse: quelle che
    l'utente aveva già aperte non si fotografano (possono contenere qualsiasi cosa)."""
    import win32con
    import win32gui

    from grillo.tools import bring_to_front

    page = (output / "pagina.html").resolve()
    page.write_text(PAGE, encoding="utf-8")
    for name, command, title_re, class_name in REAL:
        matches = (lambda t, c, r=title_re, k=class_name: (k and c == k) or (r and re.search(r, t)))
        before = _windows()
        if any(matches(t, c) for t, c in before.values()) and class_name is None and name != "Edge":
            # Blocco note aprirebbe una scheda nella finestra che c'è, Impostazioni la riuserebbe.
            print(f"--  {name}: salto, è già aperta una finestra dell'utente")
            continue
        subprocess.Popen([a.replace("{pagina}", page.as_uri()) for a in command],
                         creationflags=subprocess.CREATE_NO_WINDOW)
        h = None
        for _ in range(80):
            time.sleep(0.25)
            new = [x for x, (t, c) in _windows().items() if x not in before and matches(t, c)]
            if new:
                h = new[0]
                break
        if h is None:
            print(f"NO  {name}: in 20 s non è comparsa una finestra nuova")
            continue
        try:
            time.sleep(3)  # che finisca di disegnarsi
            bring_to_front(h)
            time.sleep(1)
            if win32gui.GetForegroundWindow() != h:
                print(f"    ({name}: non è in primo piano, l'immagine può contenere altre finestre)")
            yield f"vera {name}", screen.capture(h)
        finally:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)


# --- main ----------------------------------------------------------------------------------------

def redone(folder: Path):
    """(nome, pulita, riquadri) dalle catture salvate: per riprovare i posti senza riaprire niente."""
    for f in sorted(folder.glob("*.cattura.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        yield data["nome"], Image.open(f.with_name(f.name.replace(".cattura.json", "-pulita.png"))).convert("RGB"), \
            [(n, tuple(r)) for n, r in data["riquadri"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--finto", action="store_true", help="solo il PC finto", dest='fake')
    parser.add_argument("--vere", action="store_true", help="solo le finestre vere di questo PC", dest='real')
    parser.add_argument("--rifai", metavar="CARTELLA", help="rimette i numeri sulle catture salvate in CARTELLA", dest='redo')
    parser.add_argument("--cartella", help="dove salvare le immagini (predefinito banco/schermate/numeri/<data>)", dest='folder')
    args = parser.parse_args()
    all_ones = not args.fake and not args.real and not args.redo
    output = Path(args.folder) if args.folder else FOLDER / time.strftime("%Y-%m-%d_%H%M%S")
    output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    logging.disable(logging.INFO)  # RapidOCR scrive a ogni immagine quali modelli usa
    screen._next_id = itertools.count(400)  # numeri a tre cifre, come nella suite dopo qualche prova

    def captures():
        """(nome, pulita, con i numeri, posti), salvando la cattura per --rifai."""
        sources = []
        if args.fake or all_ones:
            sources.append(fakes())
        if args.real or all_ones:
            sources.append(real(output))
        for name, snap in itertools.chain(*sources):
            clean, marked, places = screen.vision_image(snap)
            base = re.sub(r"[^\w-]+", "_", name).strip("_")[:60]
            clean.save(output / f"{base}-pulita.png")
            (output / f"{base}.cattura.json").write_text(json.dumps(
                {"nome": name, "riquadri": [(p[0], p[1]) for p in places]}, ensure_ascii=False), encoding="utf-8")
            yield name, clean, marked, places
        if args.redo:
            for name, clean, boxes in redone(Path(args.redo)):
                marked = clean.copy()
                yield name, clean, marked, screen._draw_marks(marked, boxes)

    windows = wrong = 0
    for name, clean, marked, places in captures():
        windows += 1
        if not check(name, clean, marked, places, output):
            wrong += 1
    print(f"\n{windows - wrong}/{windows} finestre senza numeri sulle scritte. Immagini in {output}")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
