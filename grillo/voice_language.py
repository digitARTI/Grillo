# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The voice according to the language of a text (the lang attribute of a web page), with reader.voice_by_language.

Only what does not touch a voice: the language codes, the Piper voice of a language among the files on the PC, and the
split of a sentence into Grillo's words and the page's. speech.py synthesizes.
"""

import locale
from pathlib import Path

from .model_urls import PIPER_CATALOG


def code(language: object) -> str:
    """The primary language ("en", "fr") of a tag ("en-GB", "en_US") or of a Windows language number (the whole one,
    or only the primary language, as browsers give it: 9 for English). "" if there is none."""
    if isinstance(language, int):
        # windows_locale has whole numbers only: 0x400 is the default variant of a language
        language = locale.windows_locale.get(language) or locale.windows_locale.get(language | 0x400, "")
    if not isinstance(language, str):
        return ""
    primary = language.strip().replace("_", "-").split("-")[0].lower()
    return primary if primary.isalpha() and 2 <= len(primary) <= 3 else ""


def piper_voice(language: str, folder: Path) -> str:
    """The Piper voice of that language among the files in the folder, those of the catalog first; "" if none."""
    try:
        present = sorted(p.name[:-5] for p in folder.glob(f"{language}_*.onnx")
                         if (folder / (p.name + ".json")).is_file())
    except OSError:
        return ""
    catalog = [v["nome"] for v in PIPER_CATALOG.get(language, ()) if v["nome"] in present]
    return (catalog or present or [""])[0]


def split(text: str, name: str, language: str) -> list[tuple[str, str]]:
    """The sentence as (piece, language): name, the page's text, in its language; what Grillo says around it (the
    role, the state) with "". The whole sentence in Grillo's voice if name is not in it."""
    start = text.find(name) if name else -1
    if start < 0:
        return [(text, "")]
    pieces = [(text[:start], ""), (name, language), (text[start + len(name):], "")]
    return [(p.strip(), lang) for p, lang in pieces if any(c.isalnum() for c in p)]
