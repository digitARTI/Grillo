# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The items of the classic Windows menus (the "#32768" window: drop-down menus and context menus)
and those of the open list of a classic combo box (the "ComboLBox" window).

With one of these menus open, UI Automation keeps saying that the focus is on the menu bar item
("File"): the item you are really on is only in the classic Windows event, which carries the
menu window and the item number. Here it is read from there, with classic accessibility
(MSAA), and put in the same shape as the event descriptions of events.describe.

voice() is pure logic and can be tested anywhere; the rest needs Windows.
"""

import ctypes
import logging
import threading

from .i18n import _, pgettext

log = logging.getLogger("grillo.menu")

MENU_ITEM, LIST_ITEM = 50011, 50007
CLASS = "#32768"       # the classic menu
DROPDOWN = "ComboLBox"   # the open list of a classic combo box: UI Automation stays on the box
# MSAA states and roles needed here
UNAVAILABLE, CHECKED, HAS_SUBMENU = 0x1, 0x10, 0x40000000
_ROLE_ITEM, _ROLE_SEPARATOR, _ROLE_IN_LIST, _ROLE_TAB = 12, 21, 34, 37
_ROLES = {CLASS: _ROLE_ITEM, DROPDOWN: _ROLE_IN_LIST}
_MAX_COUNT = 80  # beyond that, the position is not counted: each item is a call to the application
_local = threading.local()


def voice(name, state, position: int = 0, amount: int = 0, hwnd: int = 0, pid: int = 0,
         kind: int = MENU_ITEM, class_name: str = CLASS) -> dict | None:
    """The description of a menu or drop-down item, or None if it has no name (a separator).

    For a menu, nome is the MSAA one: "New<TAB>Ctrl+N". The shortcut, "checked" and "submenu"
    go into di_menu, which the reader says after the name (see reader.states). For a drop-down
    the name stays as it is. classe_menu is the window it comes from: it tells when it has closed."""
    extras = []
    state = state if isinstance(state, int) else 0
    if kind == MENU_ITEM:
        text, __, shortcut = str(name or "").partition("\t")
        text = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
        extras = [word for bit, word in ((CHECKED, pgettext("menu item", "checked")), (HAS_SUBMENU, _("submenu"))) if state & bit]
        if shortcut.strip():
            extras.append(" ".join(shortcut.split()))
    else:
        text = str(name or "")
    text = " ".join(text.split())
    if not text:
        return None
    return {"menu": True, "classe_menu": class_name, "nome": text, "tipo": kind, "di_menu": extras,
            "abilitato": not state & UNAVAILABLE, "posizione": position, "quanti": amount,
            "rect": (), "hwnd": hwnd, "pid": pid}


def known_class(hwnd) -> str:
    """"#32768" or "ComboLBox" if the window is a classic menu or a drop-down, otherwise an empty string."""
    if not hwnd:
        return ""
    b = ctypes.create_unicode_buffer(16)
    if ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(hwnd), b, 16) <= 0:
        return ""
    return b.value if b.value in _ROLES else ""


def is_popup(hwnd) -> bool:
    """True if the window is an open classic menu."""
    return known_class(hwnd) == CLASS


def opened(class_name: str | None = None) -> bool:
    """True if right now a classic menu (or drop-down) is visible: Windows also keeps hidden
    ones."""
    class_name = class_name or CLASS
    u = ctypes.windll.user32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    h = None
    for __ in range(64):
        h = u.FindWindowExW(None, h, class_name, None)
        if not h:
            return False
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            return True
    return False


def _msaa():
    """The IAccessible interface, with COM ready on this thread."""
    if not getattr(_local, "kind", None):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread already initialized in another way: fine anyway
        comtypes.client.GetModule("oleacc.dll")
        from comtypes.gen.Accessibility import IAccessible

        _local.kind = IAccessible
    return _local.kind


def _from_event(hwnd, object: int, child: int):
    """(accessible object, child) of a classic Windows event, or (None, None)."""
    import comtypes.automation

    acc = ctypes.POINTER(_msaa())()
    var = comtypes.automation.VARIANT()
    outcome = ctypes.windll.oleacc.AccessibleObjectFromEvent(ctypes.c_void_p(hwnd), ctypes.c_ulong(object & 0xFFFFFFFF),
                                                           ctypes.c_ulong(child & 0xFFFFFFFF), ctypes.byref(acc),
                                                           ctypes.byref(var))
    return (acc, var) if outcome == 0 and acc else (None, None)


def valid_choice(name, role) -> tuple[str, int] | None:
    """(name, role) of a "choice" the reader may care about: a list item or a tab with
    a name. What to do with it is decided by focus.what_is_the_choice."""
    text = " ".join(str(name or "").split())
    return (text, role) if text and role in (_ROLE_IN_LIST, _ROLE_TAB) else None


def choice(hwnd, object: int, child: int) -> tuple[str, int] | None:
    """Name and role of what was chosen in a classic "choice" event, or None if it does not matter or
    cannot be read. Like read(), it must be called right away from the thread that receives the event."""
    try:
        acc, var = _from_event(hwnd, object, child)
        if acc is None:
            return None
        return valid_choice(acc.accName(var), acc.accRole(var))
    except Exception as e:
        log.debug("Choice not read: %s", e)
        return None


def read(hwnd, object: int, child: int) -> dict | None:
    """The menu or drop-down item of a focus or selection event (window, object, child),
    or None if it cannot be read.

    Call it from the thread that receives the event, right away: the menu may close a moment later."""
    try:
        class_name = known_class(hwnd)
        if not class_name:
            return None
        acc, var = _from_event(hwnd, object, child)
        if acc is None:
            return None
        if acc.accRole(var) != _ROLES[class_name]:
            return None
        position = amount = 0
        if child > 0:  # the items are "simple" children of the window
            try:
                all_ones = int(acc.accChildCount)
                if class_name == DROPDOWN:
                    position, amount = (child, all_ones) if child <= all_ones else (0, 0)
                elif 0 < all_ones <= _MAX_COUNT:  # in menus they are counted skipping the separators
                    for i in range(1, all_ones + 1):
                        if acc.accRole(i) != _ROLE_SEPARATOR:
                            amount += 1
                            if i == child:
                                position = amount
            except Exception:
                position = amount = 0
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        return voice(acc.accName(var), acc.accState(var), position, amount if position else 0, int(hwnd or 0),
                    pid.value, kind=MENU_ITEM if class_name == CLASS else LIST_ITEM, class_name=class_name)
    except Exception as e:  # the menu has closed, or the application does not respond: back to the usual way
        log.debug("Menu item not read: %s", e)
        return None
