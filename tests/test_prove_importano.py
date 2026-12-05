# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La regola di conftest.importa_o_salta: un modulo di Grillo che non si carica fa fallire la prova; una
libreria esterna che manca (PySide6, Pillow) la fa saltare. Senza, su GitHub un errore dentro Grillo
diventava uno «skip» e le prove restavano verdi."""

import sys
import types

import pytest

from conftest import importa_o_salta


def test_una_libreria_esterna_che_manca_fa_saltare():
    with pytest.raises(pytest.skip.Exception):
        importa_o_salta("libreria_che_non_esiste_davvero")


def test_un_modulo_di_grillo_che_non_si_carica_fa_fallire(monkeypatch):
    rotto = types.ModuleType("grillo.rotto_per_prova")

    def carica(nome, *a, **k):
        raise ImportError("cannot import name 'manca' from 'grillo.rotto_per_prova'", name="grillo.rotto_per_prova")

    monkeypatch.setitem(sys.modules, "grillo.rotto_per_prova", rotto)
    monkeypatch.setattr("importlib.import_module", carica)
    with pytest.raises(ImportError):
        importa_o_salta("grillo.rotto_per_prova")


def test_un_modulo_di_grillo_che_vuole_una_libreria_esterna_che_manca_fa_saltare(monkeypatch):
    def carica(nome, *a, **k):
        raise ModuleNotFoundError("No module named 'PIL'", name="PIL")

    monkeypatch.setattr("importlib.import_module", carica)
    with pytest.raises(pytest.skip.Exception):
        importa_o_salta("grillo.overlay")


def test_un_modulo_di_grillo_che_si_carica_si_restituisce():
    assert importa_o_salta("grillo.moduli").__name__ == "grillo.moduli"
