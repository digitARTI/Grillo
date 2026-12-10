# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The REAPER module: in REAPER the one-letter keys are commands (S splits, M mutes...), not text.
Outside a field they are not echoed: what is said is what the program does with them."""

from . import Module


class ReaperModule(Module):
    name = "reaper"
    programs = frozenset({"reaper"})

    def echoes_shortcuts(self) -> bool:
        return False
