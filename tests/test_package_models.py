# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The package without models (tools/create_package.py): voices and the assistant's models are downloaded only when the
person asks for them, so the package, the installer made from it and a reinstall from the zip carry none and remove none.
The package is built here with its slow parts faked (Python, the libraries, comtypes and pywin32's cache)."""

import io
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ENGINE_VARIABLES = {"TTS_BACKEND", "READER_ENGINE", "LETTORE_MOTORE"}


@pytest.fixture
def create_package(monkeypatch):
    for name in ("dotenv", "PIL", "packaging"):
        pytest.importorskip(name)
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    sys.modules.pop("create_package", None)
    import create_package as C

    yield C
    sys.modules.pop("create_package", None)


def _build(C, monkeypatch, out: Path, *args: str) -> Path:
    """Runs create_package's main into out, with the slow parts faked and the .env left to its own test."""
    monkeypatch.setattr(C, "check_lock", lambda: [])
    monkeypatch.setattr(C, "copy_python", lambda dst: dst.mkdir(parents=True))
    monkeypatch.setattr(C, "copy_libraries", lambda site: 0)
    monkeypatch.setattr(C, "generate_comtypes", lambda python, site: None)
    monkeypatch.setattr(C, "make_pywin32_gen", lambda site: None)
    monkeypatch.setattr(C, "check_package", lambda package: None)
    monkeypatch.setattr(C, "write_env", lambda dst: (dst / ".env").write_text("SERIAL_PORT=auto\n", encoding="utf-8"))
    monkeypatch.setattr(sys, "argv", ["create_package.py", "--output", str(out), "--commit", "abc", *args])
    C.main()
    return out


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_the_package_has_no_models(create_package, monkeypatch, tmp_path):
    out = _build(create_package, monkeypatch, tmp_path / "Grillo")
    assert not (out / "modelli").exists()
    # The hashes stay: the updates and the system task check a download against them.
    assert (out / "modelli.sha256").read_bytes() == (ROOT / "modelli.sha256").read_bytes()
    assert not hasattr(create_package, "copy_models")


def test_the_package_check_refuses_models(monkeypatch, tmp_path):
    """The check shared by create_package and publish_release: a models folder would make the installer heavy again."""
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import package_check

    monkeypatch.setattr(package_check, "comtypes_problem", lambda package: None)
    monkeypatch.setattr(package_check, "pywin32_problem", lambda package: None)
    (tmp_path / "python").mkdir()
    for name in (package_check.LAUNCHER, package_check.SECURE_LAUNCHER):
        (tmp_path / "python" / name).write_bytes(b"x")
    (tmp_path / "modelli.sha256").write_text("", encoding="utf-8")
    assert package_check.package_problem(tmp_path) is None
    (tmp_path / "modelli" / "piper").mkdir(parents=True)
    assert "modelli" in package_check.package_problem(tmp_path)


def test_the_package_env_chooses_no_voice_engine(create_package, monkeypatch, tmp_path):
    """The engines' default is the user's (Windows voices, the assistant off): a name from this PC's .env would be
    imported at the first start and ask for a voice nobody downloaded."""
    from dotenv import dotenv_values

    C = create_package
    assert ENGINE_VARIABLES <= C.engine_variables()   # derived from grillo/settings.py, old names included
    dev = tmp_path / "dev"
    dev.mkdir()
    (dev / ".env").write_text("TTS_BACKEND=kokoro\nREADER_ENGINE=piper\nLETTORE_MOTORE=sapi5\n# TTS_BACKEND=piper\n"
                              "WHISPER_MODEL=small\n", encoding="utf-8")
    monkeypatch.setattr(C, "ROOT", dev)
    monkeypatch.setattr(C, "log", lambda *a, **k: None)
    out = tmp_path / "package"
    out.mkdir()
    C.write_env(out)
    values = dotenv_values(out / ".env")
    assert not ENGINE_VARIABLES & set(values) and values["WHISPER_MODEL"] == "small"
    # And from .env.example, which names Kokoro for developers (a clone has no .env).
    (dev / ".env").unlink()
    (dev / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
    C.write_env(out)
    assert "TTS_BACKEND" in dotenv_values(ROOT / ".env.example")
    assert not ENGINE_VARIABLES & set(dotenv_values(stream=io.StringIO((out / ".env").read_text(encoding="utf-8"))))


def test_reader_only_is_still_accepted(create_package, monkeypatch, tmp_path, capsys):
    """Older scripts pass --reader-only: it changes nothing, the package is the same."""
    plain = _build(create_package, monkeypatch, tmp_path / "plain" / "Grillo")
    reader = _build(create_package, monkeypatch, tmp_path / "reader" / "Grillo", "--reader-only")
    assert _files(reader) == _files(plain)
    assert not (reader / "policies.json").exists()
    assert "--reader-only changes nothing" in capsys.readouterr().out


def test_reinstalling_from_the_zip_keeps_the_models(monkeypatch, tmp_path):
    """A reinstall or update from the zip puts grillo\\ and python\\ back as the package has them, but modelli\\ is the
    person's: the voices and models they downloaded stay, whatever is in it."""
    pytest.importorskip("PySide6")
    from grillo import installa

    assert "modelli" not in installa.SYNCED
    package, home = tmp_path / "package", tmp_path / "Grillo"
    for root in (package, home):
        (root / "grillo").mkdir(parents=True)
        (root / "grillo" / "installa.py").write_text("new" if root == package else "the old one", encoding="utf-8")
    (home / "grillo" / "gone.py").write_text("an old file", encoding="utf-8")
    kept = [home / "modelli" / "piper" / "it_IT-paola-medium.onnx", home / "modelli" / "kokoro" / "voices-v1.0.bin",
            home / "modelli" / "something" / "by hand.txt"]
    for f in kept:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"downloaded")
    monkeypatch.setattr(installa, "stop_running", lambda dst: None)
    monkeypatch.setattr(installa, "subprocess", types.SimpleNamespace(run=lambda *a, **k: None, CREATE_NO_WINDOW=0))
    monkeypatch.setattr(installa, "shortcut_dirs", lambda links: (tmp_path / "startup", tmp_path / "menu"))
    monkeypatch.setattr(installa, "desktop_dir", lambda links: tmp_path / "desktop")
    monkeypatch.setattr(installa, "_link", lambda *a, **k: None)
    installa.install(package, home, tmp_path / "links", lambda *a: None, start=False)
    assert (home / "grillo" / "installa.py").read_text(encoding="utf-8") == "new"
    assert not (home / "grillo" / "gone.py").exists()   # grillo\\ is still synced
    assert all(f.read_bytes() == b"downloaded" for f in kept)
