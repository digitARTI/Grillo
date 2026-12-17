# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Java (Swing) programs through the Java Access Bridge.

Of a Swing window, Windows sees only the frame: inside, for UI Automation and for classic
accessibility, there is nothing. Java exposes its controls another way, the "bridge" (Java Access
Bridge): a library that lives inside every Java, `windowsaccessbridge-64.dll`, used to ask the
virtual machine who has the focus and what it is made of. Here it is used to describe that element in the
same form as events.describe, so the reader says it like all the others.

The bridge works only if it is turned on for the user: Control Panel, Accessibility, "Enable Java
Access Bridge", or `jabswitch -enable` from Java's `bin` folder (it writes
`.accessibility.properties` in the user's folder). If it is off, only the title of a Java program can be read.

description() and where_to_look() are pure logic and can be tried anywhere; Bridge needs Windows.
"""

import ctypes
import logging
import ntpath
import os
import threading
import time
from typing import Callable

from . import elevation, unexpected
from .i18n import _, pgettext

log = logging.getLogger("grillo.java")

LIBRARY = "windowsaccessbridge-64.dll"
LIST_ENTRY, TREE_ITEM, MENU_ITEM, TAB, COMBO_BOX, CHECKBOX, RADIO = 50007, 50024, 50011, 50019, 50003, 50002, 50013
BUTTON, FIELD = 50000, 50004
# The role Java gives (in English, the same on every PC) -> the type the reader already knows how to say.
KINDS = {"push button": BUTTON, "toggle button": BUTTON, "check box": CHECKBOX, "radio button": RADIO,
        "combo box": COMBO_BOX, "text": FIELD, "password text": FIELD, "list": 50008, "menu": MENU_ITEM,
        "menu item": MENU_ITEM, "menu bar": 50010, "popup menu": 50009, "page tab": TAB, "page tab list": 50018,
        "tree": 50023, "table": 50036, "slider": 50015, "spinbox": 50016, "scroll bar": 50014, "progress bar": 50012,
        "label": 50020, "panel": 50033, "frame": 50032, "dialog": 50032, "internal frame": 50032, "window": 50032,
        "tool bar": 50021, "hyperlink": 50005, "tool tip": 50022, "alert": 50032, "option pane": 50033,
        "root pane": 50033, "layered pane": 50033, "glass pane": 50033, "viewport": 50033, "scroll pane": 50033,
        "split pane": 50033, "editor pane": 50030, "file chooser": 50033, "color chooser": 50033, "canvas": 50033,
        "separator": 50038, "icon": 50006, "table header": 50034, "column header": 50035, "row header": 50035}
# Whoever holds the focus while an item is chosen inside: for these the chosen item is said, with the right type.
SLIDER, SPIN_BOX = 50015, 50016
VALUE_INTERFACE = 1  # cAccessibleValueInterface in accessibleInterfaces (AccessBridgePackages.h)
WITH_ITEMS = {"list": LIST_ENTRY, "tree": TREE_ITEM, "table": LIST_ENTRY, "page tab list": TAB}


def description(info: dict, hwnd: int = 0, pid: int = 0, kind: int | None = None, amount: int = 0,
                value: str | None = None) -> dict:
    """A Java element in the form of events.describe (see reader.phrase and reader.states).

    info are the fields the bridge returns: name, description, role_en_US, states_en_US,
    indexInParent, x, y, width, height. kind forces the type (the item chosen in a list comes from Java
    as "label"); amount is how many items the one that contains it has, to say "2 of 3"; value is the bridge's
    AccessibleValue (a slider's position), said only for sliders and spin boxes."""
    role = str(info.get("role_en_US") or "").strip().lower()
    states = {s.strip().lower() for s in str(info.get("states_en_US") or "").split(",") if s.strip()}
    wanted_one = kind if kind is not None else KINDS.get(role)
    d = {"java": True, "nome": " ".join(str(info.get("name") or "").split()), "tipo": wanted_one, "tipo_locale": role,
         "classe": "Java", "hwnd": hwnd, "pid": pid, "abilitato": "enabled" in states,
         "rect": tuple(int(info.get(k) or 0) for k in ("x", "y", "width", "height")),
         "aiuto": " ".join(str(info.get("description") or "").split()), "password": role == "password text"}
    ticked = "checked" in states
    if wanted_one == MENU_ITEM:
        d["menu_java"] = True
        # (of an open menu Java also says "checked": the check mark counts only for the items that have one)
        d["di_menu"] = [word for applies, word in ((ticked and role in ("check box", "radio button"), pgettext("menu item", "checked")),
                                                   (role == "menu", _("submenu"))) if applies]
    elif role in ("check box", "toggle button"):
        d["ha_spunta"], d["spunta"] = True, int(ticked)
    elif role == "radio button":
        d["ha_selezione"], d["selezionato"] = True, ticked
    elif wanted_one == TAB:
        d["ha_selezione"], d["selezionato"] = True, "selected" in states
    if value is not None and wanted_one in (SLIDER, SPIN_BOX):
        d["ha_valore"], d["valore"] = True, " ".join(value.split())
    if wanted_one != MENU_ITEM and ("expanded" in states or "collapsed" in states):
        d["ha_espansione"], d["espansione"] = True, int("expanded" in states)
    if wanted_one in (LIST_ENTRY, TREE_ITEM, MENU_ITEM, TAB) and amount > 0:
        try:
            d["posizione"], d["quanti"] = int(info.get("indexInParent")) + 1, amount
        except (TypeError, ValueError):
            pass
    return d


def choice_now(states) -> bool:
    """True if among an element's new states there is "selected" or "focused". For simple menu items
    Java sends no focus events: the only way to know you got there is this change of state."""
    present_ones = {s.strip().lower() for s in str(states or "").split(",")}
    return "selected" in present_ones or "focused" in present_ones


def where_to_look(executable: str | None, environment: dict | None = None) -> list[str]:
    """Where the bridge library can be, in order: next to the Java that opened the window (each
    Java has its own), in the Java given by JAVA_HOME, among the Windows libraries (older Javas)."""
    environment = os.environ if environment is None else environment
    folders = []
    if executable:
        folders.append(ntpath.dirname(executable))
    if environment.get("JAVA_HOME"):
        folders.append(ntpath.join(environment["JAVA_HOME"], "bin"))
    folders.append(ntpath.join(environment.get("SystemRoot") or r"C:\Windows", "System32"))
    return [ntpath.join(c, LIBRARY) for c in dict.fromkeys(folders)]


def java_window(d: dict | None) -> bool:
    """True if the element Windows gives as focused is the frame of a Java window."""
    return bool(d) and str(d.get("classe") or "").startswith("SunAwt")


class _Info(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar * 1024), ("description", ctypes.c_wchar * 1024),
                ("role", ctypes.c_wchar * 256), ("role_en_US", ctypes.c_wchar * 256),
                ("states", ctypes.c_wchar * 256), ("states_en_US", ctypes.c_wchar * 256),
                ("indexInParent", ctypes.c_int), ("childrenCount", ctypes.c_int),
                ("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("accessibleComponent", ctypes.c_int), ("accessibleAction", ctypes.c_int),
                ("accessibleSelection", ctypes.c_int), ("accessibleText", ctypes.c_int),
                ("accessibleInterfaces", ctypes.c_int)]


class _Text(ctypes.Structure):
    _fields_ = [("charCount", ctypes.c_int), ("caretIndex", ctypes.c_int), ("indexAtPoint", ctypes.c_int)]


class _Pieces(ctypes.Structure):
    _fields_ = [("letter", ctypes.c_wchar), ("word", ctypes.c_wchar * 256), ("sentence", ctypes.c_wchar * 1024)]


_OBJECT = ctypes.c_int64   # a Java object, seen from outside
_ON_EVENT = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT)
_ON_DESCENDANT = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT, _OBJECT, _OBJECT)
_ON_STATE = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT, ctypes.c_wchar_p, ctypes.c_wchar_p)
class _Selection(ctypes.Structure):
    # selectedText is cut by the bridge at 1024 characters: only the positions are used
    _fields_ = [("start", ctypes.c_int), ("end", ctypes.c_int), ("selectedText", ctypes.c_wchar * 1024)]


CHARACTER, WORD, LINE = 0, 2, 3  # the same units as events.py
CHUNK = 5000  # characters asked for at a time: an answer of the bridge holds 10240
SELECTION_MAX = 100_000  # characters of a selection, at most, as in events.py


class Bridge:
    """The connection with the open Java programs. It starts by itself the first time it is needed (focus_now) and
    stays up: a thread of its own pumps the messages the bridge uses to talk to the virtual machines.

    on_focus(instant): Java says the focus, or the item chosen in a list, changed: worth a look.
    on_menu(description, instant): an item of a Java menu was reached."""

    def __init__(self, on_focus: Callable[[float], None], on_menu: Callable[[dict, float], None]):
        self.on_focus, self.on_menu = on_focus, on_menu
        self._dll = None
        self._start_lock = threading.Lock()
        self._tried: set[str] = set()   # libraries that did not load: not tried again on every key
        self._focused: tuple[int, int] | None = None   # (virtual machine, element) of the last focus_now
        self._voice: tuple[int, int] | None = None      # the last menu item announced
        self.ready_since = 0.0

    # --- start ---------------------------------------------------------------------------------

    def _start(self, hwnd: int) -> bool:
        """Loads the bridge library, looking for it starting from the Java that opened the window."""
        if self._dll is not None:
            return True
        with self._start_lock:
            if self._dll is not None:
                return True
            executable = None
            try:
                import psutil

                pid = ctypes.c_ulong()
                ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
                executable = psutil.Process(pid.value).exe()
            except Exception:
                unexpected.note()
            for path in where_to_look(executable):
                if path.lower() in self._tried or not os.path.exists(path):
                    continue
                self._tried.add(path.lower())
                path = elevation.library_path(path)   # with uiAccess, only from protected folders
                if path is None:
                    continue
                ready = threading.Event()
                threading.Thread(target=self._run, args=(path, ready), name="java", daemon=True).start()
                ready.wait(5)
                if self._dll is not None:
                    log.info("Java Access Bridge loaded from %s", path)
                    return True
            return False

    def _run(self, path: str, ready: threading.Event) -> None:
        """The bridge's thread: starts it and pumps its messages (Java's answers arrive this way)."""
        from ctypes import wintypes

        try:
            dll = ctypes.CDLL(path)
            dll.Windows_run()
            c_long, P = ctypes.c_long, ctypes.POINTER
            for name, return_type, arguments in (
                    ("isJavaWindow", ctypes.c_int, [ctypes.c_void_p]),
                    ("getAccessibleContextWithFocus", ctypes.c_int, [ctypes.c_void_p, P(c_long), P(_OBJECT)]),
                    ("getAccessibleContextInfo", ctypes.c_int, [c_long, _OBJECT, P(_Info)]),
                    ("getAccessibleSelectionFromContext", _OBJECT, [c_long, _OBJECT, ctypes.c_int]),
                    ("getAccessibleParentFromContext", _OBJECT, [c_long, _OBJECT]),
                    ("getCurrentAccessibleValueFromContext", ctypes.c_int,
                     [c_long, _OBJECT, ctypes.c_wchar_p, ctypes.c_short]),
                    ("releaseJavaObject", None, [c_long, _OBJECT]),
                    ("getAccessibleTextInfo", ctypes.c_int, [c_long, _OBJECT, P(_Text), ctypes.c_int, ctypes.c_int]),
                    ("getAccessibleTextItems", ctypes.c_int, [c_long, _OBJECT, P(_Pieces), ctypes.c_int]),
                    ("getAccessibleTextLineBounds", ctypes.c_int,
                     [c_long, _OBJECT, ctypes.c_int, P(ctypes.c_int), P(ctypes.c_int)]),
                    ("getAccessibleTextSelectionInfo", ctypes.c_int, [c_long, _OBJECT, P(_Selection)]),
                    ("getAccessibleTextRange", ctypes.c_int,
                     [c_long, _OBJECT, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_short])):
                function = getattr(dll, name)
                function.restype, function.argtypes = return_type, arguments
            # Kept alive: the bridge calls them back as long as the process lives.
            self._callbacks = (_ON_EVENT(self._focus), _ON_EVENT(self._menu), _ON_DESCENDANT(self._descendant),
                              _ON_STATE(self._state))
            dll.setFocusGainedFP(self._callbacks[0])
            dll.setMenuSelectedFP(self._callbacks[1])
            dll.setPropertyActiveDescendentChangeFP(self._callbacks[2])
            dll.setPropertyStateChangeFP(self._callbacks[3])
            self._dll, self.ready_since = dll, time.perf_counter()
        except Exception as e:
            log.info("Java Access Bridge not loaded from %s: %s", path, e)
            ready.set()
            return
        ready.set()
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # --- what Java says by itself (bridge thread: only immediate things) --------------------

    def _focus(self, vm: int, event: int, event_source: int) -> None:
        self._leave(vm, event, event_source)
        self.on_focus(time.perf_counter())

    def _descendant(self, vm: int, event: int, event_source: int, before: int, after: int) -> None:
        self._leave(vm, event, event_source, before, after)
        self.on_focus(time.perf_counter())

    def _menu(self, vm: int, event: int, event_source: int) -> None:
        t = time.perf_counter()
        try:
            self._leave(vm, event)
            d = self._describe(vm, event_source, kind=MENU_ITEM)
            old, self._voice = self._voice, (vm, event_source)
            if old:
                self._leave(*old)
            if d and d["nome"]:
                self.on_menu(d, t)
        except Exception:
            log.debug("Java menu item not read", exc_info=True)

    def _state(self, vm: int, event: int, event_source: int, before, after) -> None:
        """A state changed. It matters when a menu item becomes "selected": that is how Java says
        it was reached with the arrows."""
        try:
            self._leave(vm, event)
            if choice_now(after) and not choice_now(before):
                info = self._info(vm, event_source)
                role = info.role_en_US.strip().lower() if info is not None else ""
                if role in ("menu", "menu item") or (role in ("check box", "radio button")
                                                      and self._in_a_menu(vm, event_source)):
                    return self._menu(vm, 0, event_source)
            self._leave(vm, event_source)
        except Exception:
            log.debug("Java state change not read", exc_info=True)

    def _leave(self, vm: int, *objects: int) -> None:
        """Tells Java these objects are no longer needed: until it is told, it does not throw them away."""
        for o in objects:
            if o:
                try:
                    self._dll.releaseJavaObject(vm, o)
                except Exception:
                    unexpected.note()

    # --- questions ---------------------------------------------------------------------------------

    def _info(self, vm: int, object: int) -> _Info | None:
        info = _Info()
        return info if self._dll.getAccessibleContextInfo(vm, object, ctypes.byref(info)) else None

    def _describe(self, vm: int, object: int, hwnd: int = 0, kind: int | None = None) -> dict | None:
        info = self._info(vm, object)
        if info is None:
            return None
        fields = {k: getattr(info, k) for k, __ in _Info._fields_}
        role = info.role_en_US.strip().lower()
        amount = 0
        if kind is not None or role in ("menu", "menu item", "page tab"):
            amount = self._siblings(vm, object)
        if kind is None and role in ("check box", "radio button") and self._in_a_menu(vm, object):
            kind = MENU_ITEM  # menu items with a check mark: Java calls them check boxes
        d = description(fields, hwnd, 0, kind, amount, self._value(vm, object, info))
        if role == "combo box" and info.accessibleSelection:
            choice = self._dll.getAccessibleSelectionFromContext(vm, object, 0)
            if choice:
                inside = self._info(vm, choice)
                self._leave(vm, choice)
                if inside is not None:
                    d["ha_valore"], d["valore"] = True, " ".join(inside.name.split())
        elif d["tipo"] == FIELD and info.accessibleText:
            d["ha_valore"], d["valore"] = True, "" if d["password"] else self._all_text(vm, object)
        return d

    def _value(self, vm: int, object: int, info: "_Info") -> str | None:
        """The current AccessibleValue of a slider or spin box (a JSlider's position), or None."""
        if not info.accessibleInterfaces & VALUE_INTERFACE or KINDS.get(info.role_en_US.strip().lower()) not in (
                SLIDER, SPIN_BOX):
            return None
        buffer = ctypes.create_unicode_buffer(256)
        if not self._dll.getCurrentAccessibleValueFromContext(vm, object, buffer, 256):
            return None
        return buffer.value

    def _siblings(self, vm: int, object: int) -> int:
        """How many items the one that contains this element has."""
        parent = self._dll.getAccessibleParentFromContext(vm, object)
        if not parent:
            return 0
        info = self._info(vm, parent)
        self._leave(vm, parent)
        return int(info.childrenCount) if info is not None else 0

    def _in_a_menu(self, vm: int, object: int) -> bool:
        parent = self._dll.getAccessibleParentFromContext(vm, object)
        if not parent:
            return False
        info = self._info(vm, parent)
        self._leave(vm, parent)
        return info is not None and info.role_en_US.strip().lower() in ("popup menu", "menu")

    def _all_text(self, vm: int, object: int, limit: int = 200) -> str:
        text = _Text()
        if not self._dll.getAccessibleTextInfo(vm, object, ctypes.byref(text), 0, 0) or text.charCount <= 0:
            return ""
        end = min(text.charCount, limit)
        buffer = ctypes.create_unicode_buffer(end + 1)
        if not self._dll.getAccessibleTextRange(vm, object, 0, end - 1, buffer, end + 1):
            return ""
        return buffer.value

    def focus_now(self, hwnd: int) -> dict | None:
        """The Java element that has the focus in the window, or None if the bridge is not there, is off or has not
        answered yet. Of a list, a tree or a group of tabs it gives the chosen item."""
        if not hwnd or not self._start(hwnd):
            return None
        try:
            dll = self._dll
            if not dll.isJavaWindow(ctypes.c_void_p(hwnd)):
                return None
            vm, object = ctypes.c_long(), _OBJECT()
            if not dll.getAccessibleContextWithFocus(ctypes.c_void_p(hwnd), ctypes.byref(vm), ctypes.byref(object)):
                return None
            vm, object = vm.value, object.value
            if not object:
                return None
            old_value, self._focused = self._focused, (vm, object)
            if old_value and old_value != (vm, object):
                self._leave(*old_value)
            info = self._info(vm, object)
            if info is None:
                return None
            role = info.role_en_US.strip().lower()
            if role in WITH_ITEMS and info.accessibleSelection:
                choice = dll.getAccessibleSelectionFromContext(vm, object, 0)
                if choice:
                    d = self._describe(vm, choice, hwnd, WITH_ITEMS[role])
                    self._leave(vm, choice)
                    if d and d["nome"]:
                        if WITH_ITEMS[role] == TAB:
                            d["selezionato"] = True
                        return d
            return self._describe(vm, object, hwnd)
        except Exception:
            log.debug("Java focus not read", exc_info=True)
            return None

    def menu_open(self) -> bool:
        """True if the last menu item announced is still the chosen one: with an open menu Java
        keeps saying the focus is where it was before, and it must not be repeated."""
        if self._dll is None or not self._voice:
            return False
        try:
            info = self._info(*self._voice)
            states = info.states_en_US.lower() if info is not None else ""
            return "armed" in states or "selected" in states
        except Exception:
            unexpected.note()
            return False

    def text_at_cursor(self, unit: int) -> str | None:
        """The character, word or line where the cursor is in the Java field that has the focus.
        None if it is not a text field."""
        if self._dll is None or not self._focused:
            return None
        try:
            vm, object = self._focused
            text = _Text()
            if not self._dll.getAccessibleTextInfo(vm, object, ctypes.byref(text), 0, 0):
                return None
            if text.caretIndex >= text.charCount:
                return ""  # at the end of the text
            if unit == LINE:
                begin, end = ctypes.c_int(), ctypes.c_int()
                if not self._dll.getAccessibleTextLineBounds(vm, object, text.caretIndex, ctypes.byref(begin),
                                                             ctypes.byref(end)):
                    return None
                amount = min(end.value - begin.value + 1, 2000)
                buffer = ctypes.create_unicode_buffer(amount + 1)
                if amount <= 0 or not self._dll.getAccessibleTextRange(vm, object, begin.value,
                                                                       begin.value + amount - 1, buffer, amount + 1):
                    return ""
                return buffer.value
            chunks = _Pieces()
            if not self._dll.getAccessibleTextItems(vm, object, ctypes.byref(chunks), text.caretIndex):
                return None
            return chunks.word if unit == WORD else chunks.letter
        except Exception:
            log.debug("Java text not read", exc_info=True)
            return None

    def _range(self, vm: int, object: int, start: int, end: int) -> str | None:
        """The text from start to end (end not included), a piece at a time. None if Java does not give it."""
        pieces = []
        while start < end:
            amount = min(end - start, CHUNK)
            buffer = ctypes.create_unicode_buffer(amount + 1)
            if not self._dll.getAccessibleTextRange(vm, object, start, start + amount - 1, buffer, amount + 1):
                return None
            pieces.append(buffer.value)
            start += amount
        return "".join(pieces)

    def selection(self) -> str | None:
        """The selected text in the Java field that has the focus, as it is. "" if nothing is selected, None if it
        is not a text field or Java does not answer."""
        if self._dll is None or not self._focused:
            return None
        try:
            vm, object = self._focused
            text, chosen = _Text(), _Selection()
            if (not self._dll.getAccessibleTextInfo(vm, object, ctypes.byref(text), 0, 0)
                    or not self._dll.getAccessibleTextSelectionInfo(vm, object, ctypes.byref(chosen))):
                return None
            start, end = sorted((chosen.start, chosen.end))
            start, end = max(start, 0), min(end, text.charCount)
            return self._range(vm, object, start, min(end, start + SELECTION_MAX))
        except Exception:
            log.debug("Java selection not read", exc_info=True)
            return None
