# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Closes what a shell command of the assistant started (shell.py), also when Grillo is gone.

The guard is a small Python of its own, started before the command. It finds the processes of the command's sandbox by
its mark and ends them: when Grillo says that the command has finished, or when Grillo falls or says nothing in time.
Only the standard library here: it starts with -I -S, in a moment.
"""

import ctypes
import os
import select
import signal
import sys
import time

READY, CLOSE = b"ready\n", b"close\n"
FIRST = 5.0   # seconds of trying before the answer to Grillo
MORE = 60.0   # seconds the guard goes on trying, when something does not let itself be closed

_lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib") if sys.platform == "darwin" else None
_ZOMBIE = 5


def may_ask(pid: int, service: str) -> bool:
    """Whether that process may ask for that service. sandbox_check is in the system library, not in the documents."""
    check = _lib.sandbox_check
    check.argtypes, check.restype = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int), ctypes.c_int   # then the service
    return check(pid, b"mach-lookup", 0x40000000 | 2, ctypes.c_char_p(service.encode())) == 0   # no report | its name


def _whose(pid: int, mark: str) -> bool | None:
    """Whether that process is of the sandbox with that mark: the sandbox stays on whoever leaves the group, or loses its
    parent. Outside any sandbox both names are allowed, in another one both are denied.

    The dead are denied everything too. So one of others that ends between the two questions, or enters a sandbox of its
    own, would look like ours: the mark is asked for again. None: it changed meanwhile, this time nothing is known."""
    if not may_ask(pid, mark) or may_ask(pid, mark + ".other"):
        return False
    return True if may_ask(pid, mark) else None


def ours(pid: int, mark: str) -> bool:
    """A process of the sandbox with that mark, for sure."""
    return _whose(pid, mark) is True


def _pids() -> set[int]:
    """Every process, in one look. macOS leaves out without a word those that end while it makes the list."""
    room = _lib.proc_listallpids(None, 0) + 500
    found = (ctypes.c_int * room)()
    n = _lib.proc_listallpids(found, ctypes.sizeof(found))
    return set(found[:n]) if 0 < n < room else set()   # empty: the look does not count


def _status(pid: int) -> int:
    """How that process is (_ZOMBIE: dead, not yet collected); 0 if it is not there, or is being born."""
    info = (ctypes.c_uint32 * 16)()   # proc_bsdshortinfo: pid, parent, group, status...
    return info[3] if _lib.proc_pidinfo(pid, 13, ctypes.c_uint64(1), info, ctypes.sizeof(info)) > 0 else 0


def _newborn() -> int:
    """The number of a process born now, and already ended. macOS gives the numbers in order."""
    pid = os.fork()
    if not pid:
        os._exit(0)
    os.waitpid(pid, 0)
    return pid


def _end(pid: int, mark: str) -> bool | None:
    """Ends that process if it is of that sandbox. The answer is that of _whose."""
    if whose := _whose(pid, mark):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return whose


def close(mark: str, seconds: float) -> tuple[int, bool]:
    """Ends every process of that sandbox: how many, and whether none is left for sure.

    One that forks and exits without stopping is never there when it is looked at, so a look that finds nobody proves
    nothing by itself. It does if nobody was born meanwhile: two processes of ours, one before and one after, have
    numbers in a row. Then whoever is left has not forked, was there for the whole look, and was seen."""
    closed: set[int] = set()
    others: set[int] = {0, os.getpid()}
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        before = _newborn()
        there = _pids()
        sure = bool(there)
        others &= there   # the number of one that ended can go to a new one
        for pid in sorted(there - others, reverse=True):   # the newest first
            if (ended := _end(pid, mark)) is not False:
                if ended:
                    closed.add(pid)
                sure = False   # also when nothing is known of it: it is looked at again
            elif status := _status(pid):
                others.add(pid)
                sure = sure and status != _ZOMBIE   # dead since when? Maybe after this look, with a child
            else:
                sure = False
        after = _newborn()
        if sure and after > before and others.issuperset(range(before + 1, after)):
            return len(closed), True
        # Someone is being born: waited for at the next numbers, where the next of such a chain will be.
        pid, until = after + 1, time.monotonic() + 0.01
        while time.monotonic() < until:
            for near in range(pid, pid + 6):
                if (ended := _end(near, mark)) is not False:   # None: maybe one of the chain, already gone
                    if ended:
                        closed.add(near)
                    pid, until = near + 1, time.monotonic() + 0.01
                    break
    return len(closed), False


def watch() -> None:
    """The guard. From its input: the mark and the seconds, then CLOSE, which it answers with how many it closed and
    whether none is left. The end of the input means that Grillo is gone."""
    for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGQUIT", "SIGUSR1", "SIGUSR2", "SIGALRM", "SIGPIPE"):
        signal.signal(getattr(signal, name), signal.SIG_IGN)   # the command may send them to everyone
    mark, seconds = os.read(0, 4096).decode().split()
    close(mark + ".none", 0.5)   # of no process: the functions of the system are all there, better to know now
    os.write(1, READY)
    if select.select([0], [], [], float(seconds))[0] and os.read(0, 64) == CLOSE:
        closed, clear = close(mark, FIRST)
        try:
            os.write(1, b"%d %d\n" % (closed, clear))
        except OSError:
            pass
        if clear:
            return
    for _again in range(3):   # a sandbox that was just starting is not recognized yet
        close(mark, MORE)
        time.sleep(0.5)


if __name__ == "__main__":
    watch()
