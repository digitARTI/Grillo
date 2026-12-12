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
    assert install_mode.inbox_dir() == tmp_path / "program" / "Grillo" / "arrivo"
