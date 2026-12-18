# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The OCR engine chosen on each system, without the real engines."""

import types

from PIL import Image

from grillo import config, ocr  # noqa: F401  (the settings load before the platform is faked)


def test_apple_engine_on_windows_is_windows_ocr(monkeypatch):
    """OCR_ENGINE=apple (env or a hand-edited file) must not raise on Windows: it reads with Windows OCR."""
    monkeypatch.setattr(ocr, "sys", types.SimpleNamespace(platform="win32"))  # only as ocr sees it
    used = []
    monkeypatch.setattr(ocr, "_windows", lambda img, origin, gap: used.append("windows") or [])
    monkeypatch.setattr(ocr, "_apple", lambda *a, **k: used.append("apple") or [])
    monkeypatch.setattr(ocr, "_rapid", lambda *a, **k: used.append("rapidocr") or [])
    assert ocr.read_image(Image.new("RGB", (4, 4)), engine="apple") == []
    assert used == ["windows"]
