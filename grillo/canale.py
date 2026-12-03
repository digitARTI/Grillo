# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il canale tra i processi di Grillo (fase 2 del piano per l'applicazione unica).

Il supervisore apre una named pipe della sessione e i figli (nucleo, assistente, interfaccia) si
collegano con la chiave casuale che il supervisore passa loro nell'ambiente (GRILLO_CANALE).
L'autenticazione è nei due sensi (multiprocessing.connection): un programma che non ha la chiave
non può né parlare a Grillo né fingersi il supervisore.

Ogni messaggio è un dizionario JSON con «t» (che cos'è) e «a» (a chi va: nucleo, assistente,
interfaccia, supervisore, tutti); il supervisore lo inoltra e aggiunge «da». Un messaggio può
portare dei byte, per esempio l'audio di una risposta.

Regole:
- invia() non aspetta mai: mette in coda e torna. Il thread dell'hook di tastiera lo può chiamare;
- i messaggi arrivano in un thread a parte, uno alla volta: chi li riceve non deve bloccarsi a lungo;
- chiedi() aspetta una risposta, ma non va chiamato dal thread che riceve i messaggi;
- una conferma di un'azione rischiosa la dà solo chi ha sentito l'utente (i tasti del nucleo,
  l'overlay, il display): il canale la porta, non la inventa.
"""

import ctypes
import itertools
import json
import logging
import os
import queue
import re
import secrets
import threading
from multiprocessing.connection import Client, Listener
from typing import Callable

log = logging.getLogger("grillo.canale")

VERSIONE = 1
AMBIENTE = "GRILLO_CANALE"
PROCESSI = ("nucleo", "assistente", "interfaccia")
_TROPPI = 2000  # messaggi in coda verso un processo che non legge: oltre si buttano


def presente() -> bool:
    """Questo processo è stato avviato dal supervisore."""
    return bool(os.environ.get(AMBIENTE))


def _codifica(msg: dict, dati: bytes = b"") -> bytes:
    testa = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return len(testa).to_bytes(4, "little") + testa + dati


def _decodifica(pacco: bytes) -> tuple[dict, bytes]:
    n = int.from_bytes(pacco[:4], "little")
    return json.loads(pacco[4:4 + n].decode("utf-8")), pacco[4 + n:]


class _Uscita:
    """Una connessione con la sua coda e il suo thread di invio: chi invia non aspetta mai."""

    def __init__(self, conn, nome: str, su_rotta: Callable[[], None] | None = None):
        self.conn, self.nome, self.su_rotta = conn, nome, su_rotta
        self._coda: queue.Queue[bytes | None] = queue.Queue()
        self.chiusa = False
        threading.Thread(target=self._gira, name=f"canale-{nome}", daemon=True).start()

    def invia(self, pacco: bytes) -> bool:
        if self.chiusa:
            return False
        if self._coda.qsize() > _TROPPI:
            log.warning("Il processo %s non legge: butto un messaggio", self.nome)
            return False
        self._coda.put(pacco)
        return True

    def chiudi(self) -> None:
        self.chiusa = True
        self._coda.put(None)

    def _gira(self) -> None:
        while (pacco := self._coda.get()) is not None:
            try:
                self.conn.send_bytes(pacco)
            except (OSError, EOFError, ValueError):
                self.chiusa = True
                if self.su_rotta:
                    self.su_rotta()
                return
        try:
            self.conn.close()
        except OSError:
            pass


class Centrale:
    """Nel supervisore: accetta i figli e inoltra i loro messaggi.

    su_messaggio(da, msg, dati) riceve quelli per il supervisore e anche «collegato» e
    «scollegato» quando un figlio arriva o se ne va."""

    def __init__(self, su_messaggio: Callable[[str, dict, bytes], None]):
        self.su_messaggio = su_messaggio
        self.chiave = secrets.token_bytes(32)
        sessione = ctypes.c_ulong()
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sessione))
        utente = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("USERNAME", "utente"))
        # PID e una parte casuale nel nome: un altro programma non può aprire la pipe prima di noi con
        # un nome noto (e la chiave fa il resto).
        self.indirizzo = f"\\\\.\\pipe\\Grillo-{sessione.value}-{utente}-{os.getpid()}-{secrets.token_hex(4)}"
        self._ascolto = Listener(self.indirizzo, "AF_PIPE", authkey=self.chiave)
        self._figli: dict[str, _Uscita] = {}
        self._lock = threading.Lock()
        threading.Thread(target=self._accetta, name="canale-accetta", daemon=True).start()

    def ambiente(self) -> dict[str, str]:
        return {AMBIENTE: f"{self.indirizzo}|{self.chiave.hex()}"}

    def collegati(self) -> list[str]:
        with self._lock:
            return [k for k, u in self._figli.items() if not u.chiusa]

    def invia(self, a: str, msg: dict, dati: bytes = b"") -> bool:
        with self._lock:
            uscita = self._figli.get(a)
        return bool(uscita) and uscita.invia(_codifica(msg, dati))

    def a_tutti(self, msg: dict, dati: bytes = b"", tranne: str = "") -> None:
        for chi in self.collegati():
            if chi != tranne:
                self.invia(chi, msg, dati)

    def _accetta(self) -> None:
        while True:
            try:
                conn = self._ascolto.accept()
            except Exception as e:  # chiave sbagliata, client caduto a metà: si aspetta il prossimo
                log.warning("Collegamento al canale rifiutato: %s: %s", type(e).__name__, e)
                continue
            threading.Thread(target=self._servi, args=(conn,), name="canale-figlio", daemon=True).start()

    def _servi(self, conn) -> None:
        chi, uscita = "", None
        try:
            msg, _ = _decodifica(conn.recv_bytes())
            chi = msg.get("chi", "")
            if msg.get("t") != "ciao" or chi not in PROCESSI or msg.get("v") != VERSIONE:
                log.warning("Saluto non valido sul canale: %s", msg)
                conn.close()
                return
            uscita = _Uscita(conn, chi)
            with self._lock:
                vecchia, self._figli[chi] = self._figli.get(chi), uscita
            if vecchia:
                vecchia.chiudi()
            log.info("Sul canale: %s (processo %s)", chi, msg.get("pid"))
            self.su_messaggio(chi, {"t": "collegato", "pid": msg.get("pid")}, b"")
            while True:
                msg, dati = _decodifica(conn.recv_bytes())
                self._inoltra(chi, msg, dati)
        except (EOFError, OSError, ValueError):
            pass
        finally:
            if chi and uscita:
                with self._lock:
                    if self._figli.get(chi) is uscita:
                        del self._figli[chi]
                uscita.chiudi()
                log.info("Fuori dal canale: %s", chi)
                self.su_messaggio(chi, {"t": "scollegato"}, b"")

    def _inoltra(self, da: str, msg: dict, dati: bytes) -> None:
        msg["da"] = da
        a = msg.get("a")
        if a == "supervisore":
            self.su_messaggio(da, msg, dati)
        elif a == "tutti":
            self.a_tutti(msg, dati, tranne=da)
        elif a in PROCESSI:
            if not self.invia(a, msg, dati) and msg.get("id") is not None and msg.get("t") != "risposta":
                # Chi ha chiesto non aspetta invano: il destinatario non c'è.
                self.invia(da, {"t": "risposta", "id": msg["id"], "assente": True})
        else:
            log.warning("Messaggio senza destinatario da %s: %s", da, msg.get("t"))


class Collegamento:
    """In un figlio: il suo capo del canale. su_messaggio(msg, dati) gira in un thread a parte."""

    def __init__(self, chi: str, su_messaggio: Callable[[dict, bytes], None],
                 su_chiuso: Callable[[], None] | None = None):
        indirizzo, chiave = os.environ[AMBIENTE].split("|")
        self.chi = chi
        self.su_messaggio, self.su_chiuso = su_messaggio, su_chiuso
        self.chiuso = threading.Event()
        self._conn = Client(indirizzo, "AF_PIPE", authkey=bytes.fromhex(chiave))
        self._uscita = _Uscita(self._conn, "supervisore", self._rotto)
        self._attese: dict[int, list] = {}
        self._numeri = itertools.count(1)
        self._lavori: queue.Queue = queue.Queue()
        self.invia({"t": "ciao", "chi": chi, "pid": os.getpid(), "v": VERSIONE})
        threading.Thread(target=self._leggi, name="canale-leggi", daemon=True).start()
        threading.Thread(target=self._lavora, name="canale-lavora", daemon=True).start()

    def invia(self, msg: dict, dati: bytes = b"") -> bool:
        return self._uscita.invia(_codifica(msg, dati))

    def chiedi(self, msg: dict, attesa: float = 2.0) -> dict | None:
        """Manda una domanda e aspetta la risposta (None se non arriva in tempo o se non c'è nessuno)."""
        n = next(self._numeri)
        evento = threading.Event()
        self._attese[n] = [evento, None]
        try:
            self.invia({**msg, "id": n})
            if not evento.wait(attesa):
                return None
            risposta = self._attese[n][1]
            return None if risposta.get("assente") else risposta
        finally:
            self._attese.pop(n, None)

    def rispondi(self, domanda: dict, **risposta) -> None:
        if domanda.get("id") is not None and domanda.get("da"):
            self.invia({**risposta, "t": "risposta", "a": domanda["da"], "id": domanda["id"]})

    def chiudi(self) -> None:
        self._uscita.chiudi()

    def _rotto(self) -> None:
        if not self.chiuso.is_set():
            self.chiuso.set()
            if self.su_chiuso:
                self.su_chiuso()

    def _leggi(self) -> None:
        try:
            while True:
                msg, dati = _decodifica(self._conn.recv_bytes())
                if msg.get("t") == "risposta" and msg.get("id") in self._attese:
                    attesa = self._attese[msg["id"]]
                    attesa[1] = msg
                    attesa[0].set()
                else:
                    self._lavori.put((msg, dati))
        except (EOFError, OSError, ValueError):
            pass
        log.info("Canale chiuso: il supervisore non c'è più")
        self._lavori.put(None)
        self._rotto()

    def _lavora(self) -> None:
        while (lavoro := self._lavori.get()) is not None:
            try:
                self.su_messaggio(*lavoro)
            except Exception:
                log.exception("Errore su un messaggio del canale (%s)", lavoro[0].get("t"))
