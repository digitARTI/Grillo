# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Geometric check of the numbers that look_at_screen draws on the image for the view.

For each window it builds the image as the view would receive it (screen.vision_image, without
sending it to the model) and checks every number:
- it does not cover or touch a text, neither its control's nor another's: no pixel of the
  text under the number or 1 px away, and the number is not on the middle line of the text
  (squeezed between two words);
- it does not overlap another number and stays inside the image;
- for information: how many sit next to a text on the same line, detached from the box,
  inside the box or on the line of another control (they can be attributed to that one), in the
  small format, with the line, and how many lines cross a text.

The texts are found by OCR on the clean image, hence independently of how screen.py
picks the places: Windows OCR, word by word, plus RapidOCR where Windows sees nothing
(isolated digits). Each rectangle is then tightened to the line of text it contains.

    .venv\\Scripts\\python tools\\check_numbers.py            fake PC and real windows
    .venv\\Scripts\\python tools\\check_numbers.py --fake    fake PC only: the v- tests and every
                                                          fake program of the level 3 tests
    .venv\\Scripts\\python tools\\check_numbers.py --real     real windows of this PC only: Notepad,
                                                          File Explorer, Calculator, Edge (on a test page
                                                          with form and table), Settings
    .venv\\Scripts\\python tools\\check_numbers.py --redo FOLDER
                                                          puts the numbers back on the captures saved in
                                                          FOLDER, without reopening anything

The real windows are opened on purpose and closed at the end. If a program already has a window
of the user's (Notepad would open a tab there, Settings would reuse it) it is skipped: the user's
windows are not photographed, they may contain anything. The images (with the numbers, and with
the texts found in blue and the wrong numbers in yellow) and the captures for --redo go to
banco/schermate/numeri/<date> (outside git). It exits with 1 if a number covers or touches a text,
if two numbers overlap or if one goes outside the image.
"""

import argparse

from cliflags import add_flag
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


# --- the texts and the check -------------------------------------------------------------------

def written_ones(img: Image.Image, boxes: list) -> tuple[list[tuple[str, tuple[int, int, int, int]]], np.ndarray]:
    """The texts of the clean image according to OCR, with the rectangle tight around their pixels, and
    the map of the text pixels (only those inside the texts found). A text has at least
    one letter or digit: OCR reads even an empty checkbox as «□»."""
    by_engine = {}
    for engine in ("windows", "rapidocr"):
        try:
            by_engine[engine] = [s for s in ocr.read_image(img, engine=engine) if re.search(r"[^\W_]", s[0])]
        except Exception as e:  # Windows OCR without the language pack, for example
            print(f"  (OCR {engine} not available: {e})")
            by_engine[engine] = []
    # Windows rectangles are word by word and tight; RapidOCR's are wider, sometimes
    # with the icon next to them. From RapidOCR only what Windows did not see is kept (the
    # isolated digits, which Windows skips).
    found = by_engine["windows"] + [s for s in by_engine["rapidocr"]
                                       if not any(distance(s[1], w[1]) <= 0 for w in by_engine["windows"])]
    ink = screen.ink_map(img)
    W, H = img.size
    pixel = np.zeros(ink.shape, dtype=bool)
    out = []
    for text, (x0, y0, x1, y1) in found:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W - 1, x1), min(H - 1, y1)
        part = ink[y0:y1 + 1, x0:x1 + 1]
        # The text line is the band of rows with the fullest pixels; the others are pieces of what
        # the OCR rectangle takes in around it (borders, corners of nearby buttons).
        full = part.sum(1)
        bands, begin, holes = [], None, 0
        for i, v in enumerate(list(full) + [0, 0, 0]):
            if v and begin is None:
                begin, holes = i, 0
            elif not v and begin is not None:
                holes += 1
                if holes > 2:  # two empty rows inside a letter do not happen
                    bands.append((begin, i - holes))
                    begin = None
            elif v:
                holes = 0
        if bands:  # if there are no pixels, the whole rectangle is kept: better wide than lost
            a, b = max(bands, key=lambda f: full[f[0]:f[1] + 1].sum())
            xs = np.nonzero(part[a:b + 1].any(0))[0]
            x0, y0, x1, y1 = x0 + int(xs.min()), y0 + a, x0 + int(xs.max()), y0 + b
            pixel[y0:y1 + 1, x0:x1 + 1] |= ink[y0:y1 + 1, x0:x1 + 1]
        else:
            pixel[y0:y1 + 1, x0:x1 + 1] = True
        out.append((text, (x0, y0, x1, y1)))
    return out, pixel


def distance(a, b) -> int:
    """Free pixels between two rectangles (ends included): 0 or less if they overlap, 1 if they
    touch with no pixel in between."""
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
        # Covers: has a pixel of the text under it, or sits on its middle line (squeezed between two
        # words). Touches: has a pixel of the text 1 px from the edge. Touching only the empty corner
        # of a text's rectangle (between two rows of a table) does not count.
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
        # On the same line as a text and less than 4 px away: it can be read as part of the text.
        beside += any(lab[1] <= t[3] and t[1] <= lab[3] and 1 < max(t[0] - lab[2], lab[0] - t[2]) <= 4
                       for _, t in texts)
        for m, _, other, _ in places[i + 1:]:
            if distance(lab, other) <= 0:
                errors.append((lab, f"[{n}] si sovrappone a [{m}]"))
        if distance(lab, box) > 1 and not contains(box, lab) and not line:
            detached += 1
        if any(distance(lab, b) <= 0 and not contains(b, box) and b != box for _, b, _, _ in places):
            ambiguous += 1
        # On the line of another control, less than 40 px away, and not on its own: it is read as its.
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
    print(f"{outcome} {name}: {len(places)} numbers, {len(texts)} labels; wrong {len(errors)}, "
          f"next to a text {beside}, detached {detached}, inside another box {ambiguous}, "
          f"on the line of another {foreign}, small {small}, with the line {with_line} "
          f"(on a label {lines_on_labels})")
    for _, msg in errors[:15]:
        print("      " + msg)
    return not errors


def _label_height() -> int:
    font = ImageFont.load_default(size=screen._MARK_FONTS[0])
    left, top, right, bottom = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), "0", font=font)
    return bottom - top + 4


# --- fake PC ------------------------------------------------------------------------------------

def fakes():
    """(name, Snapshot) for the v- tests and for every fake program of the level 3 tests."""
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
                except Exception as e:  # a fake program that wants a file to open
                    print(f"    (fake {p.id}: {name} does not open by itself: {e})")
                    continue
                app = d.windows[d.foreground()]
                if app.title not in seen_ones:
                    seen_ones.add(app.title)
                    yield f"finto {p.id} {app.title}", screen.capture()


# --- finestre vere -------------------------------------------------------------------------------

# A test web page for Edge: form with values, dense table, small buttons and links.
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

# (name, command to open it, title or class of the window, seconds to finish drawing)
REAL = [
    ("Blocco note", ["notepad.exe"], r"Blocco note|Notepad", None),
    ("Esplora file", ["explorer.exe"], None, "CabinetWClass"),
    ("Calcolatrice", ["calc.exe"], r"^(Calcolatrice|Calculator)$", None),
    ("Edge", ["cmd", "/c", "start", "", "msedge", "--new-window", "{pagina}"], r"Prova numeri.*Edge", None),
    ("Impostazioni", ["cmd", "/c", "start", "", "ms-settings:"], r"^(Impostazioni|Settings)$", None),
]


def _is_hidden(h: int) -> bool:
    """Closed Store apps stay alive with a «cloaked» window: visible to Windows,
    but not on the screen."""
    import ctypes

    cloaked = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def _windows() -> dict[int, tuple[str, str]]:
    """The main windows on the screen. Not the Store apps' CoreWindows: the frame is
    the ApplicationFrameWindow that contains them."""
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
    """(name, Snapshot) for the real windows. Only windows opened here, then closed again: those
    the user had already opened are not photographed (they may contain anything)."""
    import win32con
    import win32gui

    from grillo.tools import bring_to_front

    page = (output / "pagina.html").resolve()
    page.write_text(PAGE, encoding="utf-8")
    for name, command, title_re, class_name in REAL:
        matches = (lambda t, c, r=title_re, k=class_name: (k and c == k) or (r and re.search(r, t)))
        before = _windows()
        if any(matches(t, c) for t, c in before.values()) and class_name is None and name != "Edge":
            # Notepad would open a tab in the existing window, Settings would reuse it.
            print(f"--  {name}: skipping, a user window is already open")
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
            print(f"NO  {name}: no new window appeared within 20 s")
            continue
        try:
            time.sleep(3)  # let it finish drawing
            bring_to_front(h)
            time.sleep(1)
            if win32gui.GetForegroundWindow() != h:
                print(f"    ({name}: not in the foreground, the image may contain other windows)")
            yield f"vera {name}", screen.capture(h)
        finally:
            win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)


# --- main ----------------------------------------------------------------------------------------

def redone(folder: Path):
    """(name, clean, boxes) from the saved captures: to retry the places without reopening anything."""
    for f in sorted(folder.glob("*.cattura.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        yield data["nome"], Image.open(f.with_name(f.name.replace(".cattura.json", "-pulita.png"))).convert("RGB"), \
            [(n, tuple(r)) for n, r in data["riquadri"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_flag(parser, "--fake", "--finto", action="store_true", help="only the fake PC", dest='fake')
    add_flag(parser, "--real", "--vere", action="store_true", help="only the real windows of this PC", dest='real')
    add_flag(parser, "--redo", "--rifai", metavar="FOLDER", help="put the numbers again on the captures saved in FOLDER", dest='redo')
    add_flag(parser, "--folder", "--cartella", help="where to save the images (default banco/schermate/numeri/<date>)", dest='folder')
    args = parser.parse_args()
    all_ones = not args.fake and not args.real and not args.redo
    output = Path(args.folder) if args.folder else FOLDER / time.strftime("%Y-%m-%d_%H%M%S")
    output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    logging.disable(logging.INFO)  # RapidOCR writes which models it uses for every image
    screen._next_id = itertools.count(400)  # three-digit numbers, as in the suite after a few tests

    def captures():
        """(name, clean, with the numbers, places), saving the capture for --redo."""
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
    print(f"\n{windows - wrong}/{windows} windows with no numbers on the labels. Images in {output}")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
