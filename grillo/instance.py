# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""One Grillo at a time outside Windows (there it is a mutex, supervisor.py): an exclusive lock on a file of the data
folder. The system releases it when the process ends, even if it crashes. The file holds the PID of whoever has the
lock, so that another process can find the running Grillo (to ask it to open the settings)."""

import os

from .install_mode import data_dir

NAME = "grillo.lock"


def lock(name: str = NAME, role: str = ""):
    """The open file with the lock and this process's PID written in it, then the role (for example "supervisor":
    only a supervisor takes SIGUSR1 to open the settings), or None if another process holds it."""
    import fcntl

    f = open(data_dir() / name, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    f.truncate(0)
    f.write(f"{os.getpid()} {role}".strip())
    f.flush()
    return f


def holder(name: str = NAME) -> int:
    """The PID of the process that holds the lock, 0 if nobody does. It looks by trying the lock for a moment."""
    return holder_role(name)[0]


def holder_role(name: str = NAME) -> tuple[int, str]:
    """(PID, role) of the process that holds the lock; (0, "") if nobody does."""
    import fcntl

    try:
        f = open(data_dir() / name, "r")
    except OSError:
        return 0, ""
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            parts = f.read().split()
            try:
                return int(parts[0]), (parts[1] if len(parts) > 1 else "")
            except (IndexError, ValueError):
                return 0, ""
        fcntl.flock(f, fcntl.LOCK_UN)
        return 0, ""
