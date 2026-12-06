# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The line where the cursor is, when the application returns several lines together as the "line".

In the text areas of web pages (Chrome, Edge) UI Automation, asked for the cursor's line,
answers with the whole field: pressing down arrow you heard the whole text every time. Here, from the
text received and how many characters come before the cursor, the real line is worked out.

Pure logic: it can be tried anywhere. It is used by events.py.
"""


def line_at(text: str, position: int) -> str:
    """The line of text in which position falls (the characters before the cursor). A one-line
    text stays as it is, with its line break at the end."""
    body = text.rstrip("\r\n")
    if "\n" not in body and "\r" not in body:
        return text
    position = max(0, min(position, len(text)))
    begin = max(text.rfind("\n", 0, position), text.rfind("\r", 0, position)) + 1
    end = min((i for i in (text.find("\n", position), text.find("\r", position)) if i >= 0), default=len(text))
    return text[begin:end]
