# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei menu classici che hanno bisogno di Windows: come il lettore dice una voce di menu.

Si lanciano su Windows (python -m pytest tests/test_menu_windows.py); altrove si saltano.
"""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

from grillo import menu as m  # noqa: E402
from grillo.i18n import _ as tr  # noqa: E402


def pos(posizione, quanti):
    """«2 di 12» in italiano, «2 of 12» in inglese: come il lettore dice la posizione."""
    return tr("{position} of {total}").format(position=posizione, total=quanti)

FILE = {"nome": "File", "tipo": 50011, "rect": (0, 0, 40, 20), "hwnd": 1, "pid": 1, "ha_espansione": True,
        "espansione": 1, "posizione": 1, "quanti": 8}


class VoceFinta:
    def __init__(self):
        self.detti = []

    def di(self, testo, interrompi=True, da=None, forza=False, generazione=None, scritto=False):
        self.detti.append(testo)


@pytest.fixture
def lettore(monkeypatch):
    modulo = pytest.importorskip("grillo.lettore")
    L = modulo.Lettore
    finto = SimpleNamespace(voce=VoceFinta(), web=SimpleNamespace(su_focus=lambda d, f: False), _ultimo=None,
                            _ultimo_a=0.0, _tasto_a=0.0, _verifica=0.0, _nav=None, _riga=None,
                            _finestra=modulo.user32.GetForegroundWindow(), _rimandato=None, _scheda=None,
                            _scelta_detta=None, _muto_da=0.0, _vk=0, _leggi=None, _col_focus=None)
    finto._focus = lambda d, t: L._focus(finto, d, t)
    finto._focus_ora = lambda: L._focus_ora(finto)
    finto.braille = modulo.braille.Braille(None)
    finto._riga_al_braille = lambda: L._riga_al_braille(finto)
    finto._elemento_al_braille = lambda d, **k: L._elemento_al_braille(finto, d, **k)
    finto._scrittura, finto._intestazione = SimpleNamespace(fine=lambda: None), ""
    finto._formati_della = lambda *a, **k: None
    finto.java = SimpleNamespace(focus_ora=lambda hwnd: None, menu_aperto=lambda: False, pronto_da=0.0)
    from grillo.moduli import Registro

    finto.moduli = Registro.di_serie(finto, nome_finestra=lambda hwnd: "")
    finto.modulo = finto.moduli.predefinito
    finto._modulo_del_focus = lambda d: L._modulo_del_focus(finto, d)
    monkeypatch.setattr(modulo.eventi, "focus_ora", lambda: dict(FILE))
    monkeypatch.setattr(modulo.eventi, "riga_e_posizione", lambda: None)
    return modulo, L, finto


def test_frase_di_una_voce_di_menu(language, lettore):
    modulo, _, _ = lettore
    if language == "it":  # ancora: il catalogo italiano
        assert modulo.frase(m.voce("File recenti", m.HA_SOTTOMENU, 10, 12)) == "File recenti, sottomenu, 10 di 12"
        assert modulo.frase(m.voce("Dividi documento", m.NON_DISPONIBILE, 5, 12)) == \
            "Dividi documento, non disponibile, 5 di 12"
    assert modulo.frase(m.voce("Nuovo\tCtrl+N", 0, 1, 12)) == f"Nuovo, Ctrl+N, {pos(1, 12)}"
    assert modulo.frase(m.voce("Dividi documento", m.NON_DISPONIBILE, 5, 12)) == f"Dividi documento, {tr('unavailable')}, {pos(5, 12)}"
    assert modulo.frase(m.voce("File recenti", m.HA_SOTTOMENU, 10, 12)) == f"File recenti, {tr('submenu')}, {pos(10, 12)}"


def test_il_lettore_dice_la_voce_di_menu(language, lettore):
    _, L, finto = lettore
    d = m.voce("Apri...\tCtrl+O", 0, 2, 12)
    L._menu(finto, d, time.perf_counter())
    assert finto.voce.detti == [f"Apri..., Ctrl+O, {pos(2, 12)}"] and finto._ultimo is d


def test_la_stessa_voce_arrivata_due_volte_si_dice_una_volta(language, lettore):
    _, L, finto = lettore
    t = time.perf_counter()
    L._menu(finto, m.voce("Apri", 0, 2, 12), t)
    L._menu(finto, m.voce("Apri", 0, 2, 12), t + 0.01)
    assert finto.voce.detti == [f"Apri, {pos(2, 12)}"]


def test_due_voci_con_lo_stesso_nome_si_dicono_tutte_e_due(language, lettore):
    _, L, finto = lettore
    t = time.perf_counter()
    L._menu(finto, m.voce("Vuoto", 0, 2, 5), t)
    L._menu(finto, m.voce("Vuoto", 0, 3, 5), t + 0.01)
    assert finto.voce.detti == [f"Vuoto, {pos(2, 5)}", f"Vuoto, {pos(3, 5)}"]


def test_con_il_menu_aperto_non_si_torna_alla_voce_della_barra(language, lettore, monkeypatch):
    # UI Automation, a menu aperto, continua a dire che il focus è su «File»: non va ripetuto a ogni freccia.
    modulo, L, finto = lettore
    monkeypatch.setattr(modulo.menu, "aperto", lambda classe=None: True)
    L._menu(finto, m.voce("Nuovo", 0, 1, 12), time.perf_counter())
    L._riguarda(finto)
    assert finto.voce.detti == [f"Nuovo, {pos(1, 12)}"]


def test_chiuso_il_menu_si_torna_a_leggere_il_focus(lettore, monkeypatch):
    modulo, L, finto = lettore
    monkeypatch.setattr(modulo.menu, "aperto", lambda classe=None: False)
    L._menu(finto, m.voce("Nuovo", 0, 1, 12), time.perf_counter())
    L._riguarda(finto)
    assert finto.voce.detti[-1].startswith("File")


def test_nessun_menu_aperto_su_un_pc_fermo():
    assert m.aperto() is False and m.aperto(m.TENDINA) is False


def test_la_voce_di_una_tendina_si_dice_con_la_posizione(language, lettore):
    _, L, finto = lettore
    L._menu(finto, m.voce("Bahnschrift", 0, 3, 250, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA), time.perf_counter())
    assert finto.voce.detti == [f"Bahnschrift, {pos(3, 250)}"]


def test_con_la_tendina_aperta_non_si_ripete_la_casella(language, lettore, monkeypatch):
    modulo, L, finto = lettore
    viste = []
    monkeypatch.setattr(modulo.menu, "aperto", lambda classe=None: viste.append(classe) or True)
    L._menu(finto, m.voce("Arial", 0, 1, 250, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA), time.perf_counter())
    L._riguarda(finto)
    assert finto.voce.detti == [f"Arial, {pos(1, 250)}"] and viste == [m.TENDINA]


def test_lo_stesso_elemento_che_si_sposta_non_si_ripete(language, lettore):
    # Un menu che compare con un'animazione: stesso elemento, rettangolo diverso, a pochi centesimi.
    _, L, finto = lettore
    t = time.perf_counter()
    voce = {"nome": "App installate", "tipo": 50011, "hwnd": 5, "pid": 7, "posizione": 1, "quanti": 17}
    L._focus(finto, dict(voce, rect=(10, 500, 200, 30)), t)
    L._focus(finto, dict(voce, rect=(10, 480, 200, 30)), t + 0.1)
    L._focus(finto, dict(voce, rect=(10, 470, 200, 30)), t + 0.2)
    assert finto.voce.detti == [f"App installate, {pos(1, 17)}"]


def test_lo_stesso_elemento_dopo_un_po_si_ripete(lettore):
    _, L, finto = lettore
    t = time.perf_counter()
    voce = {"nome": "App installate", "tipo": 50011, "hwnd": 5, "pid": 7}
    L._focus(finto, dict(voce, rect=(10, 500, 200, 30)), t)
    L._focus(finto, dict(voce, rect=(10, 480, 200, 30)), t + 2.0)
    assert len(finto.voce.detti) == 2


def test_la_finestra_che_ospita_un_menu_moderno_non_si_annuncia(lettore):
    _, L, finto = lettore
    L._focus(finto, {"nome": "Popup", "tipo": 50032, "classe": "Popup", "hwnd": 5, "pid": 7, "rect": ()},
             time.perf_counter())
    assert finto.voce.detti == []


def test_leggi_non_si_rompe_su_una_finestra_che_non_e_un_menu():
    import ctypes

    assert m.e_popup(ctypes.windll.user32.GetDesktopWindow()) is False
    assert m.leggi(ctypes.windll.user32.GetDesktopWindow(), -4, 1) is None


CASELLA = {"nome": "Tipo di carattere:", "tipo": 50003, "rect": (0, 0, 100, 20), "hwnd": 9, "pid": 1,
           "ha_valore": True, "valore": "Arial Black", "ha_espansione": True, "espansione": 0}


def test_scelta_una_voce_a_tendina_chiusa_la_casella_non_si_ripete(language, lettore, monkeypatch):
    # Con le frecce su una casella chiusa arriva la voce scelta: la casella, che ora ha quel valore, non va riletta.
    modulo, L, finto = lettore
    monkeypatch.setattr(modulo.menu, "aperto", lambda classe=None: False)
    monkeypatch.setattr(modulo.eventi, "focus_ora", lambda: dict(CASELLA))
    L._menu(finto, m.voce("Arial Black", 0, 2, 146, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA), time.perf_counter())
    L._riguarda(finto)
    assert finto.voce.detti == [f"Arial Black, {pos(2, 146)}"] and finto._ultimo["tipo"] == 50003


def test_chiusa_la_tendina_senza_scegliere_la_casella_si_rilegge(language, lettore, monkeypatch):
    modulo, L, finto = lettore
    monkeypatch.setattr(modulo.menu, "aperto", lambda classe=None: False)
    monkeypatch.setattr(modulo.eventi, "focus_ora", lambda: {**CASELLA, "valore": "Arial"})
    L._menu(finto, m.voce("Arial Black", 0, 2, 146, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA), time.perf_counter())
    L._riguarda(finto)
    assert finto.voce.detti[-1].startswith("Tipo di carattere:") and "Arial" in finto.voce.detti[-1]


def test_la_barra_dei_menu_da_sola_non_si_annuncia(lettore):
    # Aprendo il menu di sistema il focus passa un attimo sulla barra: subito dopo arriva la voce.
    _, L, finto = lettore
    L._focus(finto, {"nome": "applicazione", "tipo": 50010, "hwnd": 5, "pid": 7, "rect": ()}, time.perf_counter())
    assert finto.voce.detti == []
