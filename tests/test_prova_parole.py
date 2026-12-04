# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della parte senza voce di tools/prova_parole.py."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import prova_parole as p  # noqa: E402

VOCI = [{"scritto": "backup", "detto": "becap"}, {"scritto": "cloud", "detto": "claud"},
        {"scritto": "download", "detto": "daunlod"}]


def test_argomenti():
    assert p.argomenti([]) == ("", False)
    assert p.argomenti(["--elenco"]) == ("", True)
    assert p.argomenti(["--da", "Cloud"]) == ("cloud", False)


def test_argomento_sconosciuto():
    with pytest.raises(SystemExit):
        p.argomenti(["--boh"])


def test_da_dove_riprende_dalla_parola():
    assert p.da_dove(VOCI, "") == 0
    assert p.da_dove(VOCI, "cloud") == 1


def test_da_dove_parola_assente_riprende_dalla_successiva():
    assert p.da_dove(VOCI, "c") == 1
    assert p.da_dove(VOCI, "zzz") == 3


def test_elenco_stampa_tutte_le_voci(capsys):
    assert p.main(["--elenco"]) == 0
    righe = capsys.readouterr().out.strip().splitlines()
    assert "download -> daunlod" in righe
    assert len(righe) >= 500
