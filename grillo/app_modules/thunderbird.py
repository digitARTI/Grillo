# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Thunderbird module: the text of a message is read in browse mode, as a web page in Edge and Chrome.

Thunderbird shows a message without a cursor (its caret browsing, F7, is off unless the person turns it on): the
arrows only scroll it. With nothing that moves, the reader said the first line at every arrow, or with the Gecko of
before native UI Automation (Thunderbird before 143) nothing at all; only Grillo+Down read the message, always from
the start. In browse mode the arrows, H, K, T... move the reader's own cursor in the message, and Grillo+Down reads
from where it is.

The message is a read-only document, inside the same window as the folders, the list and the toolbars: browse mode
holds only while the focus is in that document or in an element of it (a link). Everywhere else the keys stay
Thunderbird's. The document where one writes a message is not read-only: there one types, as always. The page is
the document with the focus (web.SEVERAL_DOCUMENTS), and choosing another message in the list does not change the
window title: a document different from the one read is a new page.
"""

from . import DOCUMENT, Module
from .web import WebModule

PROGRAM = "thunderbird"


class ThunderbirdModule(WebModule):
    name = "thunderbird"

    def __init__(self, reader):
        Module.__init__(self, reader)  # not the browsers of WebModule: only Thunderbird
        self.programs = frozenset({PROGRAM})

    def applies_to(self, d: dict) -> bool:
        return False  # by the program of the window only

    def released(self) -> None:
        if self.l.web is not None:  # None on the secure desktop
            super().released()

    def on_focus(self, d: dict, window: int) -> bool:
        p = self.l.web
        if p is None:
            return False
        from .. import web

        index = p.index
        known = index is not None and index.hwnd == window
        rid = web._rid(d.get("rid"))
        message = d.get("tipo") == DOCUMENT and bool(d.get("sola_lettura"))
        if not message and not (known and rid and (rid in index.by_rid or rid == index.doc_rid)):
            self.released()  # the folders, the list, a toolbar, the message being written: Thunderbird's keys
            return False
        if message and known and rid and rid != index.doc_rid and rid not in index.by_rid:
            # Another message in the same window (same title): it is read from its start, not as a change of the old.
            p.outside()
            p.index, p.cursor = None, -1
        return super().on_focus(d, window)
