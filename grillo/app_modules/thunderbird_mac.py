# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Thunderbird module on macOS: as thunderbird.py on Windows, browse mode only in the text of a message.

Without it the whole window was a page: in the list of the messages Down did not choose the next message, it moved
Grillo's own cursor among the buttons of the window. The card of the focus says where it is (`pagina_app`, from
mac/thunderbird.py): "pagina" only in a message or in a site opened in a tab.
"""

from . import programs
from .thunderbird import PROGRAM, ThunderbirdModule
from .web import WebModule

_TEXT = 50020


class MacThunderbirdModule(ThunderbirdModule):
    row_kind = _TEXT  # a row of the list is a static text here

    def applies_to(self, d: dict) -> bool:
        return bool(d.get("pid")) and programs.name(d["pid"]) == PROGRAM

    def announcement(self, source: dict) -> bool:
        return False  # the status bar is a button, not a live region

    def status_bar(self, window: int) -> str | None:
        return None   # the reader finds it by itself

    def released(self) -> None:
        self._said_by_row({})   # in another app: the row, reached again, is said again
        super().released()

    def on_focus(self, d: dict, window: int) -> bool:
        page = self.l.web
        if page is None:
            return False
        if d.get("pagina_app") != "pagina":
            super().released()   # the page alone: the row may be the same, marked as read
            return self._said_by_row(d)
        self._said_by_row({})  # out of the list: its row, reached again, is said again
        index = page.index
        page.document = (d.get("documento"),)  # a reading of another message, ended late, is not it
        if index is not None and index.hwnd == window and index.doc_rid != (d.get("documento"),):
            page.outside()     # another message in the same window, which keeps its title: a new page
            page.index, page.cursor = None, -1
        return WebModule.on_focus(self, d, window)
