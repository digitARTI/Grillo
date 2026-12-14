# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The settings of the copy on the secure desktop (secure_desktop.py): the limits that keep it audible.

Task 4 adds the closed list of keys, their checks and the reading of the file written by the system task.
"""

# Percent: the copy on the UAC prompt never starts below it (speech.Speaker) nor goes below it with the keys
# (Reader.volume_of), whatever a program of the user writes in the settings.
MIN_VOLUME = 40
