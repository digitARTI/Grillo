# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Shows Grillo's overlay in all its states, without a microphone or the model.

    .venv\\Scripts\\python tools\\demo_overlay.py              cycles through the states (clicks end up here)
    .venv\\Scripts\\python tools\\demo_overlay.py --background     with a colored background behind, for the glass
    .venv\\Scripts\\python tools\\demo_overlay.py --photo DIR   saves one image per state in DIR and exits

The theme follows Windows; to try both: set GRILLO_OVERLAY_THEME=light (or dark).
The overlay does not appear in Windows screenshots (it is excluded from captures): the images of
--photo are drawn by the overlay itself.
"""

import argparse

from cliflags import add_flag
import math
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

from grillo import overlay  # noqa: E402

ANSWER = ("Domani a Milano è previsto sole al mattino e qualche nuvola nel pomeriggio, con massime intorno "
          "ai 21 gradi. Perfetto per una passeggiata in centro o per un giro in bicicletta lungo i Navigli.")
STEPS = [
    ("avvio", lambda ov: ov.state("avvio")),
    ("pronto", lambda ov: (ov.state("idle"), ov.notice(ov.hint))),
    ("ascolto", lambda ov: ov.state("listening", "Ti ascolto...")),
    ("domanda", lambda ov: (ov.text("user", "Che tempo fa domani a Milano?"),
                            ov.state("thinking", "Trascrivo..."))),
    ("strumento", lambda ov: ov.state("thinking", "Apri web...")),
    ("risposta", lambda ov: (ov.text("grillo", ANSWER), ov.state("speaking"))),
    ("conferma", lambda ov: (ov.state("confirm", "Chiudo Microsoft Excel"),
                             ov.confirm("Chiudo «Microsoft Excel - Ore marzo.xlsx»: se ci sono modifiche non "
                                        "salvate, Excel chiederà se salvarle.", 30))),
    ("errore", lambda ov: ov.state("error", "Il mio cervello non risponde, riprova tra poco")),
    ("scollegata", lambda ov: (ov.state("off"), ov.notice("Scheda scollegata: chiudo tra 8 secondi"))),
]


class Backdrop(QWidget):
    """A colored background with some text, to see the glass blur."""

    def paintEvent(self, _):
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width(), 0)
        for i, c in enumerate(["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#0a84ff", "#5e5ce6", "#af52de"]):
            g.setColorAt(i / 6, QColor(c))
        p.fillRect(self.rect(), g)
        p.setPen(QColor("#111"))
        p.setFont(QFont("Segoe UI", 18, QFont.Bold))
        for y in range(30, self.height(), 36):
            p.drawText(12, y, "Testo dietro il vetro di Grillo  0123456789  " * 2)


def levels(ov: overlay.Overlay, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        t = time.time()
        ov.level(55 + 40 * math.sin(t * 9) * math.sin(t * 2.3))
        time.sleep(0.06)


def main() -> None:
    parser = argparse.ArgumentParser()
    add_flag(parser, "--background", "--sfondo", action="store_true", help="colored background behind the overlay")
    add_flag(parser, "--photo", "--foto", type=Path, help="folder where to save an image per state", dest='photo')
    add_flag(parser, "--seconds", "--secondi", type=float, default=4, help="duration of each state", dest='seconds')
    args = parser.parse_args()

    app = overlay.app()
    ov = overlay.Overlay(on_event=lambda ev: print("event:", ev))
    if args.sfondo or args.photo:
        x, edge, _ = ov._anchor
        back = Backdrop(None, Qt.FramelessWindowHint | Qt.Tool)
        back.setGeometry(x - 120, edge - 330, overlay.WIDTH + 240, 360)
        back.show()
    ov.show()

    if args.photo:
        args.photo.mkdir(parents=True, exist_ok=True)
        queue = list(STEPS)

        def shoot_next():
            if not queue:
                app.quit()
                return
            name, step = queue.pop(0)
            step(ov)
            ov.level(70)
            # time to redraw and rebuild the glass, then the photo
            QTimer.singleShot(900, lambda: (ov.grab().save(str(args.photo / f"{name}.png")), shoot_next()))

        QTimer.singleShot(800, shoot_next)
    else:
        def cycle():
            while True:
                for name, step in STEPS:
                    print(name)
                    step(ov)
                    if name in ("ascolto", "risposta"):
                        levels(ov, args.seconds)
                    else:
                        time.sleep(args.seconds)

        threading.Thread(target=cycle, daemon=True).start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
