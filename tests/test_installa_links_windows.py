# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Start menu shortcuts of the zip install (grillo/installa.py): the Settings and Uninstall ones have the
name of Grillo's language, and an install removes those of the other language (and the Italian ones of 0.1.x).
Needs Windows (WScript.Shell writes the .lnk files) and PySide6; skipped elsewhere."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

NAMES = {"en": ("Grillo Settings.lnk", "Uninstall Grillo.lnk"),
         "it": ("Impostazioni di Grillo.lnk", "Disinstalla Grillo.lnk")}


@pytest.fixture
def installa():
    pytest.importorskip("PySide6")
    pytest.importorskip("win32com.client")
    pytest.importorskip("psutil")  # grillo.installa_passi needs it; the CI job does not install it
    from grillo import installa

    return installa


def test_link_names_follow_the_language(installa, language):
    settings, uninstall = NAMES[language]
    assert installa.link_name(installa.SETTINGS_LINK) == settings
    assert installa.link_name(installa.UNINSTALL_LINK) == uninstall
    assert installa.link_name("Grillo.lnk") == "Grillo.lnk"


def test_install_replaces_the_other_language_shortcuts(installa, language, settings_tmp, tmp_path):
    links = tmp_path / "links"
    __, menu = installa.shortcut_dirs(links)
    menu.mkdir(parents=True)
    for names in NAMES.values():  # an earlier install in each language
        for name in names:
            (menu / name).write_bytes(b"old")
    package = tmp_path / "package"  # not a Grillo folder: nothing to stop, and nothing is copied (same folder)
    package.mkdir()
    installa.install(package, package, links, lambda *a: None, start=False)
    found = {p.name for p in menu.iterdir()}
    assert found == {"Grillo.lnk", *NAMES[language]}
    for name in NAMES[language]:
        assert (menu / name).read_bytes() != b"old"
    assert (installa.desktop_dir(links) / "Grillo.lnk").exists()
    settings = installa._shell().CreateShortcut(str(menu / NAMES[language][0]))
    assert settings.Arguments == "-E -s -m grillo --settings"
