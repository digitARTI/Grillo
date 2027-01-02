# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The channel between Grillo's processes (phase 2 of the single-application plan).

The supervisor opens a named pipe (a Unix socket on the Mac) for the session and the children (core, assistant, interface) connect with
the random key the supervisor passes them in the environment (GRILLO_CHANNEL; on the Mac through a pipe, see
private_env.py).
Authentication goes both ways (multiprocessing.connection): a program without the key
can neither talk to Grillo nor pose as the supervisor.

Each message is a JSON dictionary with "t" (what it is) and "a" (who it goes to: core, assistant,
interface, supervisor, everyone); the supervisor forwards it and adds "da" (from). A message can
carry bytes, for example the audio of an answer.

Rules:
- send() never waits: it queues and returns. The keyboard hook thread can call it;
- messages arrive on a separate thread, one at a time: whoever receives them must not block for long;
- ask() waits for an answer, but must not be called from the thread that receives messages;
- a confirmation of a risky action is given only by whoever heard the user (the core's keys,
  the overlay, the display): the channel carries it, it does not invent it.
"""

import itertools
import json
import logging
import os
import queue
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
from multiprocessing.connection import Client, Listener
from typing import Callable

from . import private_env

log = logging.getLogger("grillo.channel")

VERSION = 1
ENVIRONMENT = "GRILLO_CHANNEL"
PROCESSES = ("nucleo", "assistente", "interfaccia")
STUCK_AFTER = 30.0  # seconds without an "alive" from the reader thread after which the core is stopped (by the supervisor, or by itself with uiAccess)
JUMP = 5.0          # a check round farther than this from the previous one: the PC was suspended
_TOO_MANY = 2000  # messages queued towards a process that is not reading: beyond this they are dropped


_started_by_supervisor = False  # known also after Link has removed the key from the environment


def present() -> bool:
    """This process was started by the supervisor."""
    return _started_by_supervisor or bool(private_env.everything().get(ENVIRONMENT))


def address_family(address: str) -> str:
    """The kind of address: a Windows named pipe, or else a Unix socket (macOS)."""
    return "AF_PIPE" if address.startswith("\\\\.\\pipe\\") else "AF_UNIX"


_SOCKET_LIMIT = 100  # the path of a Unix socket must fit in about 104 characters


def _unix_address() -> str:
    """A socket in a folder only we can enter: another user cannot reach or replace it."""
    name = f"grillo-{os.getpid()}-{secrets.token_hex(4)}.sock"
    folder = tempfile.mkdtemp(prefix="grillo-")  # 0700
    if len(os.path.join(folder, name)) > _SOCKET_LIMIT:
        shutil.rmtree(folder, ignore_errors=True)
        folder = tempfile.mkdtemp(prefix="grillo-", dir="/tmp")
    return os.path.join(folder, name)


def _encode(msg: dict, data: bytes = b"") -> bytes:
    head = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return len(head).to_bytes(4, "little") + head + data


def _decode(packet: bytes) -> tuple[dict, bytes]:
    n = int.from_bytes(packet[:4], "little")
    return json.loads(packet[4:4 + n].decode("utf-8")), packet[4 + n:]


class _Output:
    """A connection with its queue and its sending thread: whoever sends never waits."""

    def __init__(self, conn, name: str, on_broken: Callable[[], None] | None = None):
        self.conn, self.name, self.on_broken = conn, name, on_broken
        self._queue: queue.Queue[bytes | None] = queue.Queue()
        self.is_closed = False
        threading.Thread(target=self._run, name=f"canale-{name}", daemon=True).start()

    def send(self, packet: bytes) -> bool:
        if self.is_closed:
            return False
        if self._queue.qsize() > _TOO_MANY:
            log.warning("Process %s is not reading: dropping a message", self.name)
            return False
        self._queue.put(packet)
        return True

    def close(self) -> None:
        self.is_closed = True
        self._queue.put(None)

    def drain(self, timeout: float) -> bool:
        """Waits, at most timeout seconds, until what was sent has left. True if it has."""
        end = time.monotonic() + timeout
        while self._queue.unfinished_tasks and not self.is_closed and time.monotonic() < end:
            time.sleep(0.01)
        return not self._queue.unfinished_tasks

    def _run(self) -> None:
        while (packet := self._queue.get()) is not None:
            try:
                self.conn.send_bytes(packet)
            except (OSError, EOFError, ValueError):
                self.is_closed = True
                if self.on_broken:
                    self.on_broken()
                return
            finally:
                self._queue.task_done()
        try:
            self.conn.close()
        except OSError:
            pass


class Hub:
    """In the supervisor: accepts the children and forwards their messages.

    on_message(from, msg, data) receives those for the supervisor and also "linked" and
    "unlinked" when a child arrives or leaves."""

    def __init__(self, on_message: Callable[[str, dict, bytes], None]):
        self.on_message = on_message
        self.key = secrets.token_bytes(32)
        self._closed = False
        if sys.platform == "win32":
            import ctypes
            session = ctypes.c_ulong()
            ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
            user = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("USERNAME", "utente"))
            # PID and a random part in the name: another program cannot open the pipe before us with
            # a known name (and the key does the rest).
            self.address = f"\\\\.\\pipe\\Grillo-{session.value}-{user}-{os.getpid()}-{secrets.token_hex(4)}"
        else:
            self.address = _unix_address()
        try:
            self._listener = Listener(self.address, address_family(self.address), authkey=self.key)
        except BaseException:
            self._remove_folder()
            raise
        self._children: dict[str, _Output] = {}
        self._lock = threading.Lock()
        threading.Thread(target=self._accept, name="canale-accetta", daemon=True).start()

    def environment(self) -> dict[str, str]:
        return {ENVIRONMENT: f"{self.address}|{self.key.hex()}"}

    def close(self) -> None:
        """Closes the listener (the accepting thread ends); on the Mac it removes the socket and its folder."""
        self._closed = True
        try:
            self._listener.close()
        except OSError:
            pass
        self._remove_folder()

    def _remove_folder(self) -> None:
        if address_family(self.address) == "AF_UNIX":
            shutil.rmtree(os.path.dirname(self.address), ignore_errors=True)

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
            except Exception as e:  # wrong key, client dropped halfway: wait for the next one
                if self._closed:
                    return
                log.warning("Connection to the channel refused: %s: %s", type(e).__name__, e)
                continue
            threading.Thread(target=self._serve, args=(conn,), name="canale-figlio", daemon=True).start()

    def _serve(self, conn) -> None:
        who, output = "", None
        try:
            msg, _ = _decode(conn.recv_bytes())
            who = msg.get("chi", "")
            if msg.get("t") != "ciao" or who not in PROCESSES or msg.get("v") != VERSION:
                log.warning("Invalid greeting on the channel: %s", msg)
                conn.close()
                return
            output = _Output(conn, who)
            with self._lock:
                old, self._children[who] = self._children.get(who), output
            if old:
                old.close()
            log.info("On the channel: %s (process %s)", who, msg.get("pid"))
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
                log.info("Off the channel: %s", who)
                self.on_message(who, {"t": "scollegato"}, b"")

    def _forward(self, since: str, msg: dict, data: bytes) -> None:
        msg["da"] = since
        a = msg.get("a")
        if a == "supervisore":
            self.on_message(since, msg, data)
        elif a == "tutti":
            self.to_all(msg, data, except_for=since)
            if msg.get("t") == "impostazioni_cambiate":   # the supervisor follows the settings too
                self.on_message(since, msg, data)
        elif a in PROCESSES:
            if not self.send(a, msg, data) and msg.get("id") is not None and msg.get("t") != "risposta":
                # Whoever asked does not wait in vain: the recipient is not there.
                self.send(since, {"t": "risposta", "id": msg["id"], "assente": True})
        else:
            log.warning("Message without a recipient from %s: %s", since, msg.get("t"))


class Link:
    """In a child: its end of the channel. on_message(msg, data) runs on a separate thread."""

    def __init__(self, who: str, on_message: Callable[[dict, bytes], None],
                 on_closed: Callable[[], None] | None = None):
        global _started_by_supervisor
        # Out of the environment: the programs started from here must not receive it.
        given = private_env.values.pop(ENVIRONMENT, "")
        address, key = (os.environ.pop(ENVIRONMENT, "") or given).split("|")
        _started_by_supervisor = True
        self.who = who
        self.on_message, self.on_closed = on_message, on_closed
        self.closed = threading.Event()
        self._conn = Client(address, address_family(address), authkey=bytes.fromhex(key))
        self._output = _Output(self._conn, "supervisore", self._broken)
        self._waits: dict[int, list] = {}
        self._numbers = itertools.count(1)
        self._jobs: queue.Queue = queue.Queue()
        self.send({"t": "ciao", "chi": who, "pid": os.getpid(), "v": VERSION})
        threading.Thread(target=self._read, name="canale-leggi", daemon=True).start()
        threading.Thread(target=self._work_lock, name="canale-lavora", daemon=True).start()

    def send(self, msg: dict, data: bytes = b"") -> bool:
        return self._output.send(_encode(msg, data))

    def drain(self, timeout: float = 1.0) -> bool:
        """Before the process ends: waits, at most timeout seconds, for the messages sent to leave."""
        return self._output.drain(timeout)

    def ask(self, msg: dict, wait: float = 2.0) -> dict | None:
        """Sends a question and waits for the answer (None if it does not arrive in time or if there is nobody)."""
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
        log.info("Channel closed: the supervisor is gone")
        self._jobs.put(None)
        self._broken()

    def _work_lock(self) -> None:
        while (work := self._jobs.get()) is not None:
            try:
                self.on_message(*work)
            except Exception:
                log.exception("Error on a channel message (%s)", work[0].get("t"))
