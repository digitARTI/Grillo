# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The command-line flags: English names, and the Italian spellings of 0.1.x-0.2.1 accepted forever.

Shortcuts made by Grillo 0.1.x, the Startup .lnk, installers and uninstallers up to 0.2.1 (Inno Exec lines), an old
avvio.py (never updated by code-only updates) and users' scripts call the Italian spellings: each one must still
parse to the same destination as its English twin (docs/compat-contracts.md 5.x). The tables are written here on
purpose, not read from the modules: removing an alias there must fail here.
"""

import re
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


def _tool_argv(flag, value):
    return [flag] if value is None else [flag, *value.split(" ")]  # "a b": two values (nargs=2)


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


def test_secure_desktop_is_hidden_and_parsed(capsys):
    """--secure-desktop is handled before the parser (grillo/__main__.py), but the parser knows it, hidden."""
    m = pytest.importorskip("grillo.__main__")
    assert m.build_parser().parse_args(["--secure-desktop"]).secure_desktop is True
    with pytest.raises(SystemExit):
        m.build_parser().parse_args(["--help"])
    assert "--secure-desktop" not in capsys.readouterr().out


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
    assert len(lines) == 3
    for line in lines:
        # every '"' + expression + '"' of the Pascal line is a folder
        command = re.sub(r"\"' \+ .*? \+ '\"", lambda m: '"C:\\Grillo"', line.split("installa_passi", 1)[1])
        words = shlex.split(command.split("'")[0])
        a = parse(words)
        assert a.folder == Path("C:\\Grillo")
    # StopGrillo runs the grillo\ already installed, which may know only the Italian spelling
    assert any("--ferma --cartella" in line for line in lines)


def test_the_zip_install_old_uninstall_shortcut_parses():
    a = _installa()(_module_args("-E -s -m grillo.installa --rimuovi", "grillo.installa"))
    assert a.remove


# --- the developer tools (tools/*.py): English flags, the Italian spellings of 0.2.1 and earlier hidden ------------------

# (Italian spelling, English name, value or None for a switch); written here on purpose, as above.
TOOLS = {
    "bench_choice": [("--dettagli", "--details", None), ("--griglia", "--grid", None)],
    "bench_llm": [("--livelli", "--levels", "2"), ("--solo", "--only", "web"), ("--ripeti", "--repeat", "3"),
                  ("--paralleli", "--parallel", "2"), ("--modello", "--model", "m"), ("--ragionamento", "--reasoning", "low"),
                  ("--max-token", "--max-tokens", "9"), ("--secondi-max", "--max-seconds", "10"),
                  ("--lettore", "--reader", None), ("--decisore", "--decider", "jev"), ("--etichetta", "--label", "x"),
                  ("--elenco", "--list", None), ("--controlla", "--check", None), ("--rifai-report", "--redo-report", "run"),
                  ("--confronta", "--compare", "a b"), ("--mostra", "--show", "a b"), ("--immagine", "--image", "a b")],
    "bench_local_decider": [("--dettagli", "--details", None), ("--modelli", "--models", "a")],
    "bench_reader": [("--suona", "--play", None), ("--finestra", "--window", None), ("--esito", "--outcome", "o.json")],
    "bench_reader_app": [("--suona", "--play", None), ("--dettagli", "--details", None), ("--esito", "--outcome", "o.json")],
    "bench_route": [("--modello", "--model", "fp32"), ("--radice", "--root", "4")],
    "bench_unified": [("--solo", "--only", "web"), ("--ripeti", "--repeat", "3"), ("--paralleli", "--parallel", "2"),
                      ("--modello", "--model", "m"), ("--secondi-max", "--max-seconds", "10"), ("--etichetta", "--label", "x"),
                      ("--mostra-contesto", "--show-context", None), ("--rifai", "--redo", "run")],
    "check_numbers": [("--finto", "--fake", None), ("--vere", "--real", None), ("--rifai", "--redo", "run"),
                      ("--cartella", "--folder", "out")],
    "check_receivers": [("--suona", "--play", None), ("--esito", "--outcome", "o.json")],
    "check_review": [("--finestra", "--window", None), ("--esito", "--outcome", "o.json")],
    "check_unified": [("--intero", "--whole", None), ("--esito", "--outcome", "o.json")],
    "check_windows": [("--esito", "--outcome", "o.json")],
    "collect_app": [("--solo", "--only", "a"), ("--schede", "--tabs", "2")],
    "create_installer": [("--origine", "--source", "dist")],
    "create_package": [("--uscita", "--output", "out"), ("--ignora-lock", "--ignore-lock", None),
                       ("--solo-lettore", "--reader-only", None)],
    "demo_overlay": [("--sfondo", "--background", None), ("--foto", "--photo", "out"), ("--secondi", "--seconds", "2")],
    "diagnose_app": [("--secondi", "--seconds", "20"), ("--testi", "--texts", None)],
    "download_models": [("--solo-lettore", "--reader-only", None), ("--genera-hash", "--generate-hash", None)],
    "generate_themes": [("--per-tema", "--per-theme", "3"), ("--seme", "--seed", "5"), ("--temi", "--themes", "a,b")],
    "generate_third_party": [("--controlla", "--check", None)],
    "measure_page": [("--giri", "--rounds", "3")],
    "outcome": [("--esito", "--outcome", "o.json")],
    "train_roles": [("--solo-misura", "--measure-only", None), ("--regole", "--rules", None)],
}
# the tools whose parser needs a positional, and what the old spelling of a choice is accepted as well
POSITIONAL = {"create_installer": ["1.2.3"]}
TOOL_CASES = [(tool, old, new, value) for tool, table in TOOLS.items() for old, new, value in table]


def _tool_parser(tool, monkeypatch):
    """The parser a tool builds in main(), caught at parse_args (so nothing else of main() runs). Skips the tools
    that do not import here (they need Windows or a library this machine does not have)."""
    import argparse
    import importlib

    class Caught(Exception):
        pass

    try:
        module = importlib.import_module(tool)
    except Exception as e:  # noqa: BLE001 - a Windows-only import, or a library missing in this CI
        pytest.skip(f"{tool} does not import here: {e!r}")
    if tool == "outcome":
        pytest.skip("outcome.remove_old parses with parse_known_args; see the test below")
    caught = {}
    caught["parse"] = argparse.ArgumentParser.parse_args

    def catch(self, *a, **k):
        caught["parser"] = self
        raise Caught

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", catch)
    monkeypatch.setattr(sys, "argv", [tool])
    try:
        module.main()
    except (Caught, SystemExit):
        pass
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"{tool}.main() does not reach its parser here: {e!r}")
    if "parser" not in caught:
        pytest.skip(f"{tool} did not reach parse_args")
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", caught["parse"])
    return caught["parser"]


@pytest.mark.parametrize("tool, old, new, value", TOOL_CASES, ids=[f"{c[0]}:{c[1]}" for c in TOOL_CASES])
def test_the_tools_italian_spelling_parses_like_the_english_one(tool, old, new, value, monkeypatch):
    parser = _tool_parser(tool, monkeypatch)
    prefix = POSITIONAL.get(tool, [])
    old_ns = vars(parser.parse_args([*prefix, *_tool_argv(old, value)]))
    new_ns = vars(parser.parse_args([*prefix, *_tool_argv(new, value)]))
    assert old_ns == new_ns
    assert new_ns != vars(parser.parse_args(prefix)) or tool == "create_installer"
    # hidden from --help
    assert old + " " not in parser.format_help() and old + "\n" not in parser.format_help()


def test_the_outcome_helper_takes_both_spellings(tmp_path):
    import outcome
    for flag in ("--esito", "--outcome"):
        f = tmp_path / "o.json"
        f.write_text("old")
        outcome.remove_old([flag, str(f)])
        assert not f.exists()


def test_the_hand_parsed_tools_take_both_spellings(monkeypatch):
    import check_words
    assert check_words.arguments(["--list"]) == check_words.arguments(["--elenco"]) == ("", True)
    assert check_words.arguments(["--from", "Cloud"]) == check_words.arguments(["--da", "Cloud"]) == ("cloud", False)
    import cliflags
    assert cliflags.english(["--parte", "x", "--max", "3"], {"--parte": "--part"}) == ["--part", "x", "--max", "3"]
    # demo_disc and bench_detectors read sys.argv in main(): the spellings are read from the source
    assert '{"--dry-run", "--prova"}' in (ROOT / "tools" / "demo_disc.py").read_text(encoding="utf-8")
    assert '"--parte": "--part"' in (ROOT / "tools" / "bench_detectors.py").read_text(encoding="utf-8")


def test_the_bench_route_choice_accepts_the_old_value(monkeypatch):
    parser = _tool_parser("bench_route", monkeypatch)
    assert parser.parse_args([]).model == "all"
    assert parser.parse_args(["--modello", "tutti"]).model == "tutti"


# The static check, for the tools that do not import on this machine: every flag a tool defines is English, or is an
# Italian spelling hidden next to an English twin.
ITALIAN_FLAGS = {old for table in TOOLS.values() for old, _, _ in table} | {"--parte", "--dati", "--prova", "--elenco", "--da"}


def _flag_calls():
    import ast
    for path in sorted((ROOT / "tools").glob("*.py")):
        if path.name.startswith("rename") or path.name == "publish_release.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute | ast.Name):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                if name in ("add_argument", "add_flag"):
                    flags = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)
                             and a.value.startswith("--")]
                    hidden = any(k.arg == "help" and "SUPPRESS" in ast.dump(k.value) for k in node.keywords)
                    yield path.name, name, flags, hidden


def test_every_italian_flag_of_the_tools_has_an_english_twin():
    seen = 0
    for file, kind, flags, hidden in _flag_calls():
        seen += 1
        if kind == "add_flag":
            english, aliases = flags[0], flags[1:]
            assert english not in ITALIAN_FLAGS, (file, english)
            assert aliases and all(a in ITALIAN_FLAGS or a == "--origine" for a in aliases), (file, flags)
        elif any(f in ITALIAN_FLAGS for f in flags):
            # a plain add_argument may spell an Italian flag only as a hidden alias
            assert hidden, (file, flags)
    assert seen > 40


def test_the_workflows_call_the_tools_with_english_flags():
    for name in ("rilascio.yml", "prove.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        for flag in ITALIAN_FLAGS:
            assert flag + " " not in text and not text.rstrip().endswith(flag), (name, flag)
        for line in text.splitlines():
            assert not ("tools\\" in line and any(f"{f}" in line.split() for f in ITALIAN_FLAGS)), line
