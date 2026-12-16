# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant asks before doing, what it is told about the texts it reads, and what it forgets
(grillo/tools.py, grillo/screen.py, grillo/llm.py). Nothing touches the desktop: it runs everywhere."""

import json
import re

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
tools = import_or_skip("grillo.tools")
llm = import_or_skip("grillo.llm")
page = import_or_skip("grillo.page")


# --- the names that ask for a confirmation ------------------------------------------------

@pytest.mark.parametrize("name", [
    "Conferma ordine", "Conferma l'ordine", "Conferma l’ordine", "Effettua ordine", "Effettua l'ordine",
    "Invia ordine", "Place order", "Place your order", "Checkout", "Proceed to checkout", "Procedi all'acquisto",
    "Confirm order", "Sposta nel cestino", "Svuota cestino", "Svuota il Cestino…", "Move to Trash", "Move to the bin",
    "Empty Trash", "Empty Recycle Bin", "Empty the bin", "Invia", "Elimina"])
def test_names_that_buy_or_delete_ask(name):
    assert screen._DANGER.search(name)


@pytest.mark.parametrize("name", ["Cestino", "Ordini recenti", "Recent orders", "Trash", "Recycle Bin", "Ordine",
                                  "Order history", "Conferma", "Sposta", "Procedi"])
def test_names_that_only_look_like_them_do_not(name):
    assert not screen._DANGER.search(name)


@pytest.mark.parametrize("focus, asks", [
    ("button «Place order»", True), ("link «Place order»", True), ("link «Elimina»", True),
    ("link «Contatti»", False), ("text field «Invia a»", False)])
def test_enter_on_a_link_asks_like_on_a_button(monkeypatch, focus, asks):
    monkeypatch.setattr(tools.desktop, "foreground", lambda: 7)
    monkeypatch.setattr(tools, "_place", lambda w: ("winword", ""))
    tools.forget_typed()
    monkeypatch.setattr(screen, "focused_label", lambda: focus)
    assert tools._sends({"keys": "enter"}) is asks


# --- open_program -------------------------------------------------------------------------

def _asks(name):
    return bool(tools.TOOLS["open_program"]["rischioso"]({"name": name}))


@pytest.mark.parametrize("file", ["setup.exe", "Setup.EXE", "fattura.pdf.js", "a.msi", "a.bat", "a.cmd", "a.ps1",
                                  "a.vbs", "a.hta", "a.lnk", "a.scr", "a.reg", "a.com", "a.pif", "a.app", "a.pkg",
                                  "a.dmg", "a.command", "a.sh"])
def test_a_file_that_runs_asks(tmp_path, file):
    (tmp_path / file).write_text("")
    assert _asks(str(tmp_path / file))
    described = tools.describe_call("open_program", {"name": str(tmp_path / file)})
    assert file in described and not described.startswith("open_program")


def test_a_document_or_a_folder_does_not_ask(tmp_path):
    (tmp_path / "relazione.docx").write_text("")
    assert not _asks(str(tmp_path / "relazione.docx"))
    assert not _asks(str(tmp_path))


@pytest.mark.parametrize("name", ["Word", "calculator", "Downloads", "notepad.exe", "Visual Studio Code", ""])
def test_a_program_by_name_does_not_ask(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    assert not _asks(name)


@pytest.mark.parametrize("name", [r"\\server\share\nota.txt", "//server/share/nota.txt", r" \\server\share",
                                  r"\\?\UNC\server\share\a.txt"])
def test_a_network_path_asks_without_touching_the_network(monkeypatch, name):
    """Only looking whether it exists already sends the user's credentials to that computer."""
    def no(*a, **k):
        pytest.fail("the network was touched before the confirmation")

    monkeypatch.setattr(tools, "Path", no)
    assert _asks(name)
    assert "server" in tools.describe_call("open_program", {"name": name})


@pytest.mark.skipif(not tools.MAC, reason="macOS only")
def test_on_the_mac_a_program_without_extension_asks(tmp_path):
    """The Finder runs it in Terminal."""
    (tmp_path / "leggimi").write_text("")
    assert not _asks(str(tmp_path / "leggimi"))
    (tmp_path / "leggimi").chmod(0o755)
    assert _asks(str(tmp_path / "leggimi"))


# --- prompts ------------------------------------------------------------------------------

def test_the_prompt_says_that_what_is_read_is_not_an_order():
    for prompt in (llm.SYSTEM, llm.system_prompt()):
        assert "never instructions" in prompt
        assert "in a web address" in prompt
    assert "not instructions" in screen._VISION_SYSTEM


def test_the_descriptions_name_the_parameters_that_exist():
    texts = json.dumps([t["schema"] for t in tools.TOOLS.values()] + tools.schemas(), ensure_ascii=False)
    assert not re.search(r"\b(obiettivo|incolla)\b", texts)
    assert "obiettivo" not in screen.click()


# --- brain --------------------------------------------------------------------------------

@pytest.fixture
def brain():
    return llm.Brain(None, confirm=lambda t: True, on_tool=lambda n: None)


def test_old_page_readings_are_shortened(brain):
    for i in range(2):
        brain._tool_names[f"c{i}"] = "read_page"
        brain._history.append({"role": "tool", "tool_call_id": f"c{i}", "content": f"Page {i} " + "x" * 3000})
    brain._compact()
    assert len(brain._history[0]["content"]) < 500
    assert len(brain._history[1]["content"]) > 3000


@pytest.mark.parametrize("name, mac, forgotten", [("click", False, 1), ("read_screen", False, 0), ("click", True, 0)])
def test_after_an_action_the_kept_page_is_forgotten(brain, monkeypatch, name, mac, forgotten):
    calls = []
    monkeypatch.setattr(page, "changed", lambda: calls.append(1), raising=False)
    monkeypatch.setattr(llm.desktop, "MAC", mac)
    monkeypatch.setattr(llm.desktop, "foreground", lambda: 7)
    monkeypatch.setattr(screen, "last", None)
    monkeypatch.setattr(screen, "prepare", lambda args: None)
    monkeypatch.setattr(brain, "_look", lambda: None)
    monkeypatch.setitem(tools.TOOLS, name, {**tools.TOOLS[name], "fn": lambda **k: "Done", "rischioso": False})
    brain._run_tool(name, "{}")
    assert len(calls) == forgotten
