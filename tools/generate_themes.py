# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Genera schermate etichettate di maschere d'epoca, per misurare la revisione dello schermo e
addestrare il classificatore dei ruoli su stili che le app del PC non hanno.

    .venv\\Scripts\\python tools\\generate_themes.py [--per-tema 40] [--seme 1]

Ogni maschera è una pagina HTML a caso (campi con etichetta, caselle, opzioni, tendine, schede,
elenchi, cursori, pulsanti, barra di stato) vestita con un tema: Windows 98, XP e 7 (98.css, XP.css,
7.css, scaricati in banco/temi/), i controlli del browser senza tema e uno schermo da terminale
verde. Edge senza finestra la disegna; la pagina stessa scrive dove sta ogni controllo e che ruolo
ha, quindi le etichette sono esatte. Esce in banco/temi/ nella forma di banco/groundcua/
(images/<tema>/*.png, data/<tema>/*.json), che bench_detectors.py legge con --dati temi.
"""

import argparse
import html
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo.config import ROOT  # noqa: E402

DATA = ROOT / "banco" / "temi"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CSS = {"win98": "98.css/package/dist/98.css", "winxp": "xp.css/package/dist/XP.css",
       "win7": "7.css/package/dist/7.css", "nudo": "", "terminale": ""}

LABELS = ["Nome", "Cognome", "Codice cliente", "Ragione sociale", "Partita IVA", "Indirizzo", "Città",
             "Provincia", "CAP", "Telefono", "E-mail", "Importo", "Sconto %", "Data documento", "Numero",
             "Causale", "Magazzino", "Articolo", "Quantità", "Prezzo unitario", "Note", "Riferimento",
             "Utente", "Password", "Server", "Porta", "Percorso", "Descrizione", "Categoria", "Scadenza"]
BUTTONS = ["OK", "Annulla", "Salva", "Stampa", "Cerca", "Elimina", "Conferma", "Avanti >", "< Indietro",
            "Chiudi", "Opzioni...", "Aggiorna", "Nuovo", "Modifica", "Sfoglia...", "Applica", "Esporta",
            "Importa", "Aiuto", "Fine"]
CHECKBOXES = ["Ricorda le impostazioni", "Mostra tutti", "Includi archiviati", "Invia per e-mail",
           "Stampa copia", "Avvia con Windows", "Usa proxy", "Solo lettura", "Attiva registro"]
VOICES = ["Fatture", "Clienti", "Fornitori", "Ordini", "Bolle", "Listini", "Magazzino", "Contabilità",
        "Utenti", "Archivio", "Report", "Scadenzario", "Agenti", "Provvigioni"]
TABS = ["Generale", "Dettagli", "Avanzate", "Sicurezza", "Indirizzi", "Pagamenti", "Note", "Storico"]
MENU = ["File", "Modifica", "Visualizza", "Strumenti", "Finestra", "?"]

TERMINAL = """body{background:#000;color:#33ff66;font:16px 'Consolas','Courier New',monospace;margin:0}
.window{border:0}.title-bar{background:#000;color:#33ff66;padding:4px 8px;border-bottom:1px solid #33ff66}
.title-bar-controls{display:none}.window-body{padding:10px}fieldset{border:1px dashed #33ff66;margin:8px 0}
legend{color:#ffff66}input,select,textarea{background:#000;color:#ffff66;border:0;border-bottom:1px solid #33ff66;
font:inherit}button{background:#33ff66;color:#000;border:0;font:inherit;padding:2px 10px;margin:2px}
menu{list-style:none;padding:0;display:flex;gap:16px}li[role=tab] a{color:#33ff66}li[aria-selected=true] a{color:#000;
background:#33ff66}.status-bar{border-top:1px solid #33ff66;padding:4px}ul.tree-view{border:1px solid #33ff66}
a{color:#33ff66}"""


def control(r: random.Random, theme: str, n: int) -> str:
    """Una riga della maschera: un campo con etichetta, una casella, delle opzioni..."""
    i = f"c{n}"
    kind = r.choices(["campo", "tendina", "casella", "opzioni", "cursore", "area", "pulsanti"],
                     [6, 3, 3, 2, 1, 1, 2])[0]
    et = html.escape(r.choice(LABELS))
    w = r.choice([80, 120, 160, 200, 260])
    lab = f'<label data-ruolo="testo" for="{i}">{et}:</label>'
    if kind == "campo":
        value = html.escape(r.choice(["", "", "Rossi", "12345", "Milano", "1.250,00", "01/03/1998", "MI"]))
        return f'<div class="field-row">{lab}<input data-ruolo="campo" id="{i}" type="text" value="{value}" style="width:{w}px"></div>'
    if kind == "tendina":
        options = "".join(f"<option>{html.escape(v)}</option>" for v in r.sample(VOICES, 3))
        return f'<div class="field-row">{lab}<select data-ruolo="tendina" id="{i}">{options}</select></div>'
    if kind == "casella":
        check = " checked" if r.random() < 0.4 else ""
        return (f'<div class="field-row"><input type="checkbox" id="{i}"{check}>'
                f'<label data-ruolo="casella" for="{i}">{html.escape(r.choice(CHECKBOXES))}</label></div>')
    if kind == "opzioni":
        out = "".join(f'<div class="field-row"><input type="radio" name="{i}" id="{i}{k}"{" checked" if k == 0 else ""}>'
                      f'<label data-ruolo="opzione" for="{i}{k}">{html.escape(v)}</label></div>'
                      for k, v in enumerate(r.sample(VOICES, r.randint(2, 3))))
        return f'<fieldset><legend data-ruolo="testo">{et}</legend>{out}</fieldset>'
    if kind == "cursore":
        return (f'<div class="field-row">{lab}<input data-ruolo="cursore" id="{i}" type="range" min="1" max="10" '
                f'value="{r.randint(1, 10)}" style="width:{w}px"></div>')
    if kind == "area":
        return f'<div class="field-row-stacked">{lab}<textarea data-ruolo="campo" id="{i}" rows="2" style="width:{w + 80}px"></textarea></div>'
    return '<div class="field-row">' + "".join(f'<button data-ruolo="pulsante">{html.escape(b)}</button>'
                                                for b in r.sample(BUTTONS, r.randint(1, 3))) + "</div>"


def page(r: random.Random, theme: str) -> tuple[str, int, int]:
    width, height = r.choice([(640, 480), (800, 600), (720, 540), (900, 620)])
    css = f'<link rel="stylesheet" href="{(DATA / CSS[theme]).as_uri()}">' if CSS[theme] else ""
    style = TERMINAL if theme == "terminale" else (
        "body{margin:0;font:13px 'Segoe UI',sans-serif;background:#f0f0f0}" if theme == "nudo" else "body{margin:0}")
    title = html.escape(r.choice(["Gestione clienti", "Prima nota", "Configurazione", "Anagrafica articoli",
                                   "Ordini fornitori", "Connessione al server", "Stampa documenti"]))
    parts = [f'<div class="title-bar"><div class="title-bar-text" data-ruolo="testo">{title}</div>'
             '<div class="title-bar-controls"><button data-ruolo="pulsante" aria-label="Minimize"></button>'
             '<button data-ruolo="pulsante" aria-label="Maximize"></button>'
             '<button data-ruolo="pulsante" aria-label="Close"></button></div></div>']
    body = []
    if r.random() < 0.5:  # barra dei menu
        body.append('<div style="display:flex;gap:14px;padding:2px 4px">' + "".join(
            f'<span data-ruolo="menu">{html.escape(m)}</span>' for m in MENU[:r.randint(3, 6)]) + "</div>")
    tabs = r.random() < 0.5
    if tabs:
        names = r.sample(TABS, r.randint(2, 5))
        if theme == "win7":
            t = "".join(f'<button role="tab" data-ruolo="scheda"{" aria-selected=\"true\"" if k == 0 else ""}>{html.escape(s)}</button>'
                        for k, s in enumerate(names))
        else:
            t = "".join(f'<li role="tab" data-ruolo="scheda"{" aria-selected=\"true\"" if k == 0 else ""}><a href="#">{html.escape(s)}</a></li>'
                        for k, s in enumerate(names))
        body.append(f'<menu role="tablist">{t}</menu><div class="window" role="tabpanel"><div class="window-body">')
    left = ""
    if r.random() < 0.4:  # un elenco ad albero a sinistra
        voices = "".join(f'<li data-ruolo="voce">{html.escape(v)}</li>' for v in r.sample(VOICES, r.randint(4, 8)))
        left = f'<ul class="tree-view" style="width:150px;flex:none">{voices}</ul>'
    lines = "".join(control(r, theme, k) for k in range(r.randint(4, 9)))
    body.append(f'<div style="display:flex;gap:12px">{left}<div style="display:flex;flex-direction:column;gap:8px">{lines}</div></div>')
    if tabs:
        body.append("</div></div>")
    body.append('<div class="field-row" style="justify-content:flex-end;margin-top:12px">' + "".join(
        f'<button data-ruolo="pulsante">{html.escape(b)}</button>' for b in r.sample(["OK", "Annulla", "Applica", "Chiudi", "Aiuto"], r.randint(1, 3))) + "</div>")
    state = ""
    if r.random() < 0.5:
        state = '<div class="status-bar">' + "".join(
            f'<p class="status-bar-field" data-ruolo="testo">{html.escape(s)}</p>'
            for s in r.sample(["Pronto", "Utente: admin", "Record 1 di 245", "F1 Aiuto", "Connesso"], 2)) + "</div>"
    window = (f'<div class="window" style="width:{width}px;height:{height}px;box-sizing:border-box">'
                f'{"".join(parts)}<div class="window-body">{"".join(body)}</div>{state}</div>')
    # Dopo il disegno la pagina scrive dove sta ogni controllo (in un <pre> che --dump-dom riporta).
    script = """<script>window.addEventListener('load',()=>{document.fonts.ready.then(()=>{const out=[];
for(const e of document.querySelectorAll('[data-ruolo]')){let r=e.getBoundingClientRect();
if(e.dataset.ruolo==='testo'||e.dataset.ruolo==='voce'||e.dataset.ruolo==='menu'){const g=document.createRange();g.selectNodeContents(e);const t=g.getBoundingClientRect();if(t.width>2)r=t}
if(r.width<3||r.height<3)continue;out.push({bbox:[Math.round(r.left),Math.round(r.top),Math.round(r.right),
Math.round(r.bottom)],category:e.dataset.ruolo,nome:(e.innerText||e.value||e.getAttribute('aria-label')||'').trim().slice(0,60)})}
const p=document.createElement('pre');p.id='etichette';p.style.display='none';p.textContent=JSON.stringify(out);
document.body.appendChild(p)})})</script>"""
    return (f'<!doctype html><html><head><meta charset="utf-8">{css}<style>{style}</style></head>'
            f"<body>{window}{script}</body></html>", width, height)


def draw(f: Path, png: Path, w: int, h: int, profile: str) -> list[dict]:
    base = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
            f"--user-data-dir={profile}", f"--window-size={w},{h}", "--virtual-time-budget=3000",
            "--no-first-run", "--disable-extensions"]
    subprocess.run(base + [f"--screenshot={png}", f.as_uri()], capture_output=True, timeout=60)
    dom = subprocess.run(base + ["--dump-dom", f.as_uri()], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    m = re.search(r'<pre id="etichette"[^>]*>(.*?)</pre>', dom, re.S)
    if not m or not png.exists():
        return []
    return [e for e in json.loads(html.unescape(m.group(1)))
            if e["bbox"][2] <= w and e["bbox"][3] <= h and e["bbox"][0] >= 0 and e["bbox"][1] >= 0]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--per-tema", type=int, default=40)
    p.add_argument("--seme", type=int, default=1, dest='seed')
    p.add_argument("--temi", default=",".join(CSS))
    args = p.parse_args()
    r = random.Random(args.seed)
    jobs = []
    for theme in args.temi.split(","):
        for k in range(args.per_tema):
            text, w, h = page(r, theme)
            (DATA / "pagine" / theme).mkdir(parents=True, exist_ok=True)
            (DATA / "images" / theme).mkdir(parents=True, exist_ok=True)
            (DATA / "data" / theme).mkdir(parents=True, exist_ok=True)
            f = DATA / "pagine" / theme / f"{k:03d}.html"
            f.write_text(text, encoding="utf-8")
            jobs.append((theme, k, f, w, h))

    def one_job(work):
        theme, k, f, w, h = work
        with tempfile.TemporaryDirectory(prefix="grillo_edge_") as profile:
            png = DATA / "images" / theme / f"{k:03d}.png"
            el = draw(f, png, w, h, profile)
        if el:
            (DATA / "data" / theme / f"{k:03d}.json").write_text(json.dumps(el, ensure_ascii=False, indent=1), encoding="utf-8")
        return theme, k, len(el)

    with ThreadPoolExecutor(4) as ex:
        for theme, k, n in ex.map(one_job, jobs):
            if not n:
                print(f"  {theme} {k}: niente etichette")
    for theme in args.temi.split(","):
        print(f"{theme}: {len(list((DATA / 'data' / theme).glob('*.json')))} maschere")


if __name__ == "__main__":
    main()
