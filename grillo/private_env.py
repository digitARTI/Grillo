# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Mac: the keys stay out of the environment of Grillo's processes.

macOS keeps the variables a process was started with in that process's memory and gives them to any program of the same
user that asks (KERN_PROCARGS2), even after they are removed, and the sandbox of the assistant's commands
(mac/shell.py) cannot forbid it. So, as soon as the settings are loaded:
- the variables that hold a key are taken out of the environment, and wiped where macOS reads them;
- the supervisor gives its children the keys, and the key of the channel, through a pipe (start), never as variables.

The address of a proxy, when it has a password inside, is looked for by the libraries and not by Grillo: it stays in
os.environ, where Python reads it, and not in the variables of the system, which the programs started from here receive.

On Windows nothing changes: a command there can read Grillo's memory anyway, sandbox or not.
"""

import collections
import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAC = sys.platform == "darwin"
PIPE = "GRILLO_PRIVATE"   # the number of the pipe's descriptor, in a child of the supervisor

# The names that hold a key, also those Grillo does not know, and the addresses with a password or a key inside. Of what is
# called an address, as those of the services, every value: a key can also be a piece of the path.
_NAME = re.compile(r"(KEYS?|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIALS?)(_|$)|(^|_)URLS?$", re.I)
_ADDRESS = re.compile(r"://([^/\s]*@|\S*[?&#;][^\s=]+=)")
_PROXY = re.compile(r"_proxy$", re.I)

values: dict[str, str] = {}   # what was taken out: the settings read it after the environment (everything)


def _secret(name: str, value: str) -> bool:
    return bool(_NAME.search(name) or _ADDRESS.search(value))


def _wipe(names: set[str]) -> None:
    """Zeros in place of the values, in the memory the process was started with."""
    get = ctypes.CDLL(None)._NSGetEnviron
    get.restype = ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    entries, i = get().contents, 0
    while entries and (at := entries[i]):
        name, _, value = ctypes.string_at(at).partition(b"=")
        if os.fsdecode(name) in names:
            ctypes.memset(at + len(name) + 1, 0, len(value))
        i += 1


def hide() -> None:
    """Takes the keys out of this process's environment."""
    if not MAC:
        return
    found = {k: v for k, v in os.environ.items() if _secret(k, v)}
    _wipe(set(found))
    for name, value in found.items():
        values.setdefault(name, value)
        del os.environ[name]
    _proxies()


def _proxies() -> None:
    for name, value in values.items():
        if _PROXY.search(name):
            os.environ[name] = value
            os.unsetenv(name)   # only from the system's variables: os.environ does not notice


def _receive() -> None:
    """What the supervisor gave this process."""
    given = os.environ.pop(PIPE, "")
    if not MAC or not given:
        return
    try:
        with open(int(given), "rb") as pipe:
            values.update(json.loads(pipe.read()))
        _proxies()
    except (OSError, ValueError):   # without the key of the channel the process says so and stops (core.py, channel.py)
        pass


def load(env: Path) -> None:
    """The .env in the environment, as always: it does not replace the variables already set. Its keys do not stay there."""
    from dotenv import load_dotenv

    load_dotenv(env)
    hide()


def everything():
    """The environment with the keys that were taken out of it."""
    return collections.ChainMap(os.environ, values)


def start(command: list[str], private: dict[str, str], env: dict[str, str], **options) -> subprocess.Popen:
    """Popen for a child of the supervisor. private: what must not be seen in its environment."""
    if not MAC:
        return subprocess.Popen(command, env={**env, **private}, **options)
    env = {k: v for k, v in env.items() if not _secret(k, v)}   # the proxies: they are in values
    out, into = os.pipe()
    with open(into, "wb") as pipe:
        try:
            child = subprocess.Popen(command, env={**env, PIPE: str(out)}, pass_fds=(out,), **options)
        finally:
            os.close(out)
        try:
            pipe.write(json.dumps({**values, **private}).encode())
            pipe.flush()
        except BrokenPipeError:   # it has already fallen: the supervisor will see it
            pass
    return child


_receive()
hide()
