# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The permissions of Privacy and security that the assistant needs on macOS.

macOS gives them to the program the user started (Terminal, or the Grillo app), not to Python: the user turns
them on once in System Settings. Without Accessibility the assistant neither reads the windows nor presses keys;
without Screen recording it does not see the pixels (OCR, look_at_screen). The screen reader also needs Input
monitoring, to hear the keys. The microphone is asked by macOS itself the first time Grillo listens.
"""

import logging
import subprocess

from ..i18n import _

log = logging.getLogger("grillo.mac")

PANES = {
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    "input": "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
}


def accessibility(ask: bool = False) -> bool:
    """Whether the assistant may read the windows and send keys. ask: macOS shows its request (once)."""
    import ApplicationServices as AS

    if ask:
        return bool(AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True}))
    return bool(AS.AXIsProcessTrusted())


def screen_recording(ask: bool = False) -> bool:
    import Quartz

    if Quartz.CGPreflightScreenCaptureAccess():
        return True
    return bool(Quartz.CGRequestScreenCaptureAccess()) if ask else False


def input_monitoring(ask: bool = False) -> bool:
    """Whether the reader may hear the keys (its event tap). ask: macOS shows its request (once)."""
    import Quartz

    if Quartz.CGPreflightListenEventAccess():
        return True
    return bool(Quartz.CGRequestListenEventAccess()) if ask else False


def open_pane(which: str) -> None:
    subprocess.Popen(["open", PANES[which]])


def app_message(which: str) -> str:
    """What to say to who runs Grillo installed as an app, where the permissions are Grillo's own. A permission just
    given is not seen by the processes already running: Grillo must be closed and opened again."""
    if which == "accessibility":
        return _("Grillo cannot read the windows or press keys yet: in System Settings, Privacy and security, "
                 "Accessibility, turn on Grillo, then close Grillo and open it again.")
    if which == "input":
        return _("Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
                 "turn on Grillo, then close Grillo and open it again.")
    return _("Grillo cannot see the screen yet: in System Settings, Privacy and security, Screen recording, "
             "turn on Grillo, then close Grillo and open it again.")


def missing(ask: bool = False, keys: bool = True) -> list[str]:
    """The permissions not given, in the order in which they matter: "accessibility", "input", "screen". keys: the
    reader runs, which hears the keys; without it Input monitoring is neither looked at nor asked."""
    out = []
    if not accessibility(ask):
        out.append("accessibility")
    if keys and not input_monitoring(ask):
        out.append("input")
    if not screen_recording(ask):
        out.append("screen")
    return out
