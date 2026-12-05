# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei moduli per programma dentro il lettore: il lettore chiede al modulo, e i moduli Java e web fanno
quello che il lettore faceva prima da sé. Servono Windows; altrove si saltano."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

CORNICE = {"nome": "audit-grillo swing", "tipo": 50032, "classe": "SunAwtFrame", "rect": (0, 0, 400, 500), "hwnd": 77,
           "pid": 5, "abilitato": True}
CASELLA_JAVA = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
                "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}


@pytest.fixture
def lettore():
    from grillo import lettore  # importato davvero: se si rompe, la prova fallisce invece di saltare

    return lettore


@pytest.fixture
def moduli():
    from grillo import moduli

    return moduli


def _finto(moduli, programma=""):
    """Quanto basta di un lettore per i moduli: il ponte di Java e la pagina web finti."""
    f = SimpleNamespace(java=SimpleNamespace(focus_ora=lambda hwnd: None, menu_aperto=lambda: False, pronto_da=0.0,
                                             testo_al_cursore=lambda unita: "dal ponte"),
                        _verifica=0.0)
    f.moduli = moduli.Registro.di_serie(f, nome_finestra=lambda h: programma)
    f.modulo = f.moduli.predefinito
    return f


# --- Java ---------------------------------------------------------------------------------------

def test_la_cornice_di_java_sceglie_il_modulo_java(moduli):
    f = _finto(moduli)
    assert f.moduli.per(CORNICE, 0).nome == "java"
    assert f.moduli.per({"classe": "Edit"}, 0).nome == "predefinito"


def test_il_modulo_java_chiede_al_ponte_chi_ha_il_focus(moduli):
    f = _finto(moduli)
    chieste = []
    f.java.focus_ora = lambda hwnd: chieste.append(hwnd) or dict(CASELLA_JAVA)
    assert f.moduli.per(CORNICE, 0).focus_ora(dict(CORNICE))["nome"] == "Accetto la prova" and chieste == [77]


def test_con_il_ponte_appena_partito_e_muto_si_torna_a_guardare(moduli):
    f = _finto(moduli)
    f.java.pronto_da = time.perf_counter()
    assert f.moduli.per(CORNICE, 0).focus_ora(dict(CORNICE))["tipo"] == 50032 and f._verifica > 0


def test_senza_ponte_il_cursore_si_legge_come_sempre(moduli, lettore, monkeypatch):
    f = _finto(moduli)
    java = f.moduli.per(CORNICE, 0)
    monkeypatch.setattr(lettore.eventi, "testo_al_cursore", lambda unita: "da UI Automation")
    assert java.testo_al_cursore({"tipo": 50004}, 1) == "da UI Automation"
    assert java.testo_al_cursore({"tipo": 50004, "java": True}, 1) == "dal ponte"


def test_la_barra_non_segue_il_cursore_di_java(moduli):
    java = _finto(moduli).moduli.per(CORNICE, 0)
    assert not java.segue_cursore_barra({"tipo": 50004, "java": True})
    assert java.segue_cursore_barra({"tipo": 50004})


def test_con_un_menu_di_java_aperto_vale_la_voce_detta(moduli):
    f = _finto(moduli)
    java = f.moduli.per(CORNICE, 0)
    assert not java.menu_aperto({"menu_java": True})
    f.java.menu_aperto = lambda: True
    assert java.menu_aperto({"menu_java": True}) and not java.menu_aperto({"tipo": 50000})


# --- il lettore chiede al modulo ----------------------------------------------------------------------

class Finto:
    """Un modulo che risponde in modo riconoscibile, per vedere che il lettore chiede proprio a lui."""

    def __init__(self, moduli, **risposte):
        self.m = type("ModuloFinto", (moduli.Modulo,), {"nome": "finto", "classi": ("Finta",)})(None)
        for nome, valore in risposte.items():
            setattr(self.m, nome, valore)


def test_il_lettore_chiede_il_focus_al_modulo_dell_elemento(lettore, moduli, monkeypatch):
    finto = Finto(moduli, focus_ora=lambda d: {"nome": "dal modulo"}).m
    f = SimpleNamespace(moduli=moduli.Registro([finto], moduli.Modulo(None), lambda h: ""))
    monkeypatch.setattr(lettore.eventi, "focus_ora", lambda: {"classe": "FintaClasse"})
    assert lettore.Lettore._focus_ora(f) == {"nome": "dal modulo"}


def test_la_barra_segue_il_cursore_se_lo_dice_il_modulo(lettore_finto, moduli):
    fatti = []
    lettore_finto._riga_e_selezione_al_braille = lambda: fatti.append(1)
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.modulo = Finto(moduli, segue_cursore_barra=lambda d: False).m
    lettore_finto._cursore_barra(0.0)
    assert fatti == []
    lettore_finto.modulo = moduli.Modulo(None)
    lettore_finto._cursore_barra(0.0)
    assert fatti == [1]
