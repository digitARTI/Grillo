# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which focus counts: the one Windows answers when asked, or the one from the last event.

Normally the reader asks UI Automation "who has the focus?". In an application that hosts a
web page inside a modern window (WhatsApp: WinUI with WebView2 inside) the answer is the
panel that hosts the page, with no name, while the UI Automation focus event carries
the real element (the button, the chat, the field). In that case the event counts.

This is also where what is "passing" lives: while a window opens or closes the focus briefly touches
things that do not stay (the window itself, a panel, the element of the window below, now
blocked). Said at once, they would cover the real element that arrives a moment later.

Pure logic: it can be tried anywhere. It is used by events.py and reader.py.
"""

import re

PANE, WINDOW, MENU_ITEM = 50033, 50032, 50011
VOICES = {50007, 50011, 50024}   # list, menu, tree item
# combo box, button with a menu, menu bar: they open a list and, for Windows, keep the focus
OPENERS = {50003, 50031, 50010}
DESKTOP = "#32769"   # the class of the root of everything: the whole desktop


def empty(d: dict | None) -> bool:
    """An element that says nothing: none, or a panel without a name."""
    return not d or (d.get("tipo") == PANE and not d.get("nome"))


def event_is_better(asked: dict | None, event: dict | None, event_window: int, in_front: int) -> bool:
    """True if the element of the last focus event must be used in place of what Windows answered
    (asked). event_window is the window in front when the event arrived."""
    return bool(in_front) and event_window == in_front and empty(asked) and not empty(event)


def item_of_open_list(asked: dict | None, event: dict | None) -> bool:
    """True if Windows answers with whoever opens a list (a combo box, a button with a menu, the
    menu bar) and the last focus event carries an item with a name. It happens with the dropdowns and
    menus of Qt 5 (VLC) and with the column header menus: the item you are on is only in the event. Whoever uses this
    answer must also check that the item still has the focus (see events._col_focus)."""
    if not asked or not event or not event.get("nome"):
        return False
    if event.get("tipo") == MENU_ITEM:
        # A menu item with the focus means an open menu, whatever Windows answers: in Chrome's menus
        # it answers with the page's element. If it already answers with a menu item, that one counts.
        return asked.get("tipo") != MENU_ITEM
    return asked.get("tipo") in OPENERS and event.get("tipo") in VOICES


def inside_window(asked: dict | None, event: dict | None) -> bool:
    """True if Windows answers with a window and the last focus event carries something more precise
    (not another window, not a panel). It happens in LibreOffice: asked, it often answers with the
    whole window, while the event carries the paragraph or the cell. Here too whoever uses the answer must
    check that the event's element still has the focus."""
    return (bool(asked) and bool(event) and asked.get("tipo") == WINDOW
            and event.get("tipo") not in (WINDOW, PANE, None))


NO_KIND = 50025  # "custom": what UI Automation says of an element it cannot classify


def wants_classic_text(d: dict | None) -> bool:
    """True if it is worth asking the element for the "value" of classic accessibility: for UI Automation
    it has no type, name or value. This is the case of LibreOffice Writer paragraphs, whose text is only there."""
    return bool(d) and d.get("tipo") == NO_KIND and not d.get("nome") and not d.get("ha_valore")


def is_returning(last: dict | None, now: dict | None) -> bool:
    """True if you were on an item of an open list and Windows now answers with whoever opens it. It happens at every
    arrow, for a moment, before the event of the new item arrives: like a passing element,
    the box is said only if the focus stays there (the list has closed)."""
    return bool(last and now) and bool(last.get("elenco_aperto")) and now.get("tipo") in OPENERS


def same_element(a: dict | None, b: dict | None) -> bool:
    """True if they are the same element for Windows (same identifier, type and name), even if it
    moved on the screen in the meantime: a panel closing by sliding is not a new element."""
    return (bool(a and b) and bool(a.get("rid")) and a.get("rid") == b.get("rid")
            and a.get("tipo") == b.get("tipo") and a.get("nome") == b.get("nome"))


def is_passing(d: dict | None) -> bool:
    """True if the element is one the focus does not usually stay on: a window, a panel, an
    unavailable element (menu items are not: those are scrolled even if they cannot be chosen).
    The reader waits a moment before saying it, and says it only if the focus is still there."""
    if not d or d.get("menu") or d.get("tipo") == MENU_ITEM:
        return False
    return d.get("tipo") in (WINDOW, PANE) or d.get("abilitato") is False


def root(d: dict | None) -> bool:
    """True if it is the whole desktop: Windows gives it as the "focus" when it cannot answer, and it never has it."""
    return bool(d) and d.get("classe") == DESKTOP


_ROLE_LIST_ITEM, _ROLE_TAB = 34, 37   # classic accessibility (MSAA) roles
_FIELDS = {50004, 50003}                        # text field, combo box


def what_is_the_choice(role, focused_kind) -> str | None:
    """What to say about a classic "choice" event that arrived right after a key, given the role of what
    was chosen and the type of the element that has the focus.

    - "voce": a list item chosen while the focus stays in a field. These are the suggestions under a
      search box (Windows Settings): the focus never goes there, the item is only in the event.
    - "scheda": the tab of a tabbed window changed with Ctrl+Tab. The focus goes to the first control
      of the page, and without the tab you cannot tell which page you ended up on.
    - None: not interesting (a list item chosen with the arrows is already said by the focus)."""
    if role == _ROLE_TAB:
        return "scheda"
    if role == _ROLE_LIST_ITEM and focused_kind in _FIELDS:
        return "voce"
    return None


_DESKTOPS = {"Progman", "WorkerW"}   # the windows that act as background: desktop icons and image


def title_to_say(title: str, class_name: str) -> str:
    """A window's title as it is said. For Windows the desktop is titled "Program Manager",
    a name left over from Windows 3: it is said "Desktop", as Windows calls it everywhere else."""
    return "Desktop" if class_name in _DESKTOPS else title


_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e"))  # text direction marks (dates)


def plain(text) -> str:
    """A name as it is said and shown: without the invisible text direction marks that Windows puts around
    the numbers of dates (Programs and Features, Apps and features), with the spaces joined."""
    return " ".join(str(text or "").translate(_MARKS).split())


# Names glued by the app: Windows Security names its tiles heading + state with nothing between,
# "Protezione da virus e minacceAzione consigliata.", and the voice reads "minacceAzione" as one word.


def glued(name: str) -> bool:
    """True if a lowercase letter is followed at once by an uppercase one: only then the texts inside are looked at."""
    name = name or ""
    return any(a.islower() and b.isupper() for a, b in zip(name, name[1:]))


def split_heading(name: str, texts: list[str]) -> str:
    """The name with a comma after the heading glued to it: where it starts with the text of an element inside
    (the tile's heading), followed at once by an uppercase letter. Names like "TeraCopy" or "OneDrive" stay
    whole: no element inside is called "Tera" or "One"."""
    for text in texts:
        text = plain(text)
        n = len(text)
        if n >= 3 and len(name) > n and name.startswith(text) and text[-1].islower() and name[n].isupper():
            return f"{text}, {name[n:]}"
    return name


GROUP = 50026


TEMPLATE_FIELD = "PART_TextBox"  # the field inside a WPF control made of parts (DatePicker): the name is the control's


def container_name(d: dict, parent: dict | None) -> str:
    """The name for an element without one that is all of a group with a name: the same rectangle, as
    the Search button of Task View (Win+Tab) inside the group "Cerca". Or the field of a WPF control made of parts,
    as the DatePicker: the name is given to the control, the focus goes to its field. Otherwise empty."""
    if d.get("nome") or not parent or not parent.get("nome"):
        return ""
    if d.get("id_auto") == TEMPLATE_FIELD and d.get("tipo") == 50004:
        return parent["nome"]
    if parent.get("tipo") != GROUP:
        return ""
    if not d.get("rect") or d.get("rect") != parent.get("rect"):
        return ""
    return parent["nome"]


def calendar_day(day: str, weekday: str, month: str) -> str:
    """A day of a modern calendar (the taskbar clock), whose name is only its number, with the header of its column
    (the weekday) and of its row (the month and the year): "sabato 19 dicembre 2026"."""
    if not day.isdigit() or not (weekday or month):
        return day
    return " ".join(part for part in (weekday, day, month) if part)


def inside(inner, outer) -> bool:
    """Whether a rectangle (left, top, width, height) lies within another."""
    try:
        x, y, w, h = inner
        ox, oy, ow, oh = outer
    except (TypeError, ValueError):
        return False
    return ox <= x and oy <= y and x + w <= ox + ow and y + h <= oy + oh


def shows_name_of(d: dict | None, before: dict | None) -> bool:
    """Whether d is a text inside the element read just before it that only shows part of its name: the number "5"
    inside the day button "giovedì 5 marzo 2026" of a WPF calendar, the label "_Data" (its access key marked) inside
    the label "Data". Read again, every day of a calendar would be heard twice. Or a text inside a field with a value:
    its placeholder ("<Inserire testo qui>" of a WPF DatePicker, there even when a date is written)."""
    if not d or not before or d.get("tipo") != DIALOG_TEXT or not inside(d.get("rect"), before.get("rect")):
        return False
    if before.get("tipo") == 50004 and before.get("ha_valore"):
        return True
    text = plain(d.get("nome")).replace("_", "").lower()
    return bool(text) and re.search(rf"(?<!\w){re.escape(text)}(?!\w)", plain(before.get("nome")).lower()) is not None


# The other columns of a row in a classic list in details view (SysListView32: Disk Management, Services,
# Programs and Features). The item's name is only its first column; each column is a child with one text.
LIST_VIEW = "SysListView32"
CELLS = {50020, 50004}  # text, edit (the first column of some lists is an edit)
CELL_MAX = 200          # characters of a column: a service's description can be a paragraph
COLUMNS_MAX = 20        # columns read at most


def columns(name: str, cells: list[dict]) -> list[str]:
    """What to say after the name of a row: its cells, without the first if it repeats the name and without
    the empty ones. Nothing if a child is not a plain cell (an icon, a button, File Explorer's properties)."""
    if not cells or any(c.get("tipo") not in CELLS for c in cells):
        return []
    texts = [plain(c.get("nome"))[:CELL_MAX].rstrip() for c in cells]
    if texts[0] == plain(name):
        texts = texts[1:]
    return [t for t in texts if t]


# A check box or a radio button without a name (TeraCopy's options, many Delphi programs): the text the user
# reads is a separate classic label just to its right, on the same line. It is used as the name.
CHOICES = {50002, 50013}  # check box, radio button
LABEL_GAP = 3             # control heights: how far to the right the label may start


def label_beside(control: tuple[int, int, int, int], labels: list[tuple[str, tuple[int, int, int, int]]]) -> str:
    """The text of the label just to the right of a control on the same line, or "". Rectangles are left, top,
    right, bottom on the screen; labels are (text, rectangle) of the visible classic labels of the same window."""
    left, top, right, bottom = control
    height = max(1, bottom - top)
    middle = (top + bottom) / 2
    best, distance = "", None
    for text, (l, t, r, b) in labels:
        text = " ".join(str(text or "").replace("&", "").split())
        if not text or r <= l:
            continue
        gap = l - right
        if not -2 <= gap <= LABEL_GAP * height:
            continue
        if abs((t + b) / 2 - middle) > max(height, b - t) / 2:
            continue
        if distance is None or gap < distance:
            best, distance = text, gap
    return best


# A list item that has no name because the program draws it itself (the «Copy & Paste» window TeraCopy shows
# on Ctrl+V in File Explorer): its text is read from the pixels of its rectangle.
OCR_ITEM_MAX = 200  # characters said at most


def item_text(segments: list[str]) -> str:
    """The text of an item read with OCR, from its pieces in reading order. Tiny pieces that are not words
    (an icon read as «6)») are dropped when there is something else."""
    pieces = [" ".join(str(s or "").split()) for s in segments]
    pieces = [p for p in pieces if p]
    if len(pieces) > 1:
        words = [p for p in pieces if len(p) > 2 or p.isalpha()]
        pieces = words or pieces
    return " ".join(pieces)[:OCR_ITEM_MAX].rstrip()


DIALOG_TEXT = 50020   # the kind of the texts a dialog shows (its message, its explanation)
DIALOG_TEXTS = 4      # texts said at most when a dialog opens
# The fields a text can name in a classic dialog (the label before them): edit, combo box, list, check box, radio
# button, spinner, slider, tree, document. Not the panes: a task dialog's panes can carry the message as their name.
_LABELLED = {50004, 50003, 50008, 50002, 50013, 50016, 50015, 50023, 50030}
# Where a dialog's question is not looked for: list, tree, table, data grid, header, tool bar, menu, menu bar, status
# bar, document, edit, combo box. Their texts are files, folders, cells and items (the Save dialog's list of files,
# above its name field), not what the dialog asks.
DIALOG_SKIPPED = {50008, 50023, 50036, 50028, 50034, 50021, 50009, 50010, 50017, 50030, 50004, 50003}


DIALOG_GROUP, _BUTTON = 50026, 50000  # Gecko writes a dialog's question in a group (Thunderbird, Firefox)


def dialog_question(elements: list[dict], above: int | None, groups: bool = False) -> list[str]:
    """What a Windows dialog asks, from its elements (tipo, nome, rect): its texts in the order they are seen, those
    that start above `above` (the top of the element with the focus; None: the focus is on the dialog, all of them),
    without the labels of the fields: those that end with a colon, and those that give the name to another element
    (the field says its own). The buttons are not texts: a message box says its message, then the button."""
    named = {plain(d.get("nome")) for d in elements if d.get("tipo") in _LABELLED}
    kinds = {DIALOG_TEXT, DIALOG_GROUP} if groups else {DIALOG_TEXT}
    if groups:  # a Gecko button has a group with its own name inside
        named |= {plain(d.get("nome")) for d in elements if d.get("tipo") == _BUTTON}
    found = []
    for d in elements:
        if d.get("tipo") not in kinds:
            continue
        t = " ".join(plain(d.get("nome")).split())
        rect = d.get("rect") or ()
        if (not t or t.endswith(":") or t in named
                or above is not None and len(rect) == 4 and rect[1] >= above):
            continue
        found.append(((rect[1], rect[0]) if len(rect) == 4 else (0, 0), t))
    texts = []
    for _place, t in sorted(found, key=lambda x: x[0]):
        if t not in texts:
            texts.append(t)
    return texts[:DIALOG_TEXTS]
