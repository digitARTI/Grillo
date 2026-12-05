# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo dei programmi Java (Swing, AWT): Windows ne vede solo la cornice, il resto si chiede al ponte di
Java (grillo/java.py, che il lettore crea e tiene in `lettore.java`).

Vale per gli elementi la cui classe comincia con «SunAwt», in qualsiasi processo (java.exe, javaw.exe o
l'eseguibile del programma). Quando il ponte non ha risposto (spento, appena partito) l'elemento resta la
cornice di Windows, senza «java», e per il testo e la barra vale il predefinito, come per tutti."""

import time

from . import Modulo

SI_PRESENTA = 3.0  # secondi che il ponte di Java può metterci, appena caricato, a conoscere i programmi aperti


class ModuloJava(Modulo):
    nome = "java"
    classi = ("SunAwt",)

    def vale_per(self, d: dict) -> bool:
        # La cornice che vede Windows (SunAwt...), oppure un elemento che il ponte ha già descritto (classe
        # «Java», vedi java.descrizione): è quello che il lettore annuncia quando il ponte risponde.
        return bool(d.get("java")) or super().vale_per(d)

    def focus_ora(self, d: dict, finestra: int) -> dict | None:
        """L'elemento che ha il focus per Java; se il ponte è appena partito e non sa ancora rispondere, la
        cornice e un'altra occhiata tra poco."""
        ponte = self.l.java
        dentro = ponte.focus_ora(d.get("hwnd") or finestra)
        if dentro:
            return dentro
        if ponte.pronto_da and time.perf_counter() - ponte.pronto_da < SI_PRESENTA:
            self.l._verifica = time.perf_counter() + 0.3
        return d

    def menu_aperto(self, ultimo: dict | None) -> bool:
        # Anche con un menu di Java aperto il focus, per Java, resta dov'era: vale la voce detta.
        if ultimo and ultimo.get("menu_java") and self.l.java.menu_aperto():
            return True
        return super().menu_aperto(ultimo)

    def testo_al_cursore(self, d: dict, unita: int) -> str | None:
        if d.get("java"):
            return self.l.java.testo_al_cursore(unita)
        return super().testo_al_cursore(d, unita)

    def segue_cursore_barra(self, d: dict) -> bool:
        return not d.get("java") and super().segue_cursore_barra(d)
