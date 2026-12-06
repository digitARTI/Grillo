# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's screen review (grillo/review.py): OCR, rectangles, detector and re-read
crops, all together. Every element is a proposal, texts included."""

from grillo import review


def propose(img):
    return [e.rect for e in review.read((0, 0, img.width, img.height), img)]
