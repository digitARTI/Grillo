# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the README header and of the glance card workflow.

Pure logic on the text: they run everywhere. Whoever reads the README with a screen reader hears only the
alt text of the images, so every image must have one that says what it shows.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# The English README and its Italian translation: both get the same checks, so neither can lose an alt
# text or a working internal link without a test noticing.
READMES = ("README.md", "README.it.md")
WORKFLOW = ROOT / ".github" / "workflows" / "glancecard.yml"
URL_CARD = "https://raw.githubusercontent.com/digitARTI/Grillo/glancecard/glancecard/Grillo.svg"
EMPTY_ALTS = {"badge", "image", "immagine", "logo", "icona", "icon"}


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def _alt(README):
    html = re.findall(r"<img\b[^>]*>", README)
    alt_html = [re.search(r'\balt="([^"]*)"', tag) for tag in html]
    assert all(alt_html), "un <img> del README non ha l'attributo alt"
    markdown = re.findall(r"!\[([^\]]*)\]\(", README)
    return [m.group(1) for m in alt_html] + markdown


def _slug(title):
    title = title.strip().lower()
    title = re.sub(r"[^\w\- ]", "", title)
    return title.replace(" ", "-")


@pytest.mark.parametrize("name", READMES)
def test_images_have_alt(name):
    alt = _alt(_read(name))
    assert alt, "il README non ha immagini"
    for text in alt:
        assert text.strip(), "un'immagine del README ha il testo alternativo vuoto"
        assert text.strip().lower() not in EMPTY_ALTS, f"testo alternativo che non dice niente: {text!r}"


@pytest.mark.parametrize("name", READMES)
def test_card_from_the_glancecard_branch(name):
    assert URL_CARD in _read(name)


@pytest.mark.parametrize("name", READMES)
def test_internal_anchors_exist(name):
    README = _read(name)
    titles = {_slug(t) for t in re.findall(r"^#{1,6} +(.+)$", README, re.MULTILINE)}
    titles |= {_slug(t) for t in re.findall(r"<h\d>([^<]+)</h\d>", README)}
    for still in re.findall(r"\]\(#([^)]+)\)", README):
        assert still in titles, f"il collegamento #{still} non porta a nessun titolo"


@pytest.mark.parametrize(("name", "other"), [("README.md", "README.it.md"), ("README.it.md", "README.md")])
def test_language_switch_links_the_other_readme(name, other):
    first_line = _read(name).splitlines()[0]
    assert f"]({other})" in first_line, f"{name} non porta a {other} dalla prima riga"


def test_glancecard_workflow():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "ref: glancecard" in text
    assert "theme: workbench" in text
    assert "time-zone: Europe/Rome" in text
    uses = re.findall(r"uses:\s*(\S+)", text)
    assert uses
    for use in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), f"azione non fissata per commit: {use}"
