# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il driver HumanWare Brailliant (braille_produttori/brailliant.py) senza barra vera: i pacchetti, i tasti
e un collegamento intero con porte finte che rispondono come la barra."""

import pytest

from grillo import braille_hid as h
from grillo import braille_io
from grillo.braille_produttori import brailliant as b


# --- funzioni pure -----------------------------------------------------------------------------

def test_pacchetto_seriale_delle_celle():
    assert b.pacchetto_celle([0x01, 0x03, 0xFF]) == b"\x1b\x02\x03\x01\x03\xff"
    assert b.pacchetto(b.MSG_INIT) == b"\x1b\x00\x00"


def test_rapporto_hid_delle_celle():
    assert b.rapporto_celle([0x07, 0x00, 0x38], 3) == b"\x05\x01\x00\x03\x07\x00\x38"


def test_celle_dalla_feature_o_dalla_lunghezza_del_rapporto():
    caps = bytearray(32)
    caps[24] = 40
    assert b.celle_da_caps(bytes(caps), 24) == 40
    assert b.celle_da_caps(bytes(32), 24) == 20      # 24 - 4


def test_risposta_init_seriale():
    assert b.celle_da_init(b"\x00\x00\x28") == 40
    assert b.celle_da_init(b"\x01\x00\x28") is None   # comunicazione non permessa
    assert b.celle_da_init(b"\x00") is None


def test_pollici_joystick_e_punti_hanno_i_nomi_comuni():
    assert b.decodifica({18}) == (frozenset({"indietro"}), ())
    assert b.decodifica({19}) == (frozenset({"avanti"}), ())
    assert b.decodifica({17, 20}) == (frozenset({"bilanciere_su", "bilanciere_giu"}), ())
    assert b.decodifica({21})[0] == {"joystick_su"}
    assert b.decodifica({25})[0] == {"joystick_centro"}
    assert b.decodifica({2, 9, 10})[0] == {"punto1", "punto8", "spazio"}
    assert b.decodifica({11, 1})[0] == {"bilanciere_su", "power"}   # c1: riga precedente, come in NVDA
    assert b.decodifica({15})[0] == {"avanti"} and b.decodifica({14})[0] == {"c4"}
    for nome in b.decodifica(set(range(1, 26)))[0]:
        assert nome == nome.lower()
    comuni = set(h.NOMI.values())
    assert b.decodifica({17, 18, 19, 20, 21, 22, 23, 24, 25})[0] <= comuni


def test_instradamento_da_zero():
    assert b.decodifica({80}) == (frozenset(), (0,))
    assert b.decodifica({119, 85}) == (frozenset(), (5, 39))


def test_tasti_del_rapporto_hid_fino_al_primo_zero():
    assert b.tasti_hid(b"\x04\x12\x02\x00\x13\x00") == {0x12, 0x02}


def test_combinazione_mandata_al_primo_rilascio():
    c = b.Combinazioni()
    assert c.rapporto(frozenset({10})) is None
    assert c.rapporto(frozenset({10, 2})) is None
    assert c.rapporto(frozenset({2})) == {10, 2}
    assert c.rapporto(frozenset()) is None
    c.premuto(18)
    assert c.lasciato(18) == {18}


def test_dispositivi_usb():
    assert ("hid", 0x1C71, 0xC111) in b.DISPOSITIVI
    assert ("hid", 0x1C71, 0xC006) in b.DISPOSITIVI
    assert ("seriale", 0x1C71, 0xC005) in b.DISPOSITIVI
    assert ("seriale", 0x1C71, 0xC021) in b.DISPOSITIVI
    assert len(b.DISPOSITIVI) == 12


# --- con porte finte ---------------------------------------------------------------------------

class HidFinto:
    ultimo = None

    def __init__(self, percorso, ricevi, persa=None, dim_scrittura=45, celle=40):
        self.ricevi, self.dim_scrittura, self._celle = ricevi, dim_scrittura, celle
        self.scritti, self.chiusa = [], False
        HidFinto.ultimo = self

    def leggi_feature(self, numero):
        assert numero in (1, b"\x01")
        caps = bytearray(32)
        caps[0], caps[24] = 1, self._celle
        return bytes(caps)

    def imposta_rapporto_uscita(self, dati):
        self.scritti.append(bytes(dati))

    def scrivi(self, dati):
        raise AssertionError("le HID HumanWare vogliono HidD_SetOutputReport")

    def aspetta(self, secondi):
        return False

    def chiudi(self):
        self.chiusa = True


class SerialeFinta:
    ultima = None
    risponde = True

    def __init__(self, porta, ricevi, persa=None, velocita=9600, parita="N", attesa=0.2, attesa_scrittura=None):
        assert (velocita, parita) == (115200, "E")
        self.ricevi, self.scritti, self.chiusa, self._buf = ricevi, [], False, b""
        self._arrivato = False
        SerialeFinta.ultima = self

    def manda(self, dati):
        """La barra manda dei byte: uno a ricevi(), il resto con leggi()."""
        self._buf += dati
        while self._buf:
            primo, self._buf = self._buf[:1], self._buf[1:]
            self.ricevi(primo)
            self._arrivato = True

    def leggi(self, n):
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def scrivi(self, dati):
        self.scritti.append(bytes(dati))
        if bytes(dati) == b"\x1b\x00\x00" and self.risponde:
            self.manda(b"\x1b\x01\x03\x00\x00\x20")   # permesso, 32 celle

    def aspetta(self, secondi):
        ok, self._arrivato = self._arrivato, False
        return ok

    def chiudi(self):
        self.chiusa = True


@pytest.fixture
def finte(monkeypatch):
    monkeypatch.setattr(b.braille_io, "PortaHid", HidFinto)
    monkeypatch.setattr(b.braille_io, "PortaSeriale", SerialeFinta)
    monkeypatch.setattr(b, "ATTESA_DOPO_APERTURA", 0)
    monkeypatch.setattr(b, "ATTESA_TRA_TENTATIVI", 0)
    monkeypatch.setattr(SerialeFinta, "risponde", True)
    return []


def _apri(trovato, gesti):
    return b.Driver(trovato, gesti.append, lambda d: None, lampeggia=False)


def test_hid_celle_scrittura_e_tasti(finte):
    t = braille_io.Trovato("hid", 0x1C71, 0xC111, r"\\?\hid#mantis", "APH Mantis Q40", pagina=0x93)
    d = _apri(t, finte)
    try:
        assert d.celle == 40 and d.nome == "APH Mantis Q40"
        porta = HidFinto.ultimo
        d._manda([0x01] * 40)
        assert porta.scritti[-1] == b"\x05\x01\x00\x28" + b"\x01" * 40
        porta.ricevi(b"\x04\x13\x00\x00")          # pollice destro giù
        porta.ricevi(b"\x04\x00\x00\x00")          # e su
        porta.ricevi(b"\x04\x52\x00")              # instradamento sulla terza cella
        porta.ricevi(b"\x04\x00")
        assert finte == [h.Gesto(frozenset({"avanti"})), h.Gesto(frozenset(), (2,))]
    finally:
        d.chiudi()
    assert porta.chiusa


def test_hid_senza_celle_in_caps_usa_la_lunghezza_del_rapporto(finte, monkeypatch):
    monkeypatch.setattr(b.braille_io, "PortaHid",
                        lambda p, r, s=None: HidFinto(p, r, s, dim_scrittura=24, celle=0))
    d = _apri(braille_io.Trovato("hid", 0x1C71, 0xC121, "x", "BrailleOne"), finte)
    try:
        assert d.celle == 20
    finally:
        d.chiudi()


def test_hid_standard_rifiutato(finte):
    HidFinto.ultimo = None
    with pytest.raises(OSError):
        _apri(braille_io.Trovato("hid", 0x1C71, 0xC111, "x", "Mantis", pagina=0x41), finte)
    with pytest.raises(OSError):
        _apri(braille_io.Trovato("hid", 0x1C71, 0xC131, "x", "BI 40X", pagina=0), finte)
    with pytest.raises(OSError):
        _apri(braille_io.Trovato("hid", 0x1C71, 0xC006, "x", "BI 40", pagina=0x41), finte)
    assert HidFinto.ultimo is None                  # rifiutato prima di aprire


def test_seriale_celle_scrittura_e_tasti(finte):
    d = _apri(braille_io.Trovato("seriale", 0x1C71, 0xC005, "COM3", ""), finte)
    try:
        porta = SerialeFinta.ultima
        assert porta.scritti[0] == b"\x1b\x00\x00"
        assert d.celle == 32 and d.nome == "Brailliant BI 32/40/80"
        d._manda([0x3F] * 32)
        assert porta.scritti[-1] == b"\x1b\x02\x20" + b"\x3f" * 32
        porta.manda(b"\xaa")                                    # rumore prima dell'intestazione
        porta.manda(b"\x1b\x05\x01\x0a\x1b\x05\x01\x02")        # spazio e punto 1 giù
        porta.manda(b"\x1b\x06\x01\x02\x1b\x06\x01\x0a")        # su tutti e due
        porta.manda(b"\x1b\x05\x01\x12\x1b\x06\x01\x12")        # pollice sinistro
        assert finte == [h.Gesto(frozenset({"spazio", "punto1"})), h.Gesto(frozenset({"indietro"}))]
    finally:
        d.chiudi()


def test_seriale_muta_nessuna_risposta(finte, monkeypatch):
    monkeypatch.setattr(SerialeFinta, "risponde", False)
    with pytest.raises(OSError, match="nessuna risposta"):
        _apri(braille_io.Trovato("seriale", 0x1C71, 0xC021, "COM4", ""), finte)
    porta = SerialeFinta.ultima
    assert porta.chiusa
    assert porta.scritti == [b"\x1b\x00\x00"] * b.TENTATIVI


def test_il_modulo_si_trova_tra_i_produttori():
    from grillo import braille_produttori

    assert "brailliant" in braille_produttori.MODULI
    t = braille_io.Trovato("seriale", 0x1C71, 0xC005, "COM3")
    assert braille_produttori.per(t, [b]) == [b]
