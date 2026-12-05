# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del braille che servono Windows: liblouis.dll vera, la ricerca dei dispositivi HID, i tasti della
barra nel lettore. Una barra vera non serve: quella si prova a mano (logs/braille.log)."""

import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_liblouis_a_6_punti_mette_il_segno_di_maiuscola_e_le_posizioni_tornano():
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp6")
    assert t.versione.startswith("3.")
    celle, da, a = t("Ciao")
    assert len(celle) == 5                    # il segno di maiuscola prende una cella in più
    assert da == [0, 2, 3, 4]                 # la C è dopo il segno
    assert a[0] == a[1] == 0 and a[2:] == [1, 2, 3]
    assert all(0 <= c <= 0x3F for c in celle)  # 6 punti: niente punti 7 e 8


def test_liblouis_a_8_punti_e_un_carattere_una_cella_come_la_tabella_di_riserva():
    from grillo.braille_traduci import Louis, tabella_8_punti

    t = Louis("it-it-comp8")
    testo = "Grillo 2026, è già qui?"
    celle, da, a = t(testo)
    assert celle == tabella_8_punti(testo)[0]
    assert da == a == list(range(len(testo)))


def test_liblouis_sopporta_i_caratteri_fuori_dal_piano_base_e_il_testo_vuoto():
    from grillo.braille_traduci import Louis

    t = Louis("it-it-comp8")
    celle, da, _ = t("a\U0001F600b")
    assert len(da) == 3 and len(celle) >= 3
    assert t("") == ([], [], [])


def test_si_trovano_i_dispositivi_hid_senza_errori():
    from grillo import braille_hid

    percorsi = braille_hid.percorsi()
    assert isinstance(percorsi, list)
    assert all(p.startswith("\\\\?\\") for p in percorsi)


def test_il_cercatore_parte_e_si_ferma_senza_barra():
    from grillo import braille_hid

    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, ogni=0.2)
    time.sleep(0.6)
    c.ferma()
    # Su questo PC non c'è una barra: niente deve arrivare al lettore, e niente deve cadere.
    assert all(m[0] != "barra" or m[1] is None for m in arrivati)


@pytest.fixture
def con_barra(lettore_finto, display_finto, monkeypatch):
    from grillo import braille
    from grillo.braille_hid import Gesto

    l = lettore_finto
    l.braille = braille.Braille(display_finto)
    frecce = []
    monkeypatch.setattr(type(l), "_rotore_freccia", lambda self, vk, ctrl: frecce.append(vk))
    l._ultimo, l._riga, l._parola, l._leggi = {"tipo": 50004}, None, "", None
    return l, display_finto, frecce, Gesto


def test_avanti_e_indietro_scorrono_la_barra(con_barra):
    l, display, frecce, Gesto = con_barra
    l.braille.elemento([("nome", "a" * 30), ("ruolo", "pulsante")])
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    assert display.cursore is None and frecce == []
    l._barra_tasti(Gesto(frozenset({"indietro"})), time.perf_counter())
    assert frecce == []


def test_in_fondo_alla_riga_avanti_va_alla_riga_dopo(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao", 1)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset({"avanti"})), time.perf_counter())
    assert frecce == [0x28, 0x24]   # giù e Inizio


def test_un_tasto_di_instradamento_porta_il_cursore_su_quel_carattere(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao mondo", 2)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset(), (7,)), time.perf_counter())
    assert frecce == [0x27] * 5
    frecce.clear()
    l._riga = ("ciao mondo", 7)
    l._riga_al_braille()
    l._barra_tasti(Gesto(frozenset(), (0,)), time.perf_counter())
    assert frecce == [0x25] * 7


def test_un_tasto_di_instradamento_su_un_messaggio_lo_chiude_e_basta(con_barra):
    l, display, frecce, Gesto = con_barra
    l._riga = ("ciao", 0)
    l._riga_al_braille()
    l.braille.messaggio("Salvato", time.perf_counter())
    l._barra_tasti(Gesto(frozenset(), (3,)), time.perf_counter())
    assert frecce == [] and display.riga == "ciao"


def test_il_joystick_fa_le_frecce(con_barra):
    l, display, frecce, Gesto = con_barra
    l._barra_tasti(Gesto(frozenset({"joystick_giu"})), time.perf_counter())
    assert frecce == [0x28]


def test_la_barra_collegata_e_scollegata_si_dice(lettore_finto, display_finto):
    from types import SimpleNamespace

    barra = SimpleNamespace(nome="Orbit Reader 20", celle=20, scrivi=display_finto.scrivi)
    lettore_finto._barra(barra)
    assert lettore_finto.voce.detto[-1] == "Barra braille collegata: Orbit Reader 20, 20 celle"
    lettore_finto._barra(None)
    assert lettore_finto.voce.detto[-1] == "Barra braille scollegata"


def test_si_trovano_hid_e_porte_seriali_con_vid_e_pid():
    from grillo import braille_io

    hid = braille_io.hid_presenti()
    assert all(t.tipo == "hid" and t.dove.startswith("\\\\?\\") for t in hid)
    assert all(t.tipo == "seriale" for t in braille_io.seriali_presenti())


def test_il_cercatore_con_i_driver_dei_produttori_parte_e_si_ferma_senza_barra():
    from grillo import braille_hid, braille_produttori

    assert [m.NOME for m in braille_produttori.driver()] == ["Help Tech", "Eurobraille", "Baum", "HumanWare Brailliant"]
    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, ogni=0.2, produttori=True, escludi={"COM1"})
    time.sleep(0.8)
    c.ferma()
    assert all(m[0] != "barra" or m[1] is None for m in arrivati)
