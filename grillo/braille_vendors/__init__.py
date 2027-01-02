# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The drivers for braille displays with the manufacturer's protocol. EXPERIMENTAL: ported from NVDA without
a real display to try them. They are turned on with the "braille.manufacturer_drivers" setting and write everything
to logs/braille.log.

Each module has:
- NAME: the family, for the log;
- DEVICES: a list of (kind, vid, pid), kind "hid" or "seriale", as in NVDA (registerAutomaticDetection);
- Driver(found_item, on_gesture, on_lost, blinks): a braille_io.DisplayDriver. It raises an exception if the
  device does not answer like a display of that family.

Gestures use the common names of braille_hid.NAMES where the key does the same thing (avanti, indietro,
bilanciere_su and _giu, joystick_*, punto1-8, spazio) and the routing keys as cells; the other keys
have the manufacturer's name, and end up in the log as "without a command".
"""

import importlib
import logging

log = logging.getLogger("grillo.barra")

MODULES = ("handytech", "eurobraille", "baum", "brailliant")


def driver() -> list:
    """The modules that load: a broken one does not stop the others."""
    out = []
    for name in MODULES:
        try:
            out.append(importlib.import_module(f"{__name__}.{name}"))
        except Exception:
            log.exception("Driver %s not loaded", name)
    return out


# Generic USB-serial chips: Help Tech uses them, but they are also in many other boards (Arduino, ESP32, even
# Grillo's board), which opening the port and sending them a display's commands would make restart. They are not
# searched for on their own: displays on these chips must be chosen by hand (not yet possible).
GENERIC = {("seriale", 0x0403, 0x6001)}


def _squeeze(name: str) -> str:
    """Only the letters and the digits: how macOS writes the other characters in the name of a port changes."""
    return "".join(c for c in name.lower() if c.isalnum())


def for_device(found_item, app_modules: list) -> list:
    """The modules that recognize this device: by Bluetooth name (BLUETOOTH_NAMES, NVDA's prefixes) for
    a Bluetooth port, by VID, PID and kind for USB. Generic chips never."""
    if getattr(found_item, "bluetooth", False):
        name = found_item.name or ""
        same = _squeeze if getattr(found_item, "squeezed", False) else str
        return [m for m in app_modules
                if name and any(same(name).startswith(same(p)) for p in getattr(m, "BLUETOOTH_NAMES", ()))]
    key = (found_item.kind, found_item.vid, found_item.pid)
    if key in GENERIC:
        return []
    return [m for m in app_modules if key in set(getattr(m, "DEVICES", ()))]
