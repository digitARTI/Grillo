# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the file of «Report a problem» (../report.py) needs of macOS: what it says of this Mac, the names to take out,
the folders, a write that does not wait for a question of macOS, and the clipboard.

Nothing here asks for a permission: who collects a report must not make a request of macOS appear."""

import contextlib
import functools
import logging
import re
import subprocess
import threading
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("grillo.report")

SAVE_WAIT = 3.0  # seconds: how long a folder has to take the file, see write_in_time
CLOSING_WAIT = 0.5  # the same while Grillo closes: it gives the process reporting.CLOSE_WAIT seconds for everything
_ASK_WAIT = 3.0  # seconds: how long a command of the system has to answer
_SYSTEM_VERSION = "/System/Library/CoreServices/SystemVersion.plist"


def _ask(*command: str) -> str:
    """What a command of the system says; empty if it fails."""
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=_ASK_WAIT).stdout.strip()
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ""


# --- this Mac -----------------------------------------------------------------------------------------

def _macos() -> str:
    import plistlib

    with open(_SYSTEM_VERSION, "rb") as f:
        d = plistlib.load(f)
    return f"{d['ProductVersion']} ({d['ProductBuildVersion']})"


def _processor() -> str:
    """The one Grillo's Python runs for, and the one of the Mac: on Apple silicon an Intel Python is translated."""
    import platform

    translated = _ask("/usr/sbin/sysctl", "-n", "sysctl.proc_translated") == "1"
    chip = _ask("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")
    return platform.machine() + (", translated by Rosetta" if translated else "") + (f" ({chip})" if chip else "")


def _permission(name: str) -> Callable[[], str]:
    def ask() -> str:
        from . import permissions

        return "given" if getattr(permissions, name)() else "MISSING"

    return ask


def _microphone() -> str:
    import AVFoundation

    status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(AVFoundation.AVMediaTypeAudio)
    return {0: "not asked yet", 3: "given"}.get(int(status), "MISSING")  # 1: restricted, 2: denied


def _voiceover() -> str:
    from . import safety

    return "on" if safety.voiceover_running() else "off"


# The permissions are those of the process that writes the report: it is the one that reads the apps.
FACTS: tuple[tuple[str, Callable[[], str]], ...] = (
    ("macOS", _macos), ("Processor", _processor),
    ("Permission, Accessibility", _permission("accessibility")),
    ("Permission, Input monitoring", _permission("input_monitoring")),
    ("Permission, Screen recording", _permission("screen_recording")),
    ("Permission, Microphone", _microphone), ("VoiceOver", _voiceover))


def facts() -> list[str]:
    """A line each; one that cannot be known does not stop the others."""
    out = []
    for what, ask in FACTS:
        try:
            out.append(f"{what}: {ask()}")
        except Exception as e:
            log.warning("%s not known: %s", what, type(e).__name__)
            out.append(f"{what}: not known ({type(e).__name__})")
    return out


# --- the names to take out -----------------------------------------------------------------------------

# The words of the names Apple gives to every Mac: a computer called only so says nothing of anyone, and taking it out
# would spoil the rest of the report.
_EVERY_MAC = {"mac", "imac", "macbook", "book", "pro", "air", "mini", "studio", "apple", "computer", "localhost", "local",
              "lan", "home"}
# Words of Grillo and of the system that are somebody's name too: the report is full of them.
_NOT_A_NAME = _EVERY_MAC | {"grillo", "windows", "reader", "user", "utente", "admin", "administrator", "desktop", "log"}
# How a device is called, next to the name of its owner.
_DEVICE = (r"(?:iphone|ipad|ipod|imac|macbook|mac|airpods?|beats|homepod|watch|headset|headphones?|earbuds|speaker|keyboard|mouse"
           r"|trackpad|phone|tv|pc|cuffie|auricolari|altoparlante|tastiera|telefono|computer)")


def _full_name() -> str:
    """The name of the person, as in Users and groups."""
    import os
    import pwd

    return pwd.getpwuid(os.getuid()).pw_gecos


@functools.cache
def _scutil(what: str) -> str:
    return _ask("/usr/sbin/scutil", "--get", what)


def names() -> tuple[list[str], list[str]]:
    """The names of the person, and those of this Mac: the one of Sharing («MacBook di Luisa»), the one of the local
    network («MacBook-di-Luisa») and the one of the host."""
    users, computers = [], []
    with contextlib.suppress(OSError, KeyError, ImportError):
        users.append(_full_name())
    for what in ("ComputerName", "LocalHostName", "HostName"):
        with contextlib.suppress(OSError):
            computers.append(_scutil(what))
    return users, computers


def telling(computers: list[str]) -> list[str]:
    """The names of a computer, with and without the domain (.local), except those any Mac may have."""
    every = dict.fromkeys(n for name in computers for n in (name, name.partition(".")[0]))
    return [n for n in every if not {w.lower() for w in re.findall(r"[^\W\d_]+", n)} <= _EVERY_MAC]


def without_owner(text: str) -> str:
    """The devices take the name of their owner, each its own way («AirPods di Luisa», «Luisa’s iPhone», «Cuffie Luisa»).
    Written as a name it goes wherever it is; in small letters, where it can be a common word (will, page), only when what
    is around says that it is a name. text: with its accents as NFC."""
    with contextlib.suppress(OSError, KeyError, ImportError):
        for name in re.findall(r"[^\W\d_]{2,}", unicodedata.normalize("NFC", _full_name())):
            text = re.sub(rf"(?<![^\W_])(di|de|of|von)([ _-]){name}(?![^\W_])", r"\1\2<user>", text, flags=re.IGNORECASE)
            text = re.sub(rf"(?<![^\W_]){name}(?=['’]s(?![^\W_]))", "<user>", text, flags=re.IGNORECASE)
            text = re.sub(rf"(?<![^\W_]){name}(?=[_-]+{_DEVICE}(?![^\W\d_]))", "<user>", text, flags=re.IGNORECASE)
            text = re.sub(rf"(?<![^\W_])({_DEVICE}\d*[_-]+){name}(?![^\W_])", r"\1<user>", text, flags=re.IGNORECASE)
            if len(name) > 2 and name.lower() not in _NOT_A_NAME:
                text = re.sub(rf"(?<![^\W_])(?:{name.capitalize()}|{name.upper()})(?=s?(?![^\W_]))", "<user>", text)
    return text


# --- where the file goes -------------------------------------------------------------------------------

def folders(home: Path, data: Path) -> list[tuple[Path, str]]:
    return [(home / "Desktop", "desktop"), (home / "Documents", "documents"), (data / "segnalazioni", "grillo")]


def write_in_time(write: Callable[[], Path], closing: threading.Event | None = None) -> Path:
    """write(), within SAVE_WAIT seconds (CLOSING_WAIT from when closing is set), or TimeoutError. The first time a program
    uses the Desktop or Documents macOS asks the person, and the write waits for the answer: nobody can tell beforehand.
    A file that comes later, when the person has already been told of another one, is removed."""
    lock, done, late = threading.Lock(), threading.Event(), False
    result: list[Path | Exception] = []

    def run() -> None:
        try:
            path = write()
        except Exception as e:
            result.append(e)
        else:
            with lock:
                if late:
                    path.unlink(missing_ok=True)
                else:
                    result.append(path)
        done.set()

    threading.Thread(target=run, name="save", daemon=True).start()
    end = time.monotonic() + SAVE_WAIT
    while time.monotonic() < end and not done.wait(0.02):
        if closing is not None and closing.is_set():
            end, closing = min(end, time.monotonic() + CLOSING_WAIT), None
    with lock:
        late = not result
    if late:
        raise TimeoutError("the folder does not answer: macOS may be asking the person")
    if isinstance(result[0], Exception):
        raise result[0]
    return result[0]


def to_clipboard(path: Path, board=None) -> bool:
    """The file itself, as the Finder copies it: Command+V attaches it to a chat. board: the general one if not given."""
    import AppKit

    board = board if board is not None else AppKit.NSPasteboard.generalPasteboard()
    board.clearContents()
    return bool(board.writeObjects_([AppKit.NSURL.fileURLWithPath_(str(path))]))
