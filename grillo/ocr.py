# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Reading text from pixels with OCR (locally, in Grillo's language): the Windows one or RapidOCR.

It is for windows that UI Automation cannot see into: apps in a remote session
(RemoteApp, Remote Desktop, Citrix), which on the PC are only an image. The recognized
texts become elements with their position on the screen, which Grillo can read
and click with the mouse like real controls.
"""

import asyncio
import logging
import sys
import time

from PIL import Image, ImageGrab

# onnxruntime (RapidOCR, Piper) must be loaded before Windows OCR (WinRT) starts:
# in the opposite order Python exits abruptly with a memory error.
try:
    import onnxruntime  # noqa: F401
except ImportError:
    pass

log = logging.getLogger("grillo.ocr")

# Enlarging the image helps OCR with the small characters of interfaces.
SCALE = 2
# Two words on the same line separated by more than this many line heights are
# different elements (menu items, table cells, side-by-side buttons).
GAP = 1.2

_engine = None


def grab(rect: tuple[int, int, int, int]) -> Image.Image:
    """Image of an area of the screen (screen coordinates). On macOS the coordinates are points and the screen
    gives two pixels per point on a Retina display: the image is brought back to one pixel per point, so the
    places that OCR finds are where the mouse clicks."""
    return grab_hires(rect)[0]


def grab_hires(rect: tuple[int, int, int, int]) -> tuple[Image.Image, Image.Image | None]:
    """Like grab, and on a Retina Mac also the picture at full resolution (None when it is the same): the Apple
    OCR reads small text better there (measured: text of 7 and 8 points, 3 errors fewer in 144 words)."""
    img = ImageGrab.grab(bbox=rect, all_screens=True)
    if sys.platform == "darwin":
        size = (rect[2] - rect[0], rect[3] - rect[1])
        if img.size != size and size[0] > 0 and size[1] > 0:
            return img.resize(size, Image.LANCZOS), img
    return img, None


def language() -> str:
    """The Windows OCR language asked for first: Grillo's ("it-IT", "en-US")."""
    from .languages import profile

    return profile().ocr_language


def _get_engine():
    global _engine
    if _engine is None:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        # Grillo's language first (grillo/languages); if Windows does not have that pack, the user's own.
        _engine = OcrEngine.try_create_from_language(Language(language())) or \
            OcrEngine.try_create_from_user_profile_languages()
        if _engine is None:
            raise RuntimeError("Windows OCR is not available: the language pack is missing")
    return _engine


async def _recognize(img: Image.Image):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    # In color: in grayscale it is 40% faster and on average reads the same, but in a test table
    # it always lost ticket numbers at the start of a row.
    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                    img.width, img.height)
    return await _get_engine().recognize_async(bitmap)


def read(rect: tuple[int, int, int, int], engine: str | None = None) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Texts in the screen area, in reading order: (text, rectangle on the screen)."""
    img, hires = grab_hires(rect)
    return read_image(img, (rect[0], rect[1]), engine, hires=hires)


def read_image(img: Image.Image, origin: tuple[int, int] = (0, 0), engine: str | None = None,
               gap: float | None = None, hires: Image.Image | None = None) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Like read, on an image already captured (also from the test bench). Engines (OCR_ENGINE):
    windows   Windows OCR: fast (0.2-0.4 s), skips isolated digits and symbols
    apple     Apple Vision, on the Mac: fast, with the languages of the Mac
    rapidocr  PaddleOCR PP-OCRv5 Latin via onnxruntime: also reads digits and acronyms, 1-3 s on the CPU
    gap: the distance that separates two texts on the same line, in line heights (GAP if missing).
    hires: the same picture at full resolution (grab_hires, a Retina Mac): the Apple OCR reads that one, and the
    places stay in the points of img."""
    from .config import CONFIG

    t0 = time.monotonic()
    engine = engine or CONFIG.ocr_engine
    if sys.platform == "darwin" and engine in ("apple", "windows"):
        engine = "apple" if _apple_module() is not None else "rapidocr"
    elif sys.platform != "win32":
        engine = "rapidocr"  # Windows OCR is only on Windows, Apple Vision only on the Mac
    elif engine == "apple":
        engine = "windows"  # a forced "apple" (env, hand-edited file) on Windows: Windows OCR, not an error
    if engine == "apple":
        segments = _reading_order(_apple(img, origin, hires))
    else:
        segments = _reading_order(_rapid(img, origin) if engine == "rapidocr" else _windows(img, origin, gap or GAP))
    log.info("OCR %s: %d texts in %.2fs", engine, len(segments), time.monotonic() - t0)
    return segments


def _reading_order(segments: list[tuple[str, tuple[int, int, int, int]]]) -> list:
    """Top to bottom and, within the same line, left to right. A text is in the current
    line if its vertical center is within half a height of the line's: so two cells
    of the same row do not swap because of a one-pixel difference."""
    rows: list[list] = []
    for s in sorted(segments, key=lambda s: (s[1][1] + s[1][3]) / 2):
        cy, h = (s[1][1] + s[1][3]) / 2, s[1][3] - s[1][1]
        if rows:
            row = rows[-1]
            row_cy = sum((r[1][1] + r[1][3]) / 2 for r in row) / len(row)
            if abs(cy - row_cy) <= max(h, row[0][1][3] - row[0][1][1]) / 2:
                row.append(s)
                continue
        rows.append([s])
    return [s for row in rows for s in sorted(row, key=lambda s: s[1][0])]


_apple_failed = False


def _apple_import():
    from .mac import vision_ocr

    return vision_ocr


def _apple_module():
    """The Apple OCR module, or None (with one line in the log, the first time) if Vision is not there."""
    global _apple_failed
    try:
        return _apple_import()
    except ImportError:
        if not _apple_failed:
            _apple_failed = True
            log.info("Apple OCR not available: using RapidOCR")
        return None


def _apple(img: Image.Image, origin: tuple[int, int], hires: Image.Image | None = None) -> list:
    """Apple Vision: Grillo's language first, then English. With hires it reads the full picture, and its boxes
    (relative to the picture) are measured on img, in points."""
    module = _apple_import()
    languages = list(dict.fromkeys([language(), "en-US"]))
    if hires is not None:
        return module.read(hires, origin, languages, size=img.size)
    return module.read(img, origin, languages)


_rapid_engine = None
MIN_SCORE = 0.6  # below this confidence RapidOCR often reads icons as random letters


def _rapid(img: Image.Image, origin: tuple[int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
    global _rapid_engine
    if _rapid_engine is None:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        _rapid_engine = RapidOCR(params={
            "Det.ocr_version": OCRVersion.PPOCRV5, "Det.model_type": ModelType.MOBILE,
            "Rec.lang_type": LangRec.LATIN, "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE})
    import numpy as np

    res = _rapid_engine(np.asarray(img.convert("RGB"))[:, :, ::-1])  # it wants BGR like OpenCV
    out = []
    for quad, text, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
        if score < MIN_SCORE or not text.strip():
            continue
        xs, ys = [p[0] for p in quad], [p[1] for p in quad]
        out.append((text.strip(), (origin[0] + int(min(xs)), origin[1] + int(min(ys)),
                                   origin[0] + int(max(xs)), origin[1] + int(max(ys)))))
    return out


def _windows(img: Image.Image, origin: tuple[int, int], gap: float = GAP) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Nearby words on the same line stay together, distant ones are separated."""
    scale = SCALE if max(img.size) * SCALE <= 10_000 else 1
    if scale != 1:
        img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
    result = asyncio.run(_recognize(img))
    x0, y0 = origin
    out = []
    for line in result.lines:
        words = sorted(line.words, key=lambda w: w.bounding_rect.x)
        segment, box = [], None
        for w in words:
            r = w.bounding_rect
            wr = (r.x, r.y, r.x + r.width, r.y + r.height)
            if box and wr[0] - box[2] > gap * max(wr[3] - wr[1], box[3] - box[1]):
                out.append((" ".join(segment), box))
                segment, box = [], None
            segment.append(w.text)
            box = wr if not box else (min(box[0], wr[0]), min(box[1], wr[1]), max(box[2], wr[2]), max(box[3], wr[3]))
        if segment:
            out.append((" ".join(segment), box))
    return [(text, (x0 + int(b[0] / scale), y0 + int(b[1] / scale), x0 + int(b[2] / scale), y0 + int(b[3] / scale)))
            for text, b in out]
