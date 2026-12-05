# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The settings window in Italian and in English (Qt offscreen): labels, buttons, choices and the
Piper voice rows. Needs Windows (overlay.py loads user32) and PySide6; skipped elsewhere."""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def apri(qapp, impostazioni_tmp):
    from grillo import i18n
    from grillo.interfaccia.finestra_impostazioni import FinestraImpostazioni

    aperte = []

    def apri(lingua: str):
        i18n.set_language(lingua)
        ui = SimpleNamespace(pid={}, invia=lambda a, m: None, dici=lambda testo, grezzo=False: None,
                             impostazioni_cambiate=lambda chiavi: [])
        w = FinestraImpostazioni(ui)
        aperte.append(w)
        return w

    yield apri
    i18n.set_language("it")
    for w in aperte:
        w.close()
        w.deleteLater()


def _scelte(combo):
    return [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]


@pytest.mark.parametrize("lingua, attesi", [
    ("it", {"titolo": "Impostazioni di Grillo", "categoria": "Generale", "lettore": "Avvia il lettore di schermo",
            "annulla": "Annulla", "automatica": "Automatica (lingua di Windows)"}),
    ("en", {"titolo": "Grillo settings", "categoria": "General", "lettore": "Start the screen reader",
            "annulla": "Cancel", "automatica": "Automatic (Windows language)"}),
])
def test_testi_nella_lingua_di_grillo(apri, lingua, attesi):
    from PySide6.QtWidgets import QDialogButtonBox

    w = apri(lingua)
    assert w.windowTitle() == attesi["titolo"]
    assert w.categorie.item(0).text() == attesi["categoria"]
    assert w.controlli["generale.avvia_lettore"].text() == attesi["lettore"]
    assert w.controlli["generale.avvia_lettore"].accessibleName() == attesi["lettore"]
    pulsanti = w.findChild(QDialogButtonBox)
    assert pulsanti.button(QDialogButtonBox.Cancel).text() == attesi["annulla"]
    assert pulsanti.button(QDialogButtonBox.Ok).text() == "OK"
    # «English» e «Italiano» restano nella loro lingua; i valori salvati non cambiano.
    assert _scelte(w.controlli["general.language"]) == [(attesi["automatica"], "auto"), ("English", "en"),
                                                         ("Italiano", "it")]


@pytest.mark.parametrize("lingua, prima", [
    ("it", "Come la voce Piper dell'assistente (xx_XX-nessuna-low)"),
    ("en", "Same as the assistant Piper voice (xx_XX-nessuna-low)"),
])
def test_voce_piper_dell_assistente_senza_non_installata(apri, impostazioni_tmp, lingua, prima):
    """La voce dell'assistente che non c'è sul PC si dice con il suo nome, senza «(non installata)», in tutte
    e due le lingue: il nome viene dalla voce, non togliendo il testo dalla riga dell'elenco."""
    impostazioni_tmp.imposta("assistente.voce_piper", "xx_XX-nessuna-low")
    w = apri(lingua)
    righe = _scelte(w.controlli["lettore.voce_piper"])
    assert righe[0] == (prima, "")
    # Nell'elenco dell'assistente la stessa voce ha invece il segno, per chi la sceglie.
    assistente = dict((d, t) for t, d in _scelte(w.controlli["assistente.voce_piper"]))
    assert assistente["xx_XX-nessuna-low"] != "xx_XX-nessuna-low"
