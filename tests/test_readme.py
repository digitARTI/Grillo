# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della testata del README e del workflow della glance card.

Logica pura sul testo: girano ovunque. Chi legge il README con un lettore di schermo sente solo il testo
alternativo delle immagini, quindi ogni immagine deve averne uno che dica che cosa mostra.
"""

import re
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
README = (RADICE / "README.md").read_text(encoding="utf-8")
WORKFLOW = RADICE / ".github" / "workflows" / "glancecard.yml"
URL_CARD = "https://raw.githubusercontent.com/digitARTI/Grillo/glancecard/glancecard/Grillo.svg"
ALT_VUOTI = {"badge", "image", "immagine", "logo", "icona", "icon"}


def _alt():
    html = re.findall(r"<img\b[^>]*>", README)
    alt_html = [re.search(r'\balt="([^"]*)"', tag) for tag in html]
    assert all(alt_html), "un <img> del README non ha l'attributo alt"
    markdown = re.findall(r"!\[([^\]]*)\]\(", README)
    return [m.group(1) for m in alt_html] + markdown


def _slug(titolo):
    titolo = titolo.strip().lower()
    titolo = re.sub(r"[^\w\- ]", "", titolo)
    return titolo.replace(" ", "-")


def test_immagini_hanno_alt():
    alt = _alt()
    assert alt, "il README non ha immagini"
    for testo in alt:
        assert testo.strip(), "un'immagine del README ha il testo alternativo vuoto"
        assert testo.strip().lower() not in ALT_VUOTI, f"testo alternativo che non dice niente: {testo!r}"


def test_card_dal_ramo_glancecard():
    assert URL_CARD in README


def test_ancore_interne_esistono():
    titoli = {_slug(t) for t in re.findall(r"^#{1,6} +(.+)$", README, re.MULTILINE)}
    titoli |= {_slug(t) for t in re.findall(r"<h\d>([^<]+)</h\d>", README)}
    for ancora in re.findall(r"\]\(#([^)]+)\)", README):
        assert ancora in titoli, f"il collegamento #{ancora} non porta a nessun titolo"


def test_workflow_glancecard():
    testo = WORKFLOW.read_text(encoding="utf-8")
    assert "ref: glancecard" in testo
    assert "theme: workbench" in testo
    assert "time-zone: Europe/Rome" in testo
    usi = re.findall(r"uses:\s*(\S+)", testo)
    assert usi
    for uso in usi:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uso), f"azione non fissata per commit: {uso}"
