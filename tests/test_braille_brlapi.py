# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del client BrlAPI (braille_brlapi.py) con un BRLTTY finto dall'altra parte di un socket."""

import socket
import struct
import threading
import time

import pytest

from grillo import braille_brlapi as b


def _leggi(s, n):
    dati = b""
    while len(dati) < n:
        pezzo = s.recv(n - len(dati))
        if not pezzo:
            raise ConnectionError
        dati += pezzo
    return dati


def _ricevi(s):
    lungo, tipo = struct.unpack(">II", _leggi(s, 8))
    return tipo, _leggi(s, lungo) if lungo else b""


class Brltty:
    """Il server: versione 8, autenticazione come si chiede, 40 celle, driver «bm». Ricorda i pacchetti."""

    def __init__(self, auth=(b.AUTH_NESSUNA,), celle=40, righe=1):
        self.lato, client = socket.socketpair()
        self.client = b._Socket(client)
        self.visti, self.auth, self.celle, self.righe = [], auth, celle, righe
        self.pronto = threading.Event()
        threading.Thread(target=self._gira, daemon=True).start()

    def manda(self, tipo, dati=b""):
        self.lato.sendall(b.pacchetto(tipo, dati))

    def _gira(self):
        try:
            self.manda(b.P_VERSIONE, struct.pack(">I", 8))
            self.visti.append(_ricevi(self.lato))                       # la versione del client
            self.manda(b.P_AUTH, b"".join(struct.pack(">I", a) for a in self.auth))
            if self.auth == (b.AUTH_CHIAVE,):
                self.visti.append(_ricevi(self.lato))
                self.manda(b.P_ACK)
            while True:
                tipo, dati = _ricevi(self.lato)
                self.visti.append((tipo, dati))
                if tipo == b.P_DIMENSIONI:
                    self.manda(b.P_DIMENSIONI, struct.pack(">II", self.celle, self.righe))
                elif tipo == b.P_NOME:
                    self.manda(b.P_NOME, b"bm\0")
                elif tipo == b.P_TTY:
                    self.manda(b.P_ACK)
                    self.pronto.set()
        except (ConnectionError, OSError):
            pass


def _aspetta(cond, secondi=2.0):
    fine = time.monotonic() + secondi
    while not cond() and time.monotonic() < fine:
        time.sleep(0.01)
    return cond()


def test_collegamento_dimensioni_e_modalita_tty():
    srv = Brltty()
    d = b.Driver(lambda g: None, lambda d: None, collegamento=srv.client)
    assert d.celle == 40 and d.righe == 1 and d.nome == "BRLTTY (bm)"
    assert srv.visti[0] == (b.P_VERSIONE, struct.pack(">I", 8))
    assert (b.P_TTY, struct.pack(">I", 0) + b"\x00") in srv.visti     # niente terminale, comandi di BRLTTY
    d.chiudi()


def test_le_celle_si_scrivono_come_brlapi_writedots():
    contenuto = b.scrittura([0x01, 0xC3])
    flag, inizio, misura, lungo = struct.unpack(">IIiI", contenuto[:16])
    assert flag == 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40
    assert (inizio, misura) == (1, -2)
    testo = contenuto[16:16 + lungo].decode("utf-8")
    assert testo == "⠁⣃"
    resto = contenuto[16 + lungo:]
    assert resto[:2] == b"\0\0" and resto[2:4] == bytes([0x01, 0xC3])   # AND a zero, OR con i punti
    assert resto[4:8] == struct.pack(">I", 0) and resto[8:] == b"\x05utf-8"   # cursore spento, caratteri


def test_le_celle_arrivano_a_brltty():
    srv = Brltty(celle=4)
    d = b.Driver(lambda g: None, lambda d: None, collegamento=srv.client)
    d._manda([1, 2, 3, 4])
    assert _aspetta(lambda: any(t == b.P_SCRIVI for t, _ in srv.visti))
    assert (b.P_SCRIVI, b.scrittura([1, 2, 3, 4])) in srv.visti
    d.chiudi()
    assert _aspetta(lambda: any(t == b.P_LASCIA_TTY for t, _ in srv.visti))   # la barra torna a BRLTTY


def test_i_tasti_di_brltty_diventano_gesti_di_grillo():
    srv = Brltty()
    gesti = []
    d = b.Driver(gesti.append, lambda d: None, collegamento=srv.client)
    for codice in (0x20000000 | 24, 0x20000000 | (1 << 16) | 7, 0x20000000 | (0x22 << 16) | 0x103, 0xFF52, 0x61):
        srv.manda(b.P_TASTO, struct.pack(">II", 0, codice))
    assert _aspetta(lambda: len(gesti) == 5)
    assert [(sorted(g.tasti), g.celle) for g in gesti] == [
        (["avanti"], ()), ([], (7,)), (["punto1", "punto2", "spazio"], ()), (["joystick_su"], ()),
        (["carattere:a"], ())]
    d.chiudi()


def test_un_comando_che_grillo_non_usa_non_fa_niente():
    assert b.tasto(0x20000000 | 99) is None
    assert b.tasto(0x20000000 | (0x20 << 16) | 2) == (frozenset({"tasto_backspace"}), ())
    assert b.tasto(b.UNICODE | 0xE8) == (frozenset({"carattere:è"}), ())


def test_con_la_chiave_di_brltty(monkeypatch):
    monkeypatch.setattr(b, "chiave", lambda: b"segreto")
    srv = Brltty(auth=(b.AUTH_CHIAVE,))
    d = b.Driver(lambda g: None, lambda d: None, collegamento=srv.client)
    assert (b.P_AUTH, struct.pack(">I", b.AUTH_CHIAVE) + b"segreto") in srv.visti
    d.chiudi()


def test_senza_la_chiave_che_brltty_vuole_non_ci_si_collega(monkeypatch):
    monkeypatch.setattr(b, "chiave", lambda: None)
    srv = Brltty(auth=(b.AUTH_CHIAVE,))
    with pytest.raises(OSError, match="chiave"):
        b.Driver(lambda g: None, lambda d: None, collegamento=srv.client)


def test_brltty_senza_barra_non_e_una_barra():
    srv = Brltty(celle=0)
    with pytest.raises(OSError, match="non ha una barra"):
        b.Driver(lambda g: None, lambda d: None, collegamento=srv.client)


def test_se_brltty_si_chiude_la_barra_e_persa():
    srv = Brltty()
    perse = []
    d = b.Driver(lambda g: None, perse.append, collegamento=srv.client)
    srv.lato.close()
    assert _aspetta(lambda: perse == [d])


def test_le_varianti_che_saltano_le_finestre_vuote_scorrono_anche_loro():
    assert b.tasto(0x20000000 | 25) == (frozenset({"indietro"}), ())
    assert b.tasto(0x20000000 | 26) == (frozenset({"avanti"}), ())
    assert b.tasto(b.UNICODE | 0xFFFFFF) is None          # fuori da Unicode: ignorato, non un errore


def test_il_collegamento_tcp_non_scade_mentre_si_aspettano_i_tasti(monkeypatch):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    monkeypatch.setattr(b, "PORTA", server.getsockname()[1])
    monkeypatch.setattr(b, "_Pipa", lambda nome: (_ for _ in ()).throw(OSError("niente pipe")))
    c = b.collega()
    try:
        assert c._s.gettimeout() is None
    finally:
        c.chiudi()
        server.close()
