# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""No picture of a password goes to a model (grillo/passwords.py), and the numbers drawn on the picture are those of
the controls that are in it (screen.look_at_screen). The screen and the model are faked."""

import base64
import io
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
passwords = import_or_skip("grillo.passwords")
understand = import_or_skip("grillo.understand")

WHITE = (255, 255, 255)


@pytest.fixture
def page(monkeypatch):
    """A white window at 100,50 with a password field at 120,80-180,100."""
    monkeypatch.setattr(passwords.ocr, "grab",
                        lambda r: Image.new("RGB", (r[2] - r[0], r[3] - r[1]), WHITE))
    p = SimpleNamespace(fields=lambda hwnd: [(120, 80, 180, 100)])
    monkeypatch.setattr(passwords, "fields", lambda hwnd: p.fields(hwnd))
    monkeypatch.setattr(passwords, "late", lambda hwnd: 0)
    return p


def test_the_password_field_is_covered(page):
    img = passwords.grab((100, 50, 300, 250), 7)
    assert img.size == (200, 200)
    assert img.getpixel((50, 40)) != WHITE and img.getpixel((21, 31)) != WHITE
    assert img.getpixel((5, 5)) == WHITE and img.getpixel((90, 40)) == WHITE


def test_a_field_that_moves_during_the_picture_is_covered_in_both_places(page):
    places = iter([[(120, 80, 180, 100)], [(120, 180, 180, 200)]])
    page.fields = lambda hwnd: next(places)
    img = passwords.grab((100, 50, 300, 250), 7)
    assert img.getpixel((50, 40)) != WHITE and img.getpixel((50, 140)) != WHITE


def test_a_move_that_the_program_tells_late_is_covered(page, monkeypatch):
    monkeypatch.setattr(passwords, "late", lambda hwnd: 0.2)
    old, new, asked = (120, 80, 180, 100), (120, 180, 180, 200), []
    # Chrome: just after the picture it still gives the old place.
    page.fields = lambda hwnd: asked.append(1) or [old if len(asked) < 4 else new]
    img = passwords.grab((100, 50, 300, 250), 7)
    assert img.getpixel((50, 40)) != WHITE and img.getpixel((50, 140)) != WHITE


def test_no_answer_after_the_picture_gives_no_picture(page):
    answers = iter([[]])

    def fields(hwnd):
        for boxes in answers:
            return boxes
        raise passwords.CannotTell("no")

    page.fields = fields
    with pytest.raises(passwords.CannotTell):
        passwords.grab((100, 50, 300, 250), 7)


def test_a_program_that_does_not_answer_gives_no_picture(monkeypatch):
    def broken(hwnd):
        raise OSError("timeout")

    if sys.platform == "darwin":
        from grillo.mac import ax as system
    else:
        from grillo import passwords_windows as system
    monkeypatch.setattr(system, "secure_fields", broken)
    monkeypatch.setattr(passwords.ocr, "grab", lambda r: pytest.fail("picture taken"))
    with pytest.raises(passwords.CannotTell):
        passwords.grab((0, 0, 10, 10), 7)


def _picture(url):
    return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB")


def test_the_pictures_of_the_reader_are_covered_too(page, monkeypatch):
    monkeypatch.setattr(understand, "_rectangle", lambda hwnd: (100, 50, 300, 250))
    assert _picture(understand._image(7)).getpixel((50, 40)) != WHITE
    # the crop of the field itself, 4 pixels wider on each side
    crop = _picture(understand.region_image((120, 80, 160, 20), 7))
    assert crop.getpixel((30, 14)) != WHITE


# --- what the assistant sees ------------------------------------------------------------------

@pytest.fixture
def model(monkeypatch, page):
    """look_at_screen with a fake model; model.sent are the pictures it received."""
    from grillo import llm, provider

    m = SimpleNamespace(sent=[], reads=[], marks=[])

    def snap(rect=(110, 60, 160, 80), pixels=b""):
        c = screen.Control(5, "pulsante", "Invia", rect, None)
        return screen.Snapshot(7, "Posta", (100, 50, 300, 250), [c], "", ["x"], ocr=bool(pixels), pixels=pixels)

    def create(client, role, **kw):
        m.sent.append(kw["messages"][1]["content"][1]["image_url"]["url"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="A page"))])

    m.snap = snap
    monkeypatch.setattr(screen, "capture", lambda *a: m.reads.pop(0))
    monkeypatch.setattr(screen, "_draw_marks", lambda img, marks: m.marks.append(marks) or marks)
    monkeypatch.setattr(llm, "client", lambda role: SimpleNamespace(with_options=lambda **k: None))
    monkeypatch.setattr(provider, "create", create)
    monkeypatch.setattr(provider, "arguments", lambda *a: {})
    return m


def test_the_assistant_sends_the_picture_with_the_password_covered(model):
    model.reads = [model.snap(), model.snap()]
    assert "A page" in screen.look_at_screen("what is there?")
    assert _picture(model.sent[0]).getpixel((50, 40)) != WHITE


def test_without_an_answer_about_the_passwords_nothing_is_sent(model, page):
    def broken(hwnd):
        raise passwords.CannotTell("no")

    page.fields = broken
    model.reads = [model.snap()]
    result = screen.look_at_screen("what is there?")
    assert result.startswith("Error") and "password" in result and model.sent == []


def test_controls_that_moved_before_the_picture_are_read_again(model):
    moved = (110, 140, 160, 160)
    model.reads = [model.snap(), model.snap(moved), model.snap(moved)]
    screen.look_at_screen("?")
    assert len(model.sent) == 1 and model.reads == []
    assert model.marks[-1] == [(5, (10, 90, 60, 110))]  # in the picture, whose corner is that of the window


def test_a_window_that_never_stands_still_is_looked_at_all_the_same(model):
    model.reads = [model.snap((110, y, 160, y + 20)) for y in range(60, 240, 20)]
    screen.look_at_screen("?")
    assert len(model.sent) == 1


# --- the reader says why there is no picture ---------------------------------------------------

@pytest.mark.parametrize("command", ["vision_label", "describe_image"])
@pytest.mark.parametrize("refused", [True, False])
def test_the_reader_says_that_the_picture_was_not_taken(monkeypatch, command, refused, language):
    """«The model does not know what it is» was said also when the model had not been asked."""
    from conftest import _FakeVoice

    from grillo.i18n import _

    reader = import_or_skip("grillo.reader")

    def region(rect, hwnd):
        raise passwords.CannotTell("no") if refused else OSError("other")

    r = reader.Reader.for_tests(_FakeVoice())
    r.voice.origin, r._open_request, r.assistant_alive = 0.0, 0, False
    r._screen_allowed = lambda: True
    r._element_here = lambda: {"rect": (0, 0, 10, 10), "tipo": 50000}
    monkeypatch.setattr(reader, "_foreground", lambda: 5)
    monkeypatch.setattr(understand, "region_image", region)
    getattr(r, command)()
    event = r._q.get(timeout=5)
    getattr(r, {"risposta": "_answer", "proposta_nome": "_proposed_name"}[event[0]])(*event[1:])
    said = " ".join(r.voice.spoken)
    reason = _("I did not take the picture: the program does not say whether there are passwords on the screen. "
               "Try again.")
    assert (reason.split(":")[0] in said) == refused
    assert _("The model does not know what it is. Press Grillo plus E to type the name yourself.") not in said \
        or not refused
