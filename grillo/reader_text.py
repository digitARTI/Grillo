# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the reader says of an element, of a key and of a piece of text: from the data to the words. Pure functions: they
ask nothing to the system and say nothing by themselves (reader.py does)."""

import datetime as dt
import re

from .app_modules import FIELD, WRITABLE
from .consequences import say_time
from .i18n import _, current_language, ngettext, pgettext
from .keys import TablePerLanguage
from .labels import LABELS


def _roles() -> dict[int, str]:
    return {50000: _("button"), 50001: _("calendar"), 50002: _("check box"), 50003: _("combo box"),
            50004: _("edit"), 50005: _("link"), 50006: _("image"), 50008: _("list"), 50009: _("menu"),
            50010: _("menu bar"), 50012: _("progress bar"), 50013: _("radio button"),
            50014: _("scroll bar"), 50015: _("slider"), 50016: _("spin button"), 50017: _("status bar"),
            50018: _("tab control"), 50019: _("tab"), 50021: _("tool bar"), 50022: _("tool tip"),
            50023: _("tree view"), 50026: _("group"), 50028: _("grid"), 50030: _("document"),
            50031: _("menu button"), 50032: _("window"), 50034: _("header"), 50035: _("header"),
            50036: _("table"), 50037: _("title bar")}


# How each type of control is said aloud. Those that are missing are not said: for a list
# item or a text the name is enough. It is translated when needed, not at import.
ROLES = TablePerLanguage(_roles)


def _spoken_states() -> tuple[str, ...]:
    """The states that the reader says after the name and role (see states): prepared in advance."""
    return (_("checked"), _("not checked"), _("half checked"), _("selected"), _("not selected"),
            pgettext("item with a check box", "checked"), pgettext("item with a check box", "not checked"), pgettext("item with a check box", "half checked"), _("pressed"), _("not pressed"), pgettext("switch", "on"),
            pgettext("switch", "off"), _("expanded"), _("collapsed"), _("unavailable"), _("read only"), _("submenu"))


_CHECKBOX, _COMBO_BOX, _RADIO, _TAB, _CALENDAR = 50002, 50003, 50013, 50019, 50001
_SLIDERS = {50015, 50016}  # slider and spin box: what changes with the arrows is their value
_DOCUMENT = 50030
_DATA_ITEM = 50029  # a table cell (WinForms DataGridView): the name is the place, the content is the value
_MENU_ITEM = 50011
_CELL = 50029   # DataItem: cells of Excel, Word and web tables
_VOICES = {50007, 50024, 50029}           # list items, tree items, rows
_FIELD, _WRITABLE = FIELD, WRITABLE  # where you type (see app_modules.Module)


def _characters() -> dict[str, str]:
    return {" ": _("space"), ".": _("dot"), ",": _("comma"), ";": _("semicolon"), ":": _("colon"),
            "!": _("exclamation mark"), "?": _("question mark"), "-": _("dash"), "_": _("underscore"),
            "'": _("apostrophe"), '"': _("quote"), "(": _("open parenthesis"), ")": _("close parenthesis"),
            "[": _("open bracket"), "]": _("close bracket"), "{": _("open brace"), "}": _("close brace"),
            "/": _("slash"), "\\": _("backslash"), "@": _("at"), "#": _("hash"), "*": _("star"),
            "+": _("plus"), "=": _("equals"), "<": _("less than"), ">": _("greater than"), "&": _("and sign"),
            "%": _("percent"), "€": _("euro"), "$": _("dollar"), "|": _("vertical bar"),
            "\u00a0": _("space"), "~": _("tilde"), "^": _("caret"), "`": _("backtick"), "°": _("degrees"),
            "§": _("section sign"), "£": _("pound"), "¥": _("yen"), "«": _("open guillemet"),
            "»": _("close guillemet"), "…": _("ellipsis"), "–": _("en dash"), "—": _("em dash"),
            "‘": _("open single quote"), "’": _("apostrophe"), "“": _("open quote"), "”": _("close quote"),
            "·": _("middle dot"), "•": _("bullet"), "©": _("copyright"), "®": _("registered"),
            "™": _("trademark")}


# How each character that is not a letter or a digit is said; it is translated when needed.
CHARACTERS = TablePerLanguage(_characters)


def _spelling_symbols() -> dict[str, str]:
    """How spelling says the characters that are not letters or digits (see spelling.pieces)."""
    return {**CHARACTERS, "\n": _("new line"), "\r": _("new line"), "\r\n": _("new line"),
            "\t": pgettext("character", "tab"), "←": _("left arrow"), "→": _("right arrow"), "↑": _("up arrow"),
            "↓": _("down arrow"), "×": _("times"), "÷": _("divided by"), "±": _("plus or minus"), "✓": _("check mark"),
            "²": _("squared"), "³": _("cubed"), "½": _("one half"), "¿": _("inverted question mark"),
            "¡": _("inverted exclamation mark"), "¶": _("paragraph mark")}


def _days() -> list[str]:
    return [_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"), _("Sunday")]


def _months() -> list[str]:
    return [_("January"), _("February"), _("March"), _("April"), _("May"), _("June"), _("July"), _("August"),
            _("September"), _("October"), _("November"), _("December")]


SAID_SELECTION = 200    # characters: a longer selected or unselected piece is said by its length


def _deleted(before: tuple[str, int] | None, after: tuple[str, int] | None) -> str | None:
    """The character removed by Backspace, if the current line is the previous one without exactly the
    character before the cursor. Otherwise None: better to be silent than to say a wrong character."""
    if not before or not after:
        return None
    (r0, p0), (r1, p1) = before, after
    if p0 >= 1 and p1 == p0 - 1 and r1 == r0[:p0 - 1] + r0[p0:]:
        return r0[p0 - 1]
    return None


def _toggle(d: dict) -> bool:
    """The switches of modern windows (Windows Settings): for UI Automation they are buttons."""
    return bool(d.get("ha_spunta")) and str(d.get("classe") or "").endswith("ToggleSwitch")


def states(d: dict) -> list[str]:
    """The state of an element, in words: it is what is repeated when it changes (a tick, a value)."""
    kind, out = d.get("tipo"), []
    if d.get("ha_spunta") and kind == _RADIO:
        # A radio button is "selected" or not. Firefox also exposes its tick: once is enough.
        if not d.get("ha_selezione"):
            out.append(_("selected") if d.get("spunta") == 1 else _("not selected"))
    elif d.get("ha_spunta"):
        s = d.get("spunta")
        if kind == _CHECKBOX:
            out.append({0: _("not checked"), 1: _("checked")}.get(s, _("half checked")))
        elif _toggle(d):
            out.append(pgettext("switch", "on") if s == 1 else pgettext("switch", "off"))
        elif kind in _VOICES:  # a tree or list item with its checkbox (Folder Options)
            out.append({0: pgettext("item with a check box", "not checked"), 1: pgettext("item with a check box", "checked")}.get(s, pgettext("item with a check box", "half checked")))
        else:
            out.append(_("pressed") if s == 1 else _("not pressed"))
    if d.get("ha_selezione"):
        if kind in (_TAB, _RADIO):
            out.append(_("selected") if d.get("selezionato") else _("not selected"))
        elif kind in _VOICES and not d.get("selezionato"):
            out.append(_("not selected"))
    if d.get("ha_espansione") and d.get("espansione") in (0, 1):
        # A menu item that opens is a "submenu", open or closed: so it does not change state while
        # the menu opens and closes, and you do not hear "expanded" and right after "collapsed".
        out.append(_("submenu") if kind == _MENU_ITEM else _("expanded") if d["espansione"] == 1 else _("collapsed"))
    if d.get("vuoto"):
        out.append(_("empty"))  # a list with no items (events._without_items)
    if d.get("password"):
        out.append(_("password"))
    elif kind == _CALENDAR and d.get("ha_valore") and d.get("valore"):
        out.append(" ".join(str(d["valore"]).split()))  # the chosen day of a classic month calendar (events._dates)
    elif kind in (_FIELD, _COMBO_BOX) and d.get("ha_valore"):
        # Not for a document: the "value" is the whole text, and on arriving you would hear the start
        # of the page at every window change. The text is read with the arrows and the commands.
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else _("empty"))
    elif kind == _DOCUMENT and d.get("sola_lettura") and d.get("ha_valore") and d.get("classe") == "Edit" \
            and "\n" not in str(d.get("valore") or "") and 0 < len(str(d.get("valore") or "").strip()) <= 200:
        # A read-only box of one line that UI Automation calls a document: the date of the Date and Time applet
        # (timedate.cpl). A document's text is not said, but here it is all there is: the date.
        out.append(" ".join(str(d["valore"]).split()))
    elif d.get("cella") and d.get("ha_valore"):  # a spreadsheet cell (app_modules/libreoffice.py): the content
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else pgettext("spreadsheet cell", "empty"))
    elif kind == _DATA_ITEM and d.get("ha_valore") and " ".join(str(d.get("valore") or "").split()) not in (
            "", " ".join(str(d.get("nome") or "").split())):
        out.append(" ".join(str(d["valore"]).split())[:200])
    elif kind in _SLIDERS and d.get("ha_valore") and " ".join(str(d.get("valore") or "").split()):
        # The text of the value, when there is one: it says more than the number ("-0.1 dB", "center").
        # REAPER's sliders (OSARA's FX parameters, the faders) have only this.
        value = " ".join(str(d["valore"]).split())[:200]
        # The parts of a date or time field (Edge: day "05", minutes "07") are numbers: "05" was said "zero five".
        out.append(str(int(value)) if value.isdigit() and value.isascii() else value)
    elif d.get("ha_intervallo") and isinstance(d.get("intervallo"), (int, float)):
        number = f"{d['intervallo']:g}"
        out.append(number.replace(".", ",") if current_language() == "it" else number)  # the decimal comma
    if kind in _WRITABLE and d.get("sola_lettura") and d.get("ha_valore"):
        out.append(_("read only"))
    out += d.get("di_menu") or []  # of a classic menu item: checked, submenu, the shortcut
    if d.get("abilitato") is False:
        out.append(_("unavailable"))
    return out


def changes(d: dict, new_ones: list[str], arrow: bool) -> list[str]:
    """Which state changes to say after a key. A list item that loses selection because with an
    arrow you moved to the next one is not said: right after the new item arrives."""
    if arrow and d.get("tipo") in _VOICES and new_ones == [_("not selected")]:
        return []
    return new_ones


def parts(d: dict) -> list[tuple[str, str]]:
    """What an element's announcement is made of, piece by piece: (field, text), with field
    "nome" (name), "ruolo" (role), "stato" (state) or "posizione" (position). The voice joins them into a sentence (phrase), braille
    abbreviates them (braille_presentation). A learned label (Grillo+E) counts as the name."""
    name = LABELS.name(d) or d.get("nome") or _unnamed_window(d)
    out = [("nome", name)]
    # The other columns of a row (Disk Management, Services): part of what the item is, before its state.
    out += [("nome", text) for text in d.get("colonne") or []]
    role = _("switch") if _toggle(d) else ROLES.get(d.get("tipo"))
    if role:
        out.append(("ruolo", role))
    elif not name:
        out.append(("ruolo", str(d.get("tipo_locale") or _("element"))))
    out += [("stato", s) for s in states(d)]
    try:
        if int(d.get("posizione") or 0) > 0 and int(d.get("quanti") or 0) > 0:
            out.append(("posizione", _("{position} of {total}").format(position=int(d["posizione"]), total=int(d["quanti"]))))
    except (TypeError, ValueError):
        pass
    return [(field, text) for field, text in out if text]


def _unnamed_window(d: dict) -> str:
    """The name of Windows panes that have none, known by their class: otherwise only "pane" is heard."""
    if d.get("classe") == "LauncherTipWnd":
        return _("Win+X menu")
    return ""


def phrase(d: dict) -> str:
    """How an element is announced: name, type, state, position. E.g. "Invia, pulsante" ("Send, button")."""
    return ", ".join(text for __, text in parts(d))


def same(a: dict | None, b: dict | None, rectangle: bool = True) -> bool:
    keys = ("tipo", "nome", "rect", "hwnd", "pid") if rectangle else ("tipo", "nome", "hwnd", "pid")
    return bool(a and b) and all(a.get(k) == b.get(k) for k in keys)


def character(c: str) -> str:
    if c in CHARACTERS:
        return CHARACTERS[c]
    return _("capital {letter}").format(letter=c) if c.isupper() else c


def lock_state(vk: int, on: bool) -> str:
    """What a lock key says when it is pressed, as in NVDA."""
    return {0x14: (_("Caps Lock off"), _("Caps Lock on")), 0x90: (_("Num Lock off"), _("Num Lock on")),
            0x91: (_("Scroll Lock off"), _("Scroll Lock on"))}[vk][on]


def selection_words(text: str, selected: bool) -> str:
    """A piece of text that became selected or stopped being so, as it is said."""
    n, blank = len(text), text.isspace()
    new_line = blank and any(c in text for c in "\r\n\v")
    if n > SAID_SELECTION or (blank and n > 1 and not new_line):
        return (ngettext("{n} character selected", "{n} characters selected", n) if selected else
                ngettext("{n} character unselected", "{n} characters unselected", n)).format(n=n)
    if new_line:
        shown = _("new line")
    elif text == "\t":
        shown = pgettext("character", "tab")
    else:
        shown = text if blank else text.strip()   # around a word they add nothing; alone they are what changed
        shown = character(shown) if len(shown) == 1 else shown
    return (_("selected {text}") if selected else _("unselected {text}")).format(text=shown)


def selection_change(before: str, after: str, forward: bool) -> str:
    """What to say when the selection goes from before to after with Shift and a key (forward: right, down, End,
    Page Down), as NVDA does: only the piece added or taken away. When the selection jumped elsewhere, all of it."""
    if after == before:
        return "" if after else _("no selection")
    if not after:
        return selection_words(before, False)
    if not before:
        return selection_words(after, True)
    grew = len(after) > len(before)
    big, small = (after, before) if grew else (before, after)
    at_end, at_start = big.startswith(small), big.endswith(small)
    # Both can hold ("aa" and "aaa"): the key says which end moved. Growing forward moves the end, shrinking
    # forward moves the start (the selection was made backwards).
    if at_end and (not at_start or forward == grew):
        return selection_words(big[len(small):], grew)
    if at_start:
        return selection_words(big[:len(big) - len(small)], grew)
    return selection_words(after, True)


def hour() -> str:
    n = dt.datetime.now()
    return _("It is {hour}:{minute:02d}, {weekday} {month} {day}").format(
        hour=n.hour, minute=n.minute, weekday=_days()[n.weekday()], day=n.day, month=_months()[n.month - 1])


def _review_kind(e) -> str:
    """What a review element is, in words: the role from the rules, otherwise whether it is a text, an icon
    or a frame (review.py's keys stay in Italian)."""
    if e.role:
        from .roles import spoken_role

        return spoken_role(e.role)
    return {"scritta": pgettext("found on screen", "text"), "icona": _("icon"), "riquadro": _("box")}.get(e.kind, e.kind)


def _already_said(value, heard: str) -> bool:
    """True if the value (a consequences.Value), as it would be said or as the program writes it, is a whole
    piece of what the reader has just said."""
    forms = {value.raw} | ({say_time(value.seconds)} if value.seconds is not None else set())
    return any(f and re.search(rf"(?<!\w){re.escape(f)}(?!\w)", heard) for f in forms)


def _stalled_warning(title: str) -> str:
    """For a program that does not answer: without this the user hears silence and does not know why."""
    return _("{app} is not responding").format(app=title) if title else _("The program is not responding")


def _protected_warning(title: str, why: str | None = "administrator") -> str:
    """For a window Windows protects from Grillo (key_guard.protection): there Grillo hears no key and
    UI Automation gives almost nothing, so without this the user hears silence and does not know why.
    A program with uiAccess (Magnifier, Quick Assist) is not "as administrator": it says how Grillo can read it."""
    if why == "ui_access":
        return _("{title}: app protected by Windows. Grillo reads it only when installed for all users and used "
                 "from an administrator account; Alt+Tab to leave it.").format(title=title or _("This window"))
    return _("{title}: administrator window. Grillo cannot hear the keys or read it here; "
             "Alt+Tab to leave it.").format(title=title or _("This window"))


def _normalised(text: str) -> str:
    """For comparing two phrases: case and spaces do not count."""
    return " ".join(str(text).split()).casefold()


def _secure_phrases(title: str, texts: list[str]) -> list[str]:
    """The prompt's phrases (_secure_window) without one said twice: the title (already said), and a text equal
    to the previous phrase, or to the previous phrase without its last ", <role>" part (the link "Mostra altri
    dettagli, collegamento" followed by its own text "Mostra altri dettagli")."""
    out: list[str] = []
    said = _normalised(title)
    for text in texts:
        t = _normalised(text)
        if not t or (said and t == said):
            continue
        if out:
            before = _normalised(out[-1])
            if t == before or (", " in before and t == before.rsplit(", ", 1)[0]):
                continue
        out.append(text)
    return out
