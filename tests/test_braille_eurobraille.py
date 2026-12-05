# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del driver Eurobraille (braille_produttori/eurobraille.py): pacchetti, tasti e un collegamento
con una porta finta che risponde come una barra. Girano ovunque: niente Windows, niente porte vere."""

import pytest

from grillo import braille_hid as h
from grillo.braille_produttori import eurobraille as eb


def _sistema(sotto: bytes, dati: bytes) -> bytes:
    return eb.pacchetto(eb.EB_SYSTEM, sotto, dati)


def _tasto(gruppo: bytes, dati: bytes) -> bytes:
    return eb.pacchetto(eb.EB_KEY, gruppo, dati)


def test_il_pacchetto_delle_celle_ha_stx_lunghezza_tipo_e_etx():
    assert eb.celle_pacchetto([0x01, 0xFF, 0x00]) == b"\x02\x00\x07BS\x01\xff\x00\x03"
    # con l'ACK del protocollo 3.0 il frame va prima dell'ETX e la lunghezza non cambia
    assert eb.celle_pacchetto([0x01], frame=0x20) == b"\x02\x00\x05BS\x01\x20\x03"
    assert eb.frame_dopo(0x20) == 0x21 and eb.frame_dopo(0x7F) == 0x20


def test_sull_hid_il_pacchetto_si_spezza_in_blocchi_riempiti_di_0x55():
    p = eb.celle_pacchetto([1] * 9)    # 15 byte
    blocchi = eb.blocchi_hid(p, 9)     # 8 byte per blocco
    assert blocchi == [b"\x00" + p[:8], b"\x00" + p[8:] + b"\x55"]
    assert all(len(b) == 9 for b in blocchi)


def test_un_rapporto_hid_si_legge_e_uno_a_meta_aspetta_il_seguito():
    p = _sistema(eb.EB_SYSTEM_DISPLAY_LENGTH, b"\x28")
    assert eb.rapporto_hid(b"\x00" + p + b"\x55\x55") == (("pacchetto", b"S", b"G", b"\x28"), b"")
    assert eb.rapporto_hid(b"\x00\x06\x21") == (("ack", 0x21), b"")
    cosa, resto = eb.rapporto_hid(b"\x00" + p[:3])
    assert cosa is None and resto == p[:3]
    assert eb.rapporto_hid(b"\x00" + p[3:], resto)[0] == ("pacchetto", b"S", b"G", b"\x28")


def test_un_pacchetto_seriale_si_legge_dal_primo_byte_e_dal_resto():
    p = _tasto(eb.EB_KEY_INTERACTIVE, b"\x01\x05")
    resto = bytearray(p[1:])

    def leggi(n):
        out = bytes(resto[:n])
        del resto[:n]
        return out

    assert eb.corpo_seriale(p[:1], leggi) == ("pacchetto", b"K", b"I", b"\x01\x05")
    assert resto == eb.ETX   # l'ETX arriva dopo come byte a sé


def test_un_tasto_di_instradamento_e_la_sua_cella():
    s = eb.StatoTasti()
    foto = s.pacchetto(eb.EB_KEY_INTERACTIVE, b"\x01\x05")
    assert eb.nomi_nvda(foto, eb.KEYS_ESYS) == (["routing"], [4])
    assert eb.nomi_comuni(["routing"]) == set()
    # le ripetizioni dell'instradamento si ignorano, il doppio clic ha un nome
    assert s.pacchetto(eb.EB_KEY_INTERACTIVE, b"\x02\x05") is None
    foto = s.pacchetto(eb.EB_KEY_INTERACTIVE, b"\x03\x05")
    assert eb.nomi_nvda(foto, eb.KEYS_ESYS) == (["doubleRouting"], [4])


def test_i_tasti_di_comando_fanno_il_gesto_quando_si_lasciano():
    s = eb.StatoTasti()
    assert s.pacchetto(eb.EB_KEY_COMMAND, (0x02).to_bytes(4, "big")) is None         # switch1Left giù
    assert s.pacchetto(eb.EB_KEY_COMMAND, (0x03).to_bytes(4, "big")) is None         # + switch1Right
    foto = s.pacchetto(eb.EB_KEY_COMMAND, (0x02).to_bytes(4, "big"))                 # lascia il destro
    assert eb.nomi_nvda(foto, eb.KEYS_ESYS)[0] == ["switch1Right", "switch1Left"]
    assert s.pacchetto(eb.EB_KEY_COMMAND, bytes(4)) is None                          # lascia l'altro


def test_i_nomi_dei_tasti_che_scorrono_e_fanno_frecce_sono_quelli_comuni():
    assert eb.nomi_comuni(["switch1Left"]) == {"indietro"}
    assert eb.nomi_comuni(["l8"]) == {"avanti"}
    assert eb.nomi_comuni(["joystick1Up"]) == {"bilanciere_su"}
    assert eb.nomi_comuni(["joystick2Center"]) == {"joystick_centro"}
    assert eb.nomi_comuni(["joystick1Left"]) == {"joystick1left"}
    assert eb.nomi_comuni(["joystick1Left"], "bnote 2") == {"indietro"}
    assert eb.nomi_comuni(["dot1", "dot7", "space", "backSpace"]) == {"punto1", "punto7", "spazio", "backspace"}


# --- collegamento con una porta finta -------------------------------------------------------------

class _Finta:
    """Una porta che registra quello che si scrive e risponde all'identificazione come una barra."""
    tipo = "hid"
    risposte: list[bytes] = []
    ultima = None

    def __init__(self, dove, ricevi, persa=None, **opzioni):
        self.dove, self._ricevi, self.opzioni = dove, ricevi, opzioni
        self.scritti: list[bytes] = []
        self.dim_scrittura = 9
        self._buf = bytearray()
        self._arrivato = False
        self.chiusa = False
        type(self).ultima = self

    def scrivi(self, dati: bytes) -> None:
        self.scritti.append(bytes(dati))
        if self._domanda(bytes(dati)):
            for p in self.risposte:
                self.manda(p)

    def _domanda(self, dati: bytes) -> bool:
        domanda = eb.pacchetto(eb.EB_SYSTEM, eb.EB_SYSTEM_IDENTITY)
        return dati == domanda or dati.startswith(b"\x00" + domanda)

    def manda(self, p: bytes) -> None:
        if self.tipo == "hid":
            self._ricevi(b"\x00" + p + b"\x55" * 4)
        else:
            self._buf += p
            while self._buf:
                b = bytes(self._buf[:1])
                del self._buf[:1]
                self._ricevi(b)
        self._arrivato = True

    def leggi(self, n: int) -> bytes:
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def aspetta(self, secondi: float) -> bool:
        ok, self._arrivato = self._arrivato, False
        return ok

    def chiudi(self) -> None:
        self.chiusa = True


def _risposte(tipo: int, celle: int, protocollo: bytes = b"2.0") -> list[bytes]:
    return [_sistema(eb.EB_SYSTEM_TYPE, bytes([tipo])), _sistema(eb.EB_SYSTEM_DISPLAY_LENGTH, bytes([celle])),
            _sistema(eb.EB_SYSTEM_PROTOCOL, protocollo), _sistema(eb.EB_SYSTEM_IDENTITY, b"Esys")]


@pytest.fixture
def porta(monkeypatch):
    def usa(tipo: str, risposte: list[bytes]):
        cls = type("Porta", (_Finta,), {"tipo": tipo, "risposte": risposte})
        monkeypatch.setattr(eb.io, "PortaHid", cls)
        monkeypatch.setattr(eb.io, "PortaSeriale", cls)
        monkeypatch.setattr(eb.io.DriverBarra, "_parti", lambda self: None)
        monkeypatch.setattr(eb.time, "sleep", lambda s: None)
        return cls
    return usa


def _driver(tipo, dove="X"):
    gesti = []
    d = eb.Driver(eb.io.Trovato(tipo, 0, 0, dove), gesti.append, lambda d: None)
    return d, gesti


def test_una_esys_hid_si_riconosce_scrive_le_celle_e_manda_i_gesti(porta):
    cls = porta("hid", _risposte(0x08, 40))
    d, gesti = _driver("hid")
    assert d.nome == "Eurobraille Esys 40" and d.celle == 40
    f = cls.ultima
    f.scritti.clear()
    d._manda([0x01] * 40)
    atteso = eb.blocchi_hid(eb.celle_pacchetto([0x01] * 40), 9)
    assert f.scritti == atteso
    # switch1Right premuto e lasciato: avanti
    f.manda(_tasto(eb.EB_KEY_COMMAND, (0x01).to_bytes(4, "big")))
    assert gesti == []
    f.manda(_tasto(eb.EB_KEY_COMMAND, bytes(4)))
    assert gesti == [h.Gesto(frozenset({"avanti"}))]
    # un instradamento sulla terza cella
    f.manda(_tasto(eb.EB_KEY_INTERACTIVE, b"\x01\x03"))
    assert gesti[-1] == h.Gesto(frozenset(), (2,))
    d.chiudi()
    assert f.chiusa


def test_con_il_protocollo_3_l_hid_numera_i_pacchetti_e_aspetta_l_ack(porta):
    cls = porta("hid", _risposte(0x10, 32, b"3.00"))
    d, _ = _driver("hid")
    f = cls.ultima
    f.scritti.clear()
    d._manda([0] * 32)   # nessun ACK: aspetta poco e va avanti
    flusso = b"".join(b[1:] for b in f.scritti)
    frame = flusso[3 + 2 + 32]
    assert 0x20 <= frame <= 0x7F
    assert eb.blocchi_hid(eb.celle_pacchetto([0] * 32, frame), 9) == f.scritti


def test_un_bnote_seriale_si_riconosce_byte_per_byte_e_usa_il_joystick(porta):
    cls = porta("seriale", _risposte(0x13, 40))
    d, gesti = _driver("seriale", "COM7")
    f = cls.ultima
    assert d.nome == "Eurobraille bnote 2" and d.celle == 40
    assert f.opzioni["velocita"] == 9600 and f.opzioni["parita"] == "E"
    assert f.scritti[-1] == eb.pacchetto(eb.EB_SYSTEM, eb.EB_CONNECTION_NAME, b"Grillo/07")
    f.scritti.clear()
    d._manda([0x07] * 40)
    assert f.scritti == [eb.celle_pacchetto([0x07] * 40)]
    f.manda(_tasto(eb.EB_KEY_COMMAND, (0x80000).to_bytes(4, "big")))   # joystick1Left
    f.manda(_tasto(eb.EB_KEY_COMMAND, bytes(4)))
    assert gesti == [h.Gesto(frozenset({"indietro"}))]
    f.manda(_tasto(eb.EB_KEY_BRAILLE, (0x201).to_bytes(2, "big")))     # punto 1 + spazio
    assert gesti[-1] == h.Gesto(frozenset({"punto1", "spazio"}))
    d.chiudi()
    assert f.scritti[-1] == eb.pacchetto(eb.EB_SYSTEM, eb.EB_CONNECTION_NAME, b"") and f.chiusa


def test_una_barra_che_non_risponde_non_si_collega(porta):
    cls = porta("seriale", [])
    with pytest.raises(OSError, match="nessuna risposta"):
        _driver("seriale", "COM3")
    assert cls.ultima.chiusa
    assert len(cls.ultima.scritti) == 6   # tre volte l'identificazione e la visualizzazione spenta
