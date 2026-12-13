# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The user's side of the system task \Grillo\Aggiorna (the all-users install: Program Files is not writable).

request() puts the files and richiesta.json in the inbox (%PROGRAMDATA%\Grillo\arrivo), starts the task with
schtasks (any user who has signed in may run it, nobody but the administrators may change it) and waits for the
outcome, which the task writes in %PROGRAMDATA%\Grillo\stato\esito.json, where users can only read. What the task
does is in apply_pending.py. Standard library only.
"""

import json
import logging
import shutil
import subprocess
import time
from pathlib import Path

from . import install_mode
from .i18n import _

log = logging.getLogger("grillo.system_task")

TASK = r"\Grillo\Aggiorna"
REQUEST, OUTCOME = "richiesta.json", "esito.json"
POLL = 0.25


def _outcome(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _clear_own(inbox: Path) -> None:
    """What is left in the inbox from an earlier request that the task never read: only the files this user
    may delete (his own) go; a file of someone else will make the task refuse, and the task empties the inbox."""
    try:
        entries = list(inbox.iterdir())
    except OSError:
        return
    for path in entries:
        try:
            path.unlink()
        except OSError:
            pass


def request(action: dict, files: list[Path], timeout: float = 120.0, root: Path | None = None) -> dict:
    """Asks the task for action ({"azione": ...}, see apply_pending.py) with these files next to it, and waits for
    the outcome: a dict with "esito". It never raises: a task that does not start is {"esito": "errore"}, one that
    does not answer in time is {"esito": "tempo_scaduto"}."""
    inbox, state = install_mode.inbox_dir(), install_mode.state_dir(root)
    before = (_outcome(state / OUTCOME) or {}).get("id")
    try:
        _clear_own(inbox)
        for f in files:
            shutil.copyfile(f, inbox / f.name)
        (inbox / REQUEST).write_text(json.dumps(action), encoding="utf-8")  # last: the files are already there
    except OSError as e:
        log.warning("Inbox not written: %s", e)
        return {"esito": "errore", "messaggio": f"{type(e).__name__}: {e}"}
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Task not started: %s", e)
        return {"esito": "errore", "messaggio": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        log.warning("schtasks /run: %s %s", r.returncode, (r.stderr or r.stdout or "").strip())
        return {"esito": "errore", "messaggio": (r.stderr or r.stdout or "").strip()}
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        data = _outcome(state / OUTCOME)
        if data and data.get("id") and data.get("id") != before:
            return data
        time.sleep(POLL)
    log.warning("The task did not answer in %.0f seconds", timeout)
    return {"esito": "tempo_scaduto"}


def text(outcome: dict) -> str:
    """What to say for an outcome that is not a success."""
    kind = outcome.get("esito")
    if kind == "occupato":
        return _("Grillo is open for another user of this PC: I cannot change it now. Try again when it is closed there.")
    if kind == "tempo_scaduto":
        return _("The Grillo update task did not answer. Try again later.")
    if kind in ("rifiutato", "niente", "non_applicato") and outcome.get("messaggio"):
        return _(str(outcome["messaggio"]))  # the task writes English: here it becomes the user's language
    return _("The Grillo update task could not be started. Try again later.")
