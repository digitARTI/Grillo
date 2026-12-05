# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del driver Help Tech (braille_produttori/handytech.py): i pacchetti, i tasti e il collegamento
con una porta finta che risponde come una barra vera. Girano ovunque."""

import io

import pytest

from grillo import braille_hid as h
from grillo.braille_io import Trovato
from grillo.braille_produttori import handytech as ht

MODULAR_40 = ht.MODELLI[0x89]
ACTIVE_BRAILLE = ht.MODELLI[0x54]


def test_i_dispositivi_sono_quelli_di_nvda_senza_bluetooth():
    assert ("seriale", 0x0403, 0x6001) in ht.DISPOSITIVI and ("seriale", 0x0921, 0x1200) in ht.DISPOSITIVI
    assert ("hid", 0x1FE4, 0x0054) in ht.DISPOSITIVI and ("hid", 0x1FE4, 0x0044) in ht.DISPOSITIVI
    assert len(ht.DISPOSITIVI) == len(set(ht.DISPOSITIVI)) == 2 + 22 + 3


def test_le_barre_vecchie_mandano_le_celle_con_0x01_e_le_modular_con_quattro_celle_di_stato():
    assert ht.pacchetto_celle(MODULAR_40, [0x01, 0x03]) == bytes([0x01, 0, 0, 0, 0, 0x01, 0x03])
    assert ht.pacchetto_celle(ht.MODELLI[0x72], [0xFF]) == bytes([0x01, 0xFF])   # Braillino


def test_le_barre_nuove_mandano_le_celle_in_un_pacchetto_esteso():
    assert ht.pacchetto_celle(ACTIVE_BRAILLE, [0x01, 0x02, 0x03]) == bytes(
        [0x79, 0x54, 0x04, 0x01, 0x01, 0x02, 0x03, 0x16])
    assert ht.pacchetto_esteso(0xC1) == bytes([0x79, 0x01, 0xC1, 0x16])   # prima di sapere il modello


def test_sull_hid_un_pacchetto_lungo_si_divide_in_rapporti():
    pacchetto = bytes(range(10))
    r = ht.rapporti_hid(pacchetto, 8)   # 5 byte di dati per rapporto
    assert r == [bytes([0x02, 5, 0, 1, 2, 3, 4, 0]), bytes([0x02, 5, 5, 6, 7, 8, 9, 0])]
    assert ht.rapporti_hid(b"\xff", 64) == [bytes([0x02, 1, 0xFF, 0])]


def _leggi(dati: bytes):
    return dati[0], io.BytesIO(dati[1:]).read


def test_i_pacchetti_della_barra_si_capiscono():
    assert ht.leggi_pacchetto(*_leggi(b"\xfe\x89"), vecchio=False) == [("modello", 0x89, None)]
    assert ht.leggi_pacchetto(*_leggi(b"\xfd\x54\x28"), vecchio=False) == [("modello", 0x54, 40)]
    assert ht.leggi_pacchetto(*_leggi(bytes([0x79, 0x54, 2, 0x04, 0x23, 0x16])), vecchio=False) == [
        ("modello", 0x54, None), ("tasto", 0x23)]
    assert ht.leggi_pacchetto(*_leggi(bytes([0x79, 0x54, 2, 0x07, 0x7E, 0x16])), vecchio=False)[1] == ("ack",)
    assert ht.leggi_pacchetto(*_leggi(bytes([0x79, 0x54, 4, 0xC1, 0, 0, 32, 0x16])), vecchio=False)[1] == (
        "celle", 32)
    assert ht.leggi_pacchetto(*_leggi(b"\xa3"), vecchio=True) == [("tasto", 0xA3)]
    assert ht.leggi_pacchetto(*_leggi(b"\xa3"), vecchio=False) == [("sconosciuto", b"\xa3")]


def test_il_convertitore_rimette_insieme_i_pezzi_del_flusso_seriale():
    f = ht.FlussoConvertitore()
    assert f.aggiungi(bytes([0x01, 1, 0xFE, 0, 0])) == []
    assert f.aggiungi(bytes([0x01, 2, 0x74, 0x7E])) == [b"\xfe\x74", b"\x7e"]
    assert f.aggiungi(bytes([0x01, 2, 0x79, 0x74])) == []
    assert f.aggiungi(bytes([0x01, 2, 2, 0x04])) == []
    assert f.aggiungi(bytes([0x01, 2, 0x10, 0x16])) == [bytes([0x79, 0x74, 2, 0x04, 0x10, 0x16])]


def test_la_combinazione_parte_al_primo_rilascio():
    c = ht.Combinazione()
    assert c.tasto(0x10) is None and c.tasto(0x0F) is None
    assert c.tasto(0x8F) == frozenset({0x10, 0x0F})
    assert c.tasto(0x90) is None   # il resto della stessa combinazione


def test_i_tasti_di_instradamento_sono_celle_e_quelli_per_scorrere_hanno_i_nomi_comuni():
    assert ht.nomi(MODULAR_40, frozenset({0x20 + 5})) == (set(), [5])
    assert ht.nomi(MODULAR_40, frozenset({0x0C})) == ({"indietro"}, [])           # left_tak_top
    assert ht.nomi(ACTIVE_BRAILLE, frozenset({0x08})) == ({"avanti"}, [])         # right_tak_bottom
    assert ht.nomi(ACTIVE_BRAILLE, frozenset({ht.KEY_RIGHT_SPACE})) == ({"avanti"}, [])
    assert ht.nomi(ACTIVE_BRAILLE, frozenset({ht.KEY_B4})) == ({"bilanciere_su"}, [])
    assert ht.nomi(ACTIVE_BRAILLE, frozenset({0x77})) == ({"joystick_giu"}, [])
    assert ht.nomi(ht.MODELLI[0x44], frozenset({ht.KEY_LEFT})) == ({"indietro"}, [])   # Easy Braille


def test_nelle_combinazioni_i_tasti_b_sono_i_punti():
    tasti = frozenset({ht.KEY_LEFT_SPACE, ht.KEY_B4, ht.KEY_B3, ht.KEY_B1})
    assert ht.nomi(ACTIVE_BRAILLE, tasti) == ({"spazio_sinistro", "punto1", "punto2", "punto7"}, [])
    assert ht.nomi(ht.MODELLI[0xA4], frozenset({0x7A, 0x7B})) == ({"escape", "return"}, [])
    assert ht.nomi(ht.MODELLI[0x44], frozenset({ht.KEY_RIGHT, ht.KEY_B8})) == (
        {"spazio_destro", "punto8"}, [])


# --- collegamento con una porta finta -------------------------------------------------------------

class _Porta:
    """Una porta che risponde come una barra Help Tech: al reset dice il modello, alle proprietà del
    protocollo dice le celle, a ogni riga manda l'ACK."""

    risposte: dict = {}

    def __init__(self, ricevi, silenziosa=False):
        self._ricevi = ricevi
        self.scritti: list[bytes] = []
        self.chiusa = False
        self._arrivato = False
        self.silenziosa = silenziosa

    def aspetta(self, secondi):
        ok, self._arrivato = self._arrivato, False
        return ok

    def chiudi(self):
        self.chiusa = True

    def scrivi(self, dati):
        self.scritti.append(bytes(dati))
        if not self.silenziosa:
            risposta = self.risponde(bytes(dati))
            if risposta:
                self.consegna(risposta)


class _Seriale(_Porta):
    def __init__(self, porta, ricevi, persa=None, **opzioni):
        super().__init__(ricevi, silenziosa=porta == "SILENZIO")
        self.opzioni = opzioni
        self._buf = b""
        _Seriale.ultima = self

    def leggi(self, n):
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def risponde(self, dati):
        if dati == b"\xff":
            return b"\xfe\x89"              # Modular 40
        if dati[:1] == b"\x01":
            return b"\x7e"                  # ACK della riga
        return None

    def consegna(self, dati):
        self._buf += dati
        while self._buf:
            b, self._buf = self._buf[:1], self._buf[1:]
            self._ricevi(b)
        self._arrivato = True


class _Hid(_Porta):
    dim_scrittura = 20

    def __init__(self, percorso, ricevi, persa=None):
        super().__init__(ricevi, silenziosa=percorso == "SILENZIO")
        _Hid.ultima = self

    def risponde(self, dati):
        if dati == bytes([0x02, 1, 0xFF, 0]):
            return bytes([0x01, 2, 0xFE, 0x54])                                   # Active Braille
        if dati[:5] == bytes([0x02, 5, 0x79, 0x54, 0x01]) and dati[5] == 0xC1:
            return bytes([0x01, 8, 0x79, 0x54, 4, 0xC1, 0, 0, 32, 0x16])         # 32 celle
        if dati[2:5] == bytes([0x79, 0x54, 41]):
            return bytes([0x01, 6, 0x79, 0x54, 2, 0x07, 0x7E, 0x16])             # ACK
        return None

    def consegna(self, dati):
        self._ricevi(dati.ljust(20, b"\0"))
        self._arrivato = True


@pytest.fixture
def porte_finte(monkeypatch):
    monkeypatch.setattr(ht, "PortaSeriale", _Seriale)
    monkeypatch.setattr(ht, "PortaHid", _Hid)
    monkeypatch.setattr(ht, "ATTESA", 0.01)


def test_una_modular_sulla_seriale_si_riconosce_scrive_e_manda_i_tasti(porte_finte):
    gesti, perse = [], []
    d = ht.Driver(Trovato("seriale", 0x0403, 0x6001, "COM3"), gesti.append, perse.append)
    try:
        p = _Seriale.ultima
        assert p.opzioni["velocita"] == 19200 and p.opzioni["parita"] == "O"
        assert d.nome == "Help Tech Modular 40" and d.celle == 40
        assert p.scritti == [b"\xff"]   # barra vecchia: niente proprietà del protocollo
        d._manda([0x01] + [0] * 39)
        assert p.scritti[-1] == bytes([0x01, 0, 0, 0, 0, 0x01] + [0] * 39)
        p.consegna(bytes([0x0C, 0x8C]))           # left_tak_top premuto e lasciato
        p.consegna(bytes([0x23, 0x0F, 0xA3, 0x8F]))  # instradamento sulla cella 4 con b4
        assert gesti == [h.Gesto(frozenset({"indietro"})), h.Gesto(frozenset({"punto1"}), (3,))]
        assert not perse
    finally:
        d.chiudi()
    assert _Seriale.ultima.chiusa


def test_una_active_braille_hid_dice_le_celle_vere_e_scrive_in_rapporti(porte_finte):
    gesti = []
    d = ht.Driver(Trovato("hid", 0x1FE4, 0x0054, r"\\?\hid#vid_1fe4"), gesti.append, lambda _: None)
    try:
        p = _Hid.ultima
        assert d.nome == "Help Tech Active Braille" and d.celle == 32
        p.scritti.clear()
        d._manda([0xFF] * 32 + [0] * 8)   # come fa DriverBarra: 40 celle se ne servono 40
        pacchetto = ht.pacchetto_celle(ht.MODELLI[0x54], [0xFF] * 32 + [0] * 8)
        assert b"".join(r[2:2 + r[1]] for r in p.scritti) == pacchetto
        assert all(len(r) <= 20 for r in p.scritti)
        p.consegna(bytes([0x01, 5, 0x79, 0x54, 2, 0x04, 0x17, 0x16]))   # b6 premuto
        p.consegna(bytes([0x01, 5, 0x79, 0x54, 2, 0x04, 0x97, 0x16]))   # b6 lasciato
        assert gesti == [h.Gesto(frozenset({"avanti"}))]
    finally:
        d.chiudi()


def test_una_barra_che_non_risponde_non_si_collega(porte_finte):
    with pytest.raises(OSError, match="nessuna risposta"):
        ht.Driver(Trovato("seriale", 0x0403, 0x6001, "SILENZIO"), lambda _: None, lambda _: None)
    assert _Seriale.ultima.chiusa
    with pytest.raises(OSError, match="nessuna risposta"):
        ht.Driver(Trovato("hid", 0x1FE4, 0x0054, "SILENZIO"), lambda _: None, lambda _: None)
    assert _Hid.ultima.chiusa
