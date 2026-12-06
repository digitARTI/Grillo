# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Measures the element detectors (OCR and box proposals) on the GroundCUA sample
downloaded with tools\\download_groundcua.py, without touching the screen.

    .venv\\Scripts\\python tools\\bench_detectors.py [names...] [--part sviluppo|prova|tutto] [--max N] [--data pc]

Names: windows, rapidocr, rapidocr_det (OCR), grillo (grillo/detect.py, the one in use) and the
experimental detectors in tools\\detectors\\<name>.py,
each with a function propose(img: PIL.Image) -> list[(x1, y1, x2, y2)].
Without names it measures them all; "name+windows" measures the union with Windows OCR.

Metric: an annotated element is found if the center of a proposal falls inside it
(clicking there would hit it) and the proposal is no more than 4 times larger. Each proposal
counts for only one element, the smallest that contains it. It reports the recall on all
elements, on those Windows OCR does not find (the gap a detector must
cover) and on the icon-shaped ones, plus how many proposals hit nothing
(precision) and the time per screen. In GroundCUA almost every element has a
descriptive text, even icons ("close", "search"): that is why "without text" is not measured.

The screens are split into two fixed parts: "sviluppo" (development: the first of each app) to
tune the detectors and "prova" (test: the others) for the final judgment.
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

from cliflags import english  # noqa: E402

from grillo import ocr  # noqa: E402  (loads onnxruntime before WinRT)
from grillo.config import ROOT  # noqa: E402

DATA = ROOT / "banco" / "groundcua"
PROPOSERS = Path(__file__).parent / "detectors"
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
    """(elements found, proposals that hit no element)."""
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
    if name == "grillo":  # what Grillo uses (grillo/detect.py)
        from grillo import detect

        return detect.propose
    spec = importlib.util.spec_from_file_location(name, PROPOSERS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.propose


_detector = None


def _rapid_detector(img: Image.Image) -> list[Box]:
    """Only PP-OCRv5's text detector, without recognizing the letters."""
    global _detector
    import numpy as np

    if _detector is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        _detector = RapidOCR(params={"Det.ocr_version": OCRVersion.PPOCRV5, "Det.model_type": ModelType.MOBILE})
    res = _detector(np.asarray(img.convert("RGB"))[:, :, ::-1], use_det=True, use_cls=False, use_rec=False)
    boxes = res.boxes if res.boxes is not None else []
    return [(min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)) for q in boxes]


_CACHE = DATA / "_ocr_windows.json"  # Windows OCR texts per screen: computed once


_cache: dict | None = None


def _ocr_version() -> str:
    """Changes when grillo/ocr.py changes: the earlier OCR cache is no longer valid."""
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
    """Small and almost square: icons, checkboxes, buttons with a symbol."""
    w, h = b[2] - b[0], b[3] - b[1]
    return 6 <= w <= 64 and 6 <= h <= 64 and 0.6 <= w / max(h, 1) <= 1.6


def evaluate(name: str, data: list[tuple[Path, list[dict]]]) -> dict:
    """recall: elements found out of all; missed_ocr: found among those Windows OCR
    does not find (the gap to cover); icons: found among the icon-shaped elements."""
    fns = [load_proposer(p) for p in name.split("+")]
    tot = found = missed = missed_found = icons = icons_found = wasted = props_n = 0
    by_category: dict[str, list[int]] = {}
    seconds = []
    for png, anns in data:
        img = Image.open(png).convert("RGB")
        if not seconds:  # warm-up: the first round loads the models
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
    args = english(sys.argv[1:], {"--parte": "--part", "--dati": "--data"})
    part, limit = "sviluppo", 0
    if "--part" in args:
        part = args[args.index("--part") + 1]
        del args[args.index("--part"):args.index("--part") + 2]
    if "--max" in args:
        limit = int(args[args.index("--max") + 1])
        del args[args.index("--max"):args.index("--max") + 2]
    if "--data" in args:  # another collection in the same form, e.g. banco/pc (tools/collect_app.py)
        global DATA, _CACHE
        DATA = ROOT / "banco" / args[args.index("--data") + 1]
        _CACHE = DATA / "_ocr_windows.json"
        del args[args.index("--data"):args.index("--data") + 2]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    data = samples(part)[: limit or None]
    if not data:
        print("No screens: run tools\\download_groundcua.py first")
        return
    names = args or ["windows", "rapidocr_det"] + sorted(p.stem for p in PROPOSERS.glob("*.py") if p.stem != "__init__")
    results = [evaluate(n, data) for n in names]
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return
    print(f"{len(data)} screens ({part}), {results[0]['elementi']} annotated elements, "
          f"{results[0]['n_mancati_ocr']} missed by Windows OCR, {results[0]['n_icone']} icon-shaped\n")
    print(f"{'detector':30} {'recall':>9} {'OCR misses':>12} {'icons':>7} {'precision':>11} "
          f"{'proposals':>9} {'s/screen':>12}")
    for r in results:
        print(f"{r['nome']:30} {r['richiamo']:9.1%} {r['mancati_ocr']:12.1%} {r['icone']:7.1%} "
              f"{r['precisione']:11.1%} {r['proposte_medie']:9.0f} {r['secondi_medi']:12.2f}")


if __name__ == "__main__":
    main()
