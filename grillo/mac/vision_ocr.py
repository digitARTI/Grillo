# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Apple OCR (Vision) for the Mac: text from pixels, locally, with the languages of the Mac.

The image goes to Vision from memory, as PNG bytes: no file is written. Vision gives each text with a box
normalized to the image, with the origin at the bottom left: to_rect brings it to points on the screen.
"""

import io
import logging

import Foundation  # at the top on purpose: without pyobjc-Vision the import fails and ocr.py falls back
import Vision
from PIL import Image

log = logging.getLogger("grillo.mac.vision_ocr")


def to_rect(box: tuple[float, float, float, float], size: tuple[int, int],
            origin: tuple[int, int]) -> tuple[int, int, int, int]:
    """A Vision box (x, y, width, height in 0..1, origin at the bottom left) as (left, top, right, bottom) in
    points on the screen, given the size of the image and the screen position of its top left corner."""
    x, y, w, h = box
    width, height = size
    left = origin[0] + round(x * width)
    right = origin[0] + round((x + w) * width)
    top = origin[1] + round((1 - y - h) * height)
    bottom = origin[1] + round((1 - y) * height)
    return (left, top, right, bottom)


def read(img: Image.Image, origin: tuple[int, int], languages: list[str],
         size: tuple[int, int] | None = None) -> list[tuple[str, tuple[int, int, int, int]]]:
    """The texts of an image: (text, rectangle in points on the screen). size: the image's size in points, when
    it has more pixels than points (a Retina picture); its own size if missing. Slow (it asks Vision): not for
    the reader's thread."""
    if img.width < 1 or img.height < 1:
        return []
    buffer = io.BytesIO()
    img.convert("RGB").save(buffer, format="PNG")
    data = buffer.getvalue()
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setRecognitionLanguages_(list(languages))
    request.setUsesLanguageCorrection_(True)
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
        Foundation.NSData.dataWithBytes_length_(data, len(data)), None)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Vision could not read the image: {error}")
    out = []
    for observation in request.results() or []:
        candidates = observation.topCandidates_(1)
        if not candidates:
            continue
        text = str(candidates[0].string()).strip()
        if not text:
            continue
        box = observation.boundingBox()
        out.append((text, to_rect((box.origin.x, box.origin.y, box.size.width, box.size.height), size or img.size,
                                    origin)))
    return out


def warm() -> None:
    """One reading of a white image, so that the first real one does not pay for loading the models."""
    read(Image.new("RGB", (64, 64), "white"), (0, 0), ["en-US"])
