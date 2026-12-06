# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo dei programmi Java (Swing, AWT): Windows ne vede solo la cornice, il resto si chiede al ponte di
Java (grillo/java.py, che il lettore crea e tiene in `lettore.java`).

Vale per gli elementi la cui classe comincia con «SunAwt», in qualsiasi processo (java.exe, javaw.exe o
l'eseguibile del programma). Quando il ponte non ha risposto (spento, appena partito) l'elemento resta la
cornice di Windows, senza «java», e per il testo e la barra vale il predefinito, come per tutti."""

import time

from . import Module

BRIDGE_STARTUP = 3.0  # secondi che il ponte di Java può metterci, appena caricato, a conoscere i programmi aperti


class JavaModule(Module):
    name = "java"
    classes = ("SunAwt",)

    def applies_to(self, d: dict) -> bool:
        # La cornice che vede Windows (SunAwt...), oppure un elemento che il ponte ha già descritto (classe
        # «Java», vedi java.descrizione): è quello che il lettore annuncia quando il ponte risponde.
        return bool(d.get("java")) or super().applies_to(d)

    def focus_now(self, d: dict, window: int) -> dict | None:
        """L'elemento che ha il focus per Java; se il ponte è appena partito e non sa ancora rispondere, la
        cornice e un'altra occhiata tra poco."""
        bridge = self.l.java
        inside = bridge.focus_now(d.get("hwnd") or window)
        if inside:
            return inside
        if bridge.ready_since and time.perf_counter() - bridge.ready_since < BRIDGE_STARTUP:
            self.l._verify = time.perf_counter() + 0.3
        return d

    def menu_open(self, last: dict | None) -> bool:
        # Anche con un menu di Java aperto il focus, per Java, resta dov'era: vale la voce detta.
        if last and last.get("menu_java") and self.l.java.menu_open():
            return True
        return super().menu_open(last)

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        if d.get("java"):
            return self.l.java.text_at_cursor(unit)
        return super().text_at_cursor(d, unit)

    def follows_bar_cursor(self, d: dict) -> bool:
        return not d.get("java") and super().follows_bar_cursor(d)
