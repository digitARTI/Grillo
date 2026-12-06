# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettura del testo dai pixel con l'OCR (in locale, nella lingua di Grillo): quello di Windows o RapidOCR.

Serve per le finestre che UI Automation non vede dentro: app in sessione remota
(RemoteApp, Desktop remoto, Citrix), che sul PC sono solo un'immagine. Le scritte
riconosciute diventano elementi con la loro posizione sullo schermo, che Grillo può
leggere e cliccare con il mouse come i controlli veri.
"""

import asyncio
import logging
import time

from PIL import Image, ImageGrab

# onnxruntime (RapidOCR, Piper) va caricato prima che parta l'OCR di Windows (WinRT):
# nell'ordine opposto Python si chiude di colpo con un errore di memoria.
try:
    import onnxruntime  # noqa: F401
except ImportError:
    pass

log = logging.getLogger("grillo.ocr")

# Ingrandire l'immagine aiuta l'OCR con i caratteri piccoli delle interfacce.
SCALE = 2
# Due parole sulla stessa riga separate da più di tante altezze di riga sono
# elementi diversi (voci di menu, celle di tabella, pulsanti affiancati).
GAP = 1.2

_engine = None


def grab(rect: tuple[int, int, int, int]) -> Image.Image:
    """Immagine di una zona dello schermo (coordinate dello schermo)."""
    return ImageGrab.grab(bbox=rect, all_screens=True)


def language() -> str:
    """La lingua dell'OCR di Windows chiesta per prima: quella di Grillo («it-IT», «en-US»)."""
    from .languages import profile

    return profile().ocr_language


def _get_engine():
    global _engine
    if _engine is None:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        # Prima la lingua di Grillo (grillo/languages); se Windows non ha quel pacchetto, quelle dell'utente.
        _engine = OcrEngine.try_create_from_language(Language(language())) or \
            OcrEngine.try_create_from_user_profile_languages()
        if _engine is None:
            raise RuntimeError("Windows OCR is not available: the language pack is missing")
    return _engine


async def _recognize(img: Image.Image):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    # A colori: in grigi è il 40% più veloce e in media legge uguale, ma in una tabella di prova
    # perdeva dei numeri di ticket a inizio riga, sempre.
    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                    img.width, img.height)
    return await _get_engine().recognize_async(bitmap)


def read(rect: tuple[int, int, int, int], engine: str | None = None) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Scritte nella zona dello schermo, nell'ordine di lettura: (testo, rettangolo sullo schermo)."""
    return read_image(grab(rect), (rect[0], rect[1]), engine)


def read_image(img: Image.Image, origin: tuple[int, int] = (0, 0), engine: str | None = None,
               gap: float | None = None) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Come read, su un'immagine già catturata (anche dal banco di prova). Motori (OCR_ENGINE):
    windows   OCR di Windows: veloce (0,2-0,4 s), salta cifre e simboli isolati
    rapidocr  PaddleOCR PP-OCRv5 latino via onnxruntime: legge anche cifre e sigle, 1-3 s sulla CPU
    gap: la distanza che separa due scritte sulla stessa riga, in altezze di riga (GAP se manca)."""
    from .config import CONFIG

    t0 = time.monotonic()
    engine = engine or CONFIG.ocr_engine
    segments = _reading_order(_rapid(img, origin) if engine == "rapidocr" else _windows(img, origin, gap or GAP))
    log.info("OCR %s: %d scritte in %.2fs", engine, len(segments), time.monotonic() - t0)
    return segments


def _reading_order(segments: list[tuple[str, tuple[int, int, int, int]]]) -> list:
    """Dall'alto in basso e, nella stessa riga, da sinistra a destra. Una scritta sta nella riga
    corrente se il suo centro verticale è entro metà altezza da quello della riga: così due celle
    della stessa riga non si invertono per un pixel di differenza."""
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


_rapid_engine = None
MIN_SCORE = 0.6  # sotto questa fiducia RapidOCR legge spesso icone come lettere a caso


def _rapid(img: Image.Image, origin: tuple[int, int]) -> list[tuple[str, tuple[int, int, int, int]]]:
    global _rapid_engine
    if _rapid_engine is None:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        _rapid_engine = RapidOCR(params={
            "Det.ocr_version": OCRVersion.PPOCRV5, "Det.model_type": ModelType.MOBILE,
            "Rec.lang_type": LangRec.LATIN, "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE})
    import numpy as np

    res = _rapid_engine(np.asarray(img.convert("RGB"))[:, :, ::-1])  # vuole BGR come OpenCV
    out = []
    for quad, text, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
        if score < MIN_SCORE or not text.strip():
            continue
        xs, ys = [p[0] for p in quad], [p[1] for p in quad]
        out.append((text.strip(), (origin[0] + int(min(xs)), origin[1] + int(min(ys)),
                                   origin[0] + int(max(xs)), origin[1] + int(max(ys)))))
    return out


def _windows(img: Image.Image, origin: tuple[int, int], gap: float = GAP) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Le parole vicine sulla stessa riga restano insieme, quelle lontane si separano."""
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
