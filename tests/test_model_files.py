# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the catalog of the assistant's models."""

from pathlib import Path

from grillo import install_mode, model_files as m
from grillo.model_files import GROUPS

SHA_FILE = Path(__file__).resolve().parent.parent / "modelli.sha256"


def test_the_catalog_matches_modelli_sha256():
    listed = {n: h for h, n in (r.split("  ", 1) for r in SHA_FILE.read_text().splitlines())}
    assert {f.key: f.sha256 for g in GROUPS.values() for f in g} == \
        {n: h for n, h in listed.items() if not n.startswith("piper/")}


def test_every_file_is_pinned_and_allowed():
    for g in GROUPS.values():
        for f in g:
            assert f.size > 0 and len(f.sha256) == 64 and "/main/" not in f.url
            assert f.url.startswith(("https://huggingface.co/", "https://github.com/thewh1teagle/"))


def test_whisper_uses_the_layout_of_the_previous_versions():
    for f in GROUPS["whisper"]:
        assert f.path == f"whisper/models--Systran--faster-whisper-small/snapshots/{m.WHISPER_REVISION}/{f.key.rsplit('/', 1)[1]}"
        assert f"/{m.WHISPER_REVISION}/" in f.url


def test_sizes():
    assert m.size("kokoro") == 325532387 + 28214398
    assert m.size("whisper") == 2370 + 483546902 + 2203239 + 459861


def _fill(folder, group, short=None):
    for f in GROUPS[group]:
        p = folder / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as out:
            out.truncate(f.size - (1 if f is short else 0))  # sparse: no real bytes


def test_the_install_folder_wins_and_a_short_file_does_not_count(tmp_path, monkeypatch):
    root, data = tmp_path / "root", tmp_path / "data"
    monkeypatch.setattr(install_mode, "ROOT", root)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: data)
    assert m.folders() == [root / "modelli", data / "modelli"]
    assert m.find("kokoro") is None
    _fill(root / "modelli", "kokoro")
    _fill(data / "modelli", "kokoro")
    assert m.find("kokoro") == root / "modelli"
    _fill(root / "modelli", "kokoro", short=GROUPS["kokoro"][0])
    assert m.find("kokoro") == data / "modelli"
    _fill(data / "modelli", "kokoro", short=GROUPS["kokoro"][1])
    assert m.find("kokoro") is None


def test_folders_has_no_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(install_mode, "ROOT", tmp_path)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: tmp_path)
    assert m.folders() == [tmp_path / "modelli"]
