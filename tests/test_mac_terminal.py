# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The output of the commands in the Terminal of macOS (grillo/mac/terminal.py, app_modules/terminal_mac.py). The texts
are like those the Terminal gave live. The first part runs on both systems."""

import sys
from types import SimpleNamespace

import pytest

from grillo.app_modules import console, terminal_mac
from grillo.mac import terminal

BEFORE = "Last login: Sat Jan  2 02:16:54 on ttys001\nutente@mac:~$ /prova/una-prova-del-terminale ; exit;\n"
MANY = "".join(f"riga {i}\n" for i in range(1, 31))


class Terminal:
    def __init__(self, text=BEFORE + "prova % "):
        self.text, self.asked = text, []
        self.out = terminal.Output(self.read)
        self.out.start(self.length)

    @property
    def length(self):
        return len(terminal.units(self.text))

    def read(self, start, length):
        assert start >= 0
        self.asked.append(length)
        return terminal.units(self.text)[start:start + length]

    def new(self, text, cursor=None):
        """The text becomes this: what is said."""
        self.text = text
        return self.out.new_lines(self.length, self.length if cursor is None else cursor)

    def write(self, more):
        return self.new(self.text + more)


def test_the_output_without_the_command_and_the_prompt():
    t = Terminal()
    assert t.write("echo uno") == []
    assert t.write("\nuno due\ntre\nprova % ") == ["uno due", "tre"]
    assert t.write("echo fine\nfine\nprova % ") == ["fine"]


def test_typing_deleting_and_recalling_say_nothing():
    t = Terminal()
    for command in ("e", "echo", "ech", "", "ls /un/percorso", "cd"):
        assert t.new(BEFORE + "prova % " + command) == []
    assert t.write("\nciao\nprova % ") == ["ciao"]


def test_a_command_typed_as_soon_as_the_prompt_comes():
    t = Terminal()
    assert t.write("sleep 1\n") == []
    assert t.write("prova % echo dopo\ndopo\nprova % ") == ["dopo"]  # not the command


def test_an_output_that_comes_a_little_at_a_time():
    t = Terminal()
    assert t.write("lento\n") == []          # it waits
    assert t.write("uno\n") == ["uno"]
    assert t.write("due\ntr") == ["due"]     # half a line
    assert t.write("e\nprova % ") == ["tre"]  # whole, and once
    assert t.write("ls\na\nprova % ") == ["a"]


def test_a_percentage_that_goes_up_on_its_line():
    t = Terminal()
    t.write("scarica\n")
    start = t.text
    for percentage in ("10%", "55%", "100%"):
        assert t.new(start + percentage) == []
    assert t.new(start + "100%\nfatto\nprova % ") == ["fatto"]


@pytest.mark.parametrize("mark", ["%" + " " * 39, ""])
def test_an_output_without_a_line_break_at_its_end(mark):
    t = Terminal()
    assert t.write(f"printf 7\n0007{mark}prova % ") == ["0007"]
    assert t.write("echo b\nb\nprova % ") == ["b"]


ROWS, COLUMNS = 24, 80


class Window(Terminal):
    """A Terminal with its window, as measured: after the text its empty rows; a full-screen program draws ROWS rows
    after all of it, and when it ends they go."""

    def __init__(self, text=BEFORE + "prova % "):
        self.main, self.program, self.cleared = text, None, 0
        self.text, self.asked = self.value(), []
        self.out = terminal.Output(self.read, self.full_screen)
        self.out.arrive(self.length, self.cursor)

    def value(self):
        rows = self.starts(self.main[self.cleared:])
        whole = self.main + "\n" * max(1, ROWS - len(rows))
        return whole + "\n".join((self.program + [""] * ROWS)[:ROWS]) + "\n" if self.program else whole

    @property
    def length(self):
        return len(self.text.rstrip("\n")) if self.program else len(self.main)

    @property
    def cursor(self):
        return self.length if self.at is None else self.length - len(self.text.rstrip("\n")) + self.at

    at = None

    @staticmethod
    def starts(text):
        found, column = [0], 0
        for i, c in enumerate(text):
            if c != "\n" and column == COLUMNS:
                found.append(i)
                column = 0
            column += 1
            if c == "\n":
                found.append(i + 1)
                column = 0
        return found

    def full_screen(self, length):
        rows = self.starts(self.text[:-1])
        return terminal.full_screen(
            length, ROWS, COLUMNS,
            lambda at: None if at > len(self.text) else sum(1 for s in rows if s <= at) - 1,
            lambda row: rows[row] if row < len(rows) else None, self.read)

    def says(self, main=None, program=None, row=None):
        self.main, self.program = self.main if main is None else main, program
        self.text = self.value()
        cursor = self.length
        if row is not None:   # nano, vim: the cursor is on a row of their screen
            cursor = len(self.text) - len("\n".join((program + [""] * ROWS)[row:ROWS])) - 1
        return self.out.new_lines(self.length, cursor)


@pytest.fixture(params=["almost empty", "full", "cleared"])
def window(request):
    if request.param == "almost empty":
        return Window()
    w = Window(BEFORE + "prova % seq\n" + MANY + "prova % ")
    if request.param == "cleared":
        w.cleared = len(w.main) + 1
        assert w.says(w.main + "\n\nprova % ") == [""]
        assert w.out._at >= w.cleared
    return w


def test_a_full_screen_program_is_never_read(window):
    before = window.main
    for command in ("less", "nano", "vim"):
        window.says(window.main + command + "\n")
        for top in range(1, 6):
            page = [f"testo {i} " + "x" * (i % 3) for i in range(top, top + ROWS - 1)] + [":"]
            assert window.says(program=page) == []
            assert window.says(program=page, row=top) == []
            assert window.says(program=page, row=top + 1) == []
        assert window.says(program=["testo corto", "~", "~"], row=0) == []
        assert window.says(window.main + "prova % ") == []
        assert window.says(window.main + "echo fine\nfine\nprova % ") == ["fine"]
    assert window.main.startswith(before)


def test_a_full_screen_program_already_there_on_arriving():
    w = Window()
    w.main += "vim\n"
    w.program = [f"testo {i}" for i in range(ROWS - 1)] + ["testo.txt"]
    w.text = w.value()
    w.out.arrive(w.length, w.length - 50)
    for row in range(3, 9):
        assert w.says(program=w.program, row=row) == []
    assert w.says(w.main + "prova % ") == []
    assert w.says(w.main + "echo fine\nfine\nprova % ") == ["fine"]


def test_a_command_that_does_not_end_is_read_as_it_goes(window):
    """A server: no prompt comes back, also on a screen just cleared."""
    window.says(window.main + "server\n")
    said = []
    for i in range(70):
        said += window.says(window.main + f"richiesta {i}\n")
    assert said == [f"richiesta {i}" for i in range(70)]


@pytest.mark.parametrize("many", [21, 22, 23, 24, 25, 60])
def test_an_output_as_long_as_the_window(window, many):
    lines = [""] + [f"riga nuova {i}" for i in range(many)]
    assert window.says(window.main + "cat x\n" + "\n".join(lines) + "\nprova % ") == lines


def test_clear_then_another_command():
    t = Terminal(BEFORE + "prova % seq\n" + MANY + "prova % ")
    assert t.new("prova % ") == []  # Command+K, Control+L: nothing of before is left
    assert t.write("echo fine\nfine\nprova % ") == ["fine"]


def test_a_history_that_loses_its_start():
    t = Terminal(BEFORE + MANY + "prova % ")
    assert t.new((t.text + "ls\na\nb\nprova % ")[60:]) == ["a", "b"]
    assert t.write("echo fine\nfine\nprova % ") == ["fine"]


def test_a_very_long_history_costs_the_same():
    t = Terminal("x" * 99 + "\n" + "riga di prima\n" * 150000 + "prova % ")
    t.asked.clear()
    assert t.write("echo fine\nfine\nprova % ") == ["fine"]
    assert sum(t.asked) < 3000
    t.asked.clear()
    lines = t.write("seq\n" + "".join(f"{i}\n" for i in range(100000)) + "prova % ")
    assert t.out.more and lines[-1] == "99999" and sum(t.asked) <= 3 * terminal.TAIL
    assert t.write("echo fine\nfine\nprova % ") == ["fine"] and not t.out.more


def test_characters_of_two_units():
    t = Terminal(BEFORE + "😀 prova % ")
    assert t.write("echo\n😀 ciao 😀\nà\n😀 prova % ") == ["😀 ciao 😀", "à"]


# --- the module ------------------------------------------------------------------------

@pytest.fixture
def module(monkeypatch):
    """The module on a fake Terminal: turn(text, seconds) changes the text and lets that time go by."""
    import queue

    l = SimpleNamespace(_q=queue.Queue())
    m = terminal_mac.MacTerminalModule(l)
    t = Terminal()
    m._output, m._element, m._hwnd = t.out, object(), 1
    monkeypatch.setattr(m, "_place", lambda element: (t.length, t.length))
    now = [10.0]
    monkeypatch.setattr(terminal_mac.time, "perf_counter", lambda: now[0])

    def turn(text=None, seconds=0.5):
        t.text = t.text if text is None else text
        for _i in range(round(seconds / 0.05)):
            now[0] += 0.05
            m.turn(now[0])
        said = []
        while not l._q.empty():
            name, _m, lines, gen, _t = l._q.get()
            said += lines if gen == m.generation else []
        return said

    def press(keys):
        for c in keys:   # as the reader does: \n Return, \b Backspace, \x16 Command+V
            vk = {"\n": 0x0D, "\b": 0x08, "\x16": 0x56}.get(c) or ord(c.upper())
            m.key(vk)
            if hasattr(m, "typed"):
                m.typed(vk, "" if c in "\n\b\x16" else c)

    m.turn_to, m.t, m.press = turn, t, press
    return m


def test_the_module_says_the_output_when_it_calms_down(module):
    assert module.turn_to() == []  # what is there on arriving is not output
    assert module.turn_to(module.t.text + "ls\na\n", 0.05) == []
    assert module.turn_to(module.t.text + "b\nprova % ") == ["a", "b"]
    assert module.turn_to() == []


def test_a_long_output_has_the_cap_of_windows(module):
    module.turn_to()
    said = module.turn_to(module.t.text + "seq\n" + "".join(f"{i}\n" for i in range(60)) + "prova % ")
    assert said[0] == console.to_say([str(i) for i in range(60)])[0] and said[1:] == [str(i) for i in range(40, 60)]
    said = module.turn_to(module.t.text + "seq\n" + "".join(f"{i}\n" for i in range(90000)) + "prova % ")
    assert said == [console.overflow(), *[str(i) for i in range(89980, 90000)]]


def test_a_key_throws_away_what_was_waiting(module):
    module.turn_to()
    module.turn_to(module.t.text + "ls\na\nprova % ", 0.1)
    module.turn(10.9)
    module.key(0x41)
    assert module.turn_to() == []


def test_nothing_of_the_terminal_goes_in_the_logs(module, monkeypatch, caplog):
    caplog.set_level("DEBUG")
    module.turn_to()
    monkeypatch.setattr(module.t.out, "new_lines", lambda *a: (_ for _ in ()).throw(ValueError("segreto")))
    module.turn_to(module.t.text + "echo segreto\nsegreto\nprova % ")
    assert caplog.text and "segreto" not in caplog.text


@pytest.fixture
def run(module):
    """run(command): typed with its Return, on a shell that has echoed it."""
    module.turn_to()

    def run(command):
        module.press(command + "\n")
        return module.turn_to(module.t.text + command + "\n")

    return run


@pytest.mark.parametrize("question", ["Are you sure you want to continue connecting (yes/no)? ", "Password:",
                                      "remove regular file 'a'? "])
def test_a_question_without_a_line_break_is_said_once(module, run, question):
    assert run("ssh casa") == []
    assert module.turn_to(module.t.text + question, 1.0) == [question.rstrip()]
    assert module.turn_to(seconds=3) == []
    module.press("y")
    assert module.turn_to(module.t.text + "y", 1.0) == []
    module.press("\n")
    assert module.turn_to(module.t.text + "\nPermission denied\n" + question, 1.0) == [
        "Permission denied", question.rstrip()]


def test_an_answer_typed_before_the_question_was_said_is_not_said(module, run):
    run("rm -i a")
    module.press("segreta")
    assert module.turn_to(module.t.text + "Nome: segreta", 1.0) == ["Nome:"]


def test_a_progress_line_rewritten_does_not_lose_what_follows(module, run):
    run("npm install")
    start, said = module.t.text, []
    for i in range(1, 6):
        said += module.turn_to(start + f"Fetching {i}/5", 1.0)
    assert said == ["Fetching 1/5"]   # not at each step
    assert module.turn_to(start + "added 50 packages\nprova % ") == ["added 50 packages"]


def test_a_line_rewritten_with_another_is_said(module, run):
    run("watch")
    start = module.t.text
    assert module.turn_to(start + "Building...", 1.0) == ["Building..."]
    assert module.turn_to(start + "Ready", 1.0) == ["Ready"]
    assert module.turn_to(start + "Ready\n", 1.0) == []


def test_more_lines_rewritten_together(module, run):
    run("docker pull")
    start = module.t.text + "latest: Pulling\n"
    assert module.turn_to(start + "aa: Downloading 1MB\nbb: Waiting\n") == [
        "latest: Pulling", "aa: Downloading 1MB", "bb: Waiting"]
    assert module.turn_to(start + "aa: Downloading 7MB\nbb: Waiting\n") == []
    assert module.turn_to(start + "aa: Pull complete\nbb: Waiting\n") == ["aa: Pull complete"]
    assert module.turn_to(start + "aa: Pull complete\nbb: Pull complete\nfatto\nprova % ") == ["bb: Pull complete", "fatto"]


def test_less_on_the_main_screen(module, run):
    run("less -X a")
    start = module.t.text
    assert module.turn_to(start + "riga 1\nriga 2\n:", 1.0) == ["riga 1", "riga 2"]
    module.press(" ")
    assert module.turn_to(start + "riga 1\nriga 2\nriga 3\nriga 4\n:", 1.0) == ["riga 3", "riga 4"]


def test_a_line_that_comes_in_two_pieces(module, run):
    run("installa")
    assert module.turn_to(module.t.text + "Installing... ", 1.0) == ["Installing..."]
    assert module.turn_to(module.t.text + "FAILED\n", 1.0) == ["FAILED"]
    assert module.turn_to(module.t.text + "mezza par", 0.25) == []
    assert module.turn_to(module.t.text + "ola\n", 1.0) == ["mezza parola"]
    assert module.turn_to(module.t.text + "mezza par", 1.0) == ["mezza par"]
    assert module.turn_to(module.t.text + "ola\n", 1.0) == ["mezza parola"]
    assert module.turn_to(module.t.text + "42", 1.0) == []   # a number may be going up
    assert module.turn_to(module.t.text + "\n", 1.0) == ["42"]


def test_what_is_typed_on_more_lines_is_not_output(module, run):
    run("crea-utente")
    module.press("mario\nsegreta\n")
    assert module.turn_to(module.t.text + "Nome: mario\nParola: segreta\nCreato\n") == ["Nome:", "Parola:", "Creato"]
    module.press("uno\ndux\be\n")
    assert module.turn_to(module.t.text + "uno\ndue\n", 1.0) == []


def test_what_is_pasted_on_more_lines_is_not_output(module):
    module.turn_to()
    module.press("\x16")
    assert module.turn_to(module.t.text + "export PAROLA=segreta\necho b", 1.0) == []   # zsh waits for Return
    module.press("\n")
    assert module.turn_to(module.t.text + "\nb\nprova % ", 1.0) == ["b"]
    module.press("\x16")   # a shell that runs each line at once
    assert module.turn_to(module.t.text + "echo c\nc\nprova % PAROLA=segreta\nprova % ", 1.0) == ["c"]


@pytest.mark.parametrize("before", [BEFORE + MANY, BEFORE + "riga di prima\n" * 3000])
def test_a_program_that_empties_the_history(module, before):
    module.t.text = before + "prova % "
    module._output.start(module.t.length)
    module.turn_to()
    module.press("dev\n")
    module.turn_to(module.t.text + "dev\n")
    assert module.turn_to("VITE pronto\nin ascolto\n") == ["VITE pronto", "in ascolto"]
    assert module.turn_to("VITE pronto\nin ascolto\nricaricata\n") == ["ricaricata"]
    assert module.turn_to("errore\nin ascolto\n") == ["errore"]


def test_a_history_cut_at_its_start_by_a_long_output(module):
    module.t.text = BEFORE + "riga di prima\n" * 3000 + "prova % "
    module._output.start(module.t.length)
    module.turn_to()
    text = module.t.text + "seq\n" + "".join(f"numero {i}\n" for i in range(4000))
    said = module.turn_to(text[30000:])
    assert said == [console.overflow(), *[f"numero {i}" for i in range(3980, 4000)]]


@pytest.mark.parametrize("seed", range(40))
def test_whatever_the_pieces_nothing_is_lost_nor_said_twice(seed):
    """An output cut in pieces anywhere, read at any moment: each line once."""
    import random

    chance = random.Random(seed)
    lines = [f"parola{chance.choice('abc')} {i} fine" for i in range(60)]
    text, t, said = "\n".join(lines) + "\n", Terminal(), []
    t.write("fai\n")
    while text:
        n = chance.choice([1, 3, 15, 40, 200])
        said += t.write(text[:n])
        text = text[n:]
    assert said == lines
    assert t.write("prova % ") == []


def test_a_reading_that_fails_is_done_again(module, monkeypatch):
    module.turn_to()
    read, failures = module.t.out._read, [1]

    def once(start, length):
        if failures:
            failures.pop()
            raise LookupError
        return read(start, length)

    monkeypatch.setattr(module.t.out, "_read", once)
    assert module.turn_to(module.t.text + "ls\na\nprova % ") == []
    assert module.turn_to(seconds=terminal_mac.NO_ANSWER + 0.5) == ["a"]


def test_a_new_prompt_is_said_once_and_then_known(module, run):
    run("cd altrove")
    assert module.turn_to(module.t.text + "altrove % ", 1.0) == ["altrove %"]
    module.press("l")
    module.turn_to(module.t.text + "l")
    module.press("s\n")
    assert module.turn_to(module.t.text + "s\na\naltrove % ", 1.0) == ["a"]


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_each_tab_is_followed_by_its_text_area(monkeypatch):
    from grillo.app_modules import Registry
    from grillo.mac import ax, events

    r = Registry.stock(SimpleNamespace(), window_name=lambda h: "terminal")
    m = r.for_device({"classe": "AXTextArea"}, 1)
    assert m.name == "terminale"
    monkeypatch.setattr(m, "_start", lambda: None)
    tabs = {5: object(), 6: object()}
    monkeypatch.setattr(ax, "identity", lambda el: next(k for k, v in tabs.items() if v is el))
    for rid in (5, 6):
        monkeypatch.setattr(events, "focus_element", lambda rid=rid: tabs[rid])
        assert m.on_focus({"classe": "AXTextArea", "tipo": 50030, "rid": rid}, 1) is False
        m._handle_request(m._requests.get_nowait())
        assert m._element is tabs[rid]
    m.on_focus({"classe": "AXButton", "tipo": 50000, "rid": 7}, 1)  # the search, a button
    m._handle_request(m._requests.get_nowait())
    assert m._element is None


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
@pytest.mark.parametrize("height", [343.0, 343.35, 343.0 + 13])   # in full screen some points are left over
def test_the_rows_of_the_window_come_from_the_real_measures(module, monkeypatch, height):
    """As seen live: the letter's measure is a rectangle, and the height of the text area is that of the history."""
    import ApplicationServices as AS
    import Quartz

    from grillo.mac import ax

    w = Window(BEFORE + "prova % less\n")
    w.says(program=["testo"] * (ROWS - 1) + [":"])
    rows = w.starts(w.text[:-1])
    answers = {"AXBoundsForRange": lambda arg: AS.AXValueCreate(AS.kAXValueCGRectType, Quartz.CGRectMake(9, 9, 7, 14)),
               "AXLineForIndex": lambda at: None if at > len(w.text) else sum(1 for s in rows if s <= at) - 1,
               "AXRangeForLine": lambda row: (rows[row], 1) if row < len(rows) else None,
               "AXStringForRange": lambda arg: w.text[arg[0]:arg[0] + arg[1]]}
    monkeypatch.setattr(ax, "param", lambda el, name, arg: answers[name](arg))
    area, scroll = object(), object()   # the area is as tall as all the rows, the scroll area as the window
    heights = {area: len(rows) * 14 + 7.35, scroll: height}
    monkeypatch.setattr(ax, "answer", lambda el, name: scroll if name == "AXParent" else AS.AXValueCreate(
        AS.kAXValueCGSizeType, Quartz.CGSizeMake(570, heights[el])))
    assert module._full_screen(area, w.length) == w.text.index("testo")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_a_terminal_that_hangs_is_not_taken_for_one_without_a_program(module, monkeypatch):
    """Without the size of the window less is not recognized, and its page would be said as output."""
    from grillo.mac import ax

    asked = []

    def hung(el, name):
        asked.append(name)
        raise ax.Hung

    monkeypatch.setattr(ax, "answer", hung)
    monkeypatch.setattr(ax, "attr", lambda el, name: asked.append(name))
    monkeypatch.setattr(ax, "param", lambda el, name, arg: asked.append(name))
    with pytest.raises(ax.Hung):
        module._full_screen(object(), 100)
    assert len(asked) == 1
