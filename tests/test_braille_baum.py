# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del driver Baum (braille_produttori/baum.py): il protocollo puro e un collegamento con una porta
finta che risponde come una barra vera. Girano ovunque."""

import pytest

from grillo import braille_hid as h
from grillo.braille_io import Trovato
from grillo.braille_produttori import baum

ESC = b"\x1b"


def test_in_seriale_gli_esc_degli_argomenti_si_raddoppiano():
    assert baum.raddoppia_esc(b"\x01\x1b\x02") == b"\x01\x1b\x1b\x02"
    assert baum.pacchetto(baum.BAUM_DISPLAY_DATA, b"\x1b\x00", hid=False) == b"\x1b\x01\x1b\x1b\x00"


def test_le_celle_in_seriale_e_in_hid():
    assert baum.pacchetto(baum.BAUM_DISPLAY_DATA, bytes([0x01, 0xC0, 0x00])) == b"\x1b\x01\x01\xc0\x00"
    assert baum.pacchetto(baum.BAUM_DISPLAY_DATA, bytes([0x1B, 0xFF]), hid=True) == b"\x01\x1b\xff"


def test_la_mappa_dei_tasti_di_instradamento_da_le_celle():
    assert baum.nomi_tasti(baum.BAUM_ROUTING_KEYS, 0b1000_0101, 40) == ([], [0, 2, 7])
    assert baum.lunghezza(baum.BAUM_ROUTING_KEYS, 40) == 5
    assert baum.lunghezza(baum.BAUM_ROUTING_KEYS, 80) == 10


def test_i_tasti_del_display_hanno_i_nomi_comuni_dove_fanno_la_stessa_cosa():
    assert baum.nomi_tasti(baum.BAUM_DISPLAY_KEYS, 0b10010)[0] == ["indietro", "avanti"]
    assert baum.nomi_tasti(baum.BAUM_DISPLAY_KEYS, 0b1000)[0] == ["d4"]
    assert baum.nomi_tasti(baum.BAUM_JOYSTICK_KEYS, 0b10000)[0] == ["joystick_centro"]
    # tastiera braille: secondo byte i punti, primo byte le barre spaziatrici
    assert baum.nomi_tasti(baum.BAUM_BRAILLE_KEYS, 0x0501) == (["spazio", "punto1", "punto3"], [])


def test_il_gesto_parte_al_primo_rilascio_con_tutta_la_combinazione():
    t = baum.Tasti()
    assert t.pacchetto(baum.BAUM_DISPLAY_KEYS, b"\x02") is None            # d2 giù
    assert t.pacchetto(baum.BAUM_ROUTING_KEYS, b"\x00\x01\x00\x00\x00", 40) is None  # cella 9 giù
    assert t.pacchetto(baum.BAUM_DISPLAY_KEYS, b"\x00", 40) == (["indietro"], [8])
    assert t.pacchetto(baum.BAUM_ROUTING_KEYS, b"\x00" * 5, 40) is None     # resto della combinazione
    assert t.giu == {}


def test_il_tasto_di_instradamento_singolo_si_accumula():
    t = baum.Tasti()
    assert t.pacchetto(baum.BAUM_ROUTING_KEY, b"\x03", 20) is None
    assert t.pacchetto(baum.BAUM_ROUTING_KEY, b"\x00", 20) == ([], [2])


# --- collegamento con una porta finta -------------------------------------------------------------

class _Finta:
    """Una barra Baum finta: registra le scritture e risponde all'accensione del protocollo."""
    scritte: list
    risponde = True
    identita = b"SuperVario 40\0\0\0"
    celle = 40

    def __init__(self, dove, ricevi, persa=None, **kw):
        self.dove, self._ricevi, self.kw = dove, ricevi, kw
        self.scritte, self._coda, self.chiusa = [], bytearray(), False
        _Finta.ultima = self

    def _risposte(self) -> bytes:
        return (bytes([0x84]) + self.identita, bytes([0x8A]) + b"12345678", bytes([0x01, self.celle]))

    def scrivi(self, dati):
        self.scritte.append(bytes(dati))

    def aspetta(self, secondi):
        return self.consegna()

    def chiudi(self):
        self.chiusa = True


class _SerialeFinta(_Finta):
    def scrivi(self, dati):
        super().scrivi(dati)
        if self.risponde and bytes(dati) == b"\x1b\x15\x01":
            for r in self._risposte():
                self._coda += ESC + baum.raddoppia_esc(r)

    def leggi(self, n):
        out, self._coda[:n] = bytes(self._coda[:n]), b""
        return out

    def consegna(self) -> bool:
        arrivato = bool(self._coda)
        while self._coda:  # un byte alla volta, come il thread di lettura; il resto lo prende leggi()
            b = bytes(self._coda[:1])
            del self._coda[:1]
            self._ricevi(b)
        return arrivato


class _HidFinta(_Finta):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._coda = []

    def scrivi(self, dati):
        super().scrivi(dati)
        if self.risponde and bytes(dati)[:1] == b"\x02":  # BAUM_REQUEST_INFO
            self._coda = list(self._risposte())

    def consegna(self) -> bool:
        rapporti, self._coda = list(self._coda), []
        for r in rapporti:
            self._ricevi(r)
        return bool(rapporti)


@pytest.fixture
def porte(monkeypatch):
    monkeypatch.setattr(baum, "PortaSeriale", _SerialeFinta)
    monkeypatch.setattr(baum, "PortaHid", _HidFinta)
    monkeypatch.setattr(_Finta, "risponde", True)


def test_una_barra_seriale_si_presenta_scrive_le_celle_e_manda_i_gesti(porte):
    gesti = []
    d = baum.Driver(Trovato("seriale", 0x0403, 0xFE72, "COM5", "FT232R"), gesti.append, lambda b: None)
    try:
        p = _Finta.ultima
        assert p.kw["velocita"] == 19200
        assert p.scritte == [b"\x1b\x15\x00", b"\x1b\x15\x01", b"\x1b\x15\x01"]
        assert d.nome == "SuperVario 40" and d.celle == 40
        d._manda([0x01, 0x1B] + [0] * 38)
        assert p.scritte[-1] == b"\x1b\x01\x01\x1b\x1b" + bytes(38)
        # d5 giù e su: «avanti»; poi un tasto di instradamento con un ESC raddoppiato nella mappa
        p._coda += b"\x1b\x24\x10\x1b\x24\x00"
        p._coda += b"\x1b\x22\x1b\x1b\x00\x00\x00\x00" + b"\x1b\x22\x00\x00\x00\x00\x00"
        p.consegna()
        assert gesti == [h.Gesto(frozenset({"avanti"})), h.Gesto(frozenset(), (0, 1, 3, 4))]
    finally:
        d.chiudi()
    assert p.chiusa and p.scritte[-1] == b"\x1b\x15\x00"


def test_una_barra_hid_si_presenta_e_scrive_le_celle_nel_rapporto(porte):
    gesti = []
    d = baum.Driver(Trovato("hid", 0x0483, 0xA1D3, r"\\?\hid#orbit", "Orbit"), gesti.append, lambda b: None)
    try:
        p = _Finta.ultima
        assert p.scritte[:2] == [b"\x15\x01", b"\x02\x00"]
        assert d.nome == "SuperVario 40" and d.celle == 40
        d._manda([0x07] * 40)
        assert p.scritte[-1] == b"\x01" + b"\x07" * 40
        p._coda = [b"\x34\x01", b"\x34\x00"]
        p.consegna()
        assert gesti == [h.Gesto(frozenset({"joystick_su"}))]
    finally:
        d.chiudi()


def test_una_barra_che_tace_non_si_collega(porte, monkeypatch):
    monkeypatch.setattr(_Finta, "risponde", False)
    with pytest.raises(OSError, match="nessuna risposta"):
        baum.Driver(Trovato("seriale", 0x0904, 0x2001, "COM7"), lambda g: None, lambda b: None)
    assert _Finta.ultima.chiusa
