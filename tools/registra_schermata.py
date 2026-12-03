# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Registra la finestra in primo piano per il banco di prova della percezione.

    registra.bat [secondi] [nome]

Dopo il conto alla rovescia (5 secondi: il tempo di portare davanti la finestra) salva
in banco/schermate/<nome>/ quello che Grillo vede (controlli, testi, scritte lette con
l'OCR) e l'immagine della finestra. Le schermate restano sul PC (sono in .gitignore).
"""

import json
import os
import re
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import memory, ocr, screen  # noqa: E402
from grillo.config import ROOT  # noqa: E402

FOLDER = ROOT / "banco" / "schermate"


def main() -> None:
    wait = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    for i in range(wait, 0, -1):
        print(f"Porta davanti la finestra da registrare... {i}", end="\r", flush=True)
        time.sleep(1)
    snap = screen.capture()
    name = sys.argv[2] if len(sys.argv) > 2 else "__".join(
        [snap.app, memory.screen_title(snap.title) or "senza-titolo", time.strftime("%H%M%S")])
    folder = FOLDER / re.sub(r"[^\w.-]+", "-", name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "snapshot.json").write_text(json.dumps(snap.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    ocr.grab(snap.rect).save(folder / "schermata.png")
    kinds = Counter(c.kind for c in snap.controls)
    print(f"\nRegistrata «{snap.title}» ({snap.app}) in {folder.relative_to(ROOT)}")
    print(f"  {len(snap.controls)} elementi: " + ", ".join(f"{n} {k}" for k, n in kinds.most_common()))
    print(f"  {len(snap.texts)} testi" + (", letta con l'OCR" if snap.ocr else ""))


if __name__ == "__main__":
    main()
