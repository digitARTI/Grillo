# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Mostra il disco del rotore senza Grillo: gira tra alcuni modi, prima in tema chiaro, poi scuro.

    .venv\\Scripts\\python tools\\demo_disc.py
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

from grillo import settings, overlay  # noqa: E402
from grillo.ui.disc import Disc  # noqa: E402

MODES = ["Velocità", "Volume", "Eco dei caratteri", "Eco delle parole", "Titoli", "Collegamenti"]
VALUES = ["3", "80", "attivo", "spento", "", ""]
STEP_MS = 900


def main() -> int:
    trial = "--prova" in sys.argv
    app = overlay.app()
    disc = Disc()
    app.setQuitOnLastWindowClosed(False)
    steps = []
    for theme in ("chiaro", "scuro"):
        steps.append(lambda t=theme: settings.SETTINGS.set("aspetto.tema", t))
        for i in range(len(MODES)):
            steps.append(lambda i=i: disc.display(MODES, i, VALUES[i]))
        steps.append(lambda: disc.touchpad(True))
    steps.append(lambda: disc.touchpad(False))
    steps.append(app.quit)
    for n, step in enumerate(steps):
        QTimer.singleShot(300 + n * STEP_MS, step)
    if trial:
        QTimer.singleShot(2000, app.quit)
    app.exec()
    return 0


if __name__ == "__main__":
    sys.exit(main())
