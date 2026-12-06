# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del modulo LibreOffice (grillo/moduli/libreoffice.py) con un oggetto IAccessible2 finto: Writer al
cursore, il contenuto delle celle di Calc, su e giù tra paragrafi. Servono Windows; altrove si saltano."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

PARAGRAPH, CELL = 1054, 29  # ruoli IA2


class FakeObject:
    """Un oggetto IA2 con il suo testo (il finto è anche il suo IAccessibleText)."""

    def __init__(self, role=PARAGRAPH, name="", value=None, text="Seconda parola qui", cursor=2, sel=()):
        self.ia2_role, self.name, self.value = role, name, value
        self.t, self.caretOffset, self.sel = text, cursor, list(sel)
        self.nCharacters = len(text)

    def role(self):
        return self.ia2_role

    def accName(self, child):
        return self.name

    def accValue(self, child):
        return self.value

    @property
    def nSelections(self):
        return len(self.sel)

    def selection(self, i):
        return self.sel[i]

    def text(self, a, b):
        return self.t[a:b]

    def textAtOffset(self, off, boundary):
        if boundary == 0:
            return off, off + 1, self.t[off:off + 1]
        if boundary == 1:
            begin = self.t.rfind(" ", 0, off) + 1
            end = self.t.find(" ", off)
            end = len(self.t) if end < 0 else end
            return begin, end, self.t[begin:end]
        return 0, len(self.t), self.t


@pytest.fixture
def lo(fake_reader, monkeypatch):
    """Il lettore con il modulo LibreOffice; `lo.oggetto` è quello che IA2 darebbe per il focus attuale."""
    from grillo import ia2
    from grillo.app_modules.libreoffice import LibreOfficeModule

    monkeypatch.setattr(ia2, "_text", lambda o: o)
    l = fake_reader
    m = LibreOfficeModule(l)
    l.module = m
    state = SimpleNamespace(object=FakeObject())
    monkeypatch.setattr(m, "_object", lambda window=None: state.object)
    l._word, l._line, l._read, l._formats, l._vk, l._key_at, l._verify = "", None, None, None, 0, 0.0, 0.0
    from grillo import events

    monkeypatch.setattr(events, "last_classic_focus", (5, -4, -1124, time.perf_counter()))
    return l, m, state


def _new_paragraph():
    """Il focus classico passa a un altro paragrafo (dopo il tasto)."""
    from grillo import events

    events.last_classic_focus = (5, -4, -919, time.perf_counter())


def test_the_libreoffice_program_chooses_the_module(registry_for):
    assert registry_for("soffice.bin").for_device({"classe": ""}, 1).name == "libreoffice"
    assert registry_for("notepad").for_device({"classe": ""}, 1).name == "predefinito"


@pytest.fixture
def registry_for():
    from grillo import app_modules

    return lambda program: app_modules.Registry.stock(SimpleNamespace(java=None, web=None), window_name=lambda h: program)


def test_in_a_paragraph_the_caret_is_read(lo):
    l, m, state = lo
    d = {"tipo": 50025, "nome": "Seconda parola qui", "paragrafo": True}
    assert m.reads_at_cursor(d) and m.follows_bar_cursor(d)
    assert m.text_at_cursor(d, 0) == "c" and m.text_at_cursor(d, 2) == "Seconda"
    assert m.text_at_cursor(d, 3) == "Seconda parola qui"
    assert m.line_and_position(d) == ("Seconda parola qui", 2)


def test_the_selection_comes_from_ia2(lo):
    l, m, state = lo
    state.object = FakeObject(sel=[(8, 14)])
    assert m.selection({"paragrafo": True}) == "parola"


def test_a_paragraph_without_caret_leaves_it_to_the_default(lo, monkeypatch):
    # Il paragrafo di prima, dopo freccia giù, non ha più il cursore: decide il predefinito (UI Automation, che
    # in LibreOffice non dà niente). Il predefinito qui è finto, per non dipendere da che cosa c'è sullo
    # schermo del PC che fa le prove (su GitHub è la sua console).
    from grillo import events

    l, m, state = lo
    state.object = FakeObject(cursor=-1)
    monkeypatch.setattr(events, "text_at_cursor", lambda unit: None)
    assert m.text_at_cursor({"paragrafo": True}, 3) is None
    monkeypatch.setattr(events, "text_at_cursor", lambda unit: "da UI Automation")
    assert m.text_at_cursor({"paragrafo": True}, 3) == "da UI Automation"


def test_the_cell_says_its_content(lo, language):
    from grillo.i18n import pgettext

    l, m, state = lo
    state.object = FakeObject(role=CELL, name="A1", value="42")
    d = m.focus_now({"nome": "A1", "tipo": 50025}, 1)
    assert d["cella"] and d["valore"] == "42"
    from grillo.reader import phrase

    assert phrase(d) == "A1, 42"
    state.object = FakeObject(role=CELL, name="A3", value="")
    empty_one = phrase(m.focus_now({"nome": "A3", "tipo": 50025}, 1))
    assert empty_one == "A3, " + pgettext("spreadsheet cell", "empty")
    assert empty_one == ("A3, vuota" if language == "it" else "A3, empty")


def test_a_cell_that_is_not_the_focused_one_is_unchanged(lo):
    l, m, state = lo
    state.object = FakeObject(role=CELL, name="B7", value="99")   # la riga di inserimento, un dialogo
    d = m.focus_now({"nome": "A1", "tipo": 50025}, 1)
    assert "cella" not in d and "valore" not in d


def test_an_empty_paragraph_is_said_empty(lo, language):
    l, m, state = lo
    state.object = FakeObject(text="", cursor=0)
    d = m.focus_now({"nome": "", "tipo": 50025}, 1)
    assert d["nome"] == ("vuoto" if language == "it" else "empty") and d["paragrafo"]


def test_down_to_the_next_paragraph_says_the_line_not_the_paragraph(lo):
    l, m, state = lo
    m.key(0x28, 3)
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is True
    assert l._read and l._read[0] == 3                       # la riga, letta dal cursore
    l._read = None
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False   # una volta per tasto
    assert l._read is None


def test_with_tab_the_paragraph_is_said(lo):
    l, m, state = lo
    m.key(0x09, None)
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False


def test_long_after_the_arrow_the_paragraph_is_said(lo, monkeypatch):
    l, m, state = lo
    m.key(0x28, 3)
    m._key = (0x28, 3, time.perf_counter() - 1.0)
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False


def test_without_ia2_everything_as_the_default(lo, monkeypatch):
    l, m, state = lo
    state.object = None
    from grillo import events

    d = {"tipo": 50025, "nome": "A1"}
    assert m.focus_now(dict(d), 1) == d
    monkeypatch.setattr(events, "text_at_cursor", lambda unit: "da UI Automation")   # non lo schermo vero
    assert m.text_at_cursor({"tipo": 50004}, 0) == "da UI Automation"


def test_the_object_of_another_window_does_not_count(fake_reader, monkeypatch):
    # Un dialogo o un'altra app: la finestra dell'evento non è dentro quella in primo piano.
    import ctypes

    from grillo import events, ia2
    from grillo.app_modules.libreoffice import LibreOfficeModule

    asked = []
    monkeypatch.setattr(ia2, "from_event", lambda *a: asked.append(a) or object())
    monkeypatch.setattr(events, "last_classic_focus", (123456789, -4, -1124, time.perf_counter()))
    m = LibreOfficeModule(fake_reader)
    assert m._object(ctypes.windll.user32.GetDesktopWindow()) is None and asked == []



# --- dalla revisione finale ---------------------------------------------------------------------------

def test_without_ia2_up_down_and_arrows_work_as_before(lo):
    # LibreOffice in un'altra cartella, o IA2 che non risponde: il paragrafo si dice intero, come prima.
    l, m, state = lo
    state.object = None
    m.key(0x28, 3)
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False
    assert not m.reads_at_cursor({"paragrafo": True}) and not m.follows_bar_cursor({"paragrafo": True})


def test_if_the_new_paragraph_line_was_already_read_it_is_not_said_again(lo):
    l, m, state = lo
    m.key(0x28, 3)
    _new_paragraph()
    assert m.text_at_cursor({"paragrafo": True}, 3) == "Seconda parola qui"   # _cursore è passato dopo il focus
    l._read = None
    # Il paragrafo intero non si dice (vero), e la riga, già detta, non si chiede di nuovo.
    assert m.on_focus({"paragrafo": True, "nome": "Seconda parola qui"}, 1) is True and l._read is None


def test_shift_down_past_the_paragraph_says_the_selection(lo):
    l, m, state = lo
    m.key(0x28, -1)                                            # -1: la selezione (lettore._SELEZIONE)
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is True
    assert l._read[0] == -1


def test_right_at_the_end_of_a_paragraph_says_the_character_not_the_paragraph(lo):
    l, m, state = lo
    m.key(0x27, 0)                                             # 0: il carattere
    _new_paragraph()
    assert m.on_focus({"paragrafo": True, "nome": "Seconda parola qui"}, 1) is True
    assert l._read[0] == 0


def test_if_the_focus_stays_in_the_paragraph_nothing_is_read_again(lo):
    # Maiuscolo+Inizio: LibreOffice manda anche «selezione cambiata» sullo stesso paragrafo, e il lettore
    # riguarda il focus. Non è un paragrafo nuovo: la selezione, già detta, non si ridice.
    l, m, state = lo
    m.key(0x24, -1)                                    # l'evento di focus resta quello di prima
    assert m.on_focus({"paragrafo": True, "nome": "Prima riga"}, 1) is False and l._read is None
