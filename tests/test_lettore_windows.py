# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove di come il lettore dice un elemento (frase e stati): serve Windows, perché lettore.py lo carica.

Si lanciano su Windows (python -m pytest tests/test_lettore_windows.py); altrove si saltano.
"""

import sys
import time
from types import SimpleNamespace

import pytest

from grillo.i18n import _, pgettext

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def lettore():
    return pytest.importorskip("grillo.lettore")


def pos(posizione, quanti):
    """«1 di 22» in italiano, «1 of 22» in inglese: come il lettore dice la posizione."""
    return _("{position} of {total}").format(position=posizione, total=quanti)


def bloccata(chiave):
    """Il testo detto quando i criteri dell'IT fissano un'impostazione, con la sua etichetta nella lingua di Grillo."""
    from grillo import impostazioni

    etichetta = impostazioni.SCHEMA[chiave].testo_etichetta()
    return _("{label}: set by the IT policies").format(label=etichetta)


def test_un_interruttore_si_chiama_interruttore_ed_e_attivato_o_disattivato(language, lettore):
    d = {"nome": "Ancoraggio finestre", "tipo": 50000, "classe": "ToggleSwitch", "ha_spunta": True, "spunta": 1}
    assert lettore.frase(d) == f"Ancoraggio finestre, {_('switch')}, {pgettext("switch", "on")}"
    assert lettore.frase({**d, "spunta": 0}) == f"Ancoraggio finestre, {_('switch')}, {pgettext("switch", "off")}"
    if language == "it":  # ancora: il catalogo italiano
        assert lettore.frase(d) == "Ancoraggio finestre, interruttore, attivato"


def test_le_parti_di_un_elemento_sono_quelle_della_frase_con_il_loro_campo(language, lettore):
    d = {"nome": "Mostra file nascosti", "tipo": 50024, "ha_spunta": True, "spunta": 1, "posizione": 1, "quanti": 22}
    assert lettore.parti(d) == [("nome", "Mostra file nascosti"), ("stato", pgettext("item with a check box", "checked")), ("posizione", pos(1, 22))]
    d = {"nome": "Ricordami", "tipo": 50002, "ha_spunta": True, "spunta": 0}
    assert lettore.parti(d) == [("nome", "Ricordami"), ("ruolo", _("check box")), ("stato", _("not checked"))]
    assert lettore.frase(d) == f"Ricordami, {_('check box')}, {_('not checked')}"
    if language == "it":  # ancora: il catalogo italiano
        assert lettore.frase(d) == "Ricordami, casella di controllo, non selezionata"


def test_un_elemento_senza_nome_ne_ruolo_ha_il_tipo_come_ruolo(language, lettore):
    assert lettore.parti({"tipo": 50025, "tipo_locale": "riquadro"}) == [("ruolo", "riquadro")]
    assert lettore.frase({"tipo": 50025}) == _("element")


def test_scrivendo_in_un_campo_la_barra_segue_la_riga(lettore_finto, display_finto):
    from grillo.braille import Braille

    l = lettore_finto
    l.braille = Braille(display_finto)
    l._ultimo, l._riga, l._parola = {"tipo": 50004}, ("cia", 3), ""
    l._tasto(0x4F, "o", 0.0)
    assert display_finto.riga == "ciao" and display_finto.cursore == 4
    l._tasto(0x08, "", 0.1)  # Backspace di una lettera appena scritta
    assert display_finto.riga == "cia" and display_finto.cursore == 3


def test_in_una_password_la_barra_non_mostra_la_riga(lettore_finto, display_finto):
    from grillo.braille import Braille

    l = lettore_finto
    l.braille = Braille(display_finto)
    l._ultimo, l._riga, l._parola = {"tipo": 50004, "password": True}, ("segreto", 7), ""
    assert l._riga_al_braille() is False
    assert display_finto.scritte == []


def test_un_pulsante_a_due_stati_resta_premuto_o_non_premuto(language, lettore):
    d = {"nome": "Grassetto", "tipo": 50000, "classe": "Button", "ha_spunta": True, "spunta": 1}
    assert lettore.frase(d) == f"Grassetto, {_('button')}, {_('pressed')}"


def test_una_voce_di_albero_con_la_spunta_e_spuntata_non_premuta(language, lettore):
    d = {"nome": "Mostra file nascosti", "tipo": 50024, "ha_spunta": True, "spunta": 1, "posizione": 1, "quanti": 22}
    assert lettore.frase(d) == f"Mostra file nascosti, {pgettext("item with a check box", "checked")}, {pos(1, 22)}"
    assert lettore.stati({**d, "spunta": 0}) == [pgettext("item with a check box", "not checked")]
    if language == "it":  # ancora: il catalogo italiano
        assert lettore.frase(d) == "Mostra file nascosti, spuntato, 1 di 22"


def test_una_voce_di_menu_che_si_apre_e_un_sottomenu_e_non_cambia_stato_aprendosi(language, lettore):
    d = {"nome": "File", "tipo": 50011, "ha_espansione": True, "espansione": 0, "posizione": 1, "quanti": 6}
    assert lettore.frase(d) == f"File, {_('submenu')}, {pos(1, 6)}"
    assert lettore.stati({**d, "espansione": 1}) == lettore.stati(d)


def test_una_voce_di_menu_senza_sottomenu_non_dice_niente_in_piu(lettore):
    assert lettore.frase({"nome": "Trova", "tipo": 50011, "ha_espansione": True, "espansione": 3}) == "Trova"


def test_una_casella_combinata_dice_la_voce_scelta(language, lettore):
    d = {"nome": "Mostra schede", "tipo": 50003, "ha_espansione": True, "espansione": 0, "ha_valore": True,
         "valore": "3 schede più recenti"}
    assert lettore.frase(d) == \
        f"Mostra schede, {_('combo box')}, {_('collapsed')}, 3 schede più recenti"


def test_un_pulsante_di_opzione_dice_solo_se_e_selezionato(language, lettore):
    # Firefox espone dei pulsanti di opzione sia la spunta sia la selezione: una volta basta
    d = {"nome": "Rosso", "tipo": 50013, "ha_spunta": True, "spunta": 0, "ha_selezione": True, "selezionato": False}
    assert lettore.stati(d) == [_("not selected")]
    assert lettore.stati({"nome": "Rosso", "tipo": 50013, "ha_spunta": True, "spunta": 1}) == [_("selected")]


def test_una_voce_che_perde_la_selezione_per_una_freccia_non_si_annuncia(language, lettore):
    non_selezionato, non_selezionata, spuntato = _("not selected"), _("not checked"), pgettext("item with a check box", "checked")
    assert lettore.cambi({"tipo": 50007}, [non_selezionato], freccia=True) == []
    assert lettore.cambi({"tipo": 50007}, [non_selezionato], freccia=False) == [non_selezionato]
    assert lettore.cambi({"tipo": 50002}, [non_selezionata], freccia=True) == [non_selezionata]
    assert lettore.cambi({"tipo": 50007}, [spuntato], freccia=True) == [spuntato]


# --- il lettore intero, finto: che cosa dice quando il focus cambia (vedi anche test_menu_windows.py) ---

OK = {"nome": "OK", "tipo": 50000, "rect": (10, 10, 60, 20), "hwnd": 5, "pid": 1, "abilitato": True}
FINESTRA = {"nome": "Opzioni", "tipo": 50032, "rect": (0, 0, 400, 300), "hwnd": 4, "pid": 1, "abilitato": True}
CAMPO = {"nome": "Cerca", "tipo": 50004, "rect": (0, 0, 100, 20), "hwnd": 6, "pid": 1, "ha_valore": True, "valore": "mouse"}


class VoceFinta:
    def __init__(self):
        self.detti = []

    def di(self, testo, interrompi=True, da=None, forza=False, generazione=None, scritto=False):
        self.detti.append(testo)


@pytest.fixture
def finto(lettore, monkeypatch):
    L = lettore.Lettore
    f = SimpleNamespace(voce=VoceFinta(), web=SimpleNamespace(su_focus=lambda d, fin: False), _ultimo=None,
                        _ultimo_a=0.0, _tasto_a=0.0, _verifica=0.0, _nav=None, _riga=None, _rimandato=None,
                        _scheda=None, _scelta_detta=None, _muto_da=0.0, _vk=0, _leggi=None, _col_focus=None,
                        _annunciati={},
                        _finestra=lettore.user32.GetForegroundWindow())
    f._focus = lambda d, t: L._focus(f, d, t)
    f._focus_ora = lambda: L._focus_ora(f)
    f._senza_focus = lambda: L._senza_focus(f)
    f.braille = lettore.braille.Braille(None)
    f._riga_al_braille = lambda: L._riga_al_braille(f)
    f._elemento_al_braille = lambda d, **k: L._elemento_al_braille(f, d, **k)
    f._scrittura, f._intestazione = SimpleNamespace(fine=lambda: None), ""
    f._formati_della = lambda *a, **k: None
    f.java = SimpleNamespace(focus_ora=lambda hwnd: None, menu_aperto=lambda: False, pronto_da=0.0)
    from grillo.moduli import Registro

    f.moduli = Registro.di_serie(f, nome_finestra=lambda hwnd: "")
    f.modulo = f.moduli.predefinito
    f._modulo_del_focus = lambda d: L._modulo_del_focus(f, d)
    f.risposta = dict(OK)
    monkeypatch.setattr(lettore.eventi, "focus_ora", lambda: f.risposta and dict(f.risposta))
    monkeypatch.setattr(lettore.eventi, "riga_e_posizione", lambda: None)
    monkeypatch.setattr(lettore.menu, "aperto", lambda classe=None: False)
    return L, f


def test_una_finestra_di_passaggio_non_si_dice_se_subito_dopo_arriva_l_elemento(finto):
    L, f = finto
    f.risposta = dict(FINESTRA)
    L._riguarda(f)
    assert f.voce.detti == [] and f._verifica > 0     # si tornerà a guardare
    f.risposta = dict(OK)
    L._riguarda(f)
    assert f.voce.detti == ["OK, pulsante"]


def test_una_finestra_su_cui_il_focus_resta_si_dice(finto, lettore, monkeypatch):
    L, f = finto
    f.risposta = dict(FINESTRA)
    L._riguarda(f)
    monkeypatch.setattr(lettore, "DI_PASSAGGIO", 0.0)
    L._riguarda(f)
    assert f.voce.detti == ["Opzioni, finestra"]


def test_la_scrivania_intera_non_si_dice_mai_ma_si_riprova(finto, lettore, monkeypatch):
    L, f = finto
    f.risposta = {"nome": "Desktop 1", "tipo": 50033, "classe": "#32769", "rect": (0, 0, 1920, 1080), "hwnd": 9, "pid": 4}
    L._riguarda(f)
    assert f.voce.detti == [] and f._verifica > 0
    monkeypatch.setattr(lettore, "SENZA_RISPOSTA", 0.0)
    f._verifica = 0.0
    L._riguarda(f)
    assert f.voce.detti == [] and f._verifica == 0.0   # dopo un po' si smette di riprovare


def test_se_l_applicazione_non_risponde_si_riprova(finto):
    L, f = finto
    f.risposta = None
    L._riguarda(f)
    assert f.voce.detti == [] and f._verifica > 0
    f.risposta = dict(OK)
    L._riguarda(f)
    assert f.voce.detti == ["OK, pulsante"] and f._muto_da == 0.0


def test_dopo_ctrl_tab_si_dice_in_quale_scheda_si_e_finiti(finto):
    L, f = finto
    adesso = time.perf_counter()
    f._ultimo, f._tasto_a = dict(FINESTRA), adesso
    L._scelta(f, "Cartelle", 37, adesso)
    L._riguarda(f)
    assert f.voce.detti == ["scheda Cartelle. OK, pulsante"]
    f.risposta = {**OK, "nome": "Annulla"}
    L._riguarda(f)
    assert f.voce.detti[-1] == "Annulla, pulsante"     # una volta sola


def test_il_testo_di_una_pagina_di_grillo_lo_dice_il_focus_che_arriva_dopo(finto):
    # La procedura guidata dice la pagina nuova, e subito dopo il focus ci arriva: detta a parte, il
    # focus (che interrompe) la zittiva e restavano solo il titolo della finestra e il pulsante.
    L, f = finto
    L._parla_col_focus(f, "Benvenuto in Grillo. Grillo legge lo schermo.")
    assert f.voce.detti == []
    L._riguarda(f)
    assert f.voce.detti == ["Benvenuto in Grillo. Grillo legge lo schermo. OK, pulsante"]
    assert f._col_focus is None
    L._riguarda(f)
    assert len(f.voce.detti) == 1                        # una volta sola


def test_l_etichetta_della_pagina_che_prende_il_focus_non_ripete_il_titolo(finto):
    L, f = finto
    f.risposta = {"nome": "Il tasto Grillo", "tipo": 50020, "rect": (0, 0, 300, 40), "hwnd": 5, "pid": 1}
    L._parla_col_focus(f, "Il tasto Grillo. Tenuto premuto dà i comandi.")
    L._riguarda(f)
    assert f.voce.detti == ["Il tasto Grillo. Tenuto premuto dà i comandi."]


def test_il_testo_di_una_pagina_senza_focus_nuovo_si_dice_da_solo(finto):
    L, f = finto
    L._parla_col_focus(f, "Il microfono.")
    L._senza_focus(f)
    assert f.voce.detti == ["Il microfono."] and f._col_focus is None


def test_un_suggerimento_scelto_sotto_un_campo_si_dice_se_il_focus_resta_nel_campo(finto):
    L, f = finto
    adesso = time.perf_counter()
    f._ultimo, f._tasto_a, f._leggi = dict(CAMPO), adesso, (3, adesso)
    L._scelta(f, "Dimensione puntatore mouse", 34, adesso)
    assert f._leggi is None                              # la riga del campo non si legge
    L._suggerimento(f)
    assert f.voce.detti == ["Dimensione puntatore mouse"] and f._scelta_detta is None


def test_una_voce_scelta_che_prende_anche_il_focus_la_dice_il_focus(finto):
    L, f = finto
    adesso = time.perf_counter()
    f._ultimo, f._tasto_a = dict(CAMPO), adesso
    L._scelta(f, "due.txt", 34, adesso)
    f.risposta = {"nome": "due.txt", "tipo": 50007, "rect": (0, 0, 10, 10), "hwnd": 7, "pid": 1, "posizione": 2, "quanti": 4}
    L._riguarda(f)
    assert f.voce.detti == ["due.txt, 2 di 4"] and f._scelta_detta is None


def test_lo_stesso_elemento_che_si_sposta_dopo_tanto_non_si_ripete(finto):
    L, f = finto
    aereo = {"nome": "Modalità aereo", "tipo": 50000, "rect": (10, 10, 50, 20), "hwnd": 8, "pid": 2, "rid": (42, 8, 3)}
    L._focus(f, dict(aereo), time.perf_counter() - 5)
    L._focus(f, dict(aereo, rect=(10, 90, 50, 20)), time.perf_counter())
    assert f.voce.detti == ["Modalità aereo, pulsante"]


def test_lo_stesso_paragrafo_cambiato_scrivendo_non_si_rilegge(finto):
    L, f = finto
    par = {"nome": "seconda riga", "tipo": 50025, "rect": (0, 0, 300, 20), "hwnd": 3, "pid": 9, "rid": (42, 3, 7),
           "paragrafo": True}
    f.risposta = dict(par)
    L._riguarda(f)
    f.risposta = {**par, "nome": "seconda rig"}
    L._riguarda(f)
    assert f.voce.detti == ["seconda riga"]
    f.risposta = {**par, "nome": "terza riga", "rid": (42, 3, 8), "rect": (0, 20, 300, 20)}
    L._riguarda(f)
    assert f.voce.detti[-1] == "terza riga"             # un altro paragrafo: si legge


# --- programmi Java: Windows dà la cornice, l'elemento lo dà il ponte (java.py) ---

CORNICE = {"nome": "audit-grillo swing", "tipo": 50032, "classe": "SunAwtFrame", "rect": (0, 0, 400, 500), "hwnd": 77,
           "pid": 5, "abilitato": True}
CASELLA_JAVA = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
                "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}


def test_di_una_finestra_java_si_dice_l_elemento_che_da_il_ponte(language, finto):
    L, f = finto
    f.risposta = dict(CORNICE)
    chieste = []
    casella = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
               "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}
    f.java.focus_ora = lambda hwnd: chieste.append(hwnd) or dict(casella)
    L._riguarda(f)
    frase = ", ".join(["Accetto la prova", _("check box"), _("not checked")])
    assert chieste == [77] and f.voce.detti == [frase]
    if language == "it":  # ancora
        assert f.voce.detti == ["Accetto la prova, casella di controllo, non selezionata"]
    casella["spunta"] = 1
    L._riguarda(f)
    assert f.voce.detti[-1] == _("checked")            # lo stato che cambia dopo Spazio
    if language == "it":  # ancora
        assert f.voce.detti[-1] == "selezionata"


def test_se_il_ponte_non_risponde_resta_la_cornice_e_appena_partito_si_riprova(finto, lettore, monkeypatch):
    L, f = finto
    f.risposta = dict(CORNICE)
    f.java.pronto_da = time.perf_counter()
    assert L._focus_ora(f)["tipo"] == 50032 and f._verifica > 0
    f.java.pronto_da, f._verifica = 0.0, 0.0
    assert L._focus_ora(f)["tipo"] == 50032 and f._verifica == 0.0   # ponte spento: non si insiste


def test_con_un_menu_di_java_aperto_non_si_torna_al_focus_di_prima(finto):
    L, f = finto
    voce = {"java": True, "menu_java": True, "nome": "Apri", "tipo": 50011, "di_menu": [], "hwnd": 0, "pid": 0,
            "rect": (0, 0, 80, 20), "abilitato": True, "posizione": 2, "quanti": 4}
    L._menu_java(f, dict(voce), time.perf_counter())
    f.java.menu_aperto = lambda: True
    f.risposta = dict(CORNICE)
    L._riguarda(f)
    assert f.voce.detti == ["Apri, 2 di 4"]


def test_con_un_menu_di_java_aperto_il_ponte_che_risponde_l_elemento_di_prima_non_si_ascolta(language, finto):
    # Il ponte risponde davvero: per Java il focus resta sulla casella di prima, ma il menu è aperto.
    L, f = finto
    voce = {"java": True, "menu_java": True, "nome": "Apri", "tipo": 50011, "di_menu": [], "classe": "Java",
            "hwnd": 77, "pid": 0, "rect": (0, 0, 80, 20), "abilitato": True, "posizione": 2, "quanti": 4}
    L._menu_java(f, dict(voce), time.perf_counter())
    f.java.menu_aperto = lambda: True
    f.java.focus_ora = lambda hwnd: {**CASELLA_JAVA, "classe": "Java"}
    f.risposta = dict(CORNICE)
    L._riguarda(f)
    assert f.voce.detti == ["Apri, " + pos(2, 4)]
    if language == "it":  # ancora
        assert f.voce.detti == ["Apri, 2 di 4"]


def test_le_fasi_di_una_frase_sommano_al_ritardo_intero():
    from grillo.parlato import FASI, fasi

    tappe = {"segnale": 1.004, "lavoro": 1.006, "richiesta": 1.018, "presa": 1.019, "sintetizzata": 1.089}
    f = fasi(1.0, tappe, 1.099, 0.012)
    assert tuple(f) == FASI
    assert f["evento"] == pytest.approx(4) and f["descrizione"] == pytest.approx(12) and f["sintesi"] == pytest.approx(70)
    assert sum(f.values()) == pytest.approx((1.099 - 1.0 + 0.012) * 1000)


def test_senza_evento_di_windows_il_tempo_va_alla_fase_dopo():
    from grillo.parlato import fasi

    f = fasi(1.0, {"lavoro": 1.002, "richiesta": 1.003, "presa": 1.003, "sintetizzata": 1.033}, 1.040, 0.0)
    assert f["evento"] is None and f["lettore"] == pytest.approx(2)
    assert sum(v for v in f.values() if v is not None) == pytest.approx(40)


@pytest.fixture
def freccia(finto, monkeypatch, lettore):
    """Il lettore finto subito dopo freccia giù in un campo: arriva l'evento del cursore."""
    L, f = finto
    f._ultimo, f._vk, f._righe = dict(CAMPO), 0x28, None
    f._piu_righe = lambda quando: L._piu_righe(f, quando)
    f.java = SimpleNamespace(testo_al_cursore=lambda unita: None)
    monkeypatch.setattr(lettore.eventi, "testo_al_cursore", lambda unita: "Seconda riga qui")
    return L, f


def test_in_un_campo_che_va_a_capo_la_riga_si_legge_subito(freccia, monkeypatch, lettore):
    L, f = freccia
    chiesto = []
    monkeypatch.setattr(lettore.eventi, "piu_righe", lambda: chiesto.append(1) or True)
    adesso = time.perf_counter()
    f._leggi = (lettore.eventi.RIGA, adesso)
    L._cursore(f, adesso)
    assert f.voce.detti == ["Seconda riga qui"] and f._leggi is None


def test_in_un_campo_di_una_riga_si_aspetta_la_voce_dei_suggerimenti(freccia, monkeypatch, lettore):
    L, f = freccia
    chiesto = []
    monkeypatch.setattr(lettore.eventi, "piu_righe", lambda: chiesto.append(1) or False)
    adesso = time.perf_counter()
    f._leggi = (lettore.eventi.RIGA, adesso)
    L._cursore(f, adesso)
    L._cursore(f, adesso)  # un secondo evento del cursore per lo stesso tasto: non si richiede il testo
    assert f.voce.detti == [] and f._leggi is not None and len(chiesto) == 1


# --- velocità, volume ed eco si salvano (le fixture sono in conftest.py) ---

def test_velocita_si_salva(language, lettore_finto, impostazioni_tmp):
    lettore_finto.piu_veloce()
    assert impostazioni_tmp.valore("lettore.velocita") == 4  # predefinito 3
    assert lettore_finto.voce.velocita == 4
    assert lettore_finto.voce.detto[-1] == _("Speed {value}").format(value=4)


def test_la_velocita_salvata_resta_nel_file(lettore_finto, impostazioni_tmp):
    lettore_finto.piu_lento()
    impostazioni_tmp.ricarica()
    assert impostazioni_tmp.valore("lettore.velocita") == 2


def test_velocita_non_supera_i_limiti(lettore_finto, impostazioni_tmp):
    for __ in range(20):
        lettore_finto.piu_veloce()
    assert impostazioni_tmp.valore("lettore.velocita") == 10
    assert lettore_finto.velocita_di(+1) == 10


def test_volume_non_scende_sotto_10(language, lettore_finto, impostazioni_tmp):
    for __ in range(20):
        lettore_finto.piu_piano()
    assert impostazioni_tmp.valore("lettore.volume") == 10
    assert lettore_finto.voce.volume == 10
    assert lettore_finto.voce.detto[-1] == _("Volume {value}").format(value=10)


def test_volume_di_sale_a_passi_di_10(lettore_finto, impostazioni_tmp):
    lettore_finto.volume_di(-30)
    assert lettore_finto.volume_di(+10) == 80
    assert impostazioni_tmp.valore("lettore.volume") == 80


def test_eco_si_salva_e_si_puo_forzare(language, lettore_finto, impostazioni_tmp):
    lettore_finto.cambia_eco_caratteri()
    assert lettore_finto.eco_caratteri is False
    assert impostazioni_tmp.valore("tastiera.eco_caratteri") is False
    assert lettore_finto.voce.detto[-1] == _("Character echo off")
    assert lettore_finto.eco("parole") is False
    assert impostazioni_tmp.valore("tastiera.eco_parole") is False
    assert lettore_finto.eco("parole", True) is True
    assert lettore_finto.eco_parole is True
    assert lettore_finto.voce.detto[-1] != _("Word echo on")  # eco() non parla: parlano i comandi


def test_eco_dei_tasti_dice_la_stessa_frase_di_prima(language, lettore_finto):
    lettore_finto.cambia_eco_parole()
    lettore_finto.cambia_eco_parole()
    assert lettore_finto.voce.detto == [_("Word echo off"), _("Word echo on")]
    if language == "it":  # ancora: il catalogo italiano
        assert lettore_finto.voce.detto == ["Eco delle parole spento", "Eco delle parole attivo"]


def test_impostazione_bloccata_non_cambia_e_lo_dice(language, lettore_finto, criteri_bloccano_velocita):
    lettore_finto.piu_veloce()
    assert lettore_finto.voce.detto == [bloccata("lettore.velocita")]
    if language == "it":  # ancora: il catalogo italiano
        assert lettore_finto.voce.detto == ["Velocità: la fissano i criteri dell'IT"]
    assert lettore_finto.voce.velocita == 3
    assert lettore_finto.cambia_impostazione("lettore.velocita", 7) is None
    assert lettore_finto.velocita_di(+1) is None
    assert lettore_finto.voce.velocita == 3


def test_senza_file_dell_utente_si_applica_senza_salvare(lettore_finto, impostazioni_tmp):
    impostazioni_tmp.file_utente = None
    assert lettore_finto.cambia_impostazione("lettore.velocita", 5) == 5
    assert lettore_finto.voce.velocita == 5


def test_l_interfaccia_si_avvisa_del_cambio(lettore_finto):
    lettore_finto.canale = SimpleNamespace(invia=lettore_finto.inviati.append)
    lettore_finto.piu_forte()
    assert lettore_finto.inviati == [{"t": "impostazioni_cambiate", "a": "interfaccia", "chiavi": ["lettore.volume"]}]


def test_volume_ed_eco_bloccati_restituiscono_none(language, lettore_finto, impostazioni_tmp, tmp_path):
    import json
    (tmp_path / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.volume": 50, "tastiera.eco_parole": True}}),
                                           encoding="utf-8")
    impostazioni_tmp.ricarica()
    assert lettore_finto.volume_di(-10) is None
    assert lettore_finto.eco("parole", False) is None
    lettore_finto.piu_piano()
    lettore_finto.cambia_eco_parole()
    assert len(lettore_finto.voce.detto) == 4
    coda = _("{label}: set by the IT policies").format(label="X").split("X", 1)[1]
    assert all(d.endswith(coda) for d in lettore_finto.voce.detto)  # e nient'altro


def test_il_nucleo_applica_come_i_tasti(lettore_finto):
    lettore_finto.applica_impostazione("lettore.velocita", 7)
    lettore_finto.applica_impostazione("lettore.volume", 40)
    lettore_finto.applica_impostazione("tastiera.eco_parole", False)
    assert (lettore_finto.voce.velocita, lettore_finto.voce.volume, lettore_finto.eco_parole) == (7, 40, False)


# --- il rotore da tastiera (Grillo+Alt+frecce) ---

@pytest.fixture
def davanti(lettore, monkeypatch):
    """La finestra in primo piano è la 7."""
    monkeypatch.setattr(lettore.user32, "GetForegroundWindow", lambda: 7)


@pytest.fixture
def tasti_mandati(lettore, monkeypatch):
    """I tasti che il lettore manda con keybd_event: (vk, flag); i codici di scansione in mandati.scan."""
    mandati = []
    mandati_scan = {}

    def manda(vk, scan, flag, extra):
        mandati.append((vk, flag))
        mandati_scan[vk] = scan

    monkeypatch.setattr(lettore.user32, "keybd_event", manda)
    monkeypatch.setattr(lettore, "_scan_mandati", mandati_scan, raising=False)
    return mandati


@pytest.fixture
def alt_tenuto(lettore_finto):
    """L'utente tiene Alt sinistro (Grillo+Alt+freccia): il hook lo vede giù."""
    lettore_finto.tasti = SimpleNamespace(_giu={0xA4})


def test_contesto_web_testo_altro(lettore_finto, davanti):
    from grillo.moduli.web import ModuloWeb

    l = lettore_finto
    assert l.contesto_rotore() == "altro"
    l._ultimo = {"tipo": 50004}
    assert l.contesto_rotore() == "testo"
    l._ultimo = {"tipo": 50020, "paragrafo": True}  # un paragrafo di LibreOffice
    assert l.contesto_rotore() == "testo"
    l._ultimo = {"tipo": 50000}
    l.modulo = ModuloWeb(l)  # il focus è passato nella pagina del browser
    l.web.indice, l.web.dentro = SimpleNamespace(hwnd=7), True
    assert l.contesto_rotore() == "web"
    l.web.scrittura = True
    assert l.contesto_rotore() == "testo"
    l.web.indice.hwnd = 8  # la pagina è di un'altra finestra
    assert l.contesto_rotore() == "altro"


def test_nella_barra_degli_indirizzi_non_e_la_pagina(lettore_finto, davanti):
    l = lettore_finto
    l.web.indice, l.web.dentro = SimpleNamespace(hwnd=7), False  # il focus è fuori dalla pagina
    l._ultimo = {"tipo": 50004}                                   # nella barra degli indirizzi
    assert l.contesto_rotore() == "testo"
    l._ultimo = {"tipo": 50000}                                   # su un pulsante del browser
    assert l.contesto_rotore() == "altro"
    l.web.scrittura = True                                        # rimasta da prima: non conta
    assert l.contesto_rotore() == "altro"


def test_giro_dice_nome_e_valore(language, lettore_finto):
    lettore_finto.rotore.contesto("altro")
    lettore_finto.rotore_destra()          # da velocità a volume
    assert lettore_finto.voce.detto[-1] == f"{_('Volume')}, 100"


def test_girando_all_indietro_si_dice_l_eco(language, lettore_finto):
    lettore_finto.rotore_sinistra()        # da velocità all'ultimo: l'eco delle parole
    assert lettore_finto.voce.detto[-1] == f"{_('Word echo')}, {_('on')}"


def test_girando_su_un_modo_che_non_e_un_impostazione_si_dice_solo_il_nome(language, lettore_finto, davanti):
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.rotore_destra()          # da caratteri a parole
    assert lettore_finto.voce.detto == [_("Words")]


def test_su_giu_sulla_velocita_salva(language, lettore_finto, impostazioni_tmp):
    lettore_finto.rotore_giu()             # sul modo velocità: giù = più lento
    assert impostazioni_tmp.valore("lettore.velocita") == 2
    lettore_finto.rotore_su()
    lettore_finto.rotore_su()
    assert impostazioni_tmp.valore("lettore.velocita") == 4
    assert lettore_finto.voce.detto == [_("Speed {value}").format(value=v) for v in (2, 3, 4)]


def test_su_giu_sul_volume(language, lettore_finto, impostazioni_tmp):
    lettore_finto.rotore_destra()
    lettore_finto.rotore_giu()
    assert impostazioni_tmp.valore("lettore.volume") == 90
    assert lettore_finto.voce.detto[-1] == _("Volume {value}").format(value=90)


def test_su_e_giu_sull_eco_lo_cambiano(language, lettore_finto, impostazioni_tmp):
    lettore_finto.rotore_destra()
    lettore_finto.rotore_destra()          # eco dei caratteri
    lettore_finto.rotore_su()
    assert impostazioni_tmp.valore("tastiera.eco_caratteri") is False
    lettore_finto.rotore_giu()
    assert impostazioni_tmp.valore("tastiera.eco_caratteri") is True
    assert lettore_finto.voce.detto[-2:] == [_("Character echo off"), _("Character echo on")]


def test_impostazione_bloccata_il_rotore_non_aggiunge_niente(language, lettore_finto, criteri_bloccano_velocita):
    lettore_finto.rotore_su()
    assert lettore_finto.voce.detto == [bloccata("lettore.velocita")]


def test_il_disco_sa_dove_e_il_rotore(language, lettore_finto):
    lettore_finto.canale = SimpleNamespace(invia=lettore_finto.inviati.append)
    lettore_finto.rotore_destra()
    modi = [_("Speed"), _("Volume"), _("Character echo"), _("Word echo")]
    assert lettore_finto.inviati == [{"t": "rotore", "a": "interfaccia", "modi": modi, "scelto": 1, "valore": "100"}]
    lettore_finto.rotore_giu()
    assert lettore_finto.inviati[-1] == {"t": "rotore", "a": "interfaccia", "modi": modi, "scelto": 1, "valore": "90"}


def test_nella_pagina_su_e_giu_vanno_al_tipo_scelto(language, lettore_finto, davanti):
    from grillo.moduli.web import ModuloWeb
    from grillo.tasti import VK

    chiesti = []
    lettore_finto.web = SimpleNamespace(indice=SimpleNamespace(hwnd=7), scrittura=False, dentro=True,
                                        dal_rotore=lambda vk, indietro, t: chiesti.append((vk, indietro)))
    lettore_finto.modulo = ModuloWeb(lettore_finto)  # il focus è nella pagina del browser
    lettore_finto.rotore_giu()             # titoli, avanti
    lettore_finto.rotore_destra()          # collegamenti
    lettore_finto.rotore_su()              # collegamenti, indietro
    assert chiesti == [(VK["h"], False), (VK["k"], True)]
    assert lettore_finto.voce.detto == [_("Links")]  # quello che si trova lo dice la pagina


def test_il_disco_compare_anche_muovendosi_nella_pagina_e_nel_testo(language, lettore_finto, davanti, tasti_mandati,
                                                                     alt_tenuto):
    from grillo.moduli.web import ModuloWeb

    l = lettore_finto
    l.canale = SimpleNamespace(invia=l.inviati.append)
    l.web = SimpleNamespace(indice=SimpleNamespace(hwnd=7), scrittura=False, dentro=True,
                            dal_rotore=lambda vk, indietro, t: None)
    l.modulo = ModuloWeb(l)                # il focus è nella pagina del browser
    l.rotore_giu()                         # titoli, avanti
    assert l.inviati[-1]["t"] == "rotore" and l.inviati[-1]["valore"] == ""
    assert l.inviati[-1]["modi"][l.inviati[-1]["scelto"]] == _("Headings")
    l.web.dentro = False
    l._ultimo = {"tipo": 50004}
    del l.inviati[:]
    l.rotore_giu()                         # caratteri, avanti
    assert len(l.inviati) == 1 and l.inviati[0]["modi"][l.inviati[0]["scelto"]] == _("Characters")


def test_caratteri_manda_la_freccia_e_chiede_la_lettura(lettore_finto, tasti_mandati, lettore, davanti, alt_tenuto):
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.rotore_giu()             # caratteri: avanti
    # Prima un tasto neutro e Alt su (l'utente tiene ancora Alt), poi la freccia destra (tasto esteso).
    assert tasti_mandati == [(0xFF, 0), (0xFF, 2), (0x12, 2), (0x27, 1), (0x27, 3)]
    assert lettore_finto._leggi[0] == lettore.eventi.CARATTERE
    assert lettore_finto.voce.detto == []  # il carattere lo legge _cursore
    # Con il codice di scansione, come i tasti veri (quelli che non sono nessun tasto: 0).
    assert lettore._scan_mandati == {0xFF: 0, 0x12: 0x38, 0x27: 0x4D}


def test_senza_alt_tenuto_va_solo_la_freccia(lettore_finto, tasti_mandati, davanti):
    # Dai gesti del touchpad Alt non è giù: niente Alt su né tasto neutro.
    lettore_finto.tasti = SimpleNamespace(_giu=set())
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.rotore_giu()
    assert tasti_mandati == [(0x27, 1), (0x27, 3)]


def test_in_un_paragrafo_di_libreoffice_come_la_freccia_vera(lettore_finto, tasti_mandati, davanti, alt_tenuto):
    lettore_finto._ultimo = {"tipo": 50020, "paragrafo": True}
    lettore_finto.rotore_giu()             # caratteri: la freccia va, ma non si legge al cursore (lo fa _tasto)
    assert tasti_mandati[3:] == [(0x27, 1), (0x27, 3)]
    assert lettore_finto._leggi is None and lettore_finto._vk == 0x27


def test_parole_e_righe_mandano_ctrl_freccia_e_freccia_su(lettore_finto, tasti_mandati, lettore, davanti, alt_tenuto):
    lettore_finto._ultimo = {"tipo": 50004}
    lettore_finto.rotore_destra()          # parole
    del tasti_mandati[:]
    lettore_finto.rotore_su()
    assert tasti_mandati[3:] == [(0x11, 0), (0x25, 1), (0x25, 3), (0x11, 2)]
    assert lettore_finto._leggi[0] == lettore.eventi.PAROLA
    lettore_finto.rotore_destra()          # righe
    del tasti_mandati[:]
    lettore_finto.rotore_su()
    assert tasti_mandati[3:] == [(0x26, 1), (0x26, 3)] and lettore_finto._vk == 0x26
    assert lettore_finto._leggi[0] == lettore.eventi.RIGA


# --- il disco dell'interfaccia sa quando il touchpad è acceso ---

class _TouchpadFinto:
    def __init__(self, su_dita, su_caduta=None):
        self.attivo = False

    def accendi(self):
        self.attivo = True

    def spegni(self):
        self.attivo = False


@pytest.fixture
def lettore_con_canale(lettore_finto, lettore, monkeypatch):
    monkeypatch.setattr(lettore.touchpad, "disponibile", lambda: None)
    monkeypatch.setattr(lettore.touchpad, "Touchpad", _TouchpadFinto)
    l = lettore_finto
    l.touchpad, l._gesti = None, None
    l.tasti = SimpleNamespace(su_esc=None, chiudi=lambda: None, _giu=set())
    l.voce.suono = lambda nome: None
    l.canale = SimpleNamespace(invia=l.inviati.append)
    return l


def test_il_touchpad_acceso_e_spento_lo_sa_l_interfaccia(lettore_con_canale):
    l = lettore_con_canale
    l.modalita_touchpad()
    assert l.inviati == [{"t": "touchpad", "a": "interfaccia", "attivo": True}]
    l.modalita_touchpad()
    assert l.inviati[1:] == [{"t": "touchpad", "a": "interfaccia", "attivo": False}]


def test_il_touchpad_spento_da_esc_o_dalla_chiusura_lo_sa_l_interfaccia(lettore_con_canale):
    l = lettore_con_canale
    l.modalita_touchpad()
    l._esci_touchpad(l.touchpad)             # Esc o caduta del thread
    l.modalita_touchpad()
    l._spegni_touchpad()                     # chiusura del lettore
    assert [m["attivo"] for m in l.inviati] == [True, False, True, False]


def test_senza_canale_il_touchpad_non_manda_niente(lettore_con_canale):
    l = lettore_con_canale
    l.canale = None
    l.modalita_touchpad()
    l.modalita_touchpad()
    assert l.inviati == []
