# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La revisione dello schermo del lettore (grillo/review.py): OCR, rettangoli, rilevatore e
ritagli riletti, tutto insieme. Ogni elemento è una proposta, scritte comprese."""

from grillo import review


def propose(img):
    return [e.rect for e in review.read((0, 0, img.width, img.height), img)]
