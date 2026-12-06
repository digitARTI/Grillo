# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della testata del README e del workflow della glance card.

Logica pura sul testo: girano ovunque. Chi legge il README con un lettore di schermo sente solo il testo
alternativo delle immagini, quindi ogni immagine deve averne uno che dica che cosa mostra.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
WORKFLOW = ROOT / ".github" / "workflows" / "glancecard.yml"
URL_CARD = "https://raw.githubusercontent.com/digitARTI/Grillo/glancecard/glancecard/Grillo.svg"
EMPTY_ALTS = {"badge", "image", "immagine", "logo", "icona", "icon"}


def _alt():
    html = re.findall(r"<img\b[^>]*>", README)
    alt_html = [re.search(r'\balt="([^"]*)"', tag) for tag in html]
    assert all(alt_html), "un <img> del README non ha l'attributo alt"
    markdown = re.findall(r"!\[([^\]]*)\]\(", README)
    return [m.group(1) for m in alt_html] + markdown


def _slug(title):
    title = title.strip().lower()
    title = re.sub(r"[^\w\- ]", "", title)
    return title.replace(" ", "-")


def test_images_have_alt():
    alt = _alt()
    assert alt, "il README non ha immagini"
    for text in alt:
        assert text.strip(), "un'immagine del README ha il testo alternativo vuoto"
        assert text.strip().lower() not in EMPTY_ALTS, f"testo alternativo che non dice niente: {text!r}"


def test_card_from_the_glancecard_branch():
    assert URL_CARD in README


def test_internal_anchors_exist():
    titles = {_slug(t) for t in re.findall(r"^#{1,6} +(.+)$", README, re.MULTILINE)}
    titles |= {_slug(t) for t in re.findall(r"<h\d>([^<]+)</h\d>", README)}
    for still in re.findall(r"\]\(#([^)]+)\)", README):
        assert still in titles, f"il collegamento #{still} non porta a nessun titolo"


def test_glancecard_workflow():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "ref: glancecard" in text
    assert "theme: workbench" in text
    assert "time-zone: Europe/Rome" in text
    uses = re.findall(r"uses:\s*(\S+)", text)
    assert uses
    for use in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), f"azione non fissata per commit: {use}"
