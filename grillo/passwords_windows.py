# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Where the password fields of a window are on Windows, asked to UI Automation (see passwords.py)."""

import ctypes
import logging
import os
import time
from ctypes import wintypes

from . import events, page_wait
from .page_wait import Incomplete, Seen

log = logging.getLogger("grillo.passwords")

Box = tuple[int, int, int, int]
_PASSWORD, _OFFSCREEN, _RECT, _TYPE, _DOCUMENT = 30019, 30022, 30001, 30003, 50030
_DESCENDANTS = 4
SEARCHES = 3  # tries, when the window changes under the search
_GONE = -2147220991  # UIA_E_ELEMENTNOTAVAILABLE
# The windows that show pages: Edge, Chrome, the Electron apps and WebView2 inside other programs; Firefox.
_PAGE = "Chrome_RenderWidgetHostHWND"  # the window of a page, inside the other
_BROWSERS = ("Chrome_WidgetWin_", _PAGE, "MozillaWindowClass")
# Control types that do not say what is in their place: tab, tab item, custom, group, document, window, pane.
_IMAGE = 50006
_NOTHING_SAID = {50018, 50019, 50025, 50026, 50030, 50032, 50033}
_SYSTEM = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}  # the taskbar: it asks for no password
_CAPTION, _CLICK_THROUGH = 0x00C00000, 0x00080020  # WS_CAPTION; WS_EX_LAYERED and WS_EX_TRANSPARENT


def _search(hwnd: int) -> Seen:
    uia, seen = events.uia(), Seen()
    cache = uia.CreateCacheRequest()
    for p in (_RECT, _TYPE, _PASSWORD):
        cache.AddProperty(p)
    secret = uia.CreateAndCondition(uia.CreatePropertyCondition(_PASSWORD, True),
                                    uia.CreatePropertyCondition(_OFFSCREEN, False))
    wanted = uia.CreateOrCondition(secret, uia.CreatePropertyCondition(_TYPE, _DOCUMENT))
    found = uia.ElementFromHandle(hwnd).FindAllBuildCache(_DESCENDANTS, wanted, cache)
    for i in range(found.Length):
        el = found.GetElement(i)
        if el.CachedIsPassword:
            r = el.CachedBoundingRectangle
            seen.fields.append((r.left, r.top, r.right, r.bottom))
        elif uia.RawViewWalker.GetFirstChildElement(el):  # one still empty is not a page yet
            seen.pages.add(tuple(el.GetRuntimeId()))
    if not seen.pages:
        seen.dark = _page_due(hwnd)
    return seen


def _page_due(hwnd: int) -> bool:
    """hwnd, which has no page, must have one: a browser has made the window of the page inside it, or nothing says
    what is in a big part of it. The other windows of a browser (menus, bubbles, save) have none."""
    shown = _shows_pages(hwnd)
    if not shown or _PAGE in shown:
        return bool(shown)
    uia = events.uia()
    cache = uia.CreateCacheRequest()
    for p in (_RECT, _TYPE):
        cache.AddProperty(p)
    found, said = uia.ElementFromHandle(hwnd).FindAllBuildCache(_DESCENDANTS, uia.CreateTrueCondition(), cache), []
    images = []
    for i in range(found.Length):
        el = found.GetElement(i)
        if el.CachedControlType not in _NOTHING_SAID:
            r = el.CachedBoundingRectangle
            if r.right > r.left and r.bottom > r.top:
                (images if el.CachedControlType == _IMAGE else said).append((r.left, r.top, r.right, r.bottom))
    return page_wait.blank(_place(hwnd), said, images) > page_wait.BLANK


def _search_again(hwnd: int) -> Seen:
    """_search, tried again if an element goes away meanwhile (a page that changes). Any other error is not a matter of
    trying: a program that does not answer has already taken seconds."""
    for n in range(SEARCHES):
        try:
            return _search(hwnd)
        except Exception as e:
            if getattr(e, "hresult", None) != _GONE or n == SEARCHES - 1:
                raise
        time.sleep(0.05)
    raise Incomplete("the window keeps changing")


def _shows_pages(hwnd: int) -> set[str]:
    """The classes of browser windows that hwnd is or has inside: empty if it is not of a browser."""
    import win32gui

    found = set()

    def child(h, __):
        name = win32gui.GetClassName(h)
        if name.startswith(_BROWSERS) and win32gui.IsWindowVisible(h):
            left, top, right, bottom = win32gui.GetWindowRect(h)
            if right > left and bottom > top:
                found.add(name)

    child(hwnd, None)
    try:
        win32gui.EnumChildWindows(hwnd, child, None)
    except win32gui.error:
        pass  # it has none
    return found


def secure_fields(hwnd: int, wait: bool = True) -> list[Box]:
    """The places of the visible password fields of a window. An exception if they may not be all: without `wait`, also
    at once if its page is not there yet."""
    import win32gui

    return page_wait.fields(hwnd, lambda: _search_again(hwnd), lambda: win32gui.GetWindowText(hwnd),
                            bool(_shows_pages(hwnd)), wait)


def _place(hwnd: int) -> Box:
    """The window as it is seen, without the invisible edges Windows 10 gives it to be resized."""
    import win32gui

    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)):
        return win32gui.GetWindowRect(hwnd)
    return r.left, r.top, r.right, r.bottom


def _on_screen(hwnd: int) -> bool:
    import win32gui

    cloaked = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
    return bool(win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd) and not cloaked.value)


def _in_front(hwnd: int) -> list[int]:
    """The windows that cover a part of hwnd, whatever program they are of (not this one)."""
    import win32gui
    import win32process

    top, area, windows = win32gui.GetAncestor(hwnd, 2), _place(hwnd), []  # 2 = the outermost
    win32gui.EnumWindows(lambda h, __: windows.append(h), None)  # from the front to the back
    if top not in windows or not _on_screen(top):
        raise Incomplete("the window is not on the screen")
    front = []
    for h in windows[:windows.index(top)]:
        try:
            if _on_screen(h) and win32process.GetWindowThreadProcessId(h)[1] != os.getpid() \
                    and win32gui.GetClassName(h) not in _SYSTEM:
                r = _place(h)
                if r[0] < min(r[2], area[2]) and area[0] < r[2] and r[1] < min(r[3], area[3]) and area[1] < r[3]:
                    front.append(h)
        except win32gui.error:
            continue  # closed meanwhile
    return front


def browser_shown(hwnd: int) -> bool:
    """A browser, or a program made with one, is in the picture of hwnd: they are the slowest to say what moved."""
    return any(_shows_pages(h) for h in (hwnd, *_in_front(hwnd)))


def secure_over(hwnd: int) -> list[Box]:
    """What must be covered of the windows in front of hwnd: they are in its picture too. Their password fields; the
    whole window if it cannot be asked, or if it says nothing of what is in it."""
    import win32gui

    boxes = []
    for h in _in_front(hwnd):
        try:
            place, style = _place(h), win32gui.GetWindowLong(h, -16)
            through = win32gui.GetWindowLong(h, -20) & _CLICK_THROUGH == _CLICK_THROUGH
        except win32gui.error:
            continue  # closed meanwhile
        try:
            if ctypes.windll.user32.IsHungAppWindow(wintypes.HWND(h)):
                raise Incomplete("hung")
            if style & _CAPTION == _CAPTION or not _shows_pages(h):
                boxes.extend(secure_fields(h, wait=False))
                described = events.uia().RawViewWalker.GetFirstChildElement(events.uia().ElementFromHandle(h))
            else:  # the menus and the suggestions of a browser: they have no page to wait for
                seen = _search_again(h)
                boxes.extend(seen.fields)
                described = not seen.dark
            # One that the mouse goes through is a drawing over the screen (often invisible), not a place to type.
            if described or through:
                continue
        except Exception as e:
            if not win32gui.IsWindow(h):
                continue
            log.info("A window in front does not say whether it has password fields (%s): covered whole",
                     type(e).__name__)
        boxes.append(place)
    return boxes
