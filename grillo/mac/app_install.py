# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Whether this Grillo is installed as a Mac app. The mark is <root>/mac-app.json, written by the Mac package:
{"base_mac": int, "arch": "arm64" or "x86_64", "app_mac": int}. The app's root (~/Library/Application Support/Grillo)
is the folder that holds grillo/. Run from the source code, and on other systems, there is no mark."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # the same as settings.ROOT

MARKER = "mac-app.json"
RESTART = 75  # exit code with which Grillo asks the app's launcher to start it again


def info(root: Path | None = None) -> dict | None:
    """What mac-app.json says; None if it is missing or cannot be read, or this is not macOS."""
    if sys.platform != "darwin":
        return None
    try:
        data = json.loads(((root or ROOT) / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def installing(root: Path | None = None) -> bool:
    """Whether install-grillo.sh is at work on this root: it holds the lock of install.lock while it runs. A lock file
    left by a script that was killed is not locked."""
    try:
        import fcntl

        with open((root or ROOT) / "install.lock") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # closing the file lets it go
    except BlockingIOError:
        return True
    except (ImportError, OSError):
        return False
    return False


def is_app(root: Path | None = None) -> bool:
    return info(root) is not None
