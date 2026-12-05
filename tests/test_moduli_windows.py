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
    assert f.moduli.per(CORNICE, 0).focus_ora(dict(CORNICE), 0)["nome"] == "Accetto la prova" and chieste == [77]


def test_con_il_ponte_appena_partito_e_muto_si_torna_a_guardare(moduli):
    f = _finto(moduli)
    f.java.pronto_da = time.perf_counter()
    assert f.moduli.per(CORNICE, 0).focus_ora(dict(CORNICE), 0)["tipo"] == 50032 and f._verifica > 0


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
    finto = Finto(moduli, focus_ora=lambda d, finestra: {"nome": "dal modulo"}).m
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


# --- la pagina web ------------------------------------------------------------------------------------

class PaginaFinta:
    """Quanto basta di web.Pagina: conta le uscite e i focus, e dice se è dentro una pagina."""

    def __init__(self):
        self.uscite, self.focus, self.dentro, self.scrittura, self.indice = 0, [], True, False, None
        self.letto = False

    def fuori(self):
        self.uscite += 1
        self.dentro = False

    def su_focus(self, d, finestra):
        self.focus.append(d.get("nome"))
        self.dentro = True
        return False

    def leggi_da_qui(self):
        self.letto = True
        return True


@pytest.fixture
def con_web(lettore_finto, moduli, lettore):
    """Il lettore finto con una pagina finta e un «programma in primo piano» che la prova sceglie."""
    l = lettore_finto
    l.web, l.tasti = PaginaFinta(), SimpleNamespace(rapidi=None)
    l.programma = ["msedge"]
    l.moduli = moduli.Registro.di_serie(l, nome_finestra=lambda hwnd: l.programma[0])
    l.modulo = l.moduli.predefinito
    return l


def test_la_finestra_del_browser_sceglie_il_modulo_web(con_web):
    assert con_web.moduli.per({"classe": "Chrome_RenderWidgetHostHWND"}, 1).nome == "web"
    con_web.programma[0] = "teams"
    assert con_web.moduli.per({"classe": "Chrome_RenderWidgetHostHWND"}, 1).nome == "predefinito"


def test_uscendo_dal_browser_la_pagina_esce_una_volta(con_web):
    l = con_web
    l._modulo_del_focus({"nome": "Collegamento"})
    assert l.modulo.nome == "web" and l.web.uscite == 0
    l.programma[0] = "notepad"
    l._modulo_del_focus({"nome": "Testo"})
    l._modulo_del_focus({"nome": "Testo"})
    assert l.modulo.nome == "predefinito" and l.web.uscite == 1


def test_fuori_dalla_pagina_senza_esserci_entrati_non_si_esce(con_web):
    l = con_web
    l._modulo_del_focus({"nome": "Collegamento"})
    l.web.dentro = False                      # la pagina non era in modalità navigazione
    l.programma[0] = "notepad"
    l._modulo_del_focus({"nome": "Testo"})
    assert l.web.uscite == 0


def test_dove_sono_dentro_la_pagina_non_fa_uscire(con_web, lettore, monkeypatch):
    l = con_web
    l._modulo_del_focus({"nome": "Collegamento"})
    l.programma[0] = "notepad"                # anche se intanto la domanda va a un'altra finestra
    monkeypatch.setattr(lettore.eventi, "focus_ora", lambda: {"nome": "Collegamento", "tipo": 50005})
    l.dove_sono()
    assert l.modulo.nome == "web" and l.web.uscite == 0


def test_il_rotore_nella_pagina_e_web_e_nella_scrittura_e_testo(con_web, lettore, monkeypatch):
    l = con_web
    l._modulo_del_focus({"nome": "Collegamento"})
    l.web.indice = SimpleNamespace(hwnd=lettore.user32.GetForegroundWindow())
    l._ultimo = {"tipo": 50005}
    assert l.contesto_rotore() == "web"
    l.web.scrittura = True
    assert l.contesto_rotore() == "testo"
    l.web.dentro = False
    l._ultimo = {"tipo": 50000}
    assert l.contesto_rotore() == "altro"


def test_leggi_tutto_nella_pagina_lo_fa_la_pagina(con_web, lettore, monkeypatch):
    l = con_web
    l._modulo_del_focus({"nome": "Collegamento"})
    monkeypatch.setattr(lettore.eventi, "testo_da_qui", lambda: pytest.fail("non doveva leggere il documento"))
    l.leggi_da_qui()
    assert l.web.letto


def test_fuori_dal_browser_leggi_tutto_non_chiede_alla_pagina(con_web, lettore, monkeypatch):
    l = con_web
    l.programma[0] = "notepad"
    l._modulo_del_focus({"nome": "Testo"})
    monkeypatch.setattr(lettore.eventi, "testo_da_qui", lambda: "Una frase.")
    l.leggi_da_qui()
    assert not l.web.letto and "Una frase." in l.voce.detto


# --- scrittura e lettura al cursore -------------------------------------------------------------------

def _tastiera(l):
    l._parola, l._riga, l._leggi, l._formati, l._vk, l._tasto_a, l._verifica = "", None, None, None, 0, 0.0, 0.0
    return l


def test_dove_il_modulo_dice_che_si_scrive_la_copia_della_riga_segue_i_tasti(lettore_finto, moduli):
    l = _tastiera(lettore_finto)
    l._ultimo, l._riga = {"tipo": 50000}, ("ab", 1)
    l.modulo = Finto(moduli, si_scrive=lambda d: True).m
    l._tasto(0x58, "x", 1.0)
    assert l._riga == ("axb", 2)


def test_dove_il_modulo_dice_che_si_legge_al_cursore_la_freccia_chiede_la_lettura(lettore_finto, moduli, lettore):
    l = _tastiera(lettore_finto)
    l._ultimo = {"tipo": 50000}
    l.modulo = Finto(moduli, legge_al_cursore=lambda d: True).m
    l._tasto(0x27, "", 1.0)
    assert l._leggi == (lettore.eventi.CARATTERE, 1.0)
    l.modulo = moduli.Modulo(None)
    l._tasto(0x27, "", 2.0)
    assert l._leggi is None


def test_il_rotore_nel_testo_chiede_al_modulo_se_leggere_al_cursore(lettore_finto, moduli, monkeypatch):
    l = _tastiera(lettore_finto)
    monkeypatch.setattr(l, "_rotore_freccia", lambda vk, ctrl: None, raising=False)
    monkeypatch.setattr(l, "_rotore_mostra", lambda *a: None, raising=False)
    l._ultimo = {"tipo": 50004}
    l.modulo = Finto(moduli, legge_al_cursore=lambda d: False).m
    l.rotore_giu()                      # nel testo: caratteri, avanti
    assert l._leggi is None


# --- Java dal ponte: il modulo resta Java anche quando l'elemento viene da Java -------------------------

CAMPO_JAVA = {"java": True, "nome": "Nome", "tipo": 50004, "classe": "Java", "hwnd": 77, "pid": 0,
              "rect": (5, 10, 120, 20), "abilitato": True}


def test_l_elemento_che_viene_dal_ponte_resta_del_modulo_java(moduli):
    f = _finto(moduli, programma="javaw")
    assert f.moduli.per(dict(CAMPO_JAVA), 0).nome == "java"


def test_nel_campo_di_java_la_freccia_si_legge_dal_ponte(lettore_finto, lettore, monkeypatch):
    l = _tastiera(lettore_finto)
    l.java = SimpleNamespace(testo_al_cursore=lambda unita: "b", menu_aperto=lambda: False)
    monkeypatch.setattr(lettore.eventi, "testo_al_cursore", lambda unita: None)   # la cornice non sa niente
    monkeypatch.setattr(lettore.eventi, "riga_e_posizione", lambda: None)
    l._modulo_del_focus(dict(CAMPO_JAVA))
    l._ultimo = dict(CAMPO_JAVA)
    l._leggi = (lettore.eventi.CARATTERE, 1.0)
    l._cursore(1.0)
    assert l.voce.detto == ["b"]


def test_nel_campo_di_java_la_barra_non_segue_il_cursore(lettore_finto):
    fatti = []
    lettore_finto._riga_e_selezione_al_braille = lambda: fatti.append(1)
    lettore_finto._modulo_del_focus(dict(CAMPO_JAVA))
    lettore_finto._ultimo = dict(CAMPO_JAVA)
    lettore_finto._cursore_barra(0.0)
    assert fatti == []


# --- riga, selezione e Grillo+L passano dal modulo -----------------------------------------------------

def _modulo_testo(moduli):
    return Finto(moduli, riga_e_posizione=lambda d: ("riga dal modulo", 3),
                 selezione=lambda d: "scelto dal modulo",
                 riga_con_selezione=lambda d: ("riga dal modulo", 3, (0, 4)),
                 testo_al_cursore=lambda d, unita: "testo dal modulo").m


def test_la_selezione_la_chiede_al_modulo(lettore_finto, moduli):
    lettore_finto.modulo = _modulo_testo(moduli)
    lettore_finto.leggi_selezione()
    assert lettore_finto.voce.detto == ["Selezionato: scelto dal modulo"]


def test_grillo_l_chiede_la_riga_al_modulo(lettore_finto, moduli):
    lettore_finto.modulo = _modulo_testo(moduli)
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.leggi_riga()
    assert lettore_finto.voce.detto == ["testo dal modulo"]


def test_grillo_l_in_un_campo_java_legge_dal_ponte(lettore_finto, moduli):
    from grillo.moduli.java import ModuloJava

    lettore_finto.java = SimpleNamespace(testo_al_cursore=lambda unita: "riga di Java", menu_aperto=lambda: False)
    lettore_finto.modulo = ModuloJava(lettore_finto)
    lettore_finto._ultimo = {"tipo": 50004, "java": True}
    lettore_finto.leggi_riga()
    assert lettore_finto.voce.detto == ["riga di Java"]


def test_al_focus_la_riga_la_chiede_al_modulo(lettore_finto, moduli):
    l = lettore_finto
    l._modulo_del_focus = lambda d: None
    l.modulo = _modulo_testo(moduli)
    l._focus({"nome": "Campo", "tipo": 50004, "rect": (0, 0, 9, 9)}, 1.0)
    assert l._riga == ("riga dal modulo", 3)


def test_la_riga_con_la_selezione_per_la_barra_la_chiede_al_modulo(lettore_finto, moduli, display_finto):
    l = lettore_finto
    l.braille.display = display_finto
    l._ultimo = {"tipo": 50004}
    l.modulo = _modulo_testo(moduli)
    l._riga_e_selezione_al_braille()
    assert l._riga == ("riga dal modulo", 3)
