# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Apple OCR (Vision) on the Mac."""

import logging
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Vision is only on the Mac")


def test_to_rect_turns_vision_boxes_into_screen_points():
    from grillo.mac import vision_ocr

    assert vision_ocr.to_rect((0.1, 0.8, 0.5, 0.1), (200, 100), (1000, 50)) == (1020, 60, 1120, 70)


def test_on_the_mac_the_default_engine_is_apple(monkeypatch):
    from grillo import ocr
    from grillo.mac import vision_ocr

    calls = []

    def fake(img, origin, languages):
        calls.append(languages)
        return [("Salva", (10, 10, 40, 20))]

    monkeypatch.setattr(vision_ocr, "read", fake)
    monkeypatch.setattr(ocr, "_apple_failed", False)
    assert ocr.read_image(Image.new("RGB", (50, 30))) == [("Salva", (10, 10, 40, 20))]
    assert calls


def test_without_vision_it_falls_back_to_rapidocr(monkeypatch, caplog):
    import grillo.mac
    from grillo import ocr

    # Really without pyobjc-Vision: the import fails, and the module is not kept from another test.
    monkeypatch.setitem(sys.modules, "Vision", None)
    monkeypatch.delitem(sys.modules, "grillo.mac.vision_ocr", raising=False)
    monkeypatch.delattr(grillo.mac, "vision_ocr", raising=False)
    monkeypatch.setattr(ocr, "_apple_failed", False)
    monkeypatch.setattr(ocr, "_rapid", lambda img, origin: [("Ciao", (1, 1, 5, 5))])
    with caplog.at_level(logging.INFO, logger="grillo.ocr"):
        for _ in range(2):
            assert ocr.read_image(Image.new("RGB", (50, 30))) == [("Ciao", (1, 1, 5, 5))]
    assert sum("Apple OCR not available" in r.getMessage() for r in caplog.records) == 1


def _text_image(lines):
    img = Image.new("RGB", (900, 200), "white")
    font = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 14)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((20, 20 + i * 60), line, fill="black", font=font)
    return img


def test_vision_reads_a_known_image():
    pytest.importorskip("Vision")
    from grillo.mac import vision_ocr

    origin = (300, 400)
    result = vision_ocr.read(_text_image(["Impostazioni avanzate", "Totale 1.234,56"]), origin, ["it-IT", "en-US"])
    texts = [t for t, _ in result]
    assert any("Impostazioni avanzate" in t for t in texts)
    assert any("1.234,56" in t for t in texts)
    first = next(i for i, t in enumerate(texts) if "Impostazioni" in t)
    second = next(i for i, t in enumerate(texts) if "Totale" in t)
    assert first < second
    for _, (left, top, right, bottom) in result:
        assert origin[0] <= left < right <= origin[0] + 900
        assert origin[1] <= top < bottom <= origin[1] + 200


def test_an_empty_image_gives_no_text():
    pytest.importorskip("Vision")
    from grillo.mac import vision_ocr

    assert vision_ocr.read(Image.new("RGB", (300, 100), "white"), (0, 0), ["en-US"]) == []


def test_the_mac_offers_apple_and_rapidocr():
    from grillo import settings

    mac = settings._schema("darwin")["smart.ocr"]
    assert mac.choices == ("apple", "rapidocr") and mac.default == "apple"
    win = settings._schema("win32")["smart.ocr"]
    assert win.choices == ("windows", "rapidocr") and win.default == "windows"


def test_a_retina_grab_keeps_the_full_picture_too(monkeypatch):
    from grillo import ocr

    monkeypatch.setattr(ocr.ImageGrab, "grab", lambda bbox, all_screens: Image.new("RGB", (200, 80)))
    img, hires = ocr.grab_hires((10, 20, 110, 60))
    assert img.size == (100, 40) and hires.size == (200, 80)
    assert ocr.grab((10, 20, 110, 60)).size == (100, 40)
    monkeypatch.setattr(ocr.ImageGrab, "grab", lambda bbox, all_screens: Image.new("RGB", (100, 40)))
    assert ocr.grab_hires((10, 20, 110, 60))[1] is None   # not a Retina screen: one picture is enough


def test_read_gives_the_full_picture_to_the_ocr(monkeypatch):
    from grillo import ocr

    small, full = Image.new("RGB", (100, 40)), Image.new("RGB", (200, 80))
    monkeypatch.setattr(ocr, "grab_hires", lambda rect: (small, full))
    seen = []
    monkeypatch.setattr(ocr, "read_image", lambda img, origin, engine=None, gap=None, hires=None:
                        seen.append((img, origin, hires)) or [])
    ocr.read((10, 20, 110, 60))
    assert seen == [(small, (10, 20), full)]


def test_the_apple_ocr_reads_the_full_picture_and_answers_in_points():
    pytest.importorskip("Vision")
    from grillo import ocr

    full = Image.new("RGB", (1200, 300), "white")
    ImageDraw.Draw(full).text((100, 120), "Ordine A7741-Z", fill="black",
                              font=ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 28))
    small = Image.new("RGB", (600, 150), "white")   # blank: a text found can only come from the full picture
    result = ocr.read_image(small, (1000, 500), engine="apple", hires=full)
    assert [t for t, _ in result] == ["Ordine A7741-Z"]
    left, top, right, bottom = result[0][1]
    # In points on the screen: the text starts 50 points in and sits about 60-80 points down.
    assert 1045 <= left <= 1055 and 555 <= top < bottom <= 590 and right < 1300
