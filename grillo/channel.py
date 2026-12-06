# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il canale tra i processi di Grillo (fase 2 del piano per l'applicazione unica).

Il supervisore apre una named pipe della sessione e i figli (nucleo, assistente, interfaccia) si
collegano con la chiave casuale che il supervisore passa loro nell'ambiente (GRILLO_CHANNEL).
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

log = logging.getLogger("grillo.channel")

VERSION = 1
ENVIRONMENT = "GRILLO_CHANNEL"
PROCESSES = ("nucleo", "assistente", "interfaccia")
_TOO_MANY = 2000  # messaggi in coda verso un processo che non legge: oltre si buttano


def present() -> bool:
    """Questo processo è stato avviato dal supervisore."""
    return bool(os.environ.get(ENVIRONMENT))


def _encode(msg: dict, data: bytes = b"") -> bytes:
    head = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return len(head).to_bytes(4, "little") + head + data


def _decode(packet: bytes) -> tuple[dict, bytes]:
    n = int.from_bytes(packet[:4], "little")
    return json.loads(packet[4:4 + n].decode("utf-8")), packet[4 + n:]


class _Output:
    """Una connessione con la sua coda e il suo thread di invio: chi invia non aspetta mai."""

    def __init__(self, conn, name: str, on_broken: Callable[[], None] | None = None):
        self.conn, self.name, self.on_broken = conn, name, on_broken
        self._queue: queue.Queue[bytes | None] = queue.Queue()
        self.is_closed = False
        threading.Thread(target=self._run, name=f"canale-{name}", daemon=True).start()

    def send(self, packet: bytes) -> bool:
        if self.is_closed:
            return False
        if self._queue.qsize() > _TOO_MANY:
            log.warning("Il processo %s non legge: butto un messaggio", self.name)
            return False
        self._queue.put(packet)
        return True

    def close(self) -> None:
        self.is_closed = True
        self._queue.put(None)

    def _run(self) -> None:
        while (packet := self._queue.get()) is not None:
            try:
                self.conn.send_bytes(packet)
            except (OSError, EOFError, ValueError):
                self.is_closed = True
                if self.on_broken:
                    self.on_broken()
                return
        try:
            self.conn.close()
        except OSError:
            pass


class Hub:
    """Nel supervisore: accetta i figli e inoltra i loro messaggi.

    su_messaggio(da, msg, dati) riceve quelli per il supervisore e anche «collegato» e
    «scollegato» quando un figlio arriva o se ne va."""

    def __init__(self, on_message: Callable[[str, dict, bytes], None]):
        self.on_message = on_message
        self.key = secrets.token_bytes(32)
        session = ctypes.c_ulong()
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
        user = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("USERNAME", "utente"))
        # PID e una parte casuale nel nome: un altro programma non può aprire la pipe prima di noi con
        # un nome noto (e la chiave fa il resto).
        self.address = f"\\\\.\\pipe\\Grillo-{session.value}-{user}-{os.getpid()}-{secrets.token_hex(4)}"
        self._listener = Listener(self.address, "AF_PIPE", authkey=self.key)
        self._children: dict[str, _Output] = {}
        self._lock = threading.Lock()
        threading.Thread(target=self._accept, name="canale-accetta", daemon=True).start()

    def environment(self) -> dict[str, str]:
        return {ENVIRONMENT: f"{self.address}|{self.key.hex()}"}

    def linked(self) -> list[str]:
        with self._lock:
            return [k for k, u in self._children.items() if not u.is_closed]

    def send(self, a: str, msg: dict, data: bytes = b"") -> bool:
        with self._lock:
            output = self._children.get(a)
        return bool(output) and output.send(_encode(msg, data))

    def to_all(self, msg: dict, data: bytes = b"", except_for: str = "") -> None:
        for who in self.linked():
            if who != except_for:
                self.send(who, msg, data)

    def _accept(self) -> None:
        while True:
            try:
                conn = self._listener.accept()
            except Exception as e:  # chiave sbagliata, client caduto a metà: si aspetta il prossimo
                log.warning("Collegamento al canale rifiutato: %s: %s", type(e).__name__, e)
                continue
            threading.Thread(target=self._serve, args=(conn,), name="canale-figlio", daemon=True).start()

    def _serve(self, conn) -> None:
        who, output = "", None
        try:
            msg, _ = _decode(conn.recv_bytes())
            who = msg.get("chi", "")
            if msg.get("t") != "ciao" or who not in PROCESSES or msg.get("v") != VERSION:
                log.warning("Saluto non valido sul canale: %s", msg)
                conn.close()
                return
            output = _Output(conn, who)
            with self._lock:
                old, self._children[who] = self._children.get(who), output
            if old:
                old.close()
            log.info("Sul canale: %s (processo %s)", who, msg.get("pid"))
            self.on_message(who, {"t": "collegato", "pid": msg.get("pid")}, b"")
            while True:
                msg, data = _decode(conn.recv_bytes())
                self._forward(who, msg, data)
        except (EOFError, OSError, ValueError):
            pass
        finally:
            if who and output:
                with self._lock:
                    if self._children.get(who) is output:
                        del self._children[who]
                output.close()
                log.info("Fuori dal canale: %s", who)
                self.on_message(who, {"t": "scollegato"}, b"")

    def _forward(self, since: str, msg: dict, data: bytes) -> None:
        msg["da"] = since
        a = msg.get("a")
        if a == "supervisore":
            self.on_message(since, msg, data)
        elif a == "tutti":
            self.to_all(msg, data, except_for=since)
        elif a in PROCESSES:
            if not self.send(a, msg, data) and msg.get("id") is not None and msg.get("t") != "risposta":
                # Chi ha chiesto non aspetta invano: il destinatario non c'è.
                self.send(since, {"t": "risposta", "id": msg["id"], "assente": True})
        else:
            log.warning("Messaggio senza destinatario da %s: %s", since, msg.get("t"))


class Link:
    """In un figlio: il suo capo del canale. su_messaggio(msg, dati) gira in un thread a parte."""

    def __init__(self, who: str, on_message: Callable[[dict, bytes], None],
                 on_closed: Callable[[], None] | None = None):
        address, key = os.environ[ENVIRONMENT].split("|")
        self.who = who
        self.on_message, self.on_closed = on_message, on_closed
        self.closed = threading.Event()
        self._conn = Client(address, "AF_PIPE", authkey=bytes.fromhex(key))
        self._output = _Output(self._conn, "supervisore", self._broken)
        self._waits: dict[int, list] = {}
        self._numbers = itertools.count(1)
        self._jobs: queue.Queue = queue.Queue()
        self.send({"t": "ciao", "chi": who, "pid": os.getpid(), "v": VERSION})
        threading.Thread(target=self._read, name="canale-leggi", daemon=True).start()
        threading.Thread(target=self._work_lock, name="canale-lavora", daemon=True).start()

    def send(self, msg: dict, data: bytes = b"") -> bool:
        return self._output.send(_encode(msg, data))

    def ask(self, msg: dict, wait: float = 2.0) -> dict | None:
        """Manda una domanda e aspetta la risposta (None se non arriva in tempo o se non c'è nessuno)."""
        n = next(self._numbers)
        event = threading.Event()
        self._waits[n] = [event, None]
        try:
            self.send({**msg, "id": n})
            if not event.wait(wait):
                return None
            answer = self._waits[n][1]
            return None if answer.get("assente") else answer
        finally:
            self._waits.pop(n, None)

    def reply(self, question: dict, **answer) -> None:
        if question.get("id") is not None and question.get("da"):
            self.send({**answer, "t": "risposta", "a": question["da"], "id": question["id"]})

    def close(self) -> None:
        self._output.close()

    def _broken(self) -> None:
        if not self.closed.is_set():
            self.closed.set()
            if self.on_closed:
                self.on_closed()

    def _read(self) -> None:
        try:
            while True:
                msg, data = _decode(self._conn.recv_bytes())
                if msg.get("t") == "risposta" and msg.get("id") in self._waits:
                    wait = self._waits[msg["id"]]
                    wait[1] = msg
                    wait[0].set()
                else:
                    self._jobs.put((msg, data))
        except (EOFError, OSError, ValueError):
            pass
        log.info("Canale chiuso: il supervisore non c'è più")
        self._jobs.put(None)
        self._broken()

    def _work_lock(self) -> None:
        while (work := self._jobs.get()) is not None:
            try:
                self.on_message(*work)
            except Exception:
                log.exception("Errore su un messaggio del canale (%s)", work[0].get("t"))
