# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Commands from the channel (assistant, interface) must not drive an administrator's window.

With uiAccess Grillo's keys and clicks reach even the windows of apps started as administrator. The
keyboard is the user's, but a command that arrives from the channel is not: if it generated keys or
clicks there, whoever can talk to the channel would act in a window that is protected from it. So, when
Grillo has uiAccess and the foreground app is (or may be) started as administrator, a channel command that
acts is refused; the ones that only read go on.

The command ids are the reader's method names (commands.method). This module does not import commands (it
loads user32), so the lists are written out; tests/test_command_gate.py checks they cover all the commands.
"""

import contextvars
from typing import Callable

from . import elevation
from .i18n import N_

# They send keys or clicks, or give focus or activate through UI Automation, directly or indirectly:
# object_activate (events.activate: Invoke, Toggle, Select, Expand, SetFocus; web: SetFocus),
# rotor_up and rotor_down (an arrow to the app, or the web cursor that moves the focus).
ACTING = frozenset({"object_activate", "rotor_up", "rotor_down"})

# They only read, speak, change Grillo's own state, open a Grillo window or wait for the user's keyboard
# (find, ask, label, review, explore_chart, touchpad_mode: what follows comes from the real keyboard or touchpad).
READING = frozenset({
    "read_focus", "read_title", "read_window", "read_ocr", "review", "describe_screen", "describe_image",
    "update", "label", "vision_label", "summarize", "ask", "read_status_bar", "read_selection", "read_line",
    "read_word", "read_character", "spell_last", "read_position", "follow_element",
    "read_from_here", "object_next", "object_previous", "object_parent", "object_first_child", "object_current",
    "find", "find_next", "find_previous", "change_mode", "where_am_i", "read_time", "faster", "slower", "louder",
    "quieter", "change_character_echo", "change_word_echo", "change_voice", "talk_to_assistant", "repeat_answer",
    "cancel", "menu", "help", "close", "rotor_right", "rotor_left", "touchpad_mode", "explore_chart",
    "report_problem",
})

# The only commands the copy on the secure desktop (Windows prompts, SYSTEM) runs: they read what UI Automation shows
# or change Grillo's own voice. Nothing acts there (SendInput does not work on that desktop) and nothing reads pixels.
SECURE_DESKTOP = frozenset({
    "read_focus", "read_title", "read_window", "read_selection", "read_line", "read_word", "read_character",
    "spell_last", "read_from_here", "read_position", "where_am_i", "read_time", "object_next", "object_previous",
    "object_parent", "object_first_child", "object_current", "faster", "slower", "louder", "quieter",
    "change_voice",
})

# Every other command, written out one by one: review reads from the pixels (OCR), object_activate and the rotors act,
# cancel, help, menu and close open Grillo windows or keys, the echoes and the followed elements would be saved. A new command must be put in
# one of the two lists (tests/test_command_gate.py).
SECURE_REFUSED = frozenset({
    "object_activate", "rotor_up", "rotor_down", "read_ocr", "review", "describe_screen", "describe_image",
    "update", "label", "vision_label", "summarize", "ask", "read_status_bar", "find", "find_next", "find_previous",
    "change_mode", "follow_element", "change_character_echo", "change_word_echo", "talk_to_assistant", "repeat_answer", "cancel",
    "menu", "help", "close", "rotor_right", "rotor_left", "touchpad_mode", "explore_chart", "report_problem",
})


# What is spoken for a refused command (translate with _() where it is spoken).
SECURE_REFUSAL = N_("Not available on Windows prompts.")


def secure_allowed(name: str) -> bool:
    """Whether a command may run in the copy on the secure desktop."""
    return name in SECURE_DESKTOP

# True while a command that arrived from the channel runs (in the reader's thread, see Reader._channel).
# The ContextVar does not follow deferred callbacks (for example web.go_kind -> _wait_for(..., lambda: ...),
# which run later from the reader's loop): the limit is applied by Reader._channel to the whole command.
from_channel: contextvars.ContextVar[bool] = contextvars.ContextVar("grillo_from_channel", default=False)


def _blocked(foreground_elevated: Callable[[], bool | None]) -> bool:
    """With uiAccess, an app that is, or may be, as administrator in front (not known counts as yes)."""
    return elevation.has_ui_access() and foreground_elevated() is not False


def allowed(name: str, ui_access: bool, foreground_elevated: Callable[[], bool | None]) -> bool:
    """Whether a channel command may run. False only with uiAccess, for a command that acts, if the
    foreground app is as administrator or it is not known."""
    return not (ui_access and name in ACTING and foreground_elevated() is not False)


def input_allowed() -> bool:
    """For every place that generates keys, clicks, focus or activation: False while a channel command runs
    with uiAccess and the foreground app is as administrator or not known."""
    return not (from_channel.get() and _blocked(elevation.foreground_elevated))
