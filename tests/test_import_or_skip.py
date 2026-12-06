# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La regola di conftest.importa_o_salta: un modulo di Grillo che non si carica fa fallire la prova; una
libreria esterna che manca (PySide6, Pillow) la fa saltare. Senza, su GitHub un errore dentro Grillo
diventava uno «skip» e le prove restavano verdi."""

import sys
import types

import pytest

from conftest import import_or_skip


def test_a_missing_external_library_skips():
    with pytest.raises(pytest.skip.Exception):
        import_or_skip("libreria_che_non_esiste_davvero")


def test_a_grillo_module_that_does_not_load_fails(monkeypatch):
    broken = types.ModuleType("grillo.rotto_per_prova")

    def load(name, *a, **k):
        raise ImportError("cannot import name 'manca' from 'grillo.rotto_per_prova'", name="grillo.rotto_per_prova")

    monkeypatch.setitem(sys.modules, "grillo.rotto_per_prova", broken)
    monkeypatch.setattr("importlib.import_module", load)
    with pytest.raises(ImportError):
        import_or_skip("grillo.rotto_per_prova")


def test_a_grillo_module_needing_a_missing_library_skips(monkeypatch):
    def load(name, *a, **k):
        raise ModuleNotFoundError("No module named 'PIL'", name="PIL")

    monkeypatch.setattr("importlib.import_module", load)
    with pytest.raises(pytest.skip.Exception):
        import_or_skip("grillo.overlay")


def test_a_grillo_module_that_loads_is_returned():
    assert import_or_skip("grillo.app_modules").__name__ == "grillo.app_modules"
