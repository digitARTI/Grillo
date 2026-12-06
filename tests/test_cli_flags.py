# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The command-line flags: English names, and the Italian spellings of 0.1.x-0.2.1 accepted forever.

Shortcuts made by Grillo 0.1.x, the Startup .lnk, installers and uninstallers up to 0.2.1 (Inno Exec lines), an old
avvio.py (never updated by code-only updates) and users' scripts call the Italian spellings: each one must still
parse to the same destination as its English twin (docs/compat-contracts.md 5.x). The tables are written here on
purpose, not read from the modules: removing an alias there must fail here.
"""

import shlex
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# (Italian spelling, English name, value or None for a switch)
GRILLO = [
    ("--impostazioni", "--settings", None),
    ("--lettore", "--reader", None),
    ("--con-scheda", "--with-board", None),
    ("--porta", "--port", "COM7"),
    ("--nucleo", "--core", None),
    ("--assistente", "--assistant", None),
    ("--interfaccia", "--interface", None),
]
INSTALLA = [
    ("--rimuovi", "--remove", None),
    ("--cartella", "--folder", "C:\\Grillo"),
    ("--collegamenti", "--shortcuts", "C:\\links"),
    ("--subito", "--now", None),
    ("--non-avviare", "--no-start", None),
]
INSTALLA_PASSI = [
    ("--ferma", "--stop", None),
    ("--pulisci-dati", "--clean-data", None),
    ("--cartella", "--folder", "C:\\Grillo"),
]
OVERLAY = [("--avviso", "--notice", "Plug in the board")]
PUBLISH = [("--chiave", "--key", "k.key"), ("--note", "--notes", "text"), ("--prova", "--dry-run", None)]


def _grillo():
    return pytest.importorskip("grillo.__main__").build_parser().parse_args


def _installa():
    pytest.importorskip("PySide6")
    return pytest.importorskip("grillo.installa").parse_arguments


def _installa_passi():
    return pytest.importorskip("grillo.installa_passi").parse_arguments


def _overlay():
    pytest.importorskip("PySide6")
    return pytest.importorskip("grillo.overlay").parse_arguments


def _publish():
    pytest.importorskip("grillo.aggiorna")
    P = pytest.importorskip("publish_release")
    return lambda argv: P.parse_arguments(["1.2.3", *argv] if "--key" in argv or "--chiave" in argv
                                          else ["1.2.3", "--key", "k.key", *argv])


PARSERS = {"grillo": (_grillo, GRILLO), "installa": (_installa, INSTALLA),
           "installa_passi": (_installa_passi, INSTALLA_PASSI), "overlay": (_overlay, OVERLAY),
           "publish_release": (_publish, PUBLISH)}
CASES = [(name, old, new, value) for name, (_, table) in PARSERS.items() for old, new, value in table]


def _argv(flag, value):
    return [flag] if value is None else [flag, value]


@pytest.mark.parametrize("name, old, new, value", CASES, ids=[f"{c[0]}:{c[1]}" for c in CASES])
def test_the_italian_spelling_parses_like_the_english_one(name, old, new, value):
    parse = PARSERS[name][0]()
    assert vars(parse(_argv(old, value))) == vars(parse(_argv(new, value)))
    # and it changes something: an alias stored in another dest would leave the defaults unchanged (the overlay has
    # no defaults without --notice, and publish_release is always given a key)
    if name != "overlay" and new != "--key":
        default = parse([])
        assert vars(parse(_argv(new, value))) != vars(default)


@pytest.mark.parametrize("name", list(PARSERS))
def test_help_shows_the_english_names_only(name, capsys):
    parse = PARSERS[name][0]()
    with pytest.raises(SystemExit):
        parse(["--help"])
    text = capsys.readouterr().out.split("options:", 1)[1]  # the list of options, not the description
    for old, new, _ in PARSERS[name][1]:
        hidden_by_design = name == "grillo" and new in ("--core", "--assistant", "--interface")
        assert hidden_by_design or new in text, new
        assert old + " " not in text and old + "\n" not in text and old + "," not in text, old


def test_the_overlay_still_requires_the_notice(capsys):
    parse = _overlay()
    with pytest.raises(SystemExit):
        parse([])
    assert "--notice" in capsys.readouterr().err
    assert parse(["--avviso", "x"]).notice == "x"


def test_publish_release_still_requires_the_key(capsys):
    pytest.importorskip("grillo.aggiorna")
    P = pytest.importorskip("publish_release")
    with pytest.raises(SystemExit):
        P.parse_arguments(["1.2.3"])
    assert "--key" in capsys.readouterr().err


def test_installa_defaults_stay_when_no_alias_is_given():
    m = pytest.importorskip("PySide6") and pytest.importorskip("grillo.installa")
    a = m.parse_arguments([])
    assert (a.remove, a.folder, a.shortcuts, a.immediately, a.do_not_start) == (False, m.DEFAULT_DIR, None, False, False)


# --- the command lines of older releases, as they were written ---------------------------------------------------

# What Grillo 0.1.19 (and every 0.1.x) wrote: the shortcuts of installatore/grillo.iss and grillo/installa.py LINKS,
# the children its supervisor started, and the command lines of its agent.
OLD_GRILLO_COMMANDS = [
    "-E -s -m grillo --impostazioni",           # Start menu, Impostazioni di Grillo.lnk
    "-m grillo --nucleo", "-m grillo --assistente", "-m grillo --interfaccia",   # supervisore.py _comando
    "-m grillo --overlay --con-scheda --porta COM7",                              # agente.py
]


def _module_args(command: str, module: str) -> list[str]:
    words = shlex.split(command)
    i = words.index("-m")
    assert words[i + 1] == module
    return words[i + 2:]


@pytest.mark.parametrize("command", OLD_GRILLO_COMMANDS)
def test_the_old_command_lines_of_python_m_grillo_parse(command):
    a = _grillo()(_module_args(command, "grillo"))
    assert a.settings or a.core or a.assistant or a.ui or (a.overlay and a.with_board and a.port == "COM7")


def _old_avvio_argv(argv: list[str]) -> list[str]:
    """What avvio.py of 0.1.19 (`git show v0.1.19:avvio.py`, main()) passes on to python -m grillo: sys.argv without
    --dopo PID, then runpy.run_module("grillo", alter_sys=True)."""
    argv = list(argv)
    if "--dopo" in argv:
        i = argv.index("--dopo")
        del argv[i:i + 2]
    return argv


@pytest.mark.parametrize("command", [
    "-E -s -m avvio",                 # every Grillo.lnk (Startup, Start menu, desktop) and the installer's [Run]
    "-E -s -m avvio --dopo 4242",     # the supervisor of every version relaunches after an update
    "-m avvio --lettore",             # a user's script through avvio
    "-m avvio --impostazioni",
])
def test_an_old_avvio_passes_on_what_the_new_package_parses(command):
    a = _grillo()(_old_avvio_argv(_module_args(command, "avvio")))
    assert not (a.core or a.assistant or a.ui)


@pytest.mark.parametrize("flag", ["--after", "--dopo"])
def test_the_new_avvio_waits_with_either_spelling(flag, monkeypatch):
    import avvio
    waited, passed = [], []
    monkeypatch.setattr(avvio, "_wait_for", waited.append)
    monkeypatch.setattr(avvio, "_already_open", lambda: True)
    monkeypatch.setattr(avvio.runpy, "run_module", lambda *a, **k: passed.append(list(sys.argv)))
    monkeypatch.setattr(sys, "argv", ["avvio", flag, "4242", "--reader"])
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    avvio.main()
    assert waited == [4242] and passed == [["avvio", "--reader"]]


def test_the_supervisor_keeps_writing_dopo_to_avvio():
    """The installed avvio.py may be a 0.1.x one that knows only --dopo (docs/compat-contracts.md 5.2)."""
    text = (ROOT / "grillo" / "supervisor.py").read_text(encoding="utf-8")
    assert '"-m", "avvio", "--dopo", str(os.getpid())' in text


def test_the_supervisor_child_flags_start_the_right_role():
    m = pytest.importorskip("grillo.__main__")
    s = pytest.importorskip("grillo.supervisor")
    parse = m.build_parser().parse_args
    for role, flag in s.CHILD_FLAGS.items():
        assert getattr(parse([flag]), m._DESTS[role]) is True, flag


# The Exec lines of every Inno installer and uninstaller from 0.1.10 to 0.2.1 (installatore/grillo.iss), and those of
# this one: StopGrillo still writes the Italian ones, since it runs the grillo\ already installed.
OLD_INNO_CALLS = [
    '-E -s -m grillo.installa_passi --ferma --cartella "C:\\Users\\a\\AppData\\Local\\Grillo"',
    '-E -s -m grillo.installa_passi --pulisci-dati --cartella "C:\\Users\\a\\AppData\\Local\\Grillo"',
]


@pytest.mark.parametrize("command", OLD_INNO_CALLS)
def test_the_old_inno_calls_of_installa_passi_parse(command):
    a = _installa_passi()(_module_args(command, "grillo.installa_passi"))
    assert a.folder == Path("C:\\Users\\a\\AppData\\Local\\Grillo") and (a.stop or a.clean_data)


def test_the_inno_exec_lines_use_flags_installa_passi_knows():
    parse = _installa_passi()
    text = (ROOT / "installatore" / "grillo.iss").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "grillo.installa_passi" in line and "Exec(" in line]
    assert len(lines) == 2
    for line in lines:
        flags = [w for w in line.split("installa_passi", 1)[1].split("'")[0].split() if w.startswith("--")]
        a = parse([*flags, "C:\\Grillo"] if flags[-1] in ("--folder", "--cartella") else flags)
        assert a.folder == Path("C:\\Grillo")
    # StopGrillo runs the grillo\ already installed, which may know only the Italian spelling
    assert any("--ferma --cartella" in line for line in lines)


def test_the_zip_install_old_uninstall_shortcut_parses():
    a = _installa()(_module_args("-E -s -m grillo.installa --rimuovi", "grillo.installa"))
    assert a.remove
