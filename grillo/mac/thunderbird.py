# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Where the message is in Thunderbird, on macOS.

Thunderbird draws its own windows as web pages: the folders, the list and the headers are inside web areas, as the
text of a message is. What tells them apart is the address of the nearest one (AXURL): Gecko gives "chrome:" and
"about:" for its own documents (seen in Firefox 162 on macOS 15) and for the text one is writing, and for a message
the address it was taken from. Only an address known to be a message's or a site's is read as a page: for anything
else, also without an address, the keys stay Thunderbird's.
"""

import logging

from . import ax

PROGRAM = "thunderbird"
# Local folders, IMAP, newsgroups, Exchange, a message opened from a file; and the pages opened in a tab.
_PAGES = frozenset({"mailbox", "imap", "news", "snews", "nntp", "ews", "x-moz-ews", "file", "http", "https"})
_LEVELS = 80  # how far up from the focus its web area is looked for
log = logging.getLogger("grillo.mac")
_logged: set[str] = set()


def message(el):
    """The web area of the message (or of the site) el is in, el itself included; None if it is anywhere else."""
    for _level in range(_LEVELS):
        if el is None:
            return None
        role, address, parent = ax.attrs(el, ["AXRole", "AXURL", "AXParent"])
        if role == "AXWebArea":
            kind = str(address or "").partition(":")[0].lower()
            if kind not in _PAGES and kind not in _logged:
                _logged.add(kind)   # only the kind of address: the rest says which message it is
                log.info("Thunderbird: a document with an address of kind %r keeps its own keys", kind[:20])
            return el if kind in _PAGES else None
        if role in (None, "AXWindow", "AXApplication"):
            return None
        el = parent
    return None
