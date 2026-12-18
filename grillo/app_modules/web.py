# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The module for web pages in the browsers: the browse mode of grillo/web.py (`reader.web`).

It applies when the foreground window is one of the browsers in `web.BROWSER` (on macOS those of mac/web.py): the
class is not enough, as it is the same as Teams and VS Code. When the focus moves to another module the page leaves
browse mode and its quick keys turn off (`released`)."""

from . import Module


def _browser() -> frozenset[str]:
    from .. import platform, web

    if platform.MAC:
        from ..mac.web import AxEngine

        return AxEngine.browsers
    return frozenset(b.removesuffix(".exe") for b in web.BROWSER)


class WebModule(Module):
    name = "web"

    def __init__(self, reader):
        super().__init__(reader)
        self.programs = _browser()

    def on_focus(self, d: dict, window: int) -> bool:
        return self.l.web.on_focus(d, window)

    def released(self) -> None:
        if self.l.web.inside or self.l.keys.quick_ones:
            self.l.web.outside()

    def rotor_context(self, d: dict, window: int) -> str:
        # The focus inside the page (not in the address bar) of the foreground window.
        p = self.l.web
        page = p.inside and p.index is not None and p.index.hwnd == window
        if page and not p.typing:
            return "web"
        if page and p.typing:
            return "testo"
        return super().rotor_context(d, window)

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        # In browse mode the cursor is the reader's own, in the text of the element: not the application's.
        text = self.l.web.text_at(unit)
        return text if text is not None else super().text_at_cursor(d, unit)

    def read_from_here(self) -> bool:
        return self.l.web.read_from_here()
