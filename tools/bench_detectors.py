# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Misura i rilevatori di elementi (OCR e proposte di riquadri) sul campione di GroundCUA
scaricato con tools\\download_groundcua.py, senza toccare lo schermo.

    .venv\\Scripts\\python tools\\bench_detectors.py [nomi...] [--parte sviluppo|prova|tutto] [--max N] [--dati pc]

Nomi: windows, rapidocr, rapidocr_det (OCR), grillo (grillo/detect.py, quello in uso) e i
rilevatori sperimentali in tools\\rilevatori\\<nome>.py,
ognuno con una funzione propose(img: PIL.Image) -> list[(x1, y1, x2, y2)].
Senza nomi li misura tutti; "nome+windows" misura l'unione con l'OCR di Windows.

Metrica: un elemento annotato è trovato se il centro di una proposta cade dentro di lui
(cliccare lì lo colpirebbe) e la proposta non è più di 4 volte più grande. Ogni proposta
vale per un solo elemento, il più piccolo che la contiene. Riporta il richiamo su tutti
gli elementi, su quelli che l'OCR di Windows non trova (il buco che un rilevatore deve
coprire) e su quelli a forma di icona, più quante proposte non colpiscono nulla
(precisione) e il tempo per schermata. In GroundCUA quasi ogni elemento ha un testo
descrittivo, anche le icone ("close", "search"): per questo non si misura "senza testo".

Le schermate sono divise in due parti fisse: "sviluppo" (la prima di ogni app) per
mettere a punto i rilevatori e "prova" (le altre) per il giudizio finale.
"""

import importlib.util
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image  # noqa: E402

from grillo import ocr  # noqa: E402  (carica onnxruntime prima di WinRT)
from grillo.config import ROOT  # noqa: E402

DATA = ROOT / "banco" / "groundcua"
PROPOSERS = Path(__file__).parent / "rilevatori"
MAX_RATIO = 4.0

Box = tuple[float, float, float, float]


def samples(part: str) -> list[tuple[Path, list[dict]]]:
    out = []
    for app_dir in sorted((DATA / "data").iterdir()) if (DATA / "data").exists() else []:
        for i, j in enumerate(sorted(app_dir.glob("*.json"))):
            if part != "tutto" and (part == "sviluppo") != (i == 0):
                continue
            png = DATA / "images" / app_dir.name / (j.stem + ".png")
            if png.exists():
                out.append((png, json.loads(j.read_text(encoding="utf-8"))))
    return out


def _area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def match(gt: list[Box], props: list[Box]) -> tuple[set[int], int]:
    """(elementi trovati, proposte che non colpiscono nessun elemento)."""
    found, wasted = set(), 0
    for p in props:
        cx, cy = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
        inside = [i for i, g in enumerate(gt) if g[0] <= cx <= g[2] and g[1] <= cy <= g[3]
                  and _area(p) <= MAX_RATIO * max(_area(g), 1)]
        if not inside:
            wasted += 1
            continue
        found.add(min(inside, key=lambda i: _area(gt[i])))
    return found, wasted


def load_proposer(name: str):
    if name in ("windows", "rapidocr"):
        return lambda img: [b for _, b in ocr.read_image(img, engine=name)]
    if name == "rapidocr_det":
        return _rapid_detector
    if name == "grillo":  # quello che usa Grillo (grillo/detect.py)
        from grillo import detect

        return detect.propose
    spec = importlib.util.spec_from_file_location(name, PROPOSERS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.propose


_detector = None


def _rapid_detector(img: Image.Image) -> list[Box]:
    """Solo il rilevatore di testo di PP-OCRv5, senza riconoscere le lettere."""
    global _detector
    import numpy as np

    if _detector is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        _detector = RapidOCR(params={"Det.ocr_version": OCRVersion.PPOCRV5, "Det.model_type": ModelType.MOBILE})
    res = _detector(np.asarray(img.convert("RGB"))[:, :, ::-1], use_det=True, use_cls=False, use_rec=False)
    boxes = res.boxes if res.boxes is not None else []
    return [(min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)) for q in boxes]


_CACHE = DATA / "_ocr_windows.json"  # scritte dell'OCR di Windows per schermata: si calcolano una volta


_cache: dict | None = None


def _ocr_version() -> str:
    """Cambia quando cambia grillo/ocr.py: la cache dell'OCR di prima non vale più."""
    import hashlib

    return hashlib.sha1((ROOT / "grillo" / "ocr.py").read_bytes()).hexdigest()[:12]


def windows_boxes(png: Path, img: Image.Image) -> list[Box]:
    global _cache
    if _cache is None:
        _cache = json.loads(_CACHE.read_text(encoding="utf-8")) if _CACHE.exists() else {}
        if _cache.get("_versione") != _ocr_version():
            _cache = {"_versione": _ocr_version()}
    cache = _cache
    key = str(png.relative_to(DATA))
    if key not in cache:
        cache[key] = [list(b) for _, b in ocr.read_image(img, engine="windows")]
        tmp = _CACHE.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(cache), encoding="utf-8")
        tmp.replace(_CACHE)
    return [tuple(b) for b in cache[key]]


def icon_like(b: Box) -> bool:
    """Piccolo e quasi quadrato: icone, caselle, pulsanti con un simbolo."""
    w, h = b[2] - b[0], b[3] - b[1]
    return 6 <= w <= 64 and 6 <= h <= 64 and 0.6 <= w / max(h, 1) <= 1.6


def evaluate(name: str, data: list[tuple[Path, list[dict]]]) -> dict:
    """richiamo: elementi trovati su tutti; mancati_ocr: trovati tra quelli che l'OCR di Windows
    non trova (il buco da coprire); icone: trovati tra gli elementi a forma di icona."""
    fns = [load_proposer(p) for p in name.split("+")]
    tot = found = missed = missed_found = icons = icons_found = wasted = props_n = 0
    by_category: dict[str, list[int]] = {}
    seconds = []
    for png, anns in data:
        img = Image.open(png).convert("RGB")
        if not seconds:  # riscaldamento: il primo giro carica i modelli
            for fn in fns:
                fn(img)
        t0 = time.monotonic()
        props = [tuple(b) for fn in fns for b in fn(img)]
        seconds.append(time.monotonic() - t0)
        gt = [tuple(a["bbox"]) for a in anns]
        hit, w = match(gt, props)
        ocr_hit, _ = match(gt, windows_boxes(png, img))
        tot += len(gt)
        found += len(hit)
        wasted += w
        props_n += len(props)
        for i, a in enumerate(anns):
            cat = a.get("category") or "?"
            by_category.setdefault(cat, [0, 0])
            by_category[cat][1] += 1
            by_category[cat][0] += i in hit
            if i not in ocr_hit:
                missed += 1
                missed_found += i in hit
            if icon_like(gt[i]):
                icons += 1
                icons_found += i in hit
    return {"nome": name, "schermate": len(data), "elementi": tot,
            "richiamo": found / max(tot, 1),
            "mancati_ocr": missed_found / max(missed, 1), "n_mancati_ocr": missed,
            "icone": icons_found / max(icons, 1), "n_icone": icons,
            "precisione": 1 - wasted / max(props_n, 1), "proposte_medie": props_n / max(len(data), 1),
            "secondi_medi": statistics.mean(seconds) if seconds else 0,
            "per_categoria": {k: round(v[0] / v[1], 3) for k, v in sorted(by_category.items())}}


def main() -> None:
    args = sys.argv[1:]
    part, limit = "sviluppo", 0
    if "--parte" in args:
        part = args[args.index("--parte") + 1]
        del args[args.index("--parte"):args.index("--parte") + 2]
    if "--max" in args:
        limit = int(args[args.index("--max") + 1])
        del args[args.index("--max"):args.index("--max") + 2]
    if "--dati" in args:  # un'altra raccolta nella stessa forma, es. banco/pc (tools/raccogli_app.py)
        global DATA, _CACHE
        DATA = ROOT / "banco" / args[args.index("--dati") + 1]
        _CACHE = DATA / "_ocr_windows.json"
        del args[args.index("--dati"):args.index("--dati") + 2]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    data = samples(part)[: limit or None]
    if not data:
        print("Nessuna schermata: lancia prima tools\\download_groundcua.py")
        return
    names = args or ["windows", "rapidocr_det"] + sorted(p.stem for p in PROPOSERS.glob("*.py") if p.stem != "__init__")
    results = [evaluate(n, data) for n in names]
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return
    print(f"{len(data)} schermate ({part}), {results[0]['elementi']} elementi annotati, "
          f"{results[0]['n_mancati_ocr']} mancati dall'OCR di Windows, {results[0]['n_icone']} a forma di icona\n")
    print(f"{'rilevatore':30} {'richiamo':>9} {'mancati OCR':>12} {'icone':>7} {'precisione':>11} "
          f"{'proposte':>9} {'s/schermata':>12}")
    for r in results:
        print(f"{r['nome']:30} {r['richiamo']:9.1%} {r['mancati_ocr']:12.1%} {r['icone']:7.1%} "
              f"{r['precisione']:11.1%} {r['proposte_medie']:9.0f} {r['secondi_medi']:12.2f}")


if __name__ == "__main__":
    main()
