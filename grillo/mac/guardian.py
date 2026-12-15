# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The guardian: a small detached process that puts the keyboard and VoiceOver back if the reader dies.

The reader touches a heartbeat file while it runs and writes "bye" in it when it exits cleanly. The guardian
watches the reader's process and the file: if the process is gone, or the file has not been touched for too
long (the reader is hung), it calls safety.restore(). Run it with: python -m grillo.mac.guardian --pid N --heartbeat F
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from grillo.mac import safety

BYE = "bye"


def _write(heartbeat: Path, text: str) -> None:
    """Writes the heartbeat file atomically: a temp file beside it, then os.replace(), so the guardian never reads
    it half written (an empty file would be neither a beat nor a bye). The new file also has a fresh mtime."""
    heartbeat = Path(heartbeat)
    fd, temp = tempfile.mkstemp(dir=heartbeat.parent, prefix=heartbeat.name + ".")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(temp, heartbeat)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def beat(heartbeat: Path) -> None:
    """Says "I am alive": rewrites the heartbeat file, which refreshes its modification time. Once "bye" has been
    written it stays: a late beat (another thread of the reader) must not undo a clean exit."""
    if _said_bye(heartbeat):
        return
    _write(heartbeat, "beat")


def bye(heartbeat: Path) -> None:
    """Says "I am leaving on purpose": the guardian will restore nothing."""
    _write(heartbeat, BYE)


def _alive(pid: int) -> bool:
    try:
        # If the process is our own child and has ended, it is a zombie that kill() still finds: reap it.
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False
    except ChildProcessError:
        pass  # not our child (the usual case for the guardian): kill() below is enough
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, it just is not ours
    return True


def _said_bye(heartbeat: Path) -> bool:
    try:
        return Path(heartbeat).read_text().strip() == BYE
    except OSError:
        return False


def _age(heartbeat: Path) -> float:
    """Seconds since the heartbeat file was touched; infinite if it is not there."""
    try:
        return time.time() - Path(heartbeat).stat().st_mtime
    except OSError:
        return float("inf")


def watch(pid: int, heartbeat: Path, timeout: float = 5.0, every: float = 0.5, restore=safety.restore) -> str:
    """Watches the reader until it leaves. Returns "bye" (clean exit, nothing restored), or calls restore() and
    returns "dead" (the process is gone) or "silent" (it is alive but the heartbeat is older than timeout).

    When the Mac sleeps, the reader and the guardian stop together, and on waking the last beat looks as old as the
    nap. A round of this loop lasts every plus a few milliseconds: one that lasted more than every + timeout / 2
    means the machine slept (a merely busy machine does not stall a short sleep by seconds). Then the reader gets
    a grace of timeout to beat again before its heartbeat is judged; whether it is alive is still checked.
    The rounds are timed with the wall clock, the one the heartbeat's age is measured with: on macOS
    time.monotonic() is mach_absolute_time(), which stands still while the machine sleeps and would see no gap.
    A wall clock set forward also makes the beat look old, and gets the same grace."""
    heartbeat = Path(heartbeat)
    last = time.time()
    grace_until = last
    while True:
        if _said_bye(heartbeat):
            return "bye"
        if not _alive(pid):
            # A clean exit writes bye just before the process ends: look once more.
            if _said_bye(heartbeat):
                return "bye"
            restore()
            return "dead"
        now = time.time()
        if now - last > every + timeout / 2:
            grace_until = now + timeout  # the machine slept: the reader has just woken up too
        last = now
        if now >= grace_until and _age(heartbeat) > timeout:
            restore()
            return "silent"
        time.sleep(every)


def start(heartbeat: Path) -> subprocess.Popen:
    """Starts the guardian, detached from this process (its own session), to watch the current process. The file
    is written anew: a "bye" left by the last clean exit would make this guardian leave at once."""
    _write(heartbeat, "beat")
    return subprocess.Popen(
        [sys.executable, "-m", "grillo.mac.guardian", "--pid", str(os.getpid()), "--heartbeat", str(heartbeat)],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Puts the keyboard and VoiceOver back if the Grillo reader dies.")
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--heartbeat", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    watch(args.pid, args.heartbeat, timeout=args.timeout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
