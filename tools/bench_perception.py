# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Perception bench: on the recorded screens (registra.bat) measures how much
Grillo sees and how well it recognizes the screens, without touching the screen.

    .venv\\Scripts\\python tools\\bench_perception.py

The cases are in banco/casi.json, for example:

  [{"schermata": "olk__posta-in-arrivo__101500",
    "trova": ["Chatta con Copilot", "Nuova mail"],
    "stessa_di": ["olk__posta-in-arrivo__110200"],
    "diversa_da": ["olk__copilot__101600"]}]

  trova       texts or controls that must appear among those read (icons included,
              once there is the icon detector)
  stessa_di   screens that the app map must recognize as the same
  diversa_da  screens that it must keep apart

Without cases it only shows what it sees in each recorded screen.
"""

import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import memory  # noqa: E402
from grillo.config import ROOT  # noqa: E402
from grillo.screen import Snapshot  # noqa: E402

BENCH = ROOT / "banco"


def load(name: str) -> Snapshot:
    return Snapshot.from_dict(json.loads((BENCH / "schermate" / name / "snapshot.json").read_text(encoding="utf-8")))


def main() -> None:
    folder = BENCH / "schermate"
    names = sorted(p.name for p in folder.iterdir() if (p / "snapshot.json").exists()) if folder.exists() else []
    if not names:
        print("No recorded screens: use registra.bat")
        return
    print(f"{len(names)} recorded screens\n")
    for n in names:
        s = load(n)
        kinds = Counter(c.kind for c in s.controls)
        print(f"  {n}: {len(s.controls)} elements ({', '.join(f'{v} {k}' for k, v in kinds.most_common(4))}), "
              f"{len(s.texts)} texts, {len(memory.features(s))} stable features{', OCR' if s.ocr else ''}")

    cases_file = BENCH / "casi.json"
    if not cases_file.exists():
        return
    cases = json.loads(cases_file.read_text(encoding="utf-8"))
    found = total = same_ok = same_n = diff_ok = diff_n = 0
    print()
    for case in cases:
        if case["schermata"] not in names:
            print(f"  ? {case['schermata']}: screen not recorded")
            continue
        snap = load(case["schermata"])
        names_seen = [c.name.lower() for c in snap.controls] + [t.lower() for t in snap.texts]
        for want in case.get("trova", []):
            total += 1
            if any(want.lower() in seen for seen in names_seen):
                found += 1
            else:
                print(f"  ✗ {case['schermata']}: cannot see «{want}»")
        for other, expect_same in [(o, True) for o in case.get("stessa_di", [])] + \
                                  [(o, False) for o in case.get("diversa_da", [])]:
            if other not in names:
                print(f"  ? {other}: screen not recorded")
                continue
            key_map = memory.AppMap(None)  # empty map, in memory only
            _, sid, _ = key_map.visit(snap)
            _, sid2 = key_map.recognize(load(other))
            ok = (sid2 == sid) == expect_same
            if expect_same:
                same_n, same_ok = same_n + 1, same_ok + ok
            else:
                diff_n, diff_ok = diff_n + 1, diff_ok + ok
            if not ok:
                what = "the same" if expect_same else "different"
                print(f"  ✗ {case['schermata']} and {other} should have been {what}")
    print()
    if total:
        print(f"Elements found:           {found}/{total} ({found / total:.0%})")
    if same_n:
        print(f"Same screen recognized: {same_ok}/{same_n}")
    if diff_n:
        print(f"Distinct screens:        {diff_ok}/{diff_n}")
    compare_ocr(cases, names)


def compare_ocr(cases: list[dict], names: list[str]) -> None:
    """Re-reads the recorded images with every OCR engine: how many expected texts it finds and in how long."""
    import time

    from PIL import Image

    from grillo import ocr

    print("\nOCR engines on the recorded images (only what is read from the pixels counts):")
    for engine in ("windows", "rapidocr"):
        hit = want_n = 0
        seconds = []
        for case in cases:
            png = BENCH / "schermate" / case["schermata"] / "schermata.png"
            if case["schermata"] not in names or not png.exists():
                continue
            img = Image.open(png)
            if not seconds:
                ocr.read_image(img, engine=engine)  # the first round loads the models
            t0 = time.monotonic()
            seen = [t.lower() for t, _ in ocr.read_image(img, engine=engine)]
            seconds.append(time.monotonic() - t0)
            for want in case.get("trova", []):
                want_n += 1
                hit += any(want.lower() in s for s in seen)
        if want_n:
            print(f"  {engine:9} {hit}/{want_n} ({hit / want_n:.0%}), {sum(seconds) / len(seconds):.2f}s per screen")


if __name__ == "__main__":
    main()
