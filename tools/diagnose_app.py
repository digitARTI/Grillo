# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Diagnosis on the test PC: what the reader receives from an application that «cannot be read».

    tools\\diagnosi.bat                      (double click; finds Grillo's Python by itself)
    python tools\\diagnose_app.py [--seconds 120] [--texts] [--grillo FOLDER]

Launch it with Grillo open, as during the test. At the first beep you switch from one
application to another (desktop, WhatsApp, Sonarpad): on each you press a few Tabs or
arrows and stay until two beeps sound. Three beeps: done.

For each new window it writes: process, permissions, child windows, the element with focus
(with the errors the reader usually does not record), its containers, the tree of
elements and what Grillo+B would find; it does this twice, a few seconds apart, to
see whether the application exposes the content late. Meanwhile it records the Windows
events (the ones Grillo listens to), the UI Automation focus ones (which it does not listen to) and the
announcements, saying which ones the reader would throw away.

The screen texts are masked (only the length stays): with --texts they are shown, and
then it is better to use test chats and documents. The keyboard is not recorded.

Warning: this script also queries the applications with UI Automation, and some
(Chromium-based ones) turn accessibility on precisely when someone queries them.
"""

import argparse

from cliflags import add_flag
import datetime as dt
import os
import sys
import tempfile
import threading
import time
from pathlib import Path


class Log:
    def __init__(self, path: Path):
        self.path = path
        self._f = open(path, "w", encoding="utf-8")
        self._lock = threading.Lock()  # the event threads write too
        self._begin = time.perf_counter()

    def __call__(self, text: str = "") -> None:
        with self._lock:
            self._f.write(f"{time.perf_counter() - self._begin:7.2f}  {text}\n")
            self._f.flush()  # if the script hangs on an app that does not answer, the rest is there


def grillo_folder(given: str | None) -> Path:
    candidate = [Path(given)] if given else [Path(__file__).resolve().parent.parent,
                                                   Path(os.environ.get("LOCALAPPDATA", "")) / "Grillo"]
    for c in candidate:
        if (c / "grillo" / "reader.py").is_file():
            return c
    sys.exit("Cannot find Grillo's code. Give the folder with --grillo.")


def log_path() -> Path:
    name = f"diagnosi-{dt.datetime.now():%Y%m%d-%H%M%S}.txt"
    here = Path(__file__).resolve().parent / name
    try:
        here.touch()
        return here
    except OSError:
        return Path(tempfile.gettempdir()) / name


def bip(repeats: int) -> None:
    import winsound

    for _ in range(repeats):
        winsound.Beep(880, 150)
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnosis of the applications Grillo does not read.")
    add_flag(parser, "--seconds", "--secondi", type=int, default=120, help="duration of the recording", dest='seconds')
    add_flag(parser, "--texts", "--testi", action="store_true", help="write the screen texts instead of masking them", dest='texts')
    parser.add_argument("--grillo", help="Grillo's folder (the one that contains «grillo»)")
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("This diagnosis runs only on Windows.")
    root = grillo_folder(args.grillo)
    sys.path.insert(0, str(root))
    try:
        from grillo import diagnosis
    except ImportError:
        sys.exit(f"The Grillo in {root} is older than this diagnosis: update it, or give another folder with --grillo.")

    w = diagnosis.Windows()
    log_name = Log(log_path())
    log_name(f"Diagnosis of {dt.datetime.now():%d/%m/%Y %H:%M}, Windows {sys.getwindowsversion().build}, "
             f"Grillo in {root}, texts {'visible' if args.texts else 'masked'}")
    log_name(f"Windows knows there is a screen reader: {'yes' if w.reader_declared() else 'NO'}")
    log_name(f"This script is administrator: {w.elevated()}")
    recorder = diagnosis.Recorder(log_name, args.texts, skip=w.in_front(),  # the window the script was launched from
                                  on_window=lambda: bip(2), finish=40)
    recorder.listen()
    print(f"Recording for {args.seconds} seconds. After the beep go to the desktop, then to the applications "
          "to try. On each one press a few Tab or arrow keys and wait for two beeps. Three beeps: done.")
    bip(1)
    recorder.run(threading.Event(), args.seconds)
    bip(3)
    print(f"Done. The result is in the file: {log_name.path}")


if __name__ == "__main__":
    main()
