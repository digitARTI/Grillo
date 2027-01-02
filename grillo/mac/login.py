# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Starting Grillo when the person logs in to the Mac (general.start_with_windows, whose name is of Windows).

A file in ~/Library/LaunchAgents that launchd reads at login. It opens Grillo.app through LaunchServices, as a double
click does, wherever the app is: a Python started by launchd itself would not have the permissions macOS gave to the app.
Only for Grillo installed as an app: from the source code there is no app to open. install-grillo.sh --uninstall takes
the file away. What the person turns off in System Settings, Login Items, macOS keeps off whatever the file says."""

import logging
import os
import plistlib
from pathlib import Path
from typing import Any, Callable

from . import app_install

log = logging.getLogger("grillo.mac.login")

APP = "it.digitarti.grillo"  # mac/Info.plist.in
LABEL = f"{APP}.login"
FILE = f"{LABEL}.plist"
FOLDER = Path.home() / "Library" / "LaunchAgents"


def _job() -> bytes:
    # AssociatedBundleIdentifiers: macOS names Grillo, not "open", in its notice and in Login Items.
    return plistlib.dumps({"Label": LABEL, "RunAtLoad": True, "LimitLoadToSessionType": "Aqua",
                           "ProgramArguments": ["/usr/bin/open", "-b", APP], "AssociatedBundleIdentifiers": [APP]})


def autostart(yes: bool, folder: Path | None = None) -> bool:
    """From the next login on. False if this Grillo is not an app, and nothing was done. OSError if it cannot."""
    if not app_install.is_app():
        return False
    file = (folder or FOLDER) / FILE
    if not yes:
        file.unlink(missing_ok=True)
    elif not _is_there(file):
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_name(f".{FILE}.{os.getpid()}")
        try:
            new.write_bytes(_job())
            new.chmod(0o644)
            new.replace(file)
        finally:
            new.unlink(missing_ok=True)
    log.info("Start at login %s", "on" if yes else "off")
    return True


def _is_there(file: Path) -> bool:
    try:
        return file.read_bytes() == _job()
    except OSError:
        return False


def follow_setting(read: Callable[[str], Any]) -> None:
    """At the start of Grillo. Before the first-run guide is done the person has not chosen yet; who did it before Grillo
    was an app never sees that page."""
    try:
        if read("general.first_start_done"):
            autostart(bool(read("general.start_with_windows")), FOLDER)
    except OSError as e:
        log.warning("Start at login not set: %s", type(e).__name__)
