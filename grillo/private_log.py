# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the logs say of the user's texts: what was said, typed, read on the screen or answered. Normally only how long
they are: the logs are files that get attached to a report. security.log_texts writes them whole, to look for a fault."""

from typing import Any

from .settings import read


def said(text: Any, most: int = 200) -> str:
    """A text (or a list, or the arguments of a tool) for a log line: its length, or itself, at most `most` characters,
    if the user has turned security.log_texts on. The numbers of a tool's arguments are always written."""
    if read("security.log_texts"):
        whole = ", ".join(map(str, text)) if isinstance(text, (list, tuple)) else str(text)
        return whole[:most]
    if isinstance(text, dict):
        return "{" + ", ".join(f"{k}: {v if isinstance(v, (bool, int, float)) else said(v)}" for k, v in text.items()) + "}"
    if isinstance(text, (list, tuple)):
        return f"<{len(text)} texts, {sum(len(str(t)) for t in text)} characters>"
    return f"<{len(str(text))} characters>"
