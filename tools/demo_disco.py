# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Mostra il disco del rotore senza Grillo: gira tra alcuni modi, prima in tema chiaro, poi scuro.

    .venv\\Scripts\\python tools\\demo_disco.py
    ... --prova     esce da solo dopo 2 secondi (per controllare che parta, anche con Qt offscreen)

In mezzo mostra anche l'etichetta «Rotore» della modalità touchpad.
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("GRILLO_IMPOSTAZIONI", str(Path(tempfile.mkdtemp(prefix="grillo-disco-")) / "impostazioni.json"))

from PySide6.QtCore import QTimer  # noqa: E402

from grillo import impostazioni, overlay  # noqa: E402
from grillo.interfaccia.disco import Disco  # noqa: E402

MODI = ["Velocità", "Volume", "Eco dei caratteri", "Eco delle parole", "Titoli", "Collegamenti"]
VALORI = ["3", "80", "attivo", "spento", "", ""]
PASSO_MS = 900


def main() -> int:
    prova = "--prova" in sys.argv
    app = overlay.app()
    disco = Disco()
    app.setQuitOnLastWindowClosed(False)
    passi = []
    for tema in ("chiaro", "scuro"):
        passi.append(lambda t=tema: impostazioni.IMPOSTAZIONI.imposta("aspetto.tema", t))
        for i in range(len(MODI)):
            passi.append(lambda i=i: disco.mostra(MODI, i, VALORI[i]))
        passi.append(lambda: disco.touchpad(True))
    passi.append(lambda: disco.touchpad(False))
    passi.append(app.quit)
    for n, passo in enumerate(passi):
        QTimer.singleShot(300 + n * PASSO_MS, passo)
    if prova:
        QTimer.singleShot(2000, app.quit)
    app.exec()
    return 0


if __name__ == "__main__":
    sys.exit(main())
