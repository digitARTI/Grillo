# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle regole della console che non dipendono da Windows: quali righe sono nuove, il tetto sugli
output lunghi, il raccoglitore delle raffiche (grillo/app_modules/console.py)."""

from grillo.i18n import ngettext
from grillo.app_modules.console import Collector, to_say, overflow, new_lines

P = "C:\\Windows\\System32>"


def test_typing_on_the_prompt_is_not_output():
    assert new_lines([P + "ech"], [P + "echo"], cursor=0) == []
    assert new_lines([P + "echo"], [P + "ech"], cursor=0) == []          # Backspace


def test_the_result_and_the_new_prompt_are_output():
    assert new_lines([P + "echo ciao"], [P + "echo ciao", "ciao", P], cursor=2) == ["ciao", P]


def test_the_scrolling_screen_says_only_the_lines_that_arrived():
    before = [f"riga {i}" for i in range(30)]
    assert new_lines(before, before[3:] + ["a", "b", "c"], cursor=29) == ["a", "b", "c"]


def test_after_cls_nothing_is_said():
    # Dal testo è uguale a cancellare «cls» con Backspace: meglio un prompt non ripetuto che un eco sbagliato.
    assert new_lines([P + "cls"], [P], cursor=0) == []


def test_a_command_without_output_says_the_new_prompt():
    assert new_lines([P + "cd .."], [P + "cd ..", "C:\\Windows>"], cursor=1) == ["C:\\Windows>"]


def test_empty_lines_below_the_cursor_do_not_count():
    assert new_lines([P + "x"], [P + "x", "ok", P, "", "   ", ""], cursor=2) == ["ok", P]


def test_without_cursor_the_trailing_empty_lines_are_removed():
    assert new_lines([P + "x"], [P + "x", "ok", P, "", ""]) == ["ok", P]


def test_trailing_spaces_do_not_count():
    assert new_lines([P + "x"], [P + "x   ", "ok   ", P + " "], cursor=2) == ["ok", P]


def test_the_prompt_wrapping_while_typing_is_not_output():
    # Le righe lette dalla console sono lunghe quanto la console (120): la riga piena prosegue sotto.
    long_length = P + "x" * 120
    below = long_length[120:].ljust(120)
    assert new_lines([long_length[:120]], [long_length[:120], below, " " * 120], cursor=1) == []
    assert new_lines([long_length[:120], long_length[120:]], [long_length[:120], (long_length[120:] + "y").ljust(120)], cursor=1) == []


def test_to_say_below_and_above_the_threshold(language):
    assert to_say(["a", "", " ", "b"]) == ["a", "b"]
    r = to_say([str(i) for i in range(80)])
    assert r[0] == ngettext("{n} more line above", "{n} more lines above", 60).format(n=60)
    assert r[1:] == [str(i) for i in range(60, 80)]
    if language == "it":
        assert r[0] == "altre 60 righe sopra"
    assert to_say([str(i) for i in range(50)]) == [str(i) for i in range(50)]   # 50 non supera la soglia


def test_the_collector_joins_a_burst_and_waits_for_calm():
    r = Collector()
    r.add(["a"], 0.0)
    r.add(["b"], 0.1)
    assert r.ready_lines(0.2) is None and r.ready_lines(0.26) == ["a", "b"] and r.ready_lines(0.5) is None


def test_with_output_that_does_not_stop_it_is_read_after_the_max_wait():
    r, reads = Collector(), []
    for i in range(20):                      # una riga ogni 0,06 s: la calma non arriva mai
        r.add([str(i)], i * 0.06)
        reads.append(r.ready_lines(i * 0.06))
    assert reads[17] == [str(i) for i in range(18)] and all(x is None for x in reads[:17])


def test_a_key_clears_the_collector():
    r = Collector()
    r.add(["a"], 0.0)
    r.clear()
    assert r.ready_lines(5.0) is None


def test_command_typed_fast_and_enter_in_the_same_read():
    # Tra una lettura e l'altra si è scritto il comando e premuto Invio: il comando non è output.
    assert new_lines([P], [P + "echo ciao", "ciao", P], cursor=2) == ["ciao", P]


def test_command_typed_fast_with_the_screen_scrolling():
    before = [f"riga {i}" for i in range(29)] + [P]
    after = before[2:-1] + [P + "dir", "a", "b", P]
    assert new_lines(before, after, cursor=len(after) - 1) == ["a", "b", P]


def test_output_longer_than_the_screen_says_there_is_more_above():
    before = [f"riga {i}" for i in range(29)] + [P]
    after = [f"file {i}" for i in range(29)] + [P]
    assert new_lines(before, after, cursor=29, mark_overflow=True) == [overflow(), *after]
    assert new_lines(before, after, cursor=29) == after                       # senza segno, come prima
    assert new_lines([P + "x"], [P + "x", "ok", P], cursor=2, mark_overflow=True) == ["ok", P]



# --- dalla revisione finale: il prompt di prima si ritrova, e finché il cursore ci resta non c'è output --------

L = 40  # larghezza della console nelle prove: le righe lette sono riempite di spazi fino a qui


def screen(*lines):
    return [r.ljust(L) for r in lines]


def full(n=29):
    return [f"riga {i}" for i in range(n)]


def test_recalling_a_command_with_the_arrows_is_not_output():
    before = screen(*full(), P + "dir")
    after = screen(*full(), P + "cd foo")
    assert new_lines(before, after, cursor=29, mark_overflow=True) == []


def test_correcting_in_the_middle_of_the_line_is_not_output():
    assert new_lines(screen(P + "dir"), screen(P + "dXir"), cursor=0, mark_overflow=True) == []


def test_deleting_the_wrapped_part_is_not_output():
    long_length = (P + "x" * 40)
    before = screen(*full(5), long_length[:L], long_length[L:])
    after = screen(*full(5), long_length[:L - 3], "")
    assert new_lines(before, after, cursor=5, mark_overflow=True) == []


def test_wrapping_while_typing_on_a_full_screen_is_not_output():
    long_length = P + "y" * 40
    before = screen(*full(29), long_length[:L - 1])
    after = screen(*full(29)[1:], long_length[:L], long_length[L:])     # il prompt va a capo: lo schermo scorre di uno
    assert new_lines(before, after, cursor=29, mark_overflow=True) == []


def test_pasting_past_the_edge_before_the_read_is_not_output():
    long_length = P + "z" * 50
    before = screen(*full(5), P)
    after = screen(*full(5), long_length[:L], long_length[L:])
    assert new_lines(before, after, cursor=6, mark_overflow=True) == []


def test_cls_on_a_full_screen_says_nothing():
    assert new_lines(screen(*full(), P + "cls"), screen(P), cursor=0, mark_overflow=True) == []


def test_output_after_a_command_on_a_screen_with_padded_lines():
    before = screen(*full(5), P + "echo ciao")
    after = screen(*full(5), P + "echo ciao", "ciao", P, "", "")
    assert new_lines(before, after, cursor=7, mark_overflow=True) == ["ciao", P]


def test_output_past_the_screen_on_padded_lines():
    before = screen(*full(), P + "dir")
    after = screen(*[f"file {i}" for i in range(29)], P)
    assert new_lines(before, after, cursor=29, mark_overflow=True) == [overflow(), *[f"file {i}" for i in range(29)], P]


def test_a_line_split_in_two_pieces_is_joined():
    # Windows Terminal può spezzare una riga tra un avviso e l'altro.
    r = Collector()
    r.add_text("vgasys.fon\nvga", 0.0)
    r.add_text("syse.fon\nvgasysg.fon\n", 0.05)
    assert r.ready_lines(0.3) == ["vgasys.fon", "vgasyse.fon", "vgasysg.fon"]


def test_the_last_piece_without_a_newline_is_said_anyway():
    r = Collector()
    r.add_text("ciao\nC:\\>", 0.0)
    assert r.ready_lines(0.3) == ["ciao", "C:\\>"]


def test_clearing_also_drops_the_half_piece():
    r = Collector()
    r.add_text("mez", 0.0)
    r.clear()
    r.add_text("zo\n", 1.0)
    assert r.ready_lines(2.0) == ["zo"]
