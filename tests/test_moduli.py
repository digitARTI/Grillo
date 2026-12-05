# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del registro dei moduli per programma (grillo/moduli): quale modulo vale per un elemento, e cosa fa
il modulo predefinito. Girano ovunque: il registro non carica niente di Windows finché non serve."""

from grillo.moduli import Modulo, Registro


class Java(Modulo):
    nome, classi = "java", ("SunAwt",)


class Web(Modulo):
    nome, programmi = "web", frozenset({"msedge", "chrome"})


def registro(programma=""):
    chiesti = []

    def nome_finestra(h):
        chiesti.append(h)
        return programma

    r = Registro([Java(None), Web(None)], Modulo(None), nome_finestra)
    r.chiesti = chiesti
    return r


def test_senza_niente_vale_il_predefinito():
    assert registro().per({"classe": "Edit"}, 1).nome == "predefinito"
    assert registro().per(None, 0).nome == "predefinito"


def test_la_classe_dell_elemento_sceglie_java_in_qualsiasi_programma():
    assert registro("javaw").per({"classe": "SunAwtFrame"}, 1).nome == "java"
    assert registro("msedge").per({"classe": "SunAwtCanvas"}, 1).nome == "java"   # la classe vince


def test_il_programma_della_finestra_sceglie_il_web():
    assert registro("msedge").per({"classe": "Chrome_RenderWidgetHostHWND"}, 1).nome == "web"
    assert registro("teams").per({"classe": "Chrome_RenderWidgetHostHWND"}, 1).nome == "predefinito"


def test_il_programma_si_chiede_una_volta_e_solo_se_serve():
    r = registro("msedge")
    r.per({"classe": "SunAwtFrame"}, 5)
    assert r.chiesti == []                       # deciso dalla classe: il processo non serve
    r.per({"classe": "Edit"}, 5)
    assert r.chiesti == [5]


def test_il_predefinito_si_trova_nel_registro():
    r = registro()
    assert r.predefinito.nome == "predefinito"


def test_predefinito_si_scrive_e_legge_al_cursore():
    m = Modulo(None)
    assert m.si_scrive({"tipo": 50004}) and m.legge_al_cursore({"tipo": 50030})
    assert m.si_scrive({"paragrafo": True}) and not m.legge_al_cursore({"paragrafo": True})
    assert not m.si_scrive({"tipo": 50000}) and not m.legge_al_cursore({"tipo": 50000})


def test_predefinito_la_barra_segue_il_cursore_dove_si_scrive_ma_non_nelle_password():
    m = Modulo(None)
    assert m.segue_cursore_barra({"tipo": 50004})
    assert not m.segue_cursore_barra({"tipo": 50004, "password": True})
    assert not m.segue_cursore_barra({"tipo": 50000})


def test_predefinito_contesto_del_rotore():
    m = Modulo(None)
    assert m.contesto_rotore({"tipo": 50004}, 1) == "testo"
    assert m.contesto_rotore({"paragrafo": True}, 1) == "testo"
    assert m.contesto_rotore({"tipo": 50000}, 1) == "altro"


def test_predefinito_non_tocca_il_focus_ne_la_pagina():
    m = Modulo(None)
    d = {"tipo": 50000}
    assert m.focus_ora(d, 1) is d and m.su_focus(d, 1) is False and m.leggi_da_qui() is False
    assert m.lasciato() is None
    assert m.menu_aperto(None) is False and m.menu_aperto({"tipo": 50000}) is False


class Console(Modulo):
    nome, classi_finestra = "console", ("ConsoleWindowClass",)


def test_la_classe_della_finestra_sceglie_la_console():
    r = Registro([Java(None), Console(None), Web(None)], Modulo(None), lambda h: "cmd",
                 lambda h: "ConsoleWindowClass")
    assert r.per({"classe": "", "tipo": 50030}, 1).nome == "console"
    assert r.per({"classe": "SunAwtFrame"}, 1).nome == "java"          # l'elemento vince
    r2 = Registro([Console(None), Web(None)], Modulo(None), lambda h: "msedge", lambda h: "Chrome_WidgetWin_1")
    assert r2.per({"classe": "x"}, 1).nome == "web"


def test_senza_classe_della_finestra_il_registro_di_prima_non_cambia():
    assert Registro([Web(None)], Modulo(None), lambda h: "msedge").per({}, 1).nome == "web"
