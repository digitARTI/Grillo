# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""One Grillo at a time outside Windows (there it is a mutex, supervisor.py): an exclusive lock on a file of the data
folder. The system releases it when the process ends, even if it crashes. The file holds the PID of whoever has the
lock, so that another process can find the running Grillo (to ask it to open the settings)."""

import os

from .install_mode import data_dir

NAME = "grillo.lock"


def lock(name: str = NAME):
    """The open file with the lock and this process's PID written in it, or None if another process holds it."""
    import fcntl

    f = open(data_dir() / name, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    f.truncate(0)
    f.write(str(os.getpid()))
    f.flush()
    return f


def holder(name: str = NAME) -> int:
    """The PID of the process that holds the lock, 0 if nobody does. It looks by trying the lock for a moment."""
    import fcntl

    try:
        f = open(data_dir() / name, "r")
    except OSError:
        return 0
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            try:
                return int(f.read().strip() or 0)
            except ValueError:
                return 0
        fcntl.flock(f, fcntl.LOCK_UN)
        return 0
