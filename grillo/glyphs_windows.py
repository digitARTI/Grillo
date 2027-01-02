# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Whether a cell of a window that draws its text by itself (PuTTY, see putty.py) shows a given letter.

The letter is drawn in memory with the fixed fonts that have a cell of that size, and compared with the one on the
screen, whatever the colors. The signs that cover a password are compared too: the cell shows the letter only if it
looks like it and like none of them. Only that cell is taken from the window, and it is not kept.
"""

import ctypes
from ctypes import wintypes

from .putty import COVERS, Cursor

NEAR = 0.90       # how much the cell must look like the letter (1: the same)
APART = 0.03      # and how much less like any sign that covers
_FAINT = 24       # levels of color between letter and background below which the cell is blank
_MOST = 200       # pixels of a cell, at most
_QUALITIES = (5, 4, 3, 6)      # CLEARTYPE, ANTIALIASED, NONANTIALIASED, CLEARTYPE_NATURAL
_WEIGHTS = (400, 700)
_SRCCOPY = 0x00CC0020
_CACHE = 4000     # drawn letters kept


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                *[(n, wintypes.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")],
                ("rect", wintypes.RECT)]


class _LogFont(ctypes.Structure):
    _fields_ = [*[(n, wintypes.LONG) for n in ("height", "width", "escapement", "orientation", "weight")],
                *[(n, ctypes.c_ubyte) for n in ("italic", "underline", "strike", "charset", "out", "clip", "quality",
                                               "pitch")], ("face", ctypes.c_wchar * 32)]


class _TextMetric(ctypes.Structure):
    _fields_ = [*[(n, wintypes.LONG) for n in ("height", "ascent", "descent", "internal", "external", "average",
                                              "maximum", "weight", "overhang", "aspect_x", "aspect_y")],
                *[(n, wintypes.WCHAR) for n in ("first", "last", "default", "break_")],
                *[(n, ctypes.c_ubyte) for n in ("italic", "underlined", "struck", "pitch", "charset")]]


class _BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), *[(n, wintypes.DWORD) for n in ("compression", "image", "x", "y", "used",
                                                                        "important")]]


_ENUM = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(_LogFont), ctypes.c_void_p, wintypes.DWORD, wintypes.LPARAM) \
    if hasattr(ctypes, "WINFUNCTYPE") else None


def _load():
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    h, i, p = wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p
    u.GetGUIThreadInfo.argtypes = (wintypes.DWORD, p)
    u.GetWindowThreadProcessId.argtypes = (h, p)
    u.GetDC.argtypes, u.GetDC.restype = (h,), h
    u.ReleaseDC.argtypes = (h, h)
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = (h,), h
    g.DeleteDC.argtypes = g.DeleteObject.argtypes = (h,)
    g.CreateDIBSection.argtypes, g.CreateDIBSection.restype = (h, p, wintypes.UINT, p, h, wintypes.DWORD), h
    g.SelectObject.argtypes, g.SelectObject.restype = (h, h), h
    g.BitBlt.argtypes = (h, i, i, i, i, h, i, i, wintypes.DWORD)
    g.CreateFontIndirectW.argtypes, g.CreateFontIndirectW.restype = (p,), h
    g.GetTextMetricsW.argtypes = (h, p)
    g.ExtTextOutW.argtypes = (h, i, i, wintypes.UINT, p, wintypes.LPCWSTR, wintypes.UINT, p)
    g.SetBkColor.argtypes = g.SetTextColor.argtypes = (h, wintypes.DWORD)
    g.GetGlyphIndicesW.argtypes = (h, wintypes.LPCWSTR, i, p, wintypes.DWORD)
    g.GetStockObject.argtypes, g.GetStockObject.restype = (i,), h
    g.EnumFontFamiliesExW.argtypes = (h, p, _ENUM, wintypes.LPARAM, wintypes.DWORD)
    return u, g


def colors(pixels) -> tuple[tuple, tuple]:
    """(background, letter) of a cell, as (b, g, r): the color of most of the edge, and the farthest one from it."""
    import numpy

    edge = numpy.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    found, counts = numpy.unique(edge, axis=0, return_counts=True)
    back = found[counts.argmax()]
    flat = pixels.reshape(-1, 3)
    ink = flat[numpy.abs(flat.astype(int) - back.astype(int)).sum(axis=1).argmax()]
    return tuple(int(c) for c in back), tuple(int(c) for c in ink)


def cover(pixels, back):
    """How much of each pixel the ink covers, 0 to 1, whatever the colors; None for a blank cell. pixels: rows of (b, g,
    r); back: the color of the background."""
    import numpy

    away = numpy.abs(pixels.astype(int) - numpy.array(back))
    most = away.reshape(-1, 3).max(axis=0)
    used = most >= _FAINT
    if not used.any():
        return None
    return (away[:, :, used] / most[used]).mean(axis=2)


def alike(a, b) -> float:
    """How much two cells look the same: the ink they share over all the ink."""
    import numpy

    if a is None or b is None:
        return float(a is b)
    return float(numpy.minimum(a, b).sum() / max(numpy.maximum(a, b).sum(), 1e-6))


def judge(seen, character: str, draw, fonts) -> tuple[bool, object]:
    """(whether seen shows the character, the font that tells it). draw(font, sign) gives the cover of a sign, or raises
    LookupError if the font does not have it."""
    best, chosen = NEAR, None
    for font in fonts:
        try:
            near = alike(seen, draw(font, character))
        except LookupError:
            continue
        if near >= best:
            best, chosen = near, font
        if near > 0.99:
            break
    if chosen is None:
        return False, None
    for sign in COVERS:
        try:
            if sign != character and alike(seen, draw(chosen, sign)) > best - APART:
                return False, chosen
        except LookupError:
            pass
    return True, chosen


class Window:
    """A window whose cells are looked at. To be used from one thread."""

    def __init__(self, hwnd: int):
        self._hwnd = hwnd
        self._u, self._g = _load()
        self._thread = self._u.GetWindowThreadProcessId(hwnd, None)
        self._dc = self._g.CreateCompatibleDC(None)
        self._size, self._bitmap, self._pixels = (0, 0), None, None
        self._fonts: list[int] = []       # those with a cell of this size, the last one that matched first
        self._drawn: dict[tuple, object] = {}

    def close(self) -> None:
        self._forget()
        if self._dc:
            self._g.DeleteDC(self._dc)
            self._dc = None

    def _forget(self) -> None:
        # A font or a bitmap in use is not deleted: first the stock ones go back.
        for stock in (13, 21):     # SYSTEM_FONT, DEFAULT_BITMAP
            self._g.SelectObject(self._dc, self._g.GetStockObject(stock))
        for font in self._fonts:
            self._g.DeleteObject(font)
        if self._bitmap:
            self._g.DeleteObject(self._bitmap)
        self._fonts, self._bitmap, self._pixels, self._drawn = [], None, None, {}

    def cursor(self) -> Cursor | None:
        """Where the cursor is, in the window; None without one, or if the focus is elsewhere. Windows answers by itself,
        the program is not asked."""
        info = _GuiThreadInfo(cbSize=ctypes.sizeof(_GuiThreadInfo))
        if not self._u.GetGUIThreadInfo(self._thread, ctypes.byref(info)) or info.caret != self._hwnd:
            return None
        r = info.rect
        width, height = r.right - r.left, r.bottom - r.top
        return Cursor(r.left, r.top, width, height) if 3 <= width <= _MOST and 5 <= height <= _MOST else None

    def prepare(self, width: int, height: int) -> None:
        if self._size == (width, height):
            return
        import numpy

        self._forget()
        header = _BitmapHeader(ctypes.sizeof(_BitmapHeader), width, -height, 1, 32)
        bits = ctypes.c_void_p()
        self._bitmap = self._g.CreateDIBSection(self._dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not self._bitmap:
            raise OSError("no bitmap")
        self._g.SelectObject(self._dc, self._bitmap)
        memory = (ctypes.c_ubyte * (width * height * 4)).from_address(bits.value)
        self._pixels = numpy.frombuffer(memory, numpy.uint8).reshape(height, width, 4)
        self._size = width, height
        self._find_fonts(width, height)

    def _find_fonts(self, width: int, height: int) -> None:
        faces: set[str] = set()

        def found(font, _metric, _kind, _data):
            face = font.contents
            if face.pitch & 3 == 1 and not face.face.startswith("@"):      # FIXED_PITCH
                faces.add(face.face)
            return 1

        self._g.EnumFontFamiliesExW(self._dc, ctypes.byref(_LogFont(charset=1)), _ENUM(found), 0, 0)
        metric = _TextMetric()
        for face in sorted(faces):
            for weight in _WEIGHTS:
                for size in range(-height, -height // 2):
                    for quality in _QUALITIES:
                        font = self._g.CreateFontIndirectW(ctypes.byref(_LogFont(
                            height=size, weight=weight, charset=1, quality=quality, pitch=0x31, face=face)))
                        self._g.SelectObject(self._dc, font)
                        self._g.GetTextMetricsW(self._dc, ctypes.byref(metric))
                        if (metric.average, metric.height) != (width, height):
                            self._g.SelectObject(self._dc, self._g.GetStockObject(13))
                            self._g.DeleteObject(font)
                            break      # the quality does not change the size
                        self._fonts.append(font)

    def _draw(self, font: int, sign: str, back: tuple, ink: tuple):
        """The cover of a sign drawn with a font in the colors of the cell: the smoothing depends on them."""
        key = font, sign, back, ink
        if key not in self._drawn:
            if len(self._drawn) > _CACHE:
                self._drawn.clear()
            self._g.SelectObject(self._dc, font)
            index = wintypes.WORD()
            self._g.GetGlyphIndicesW(self._dc, sign, 1, ctypes.byref(index), 1)     # GGI_MARK_NONEXISTING_GLYPHS
            if index.value == 0xFFFF or len(sign) != 1:
                self._drawn[key] = LookupError
            else:
                self._g.SetBkColor(self._dc, back[0] << 16 | back[1] << 8 | back[2])
                self._g.SetTextColor(self._dc, ink[0] << 16 | ink[1] << 8 | ink[2])
                cell = wintypes.RECT(0, 0, *self._size)
                self._g.ExtTextOutW(self._dc, 0, 0, 6, ctypes.byref(cell), sign, 1, None)    # ETO_OPAQUE, ETO_CLIPPED
                self._g.GdiFlush()
                self._drawn[key] = cover(self._pixels[:, :, :3].copy(), back)
        found = self._drawn[key]
        if found is LookupError:
            raise LookupError(sign)
        return found

    def shows(self, character: str, at: Cursor) -> bool:
        """True if that cell of the window shows the character, and could not be a sign in its place."""
        self.prepare(at.width, at.height)
        window = self._u.GetDC(self._hwnd)
        if not window:
            return False
        try:
            if not self._g.BitBlt(self._dc, 0, 0, at.width, at.height, window, at.left, at.top, _SRCCOPY):
                return False
        finally:
            self._u.ReleaseDC(self._hwnd, window)
        self._g.GdiFlush()
        pixels = self._pixels[:, :, :3].copy()
        back, ink = colors(pixels)
        seen = cover(pixels, back)
        if character == " " or seen is None:
            return character == " " and seen is None
        yes, font = judge(seen, character, lambda f, sign: self._draw(f, sign, back, ink), self._fonts)
        if yes:
            self._fonts.remove(font)
            self._fonts.insert(0, font)
        return yes
