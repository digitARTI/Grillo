# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Install mode: per user (default) or for all users (marker file in the install folder)."""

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
    assert install_mode.all_users(root) is True
    assert install_mode.data_dir(root) == tmp_path / "local" / "Grillo"
    assert (tmp_path / "local" / "Grillo").is_dir()
    assert install_mode.state_dir(root) == tmp_path / "program" / "Grillo" / "stato"
    assert install_mode.inbox_dir() == tmp_path / "local" / "Grillo" / "arrivo"  # in the user's own profile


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
