# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della ricerca delle barre dei produttori (braille_hid.Cercatore._prova_produttori), con dispositivi
e driver finti: girano ovunque, con il thread di ricerca spento."""

from types import SimpleNamespace

import pytest

from grillo import braille_hid, braille_io, braille_produttori


class DriverFinto:
    """Un driver che fa quello che gli si dice: risponde, tace, trova la barra occupata, si perde subito."""
    esito = "ok"
    creati: list = []

    def __init__(self, t, su_gesto, su_persa, lampeggia=True):
        self.nome, self.celle, self.chiuso = "Finta", 40, False
        DriverFinto.creati.append(self)
        if DriverFinto.esito == "occupata":
            raise OSError(32, "occupata")
        if DriverFinto.esito == "muta":
            raise OSError("nessuna risposta")
        if DriverFinto.esito == "persa":
            su_persa(self)   # staccata mentre si collegava

    def chiudi(self):
        self.chiuso = True


@pytest.fixture
def cercatore(monkeypatch):
    modulo = SimpleNamespace(NOME="Finto", DISPOSITIVI=[("hid", 0x1234, 0x0001), ("seriale", 0x0403, 0x6001)],
                             Driver=DriverFinto)
    trovati = [braille_io.Trovato("hid", 0x1234, 0x0001, "hid-barra", "Barra finta", 0xFF00),
               braille_io.Trovato("hid", 0x046D, 0xC52B, "hid-mouse", "Mouse", 0x01),
               braille_io.Trovato("seriale", 0x0403, 0x6001, "COM7", "FTDI")]
    monkeypatch.setattr(braille_io, "hid_presenti", lambda salta=None, falliti=None: [
        t for t in trovati if t.tipo == "hid" and t.dove not in (salta or ())])
    monkeypatch.setattr(braille_io, "porte_presenti", lambda: ([t for t in trovati if t.tipo == "seriale"], []))
    monkeypatch.setattr(braille_hid, "percorsi", lambda: [t.dove for t in trovati if t.tipo == "hid"])
    monkeypatch.setattr(braille_produttori, "driver", lambda: [modulo])
    DriverFinto.esito, DriverFinto.creati = "ok", []
    # Il thread di ricerca esce subito, anche su Windows: qui la ricerca la fanno le prove, un giro alla volta.
    monkeypatch.setattr(braille_hid, "sys", SimpleNamespace(platform="prova"))
    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, produttori=True)
    return c, arrivati


def test_si_collega_la_barra_e_non_si_toccano_mouse_e_chip_generici(cercatore):
    c, arrivati = cercatore
    assert c._prova_produttori()
    assert c.barra is DriverFinto.creati[0] and arrivati == [("barra", c.barra)]
    assert len(DriverFinto.creati) == 1   # né il mouse né il chip FTDI generico sono stati aperti


def test_una_barra_occupata_si_dice_una_volta_e_si_riprova_finche_si_libera(cercatore):
    c, arrivati = cercatore
    DriverFinto.esito = "occupata"
    for _ in range(5):
        assert not c._prova_produttori()
    assert [m for m in arrivati if m[0] == "barra_avviso"] == [
        ("barra_avviso", "La barra braille Barra finta è usata da un altro programma")]
    DriverFinto.esito = "ok"
    assert c._prova_produttori() and c.barra is not None


def test_una_barra_che_non_risponde_si_riprova_tre_volte_poi_si_lascia(cercatore):
    c, _ = cercatore
    DriverFinto.esito = "muta"
    for _ in range(5):
        c._prova_produttori()
    assert len(DriverFinto.creati) == 3
    assert "hid-barra" in c._scartati_prod


def test_una_barra_persa_mentre_si_collegava_si_chiude_e_non_si_tiene(cercatore):
    c, arrivati = cercatore
    DriverFinto.esito = "persa"
    assert not c._prova_produttori()
    assert c.barra is None and DriverFinto.creati[0].chiuso and arrivati == []


def test_una_ricerca_fermata_mentre_si_collegava_chiude_la_barra(cercatore, monkeypatch):
    c, arrivati = cercatore
    vero_init = DriverFinto.__init__

    def init_e_ferma(self, *a, **k):
        vero_init(self, *a, **k)
        c._ferma.set()   # ferma() arriva mentre il driver si sta collegando

    monkeypatch.setattr(DriverFinto, "__init__", init_e_ferma)
    assert not c._prova_produttori()
    assert c.barra is None and DriverFinto.creati[0].chiuso and arrivati == []


def test_i_chip_generici_non_li_riconosce_nessun_driver():
    t = braille_io.Trovato("seriale", 0x0403, 0x6001, "COM3")
    assert braille_produttori.per(t, braille_produttori.driver()) == []


def test_con_famiglia_e_porta_scelte_a_mano_si_prova_quella_porta_e_lo_si_dice_una_volta(monkeypatch):
    monkeypatch.setattr(braille_hid, "sys", SimpleNamespace(platform="prova"))
    provate = []

    class Driver(DriverFinto):
        def __init__(self, t, *a, **k):
            provate.append((t.tipo, t.dove))
            super().__init__(t, *a, **k)

    modulo = SimpleNamespace(__name__="grillo.braille_produttori.eurobraille", NOME="Eurobraille", DISPOSITIVI=[],
                             Driver=Driver)
    monkeypatch.setattr(braille_produttori, "driver", lambda: [modulo])
    DriverFinto.esito, DriverFinto.creati = "muta", []
    arrivati = []
    c = braille_hid.Cercatore(arrivati.append, driver="eurobraille", porta="com5")
    c._cerca()
    c._cerca()
    assert provate == [("seriale", "COM5"), ("seriale", "COM5")]
    assert [m for m in arrivati if m[0] == "barra_avviso"] == [
        ("barra_avviso", "Nessuna barra Eurobraille risponde sulla porta COM5. Continuo a provare")]
    DriverFinto.esito = "ok"
    c._cerca()
    assert c.barra is not None and arrivati[-1] == ("barra", c.barra)


def test_una_barra_bluetooth_si_riconosce_dal_nome_e_spenta_si_riprova_ogni_tanto(cercatore, monkeypatch):
    c, arrivati = cercatore
    bt = braille_io.Trovato("seriale", 0, 0, "COM9", "Esys 40 v2")
    bt.bluetooth = True
    modulo = SimpleNamespace(NOME="Eurobraille", DISPOSITIVI=[], NOMI_BLUETOOTH=("Esys",), Driver=DriverFinto)
    monkeypatch.setattr(braille_produttori, "driver", lambda: [modulo])
    monkeypatch.setattr(braille_io, "hid_presenti", lambda salta=None, falliti=None: [])
    monkeypatch.setattr(braille_io, "porte_presenti", lambda: ([], [bt]))
    c._moduli = None
    DriverFinto.esito = "muta"                        # abbinata ma spenta
    c._prova_produttori()
    c._prova_produttori()
    assert len(DriverFinto.creati) == 1                # la seconda volta aspetta: aprire la porta costa secondi
    assert "COM9" not in c._scartati_prod              # non si lascia mai: la si può accendere dopo
    c._bt_dopo["COM9"] = 0.0
    DriverFinto.esito = "ok"
    assert c._prova_produttori() and c.barra is not None


def test_una_barra_riconosciuta_ma_non_supportata_si_dice_una_volta(cercatore, monkeypatch):
    c, arrivati = cercatore
    monkeypatch.setattr(braille_io, "usb_presenti", lambda: [(0x0F4E, 0x0111), (0x046D, 0xC52B)])
    for _ in range(4):
        c._usb_dopo = 0.0
        c._avvisa_non_supportate()
    avvisi = [m[1] for m in arrivati if m[0] == "barra_avviso"]
    # Al primo giro no: una Focus recente compare un attimo come USB prima di essere una barra HID.
    assert len(avvisi) == 1 and avvisi[0].startswith("Hai collegato una barra Focus di Freedom Scientific")


def test_un_nome_bluetooth_che_non_si_legge_ancora_si_riprova_dopo(cercatore, monkeypatch):
    c, arrivati = cercatore
    bt = braille_io.Trovato("seriale", 0, 0, "COM9", "")
    bt.bluetooth = True
    monkeypatch.setattr(braille_io, "hid_presenti", lambda salta=None, falliti=None: [])
    monkeypatch.setattr(braille_io, "porte_presenti", lambda: ([], [bt]))
    c._prova_produttori()
    assert "COM9" not in c._scartati_prod and c._bt_dopo["COM9"] > 0
