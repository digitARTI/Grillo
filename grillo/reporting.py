# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""«Report a problem», in the supervisor: when the process that collects (report_run.py) starts and stops, and what is
said. One at a time, whatever keys are pressed: a press makes a photograph, a second one right after turns it into a
recording, another one ends it."""

import json
import logging
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from . import report
from .i18n import _, pgettext
from .platform import MAC
from .report_run import PHOTO_TIME

log = logging.getLogger("grillo.reporting")

LONGEST = 300.0  # seconds of a recording
AT_ONCE = 1.0  # seconds from the start of a recording in which another press does not end it (pressed three times)
SILENT = 30.0  # seconds after the end without an answer: the process is closed
CLOSE_WAIT = 3.0  # seconds a process has to save when Grillo closes
READER_WAIT = 2.0  # seconds the menu waits for the reader to say which window
TO_SAY = "da-dire.txt"  # in Grillo's folder of the reports: the name of the one saved while Grillo closed


class _Job:
    def __init__(self, process, recording: bool, now: float):
        self.process, self.recording, self.started = process, recording, now
        self.ending = not recording  # a photograph ends by itself
        self.deadline = now + PHOTO_TIME + SILENT  # of a recording: set when it ends
        self.answer: object = None
        self.done = threading.Event()


def _on_the_mac(where, name: str, clipboard: bool) -> str:
    """The same sentences with the keys of the Mac, where the Desktop has another name in some languages."""
    if clipboard:
        return {"desktop": _("Report saved on the Desktop. To send it, open the chat and press Command plus V."),
                "documents": _("Report saved in Documents. To send it, open the chat and press Command plus V.")}.get(
                    where, _("Report saved in Grillo's folder. To send it, open the chat and press Command plus V."))
    return {"desktop": pgettext("Mac", "Report saved on the Desktop. The file is called {name}."),
            "documents": _("Report saved in Documents. The file is called {name}.")}.get(
                where, _("Report saved in Grillo's folder. The file is called {name}.")).format(name=name)


def outcome(answer: dict) -> str:
    """What is said of a report saved."""
    name, clipboard = str(answer.get("name", "")), answer.get("clipboard") is True
    if MAC:
        text = _on_the_mac(answer.get("where"), name, clipboard)
    elif clipboard:
        text = {"desktop": _("Report saved on the Desktop. To send it, open the chat and press Control plus V."),
                "documents": _("Report saved in Documents. To send it, open the chat and press Control plus V.")}.get(
                    answer.get("where"),
                    _("Report saved in Grillo's folder. To send it, open the chat and press Control plus V."))
    else:
        text = {"desktop": _("Report saved on the Desktop. The file is called {name}."),
                "documents": _("Report saved in Documents. The file is called {name}.")}.get(
                    answer.get("where"), _("Report saved in Grillo's folder. The file is called {name}.")).format(name=name)
    if answer.get("texts"):
        text += " " + _("The logs hold texts from the screen: read it all before you send it.")
    return text


def _own_folder() -> Path | None:
    return next((folder for folder, where in report.folders() if where == "grillo"), None)


def _say_at_the_next_start(name: str) -> None:
    """Grillo is closing and cannot say it: nobody would look for a report in that folder."""
    try:
        if folder := _own_folder():
            (folder / TO_SAY).unlink(missing_ok=True)  # also a link in its place
            with open(folder / TO_SAY, "x", encoding="utf-8") as f:
                f.write(name)
    except OSError as e:
        log.warning("The next start will not say where the report is: %s", type(e).__name__)


def saved_while_closing() -> str:
    """At the start: what to say of a report saved in Grillo's folder while the last Grillo closed. Once, then ""."""
    try:
        if not (folder := _own_folder()):
            return ""
        with open(folder / TO_SAY, "rb") as f:
            raw = f.read(1000)
        (folder / TO_SAY).unlink()
        name = raw.decode("utf-8")
        if not name or Path(name).name != name or not (folder / name).is_file():
            return ""
    except (OSError, ValueError):
        return ""
    return _("While Grillo was closing I saved the report in the folder {folder}, inside Grillo's. The file is called "
             "{name}.").format(folder=folder.name, name=name)


class Reporter:
    """start_process(request) starts report_run and gives it the request: a Popen with stdin and stdout.
    look() must be called often: the times pass there."""

    def __init__(self, say: Callable[[str], None], start_process: Callable[[dict], subprocess.Popen],
                 clock: Callable[[], float]):
        self._say, self._start_process, self._clock = say, start_process, clock
        self._lock = threading.RLock()
        self._job: _Job | None = None
        self._asked: tuple[int, str, float] | None = None  # from the menu: the number, the mode, and when
        self._number = 0  # of the last question of the menu
        self._closing = False

    def press(self, hwnd: int, element: dict, double: bool) -> None:
        """The key, or «Report a problem» of the menu. double: pressed again right after."""
        with self._lock:
            self._asked = None
            job = self._job
            if job is None:
                self._start(double, hwnd, element)
            elif job.recording:
                self._end(job)
            elif double:
                self._job = None  # before kill: its silence is not a failure
                self._kill(job)
                self._start(True, hwnd, element)
            else:
                self._say(_("I am still preparing the report."))

    def record(self, hwnd: int, element: dict) -> None:
        """«Record a problem» of the menu: it starts a recording, or ends the one in progress."""
        with self._lock:
            self._asked = None
            if self._job is None:
                self._start(True, hwnd, element)
            elif self._job.recording:
                self._end(self._job)
            else:
                self._say(_("I am still preparing the report."))

    def asked(self, mode: str) -> int:
        """From the menu ("photo" or "record"): the reader is asked for the window, with the number returned. If it does
        not answer, and it may be the very problem to report, look() goes on without it."""
        with self._lock:
            self._number += 1
            self._asked = (self._number, mode, self._clock())
            return self._number

    def answered(self, number: int) -> bool:
        """Whether the reader's answer with this number is still waited for, once: one that comes late would end the
        recording that started without it."""
        with self._lock:
            if self._asked is None or self._asked[0] != number:
                return False
            self._asked = None
            return True

    def look(self) -> None:
        """A check round."""
        with self._lock:
            now = self._clock()
            if self._asked and now - self._asked[2] >= READER_WAIT:
                mode = self._asked[1]
                self.record(0, {}) if mode == "record" else self.press(0, {}, False)
            job = self._job
            if job is None:
                return
            if not job.ending and now - job.started >= LONGEST:
                self._end(job, _("Recording stopped after five minutes."))
            elif job.ending and now >= job.deadline:
                log.error("The report process does not answer: closing it")
                self._job = None
                self._kill(job)
                self._say(_("I could not prepare the report."))

    def close(self) -> None:
        """Grillo closes: what there is gets saved, in at most CLOSE_WAIT seconds, and nothing stays running."""
        with self._lock:
            self._closing = True
            job, self._job = self._job, None
        if job is None:
            return
        try:
            job.process.stdin.close()
        except OSError:
            pass
        if not job.done.wait(CLOSE_WAIT):
            self._kill(job)
        elif isinstance(job.answer, dict) and job.answer.get("ok") is True and job.answer.get("where") == "grillo":
            _say_at_the_next_start(str(job.answer.get("name", "")))

    # --- with the lock ---------------------------------------------------------------------------

    def _start(self, recording: bool, hwnd: int, element: dict) -> None:
        if self._closing:
            return
        try:
            process = self._start_process({"mode": "record" if recording else "photo", "hwnd": hwnd, "element": element})
        except OSError as e:
            log.error("The report process did not start: %s", type(e).__name__)
            self._say(_("I could not prepare the report."))
            return
        log.info("Report: %s started", "recording" if recording else "photograph")
        self._job = _Job(process, recording, self._clock())
        threading.Thread(target=self._answer, args=(self._job,), name="segnalazione", daemon=True).start()
        self._say(_("Recording started. Do again what does not work, then press Grillo plus Shift plus N again.")
                  if recording else _("Preparing the report, stay in this window."))

    def _end(self, job: _Job, text: str = "") -> None:
        """Ends a recording: text says why, if it was not asked with a key."""
        now = self._clock()
        if job.ending:
            self._say(_("I am still preparing the report."))
            return
        if now - job.started < AT_ONCE:
            return
        job.ending, job.deadline = True, now + SILENT
        try:
            job.process.stdin.write(b"stop\n")
            job.process.stdin.flush()
        except OSError:
            pass  # it has just fallen: _answer says it
        self._say(text or _("Recording ended, I am preparing the report."))

    @staticmethod
    def _kill(job: _Job) -> None:
        try:
            job.process.kill()
        except OSError:
            pass

    # --- on the thread of each process --------------------------------------------------------------

    def _answer(self, job: _Job) -> None:
        try:
            answer = json.loads(job.process.stdout.readline(100_000))
        except (OSError, ValueError):
            answer = None
        job.answer = answer
        job.done.set()
        with self._lock:
            if self._job is not job:
                answer = job = None  # replaced, closed, or already given up
            else:
                self._job = None
                good = isinstance(answer, dict) and answer.get("ok") is True
                log.info("Report: %s", "saved" if good else "failed")
                if isinstance(answer, dict) and not good:
                    log.error("The report was not prepared: %s", str(answer.get("error"))[:500])
                self._say(outcome(answer) if good else _("I could not prepare the report."))
