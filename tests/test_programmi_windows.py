# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del nome del programma da un pid (moduli/programmi.py): un posto solo per il registro dei moduli,
la pagina web, le etichette e le regole del braille. Servono Windows; altrove si saltano."""

import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def programmi():
    from grillo.moduli import programmi  # importato davvero: se manca, la prova fallisce invece di saltare

    return programmi


def test_il_nome_del_processo_corrente(programmi):
    assert programmi.eseguibile(os.getpid()).endswith(".exe")
    assert programmi.nome(os.getpid()) == programmi.eseguibile(os.getpid()).removesuffix(".exe")


def test_un_pid_che_non_esiste_non_ha_nome(programmi):
    assert programmi.eseguibile(0) == "" and programmi.nome(0) == "" and programmi.della_finestra(0) == ""


def test_senza_exe_il_nome_resta_com_e(programmi, monkeypatch):
    monkeypatch.setattr(programmi, "_leggi", lambda pid: "soffice.bin")
    programmi._cache.clear()
    assert programmi.eseguibile(7) == "soffice.bin" and programmi.nome(7) == "soffice.bin"


def test_la_cache_non_cresce_oltre_tanti(programmi, monkeypatch):
    monkeypatch.setattr(programmi, "_leggi", lambda pid: f"p{pid}.exe")
    programmi._cache.clear()
    for pid in range(programmi.TANTI + 50):
        programmi.eseguibile(pid + 1)
    assert len(programmi._cache) <= programmi.TANTI + 1


def test_le_etichette_tengono_il_nome_con_exe(programmi, monkeypatch):
    from grillo import etichette

    monkeypatch.setattr(programmi, "_leggi", lambda pid: "msedge.exe")
    programmi._cache.clear()
    assert etichette.programma(9) == "msedge.exe"


def test_la_pagina_web_riconosce_il_browser_dal_nome(programmi, monkeypatch):
    from grillo import web
    monkeypatch.setattr(programmi, "della_finestra", lambda hwnd: "msedge" if hwnd == 1 else "teams")
    assert web.e_browser(1) and not web.e_browser(2)
