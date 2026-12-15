# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Install mode: per user (default) or for all users (marker file in the install folder)."""

import pytest

from grillo import install_mode


def test_per_user_when_no_marker(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "program"))
    assert install_mode.all_users(tmp_path) is False
    assert install_mode.data_dir(tmp_path) == tmp_path
    assert install_mode.state_dir(tmp_path) == tmp_path / "aggiornamenti"


def test_all_users_with_marker(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "program"))
    monkeypatch.setattr(install_mode, "known_folder", lambda guid, token=None: None)   # as off Windows
    assert install_mode.all_users(root) is True
    assert install_mode.data_dir(root) == tmp_path / "local" / "Grillo"
    assert (tmp_path / "local" / "Grillo").is_dir()
    assert install_mode.state_dir(root) == tmp_path / "program" / "Grillo" / "stato"
    assert install_mode.inbox_dir() == tmp_path / "local" / "Grillo" / "arrivo"  # in the user's own profile


def test_secure_data_dir_is_the_protected_folder(tmp_path, monkeypatch):
    """The copy on the secure desktop (SYSTEM): its data in %PROGRAMDATA%\\Grillo\\stato\\protetto, never in a profile,
    and the folder is not made here (the system task makes it, protected)."""
    from grillo import secure_mode

    root = tmp_path / "root"
    root.mkdir()
    (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "program"))
    monkeypatch.setattr(secure_mode, "ACTIVE", True)
    assert install_mode.data_dir(root) == tmp_path / "program" / "Grillo" / "stato" / "protetto"
    assert not (tmp_path / "program").exists()
    assert not (tmp_path / "local").exists()


def test_the_inbox_is_in_the_known_folder_not_the_variable(tmp_path, monkeypatch):
    """The system task looks for the requests in the folder Windows gives for the user's token: if %LOCALAPPDATA% says
    something else, the inbox follows Windows, not the variable."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "variable"))
    asked = []

    def known(guid, token=None):
        asked.append(guid)
        return tmp_path / "known"

    monkeypatch.setattr(install_mode, "known_folder", known)
    assert install_mode.inbox_dir() == tmp_path / "known" / "Grillo" / "arrivo"
    assert asked == [install_mode.FOLDERID_LOCAL_APP_DATA]
    monkeypatch.setattr(install_mode, "known_folder", lambda guid, token=None: None)   # off Windows
    assert install_mode.inbox_dir() == tmp_path / "variable" / "Grillo" / "arrivo"


def _reload_user_paths(root, monkeypatch, local, with_marker):
    import importlib

    from grillo import config, memory, settings
    from grillo import __main__ as entry

    if with_marker:
        (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(install_mode, "ROOT", root)
    monkeypatch.setattr(settings, "ROOT", root)  # config reads it again when reloaded
    importlib.reload(memory)
    importlib.reload(config)
    return memory.DIR, entry.logs_dir(), config.CONFIG.whisper_dir


def test_user_paths_follow_data_dir(tmp_path, monkeypatch):
    pytest.importorskip("psutil")  # grillo.__main__ / memory need it; the GitHub tests do not install it
    import importlib

    from grillo import config, memory

    root = tmp_path / "root"
    root.mkdir()
    local = tmp_path / "local"
    try:
        memory_dir, logs, whisper = _reload_user_paths(root, monkeypatch, local, with_marker=True)
        base = local / "Grillo"
        assert memory_dir == base / "memoria"
        assert logs == base / "logs"
        assert whisper == base / "modelli" / "whisper"
        # without the marker: where they have always been
        (root / install_mode.MARKER).unlink()
        memory_dir, logs, whisper = _reload_user_paths(root, monkeypatch, local, with_marker=False)
        assert memory_dir == root / "memoria"
        assert logs == root / "logs"
        assert whisper == root / "modelli" / "whisper"
    finally:
        monkeypatch.undo()
        importlib.reload(memory)
        importlib.reload(config)
