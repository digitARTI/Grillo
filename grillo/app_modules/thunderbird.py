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

Around the message it also takes away what Thunderbird says too often, and says what it does not say:
- its status bar is a live region: at every message it said "Current state: connected. Loading message…". It is
  quiet now, and the status bar command still reads it;
- choosing a message in the list marks it as read, and the list said the whole row again (Unread, then Read): the
  same row within a moment is not said again, later only what changed in it;
- a collapsed thread says so, as its replies are hidden;
- the bar that blocks remote content: its text is said with its first button;
- an empty page loaded on the way ("about:blank") is not said, and an internal address is not read as a name.
"""

import time

from .. import events, unexpected
from ..i18n import _
from . import DOCUMENT, Module
from .web import WebModule

PROGRAM = "thunderbird"
_GROUP, _WINDOW, _TEXT, _EDIT, _BUTTON, _ITEM = 50026, 50032, 50020, 50004, 50000, 50025
_OPTION = 50007
AGAIN = 1.5  # seconds within which Thunderbird announcing the same row again is the same row (marked as read)
_BAR_BUTTON = "main-button"  # the AutomationId of the buttons of Thunderbird's bars (remote content, junk...)
_BAR_DEPTH = 2  # levels from such a button to its bar
_BAR_TEXTS = 12  # elements of the bar looked at for its text
_LIVE = 30135  # LiveSetting


def _changed(old: str, new: str) -> str:
    """What changed in a row of the list, whose parts Thunderbird separates with commas; the whole row if none is new."""
    before = old.split(", ")
    return ", ".join(p for p in new.split(", ") if p not in before) or new


class ThunderbirdModule(WebModule):
    name = "thunderbird"
    row_kind = _OPTION  # the type of a row of the list

    def __init__(self, reader):
        Module.__init__(self, reader)  # not the browsers of WebModule: only Thunderbird
        self.programs = frozenset({PROGRAM})

    def applies_to(self, d: dict) -> bool:
        return False  # by the program of the window only

    _row: tuple = ((), "", 0.0)  # (identifier, name, when) of the last row of the list said
    _bar: tuple = ("", (), 0.0)  # (text, button, when) of the last bar said with one of its buttons

    def released(self) -> None:
        if self.l.web is not None:  # None on the secure desktop
            super().released()

    def announcement(self, source: dict) -> bool:
        """The status bar: a nameless group, a live region, right inside the window."""
        return source.get("tipo") == _GROUP and not source.get("nome") and source.get("padre") == _WINDOW

    def status_bar(self, window: int) -> str | None:
        try:
            u = events.uia()
            found = u.ElementFromHandle(window).FindAll(2, u.CreateNotCondition(u.CreatePropertyCondition(_LIVE, 0)))
            for i in range(min(found.Length, 10)):
                el = found.GetElement(i)
                if el.CurrentControlType == _GROUP and not el.CurrentName:
                    inside = el.FindAll(4, u.CreateTrueCondition())
                    names = [" ".join((inside.GetElement(j).CurrentName or "").split())
                             for j in range(min(inside.Length, 20))]
                    text = " ".join(dict.fromkeys(n for n in names if n))
                    if text:  # (Thunderbird has other live regions, empty until they have a notice)
                        return text
        except Exception:
            unexpected.note()
        return None

    def on_focus(self, d: dict, window: int) -> bool:
        p = self.l.web
        if p is None:
            return False
        from .. import web

        if self._said_by_row(d):
            return True
        name = str(d.get("nome") or "")
        if d.get("tipo") == DOCUMENT and name == "about:blank":
            return True  # an empty page on the way to the message: the message follows
        if d.get("tipo") == DOCUMENT and name.startswith(("chrome://", "about:")):
            d["nome"] = ""  # the account page: its internal address is no name
        if d.get("tipo") == _BUTTON and d.get("id_auto") == _BAR_BUTTON:
            self._with_bar_text(d)

        index = p.index
        known = index is not None and index.hwnd == window
        rid = web._rid(d.get("rid"))
        message = d.get("tipo") == DOCUMENT and bool(d.get("sola_lettura"))
        if not message and not (known and rid and (rid in index.by_rid or rid == index.doc_rid)):
            self.released()  # the folders, the list, a toolbar, the message being written: Thunderbird's keys
            return False
        if message and rid and not (known and rid in index.by_rid):
            p.document = rid  # the page is this message: a reading of another one, ended late, is not it
        if message and known and rid and rid != index.doc_rid and rid not in index.by_rid:
            # Another message in the same window (same title): it is read from its start, not as a change of the old.
            p.outside()
            p.index, p.cursor = None, -1
        return super().on_focus(d, window)

    def _said_by_row(self, d: dict) -> bool:
        """A row of the list. True if it is not to be said again: the same row a moment later (Thunderbird marks it
        as read and announces it again), or later only what changed in it, said here."""
        if d.get("tipo") != self.row_kind:
            self._row = ((), "", 0.0)
            return False
        classes = str(d.get("classe") or "").split()
        if "children" in classes:  # a thread: whether its replies are hidden
            state = _("thread collapsed") if "collapsed" in classes else _("thread expanded")
            d["nome"] = f"{d.get('nome') or ''}, {state}"
        from .. import web

        rid, name, now = web._rid(d.get("rid")), str(d.get("nome") or ""), time.perf_counter()
        last_rid, last_name, when = self._row
        self._row = (rid, name, when if rid == last_rid else now)
        if not rid or rid != last_rid:
            return False
        if now - when < AGAIN or name == last_name:
            return True
        self._row = (rid, name, now)
        self.l.voice.say(_changed(last_name, name))
        return True

    def _with_bar_text(self, d: dict) -> None:
        """A button of a bar of Thunderbird (remote content blocked): the bar's text before it, once per bar. The
        text is beside the button, not in it: it was never said."""
        from .. import web

        try:
            u = events.uia()
            walker, el = u.ControlViewWalker, u.GetFocusedElement()
            name = str(d.get("nome") or "")
            for _level in range(_BAR_DEPTH):
                el = walker.GetParentElement(el)
                if not el or el.CurrentControlType == _WINDOW:
                    return
                if el.CurrentName:
                    continue
                inside = el.FindAll(4, u.CreateOrCondition(u.CreatePropertyCondition(30003, _TEXT),
                                                           u.CreatePropertyCondition(30003, _EDIT)))
                for i in range(min(inside.Length, _BAR_TEXTS)):
                    text = " ".join((inside.GetElement(i).CurrentName or "").split())
                    if len(text) > len(name) + 10:
                        # Once per bar; but Thunderbird gives the same focus up to three times in a row, and each must
                        # be the same, or the last would cover the first.
                        said, button, when = self._bar
                        rid, now = web._rid(d.get("rid")), time.perf_counter()
                        if text != said or (rid == button and now - when < AGAIN):
                            self._bar = (text, rid, when if text == said else now)
                            d["nome"] = f"{text.rstrip('. ')}. {name}"
                        return
        except Exception:
            unexpected.note()
