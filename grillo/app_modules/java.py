# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The module for Java programs (Swing, AWT): Windows sees only the frame, the rest is asked of the Java
bridge (grillo/java.py, which the reader creates and keeps in `reader.java`).

It applies to elements whose class starts with "SunAwt", in any process (java.exe, javaw.exe or
the program's executable). When the bridge has not answered (off, just started) the element stays the
Windows frame, without "java", and for the text and the display the default applies, as for everyone."""

import time

from . import Module

BRIDGE_STARTUP = 3.0  # seconds the Java bridge may take, just loaded, to learn the open programs


class JavaModule(Module):
    name = "java"
    classes = ("SunAwt",)

    def applies_to(self, d: dict) -> bool:
        # The frame Windows sees (SunAwt...), or an element the bridge has already described (class
        # "Java", see java.description): it is what the reader announces when the bridge answers.
        return bool(d.get("java")) or super().applies_to(d)

    def focus_now(self, d: dict, window: int) -> dict | None:
        """The element that has the focus for Java; if the bridge has just started and cannot answer yet, the
        frame and another look shortly."""
        bridge = self.l.java
        inside = bridge.focus_now(d.get("hwnd") or window)
        if inside:
            return inside
        if bridge.ready_since and time.perf_counter() - bridge.ready_since < BRIDGE_STARTUP:
            self.l._verify = time.perf_counter() + 0.3
        return d

    def menu_open(self, last: dict | None) -> bool:
        # Even with a Java menu open the focus, for Java, stays where it was: the entry said counts.
        if last and last.get("menu_java") and self.l.java.menu_open():
            return True
        return super().menu_open(last)

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        if d.get("java"):
            return self.l.java.text_at_cursor(unit)
        return super().text_at_cursor(d, unit)

    def selection(self, d: dict) -> str | None:
        if d.get("java"):
            return None if d.get("password") else self.l.java.selection()
        return super().selection(d)

    def follows_bar_cursor(self, d: dict) -> bool:
        return not d.get("java") and super().follows_bar_cursor(d)
