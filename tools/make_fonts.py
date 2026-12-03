# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Genera i font morbidi (formato VLW) per il display: firmware/src/fonts.h

    .venv\\Scripts\\python tools\\make_fonts.py

Font: Poppins (SIL Open Font License, vedi tools/fonts/OFL.txt).
"""

import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "firmware" / "src" / "fonts.h"

CHARS = sorted(set(
    [chr(c) for c in range(0x20, 0x7F)]
    + list("àèéìíòóùúÀÈÉÌÒÙçÇ’‘“”…«»°€·•–—")
))

# nome C -> (file, dimensione in pixel)
FONTS = {
    "font_small": ("Poppins-Medium.ttf", 11),
    "font_body": ("Poppins-Medium.ttf", 14),
    "font_title": ("Poppins-SemiBold.ttf", 17),
    "font_big": ("Poppins-SemiBold.ttf", 24),
}


def vlw(path: Path, size: int) -> bytes:
    font = ImageFont.truetype(str(path), size)
    ascent, descent = font.getmetrics()
    metrics, bitmaps = [], []
    for ch in CHARS:
        x0, y0, x1, y1 = font.getbbox(ch, anchor="ls")  # rispetto alla linea di base
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        if ch == " " or w == 0 or h == 0:
            w = h = 0
            bitmap = b""
        else:
            img = Image.new("L", (w, h), 0)
            ImageDraw.Draw(img).text((-x0, -y0), ch, font=font, fill=255, anchor="ls")
            bitmap = img.tobytes()
        advance = round(font.getlength(ch))
        # unicode, altezza, larghezza, avanzamento, sopra la base, scostamento x, riservato
        metrics.append(struct.pack(">7i", ord(ch), h, w, advance, -y0 if h else 0, x0 if w else 0, 0))
        bitmaps.append(bitmap)
    header = struct.pack(">6i", len(CHARS), 11, size, 0, ascent, descent)
    return header + b"".join(metrics) + b"".join(bitmaps)


def main() -> None:
    parts = ["// Generato da tools/make_fonts.py: non modificare a mano.",
             "// Poppins, SIL Open Font License 1.1 (tools/fonts/OFL.txt).", "#pragma once", "#include <stdint.h>", ""]
    for name, (file, size) in FONTS.items():
        data = vlw(ROOT / "fonts" / file, size)
        rows = [", ".join(f"0x{b:02x}" for b in data[i:i + 24]) for i in range(0, len(data), 24)]
        parts.append(f"// {file} {size}px, {len(data)} byte")
        parts.append(f"static const uint8_t {name}[] = {{\n  " + ",\n  ".join(rows) + "\n};\n")
        print(f"{name}: {file} {size}px -> {len(data)} byte")
    OUT.write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    main()
