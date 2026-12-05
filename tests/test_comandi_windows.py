# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei comandi del lettore: argomenti e spiegazioni della finestra «Comandi da tastiera».

Si lanciano su Windows (comandi importa tasti, che usa user32); altrove si saltano.
"""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("serve Windows", allow_module_level=True)

from grillo import comandi as c  # noqa: E402


def test_ogni_comando_ha_un_argomento():
    nei_rami = [m for _, metodi in c.CATEGORIE for m in metodi]
    assert sorted(nei_rami) == sorted(c.principali())  # tutti, una volta sola


def test_argomenti_con_nome_e_non_vuoti():
    nomi = [nome for nome, _ in c.CATEGORIE]
    assert len(nomi) == len(set(nomi)) and all(nome and metodi for nome, metodi in c.CATEGORIE)


def test_ogni_comando_ha_una_spiegazione():
    assert set(c.SPIEGAZIONI) == set(c.principali())
    for metodo, testo in c.SPIEGAZIONI.items():
        assert testo.strip() and testo.endswith("."), metodo


def test_argomento_di():
    assert c.argomento_di("leggi_titolo") == "Lettura"
    assert c.argomento_di("non_esiste") is None
