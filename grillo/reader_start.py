# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader from its start to its exit: alone (python -m grillo --reader), as the core of the whole Grillo, and as the
copy on the secure desktop. The reader itself is in reader.py."""

import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes

from . import core_launch, platform, receivers, settings, touchpad
from .i18n import _, ngettext
from .reader import Reader
from .settings import read
from .speech import error_signal

log = logging.getLogger("grillo.reader")
WINDOWS = sys.platform == "win32"
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None  # on macOS: not there, not called

def reader_present(yes: bool) -> bool:
    """Tells Windows whether a screen reader is running, and returns how it was before.

    Some applications (browsers, Office) expose all their content only if they know it.
    It is a system setting that stays even after closing: whoever turns it on must put it back
    as it was (it may already be on for another reader). macOS has no such flag: False, nothing changed."""
    if not WINDOWS:
        return False
    before = wintypes.BOOL()
    user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(before), 0)
    user32.SystemParametersInfoW(0x0047, int(yes), None, 2)
    return bool(before.value)


def _other_readers() -> list[str]:
    import psutil

    # On the Mac the other reader is VoiceOver: Grillo turns it off at the start, but it can be turned on again.
    known = {"voiceover": "VoiceOver"} if platform.MAC else {"nvda.exe": "NVDA", "narrator.exe": _("Narrator"),
                                                             "jfw.exe": "JAWS"}
    return sorted({known[p.info["name"].lower()] for p in psutil.process_iter(["name"])
                   if (p.info["name"] or "").lower() in known})


def _reader_lock(folder=None):
    """Outside Windows, the single reader is a lock on reader.lock in the data folder (not grillo.lock, which the
    whole Grillo holds while the reader runs as its core): the system releases it when the process ends, even if it
    crashes. The open file, or None if another reader holds it."""
    import fcntl

    from .install_mode import data_dir

    f = open((folder or data_dir()) / "reader.lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main(with_channel: bool = False) -> None:
    """The reader alone (python -m grillo --reader: no keys or network needed), or the core
    of the whole Grillo (with_channel: started by the supervisor, see core.py)."""
    if with_channel:
        from .core import channel_key_present
        from .core_launch import EXIT_NO_CHANNEL

        if not channel_key_present():
            raise SystemExit(EXIT_NO_CHANNEL)
    if not WINDOWS:
        main.lock = _reader_lock()  # lives as long as the process
        if main.lock is None:
            print(_("The Grillo reader is already open."))
            return
    else:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        main.mutex = kernel32.CreateMutexW(None, False, "Local\\GrilloLettore")  # lives as long as the process
        if ctypes.get_last_error() == 183:
            print(_("The Grillo reader is already open."))
            return
    if not platform.MAC:
        _serve(with_channel, [])
        return
    from .mac import startup

    notes: list[str] = []  # what the start has to tell, said with the greeting (the voice is not ready before)
    # The core of the whole Grillo: the state of VoiceOver when Grillo started, and whether the core before this one
    # (fallen) had the Mac in VoiceOver's hands, are kept by the supervisor.
    options = {}
    if with_channel:
        at_start = os.environ.get("GRILLO_VOICEOVER_AT_START")
        options = {"voiceover_at_start": None if at_start is None else at_start == "1",
                   "handed_over": os.environ.get("GRILLO_HANDED_OVER") == "1"}
    session = startup.begin(notes.append, **options)  # permissions, VoiceOver off, Caps Lock remapped, the guardian
    try:
        _serve(with_channel, notes, session, handed_over=options.get("handed_over", False))
    finally:
        session.end()


def _wait_closed(closed: threading.Event, seconds: float) -> bool:
    """Waits up to seconds for the reader to close. On macOS the main thread turns the run loop meanwhile: the
    notifications of the app in front (NSWorkspace) and of the keyboard layout arrive only there."""
    if not platform.MAC:
        return closed.wait(seconds)
    from Foundation import NSDate, NSRunLoop

    end = time.monotonic() + seconds
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))
    rest = end - time.monotonic()  # a run loop with nothing to run returns at once
    return closed.wait(rest) if rest > 0 else closed.is_set()


def warm_vision() -> threading.Thread:
    """macOS: the Apple OCR reads a blank picture once, so the first Grillo+Shift+B or Grillo+Shift+R does not wait for
    Vision to load. In a thread of its own: it must not delay the start, and a failure only goes to the log."""
    def run() -> None:
        try:
            from .mac import vision_ocr

            vision_ocr.warm()
        except Exception as e:
            log.info("The Apple OCR was not warmed up: %s", e)

    t = threading.Thread(target=run, name="vision", daemon=True)
    t.start()
    return t


def _greeting(reader: "Reader", with_channel: bool, others: list[str]) -> str:
    """What the reader says when it starts. others: the other screen readers open. On Windows it ends with the reminder
    to try Grillo as administrator, at every start: not when it already is, not when only the core started again, and
    not when the keyboard does not work (there the advice is another one, and no key could stop the voice)."""
    if not with_channel:
        greeting = _("Grillo reader on. Press Grillo plus 1 for commands.")
    elif os.environ.get("GRILLO_RESTARTED"):
        greeting = _("The Grillo reader has restarted.")
    else:
        greeting = _("Grillo is on. Press Grillo plus 1 for commands, plus N for the menu.")
    if platform.MAC:
        greeting += " " + _("The Grillo key is {key}.").format(key=reader.keys.grillo_name)
    working = getattr(reader.keys, "ok", True)
    if not working:
        greeting = _("Warning: the Grillo keyboard is not working. Close Grillo and open it again.")
    if others:
        greeting += " " + ngettext("{names} is also open: two voices will overlap.",
                                 "{names} are also open: two voices will overlap.",
                                 len(others)).format(names=_(" and ").join(others))
    if WINDOWS and working and not os.environ.get("GRILLO_RESTARTED") and core_launch.token_kind() != "elevated":
        greeting += " " + _("If you have trouble reading an app, try restarting Grillo as administrator.")
    return greeting


def _serve(with_channel: bool, notes: list[str], session=None, handed_over: bool = False) -> None:
    """The reader from its start to its exit. notes: sentences to say after the greeting. session: macOS, the
    guardian's beat (mac/startup.py), which from now on follows the reader's thread. handed_over: macOS, the Mac is
    in VoiceOver's hands (Grillo+F5 before the core fell): the reader stays silent until Grillo+F5."""
    before = reader_present(True)
    if not platform.MAC:  # NVDA, JAWS and the touchpad gestures are Windows things
        try:
            receivers.remove_registration()  # the leftovers of a crash: JAWS's name with nobody behind it
        except Exception:
            log.exception("The JAWS registration left from before was not removed")
        try:
            touchpad.reset_if_needed()  # Grillo crashed in touchpad mode: the Windows gestures come back
        except Exception:
            log.exception("The touchpad gestures left from before were not restored")
    # GRILLO_ALSO_INJECTED=1: only for the live tests, which drive the reader with keys posted by a program.
    reader = Reader(also_injected=platform.MAC and os.environ.get("GRILLO_ALSO_INJECTED") == "1")
    if handed_over:
        reader.with_voiceover = True
        reader._release_bar()   # the display too is VoiceOver's
    if platform.MAC:
        warm_vision()
    if session is not None:
        from .mac import startup

        session.alive = startup.alive(reader)
        session.handed_over = startup.handed_over(reader)
    if not platform.MAC:
        _watch_secure_desktop(reader)
    core = None
    if with_channel:
        from .core import Core

        core = Core(reader, session)
    ready_flag, end = False, time.monotonic() + 15
    while not reader.closed.is_set() and time.monotonic() < end:  # also "esci" while it is getting ready
        if reader.ready_flag(0.2):
            ready_flag = True
            break
    if not ready_flag and not reader.closed.is_set():
        log.error("The reader did not start fully: see the log")
        error_signal()
    if core:
        core.ready_flag()
    if reader.closed.is_set():
        reader_present(before)
        return
    others = _other_readers() if read("general.warn_other_readers") else []
    greeting = _greeting(reader, with_channel, others)
    reader.voice.say(" ".join([greeting] + notes))
    print(_("Grillo reader on. Grillo key ({key}) + 1: commands; + Q: close.").format(key=reader.keys.grillo_name))
    try:
        known, last, greeting_on = set(others), time.monotonic(), core is not None
        while not _wait_closed(reader.closed, 0.5):
            if greeting_on and not reader.voice.speak():
                greeting_on = False
                core.greeted()
            if time.monotonic() - last > 30 and read("general.warn_other_readers") and not reader.with_voiceover:
                last = time.monotonic()
                try:  # another reader opened after Grillo: it is said once, not at every round
                    new_ones = set(_other_readers()) - known
                    if new_ones:
                        known |= new_ones
                        reader.voice.say(ngettext(
                            "{names} has also been opened: two voices will overlap.",
                            "{names} have also been opened: two voices will overlap.",
                            len(new_ones)).format(names=_(" and ").join(sorted(new_ones))), force=True)
                except Exception:
                    log.debug("Check for other readers failed", exc_info=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            reader._turn_off_touchpad()
        except Exception:
            log.exception("Touchpad mode not turned off")
        last = threading.Thread(target=reader.receivers.close, name="ricevitori-chiudi", daemon=True)
        last.start()
        last.join(1.0)  # usually it is already done by close(); anyway we do not hang here
        reader_present(before)


def _watch_secure_desktop(reader: "Reader") -> None:
    """The user's reader, installed for all users with the Windows prompts reading on: it hands the braille bar over
    while the secure desktop is in front (Reader._secure_desktop). A failure here is logged and never stops Grillo."""
    try:
        from . import ease_of_access, input_desktop, install_mode

        if (install_mode.all_users() and read("reader.secure_desktop")
                and ease_of_access.registered(settings.ROOT)):
            def give_back() -> None:   # the watch died: a bar handed over must not stay dead
                reader._q.put(("desktop_protetto", False))   # after any "on" already queued: same order

            input_desktop.DesktopWatch(lambda on: reader._q.put(("desktop_protetto", on)), on_end=give_back).start()
    except Exception:
        log.exception("The watch of the secure desktop did not start")


def main_secure() -> int:
    """The reduced reader of the copy on the secure desktop (secure_desktop.run, secure_mode already active). Its
    own mutex (secure_desktop.take_mutex): the user's Grillo, in the same session, holds Local\\GrilloLettore. No reader_present, receivers,
    touchpad or greeting: as soon as it is ready, the prompt and its focus (_secure_start); then it waits for the
    secure desktop to go away (or MAX_LIFE). Returns the exit code."""
    from . import input_desktop, secure_desktop

    if secure_desktop.take_mutex():   # Local\GrilloProtetto, open to SYSTEM only
        secure_desktop.log.info("Another copy is already running")
        return 0

    def still_secure() -> bool:
        return input_desktop.input_desktop_name() == input_desktop.WINLOGON

    reader = Reader(secure=True)
    ready, end = False, time.monotonic() + 15
    while not reader.closed.is_set() and time.monotonic() < end and still_secure():
        if reader.ready_flag(0.2):
            ready = True
            break
    if ready:
        secure_desktop.log.info("Ready in %.2f s", time.monotonic() - secure_desktop.started_at)
    else:
        secure_desktop.log.warning("Not ready after %.2f s", time.monotonic() - secure_desktop.started_at)
    reader._q.put(("protetto_inizio",))
    reason = secure_desktop.until_done(reader.closed, still_secure, lambda: _secure_close(reader))
    secure_desktop.log.info("End: %s", reason)
    return secure_desktop.EXIT_FAILED if reason == "errore" else 0


def _secure_close(reader: Reader) -> None:
    """The end of the copy on the secure desktop: the bar left at once to the user's Grillo, the voice silent, no
    "Reader closed" (the user is back on his desktop). The process ends right after (secure_desktop._end), so a bar
    that does not close within a second is not waited for."""
    reader.closing.set()
    reader.voice.silence()
    if reader.bars:
        leaving = threading.Thread(target=reader.bars.stop, name="barra-lascia", daemon=True)
        leaving.start()
        leaving.join(1.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    main()
