# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni cambiate dal lettore (rotore, tasti) con l'interfaccia aperta (Qt offscreen):
serve Windows, perché overlay.py carica user32.

Si lanciano su Windows (python -m pytest tests/test_impostazioni_cambiate_windows.py); altrove si saltano.
"""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def finestra(qapp, impostazioni_tmp):
    from grillo.interfaccia.finestra_impostazioni import FinestraImpostazioni

    ui = SimpleNamespace(pid={}, invia=lambda a, m: None, dici=lambda testo, grezzo=False: None,
                         impostazioni_cambiate=lambda chiavi: [])
    w = FinestraImpostazioni(ui)
    w.show()
    yield w
    w.close()
    w.deleteLater()


def test_il_messaggio_del_lettore_arriva_all_interfaccia(qapp):
    from grillo.interfaccia import Interfaccia

    chiamate = []
    finta = SimpleNamespace(overlay=None, impostazioni_da_fuori=chiamate.append)
    Interfaccia._messaggio(finta, {"t": "impostazioni_cambiate", "chiavi": ["lettore.velocita"]}, b"")
    assert chiamate == [["lettore.velocita"]]


def test_la_finestra_aperta_mostra_il_valore_del_lettore_e_non_lo_riscrive(finestra, impostazioni_tmp):
    from grillo import impostazioni
    from grillo.interfaccia import Interfaccia

    nucleo = impostazioni._apri()                  # l'altro processo, sullo stesso file
    nucleo.imposta("lettore.velocita", 5)          # dal rotore
    nucleo.imposta("tastiera.eco_caratteri", False)
    Interfaccia.impostazioni_da_fuori(SimpleNamespace(_finestre={"impostazioni": finestra}),
                                      ["lettore.velocita", "tastiera.eco_caratteri"])
    assert impostazioni_tmp.valore("lettore.velocita") == 5
    assert finestra.controlli["lettore.velocita"].value() == 5
    assert finestra.controlli["tastiera.eco_caratteri"].isChecked() is False
    finestra.applica()
    assert impostazioni._apri().valore("lettore.velocita") == 5


def test_senza_finestra_aperta_si_rilegge_e_basta(qapp, impostazioni_tmp):
    from grillo import impostazioni
    from grillo.interfaccia import Interfaccia

    impostazioni._apri().imposta("lettore.volume", 60)
    Interfaccia.impostazioni_da_fuori(SimpleNamespace(_finestre={}), ["lettore.volume"])
    assert impostazioni_tmp.valore("lettore.volume") == 60
