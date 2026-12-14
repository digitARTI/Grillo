# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The chart explorer (grillo/chart_mode.py)."""

from pathlib import Path

import pytest

from grillo import chart, chart_mode, i18n
from grillo.chart import Chart, Series
from grillo.chart_mode import Explorer, Reply

LEFT, RIGHT, UP, DOWN = 0x25, 0x27, 0x26, 0x28
PAGE_UP, PAGE_DOWN, END, HOME, TAB, ESC = 0x21, 0x22, 0x23, 0x24, 0x09, 0x1B
S, R, M, C, MINUS, PLUS = ord("S"), ord("R"), ord("M"), ord("C"), 0xBD, 0xBB


@pytest.fixture(autouse=True)
def _italian():
    i18n.set_language("it")
    yield
    i18n.set_language("it")


def _cpu(values=None, step=1):
    return Chart("CPU", "misurato", False, step,
                 [Series("Utilizzo", "%", values if values is not None else list(range(60)))])


def _net():
    return Chart("Rete", "misurato", False, 1,
                 [Series("Invio", "bps", [0.0] * 60), Series("Ricezione", "bps", [0.0] * 60)])


def test_opening_says_summary_then_now():
    cpu = _cpu()
    assert Explorer([cpu]).opening() == [chart.summary_phrase(cpu, 0), "adesso, 59%, massimo"]


def test_arrows_move_one_point():
    e = Explorer([_cpu()])
    assert e.key(LEFT, False).phrases == ["meno 1 secondo, 58%"]
    assert e.key(RIGHT, False).phrases == ["adesso, 59%, massimo"]


def test_edges_say_start_and_now():
    e = Explorer([_cpu()])
    assert e.key(HOME, False).phrases == ["meno 59 secondi, 0%, minimo"]
    assert e.key(LEFT, False).phrases == ["Inizio"]
    e.key(END, False)
    assert e.key(RIGHT, False).phrases == ["Adesso"]


def test_page_keys_move_ten():
    e = Explorer([_cpu()])
    assert e.key(PAGE_UP, False).phrases == ["meno 10 secondi, 49%"]
    assert e.key(PAGE_DOWN, False).phrases == ["adesso, 59%, massimo"]


def test_up_down_change_series_name_once():
    e = Explorer([_cpu(), _net()], start=1)
    assert e.key(DOWN, False).phrases == ["Ricezione, adesso, 0 Kbps"]
    assert e.key(DOWN, False).phrases == ["Ultima linea"]
    assert e.key(UP, False).phrases == ["Invio, adesso, 0 Kbps"]
    assert e.key(UP, False).phrases == ["Prima linea"]


def test_tab_changes_chart():
    cpu, net = _cpu(), _net()
    e = Explorer([cpu, net])
    assert e.key(TAB, False).phrases == [chart.summary_phrase(net, 0)]
    assert e.key(TAB, False).phrases == ["Ultimo grafico"]
    assert e.key(TAB, True).phrases == [chart.summary_phrase(cpu, 0)]
    assert e.key(TAB, True).phrases == ["Primo grafico"]


def test_m_jumps_to_max_and_shift_m_min():
    values = [10] * 60
    values[20], values[40] = 90, 2
    e = Explorer([_cpu(values)])
    assert e.key(M, False).phrases == ["meno 39 secondi, 90%, massimo"]
    assert e.key(M, True).phrases == ["meno 19 secondi, 2%, minimo"]


def test_s_says_stats():
    cpu = _cpu()
    assert Explorer([cpu]).key(S, False).phrases == [chart.stats_phrase(cpu, 0)]


def test_c_copies_text():
    cpu = _cpu()
    r = Explorer([cpu]).key(C, False)
    assert r.copy == chart.as_text(cpu) and r.phrases == ["Dati copiati"]


def test_minus_goes_to_ten_minutes():
    short, long = _cpu(), _cpu(step=10)
    e = Explorer([short], long_charts=[long])
    r = e.key(MINUS, False)
    assert r.phrases == [chart.summary_phrase(long, 0)] and "ultimi 10 minuti" in r.phrases[0]
    assert e.key(LEFT, False).phrases[0].startswith("meno 10 secondi")
    assert e.key(MINUS, False).phrases == [chart.summary_phrase(long, 0)]  # never silent
    assert e.key(PLUS, False).phrases == [chart.summary_phrase(short, 0)]
    assert Explorer([short]).key(MINUS, False).phrases == ["Solo 60 secondi per questo grafico"]


def test_r_asks_refresh_and_replace_keeps_relative_time():
    e = Explorer([_cpu()])
    e.key(PAGE_UP, False)
    e.key(LEFT, False)
    e.key(LEFT, False)  # 12 seconds ago
    assert e.key(R, False) == Reply(refresh=True)
    assert e.replace([_cpu([5] * 60)], None) == ["meno 12 secondi, 5%"]


def test_replace_clamps_to_the_new_length():
    e = Explorer([_cpu()])
    e.key(HOME, False)
    assert e.replace([_cpu([1, 2, 3])], None) == ["meno 2 secondi, 1%, minimo"]


def test_replace_keeps_the_series():
    e = Explorer([_net()])
    e.key(DOWN, False)
    e.replace([_net()], None)
    assert e.key(UP, False).phrases == ["Invio, adesso, 0 Kbps"]


def test_escape_leaves():
    assert Explorer([_cpu()]).key(ESC, False) == Reply(leave=True, phrases=["Esplorazione del grafico chiusa"])


def test_few_points():
    e = Explorer([_cpu([1, 5, 3])])
    assert e.key(HOME, False).phrases == ["meno 2 secondi, 1%, minimo"]
    assert e.key(PAGE_DOWN, False).phrases == ["adesso, 3%"]
    assert e.key(PAGE_UP, False).phrases == ["meno 2 secondi, 1%, minimo"]
    assert e.key(PAGE_UP, False).phrases == ["Inizio"]
    assert e.key(END, False).phrases == ["adesso, 3%"]
    assert e.key(RIGHT, False).phrases == ["Adesso"]


def test_chart_without_data_says_so():
    empty = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [])])
    cpu = _cpu()
    e = Explorer([cpu, empty, cpu])
    assert e.key(TAB, False).phrases == ["Grillo non misura questo grafico"]
    assert e.key(LEFT, False).phrases == ["Grillo non misura questo grafico"]
    assert e.key(TAB, False).phrases == [chart.summary_phrase(cpu, 0)]
    assert Explorer([empty]).opening() == ["Grillo non misura questo grafico"]


def test_unknown_key_is_silent():
    assert Explorer([_cpu()]).key(0x41, False) == Reply()


def test_pure_module_has_no_windows_imports():
    source = Path(chart_mode.__file__).read_text(encoding="utf-8")
    imports = [l for l in source.splitlines() if l.startswith(("import ", "from "))]
    assert not any(w in l for l in imports for w in ("ctypes", "keys", "win32", "comtypes"))


def _mixed():
    return Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [0.0] * 60), Series("Ricezione", "bps", [])])


def test_empty_series_among_full_ones_does_not_crash():
    e = Explorer([_mixed()])
    assert e.key(DOWN, False).phrases == ["Grillo non misura questo grafico"]
    for vk in (LEFT, RIGHT, HOME, END, PAGE_UP, M, S):
        assert e.key(vk, False).phrases == ["Grillo non misura questo grafico"]
    assert e.key(UP, False).phrases == ["Invio, adesso, 0 Kbps"]


def test_opening_on_an_empty_first_series():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", []), Series("Ricezione", "bps", [0.0] * 60)])
    e = Explorer([c])
    assert e.opening() == ["Grillo non misura questo grafico"]
    assert e.key(DOWN, False).phrases == ["Ricezione, adesso, 0 Kbps"]


def test_no_charts_and_seriesless_chart():
    for e in (Explorer([]), Explorer([Chart("X", "misurato", False, 1, [])])):
        assert e.opening() == ["Grillo non misura questo grafico"]
        for vk in (LEFT, DOWN, UP, S, M, HOME):
            assert e.key(vk, False).phrases == ["Grillo non misura questo grafico"]
        assert e.key(C, False).copy is not None
        assert e.key(ESC, False).leave
        assert e.replace([], None) == ["Grillo non misura questo grafico"]


def test_extreme_of_an_all_none_series():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [None, None])])
    assert Explorer([c]).key(M, False).phrases == ["Grillo non misura questo grafico"]


def test_replace_without_long_history_goes_back_to_now():
    e = Explorer([_cpu()], long_charts=[_cpu(step=10)])
    e.key(MINUS, False)
    e.key(PAGE_UP, False)
    assert e.replace([_cpu([5] * 60)], None) == ["adesso, 5%"]


def test_long_charts_of_another_length_are_ignored():
    e = Explorer([_cpu()], long_charts=[])
    assert e.key(MINUS, False).phrases == ["Solo 60 secondi per questo grafico"]
    e = Explorer([_cpu()], long_charts=[_cpu(step=10)])
    e.replace([_cpu(), _cpu()], [_cpu(step=10)])
    assert e.key(MINUS, False).phrases == ["Solo 60 secondi per questo grafico"]


def test_tab_passes_through_a_seriesless_chart():
    cpu, net = _cpu(), _net()
    e = Explorer([cpu, Chart("X", "misurato", False, 1, []), net])
    assert e.key(TAB, False).phrases == ["Grillo non misura questo grafico"]
    assert e.key(LEFT, False).phrases == ["Grillo non misura questo grafico"]
    assert e.key(TAB, False).phrases == [chart.summary_phrase(net, 0)]
    assert e.key(TAB, True).phrases == ["Grillo non misura questo grafico"]
    assert e.key(MINUS, False).phrases == ["Solo 60 secondi per questo grafico"]



def test_r_refreshes_in_every_state_and_data_arriving_later_is_spoken():
    seriesless = Chart("X", "misurato", False, 1, [])
    for e in (Explorer([]), Explorer([seriesless]), Explorer([_mixed()])):
        e.key(DOWN, False)
        assert e.key(R, False) == Reply(refresh=True)
    e = Explorer([])
    assert e.key(R, False) == Reply(refresh=True)
    cpu = _cpu()
    assert e.replace([cpu], None) == [chart.summary_phrase(cpu, 0), "adesso, 59%, massimo"]


def test_has_data_needs_one_value_somewhere():
    empty = Chart("CPU", "misurato", False, 1.0, [Series("CPU", "%", [], 100.0)])
    nones = Chart("Rete", "misurato", False, 1.0, [Series("Invio", "bps", [None, None], None),
                                                   Series("Ricezione", "bps", [None, 5.0], None)])
    assert not chart_mode.has_data([])
    assert not chart_mode.has_data([empty, Chart("GPU", "misurato", False, 1.0, [])])
    assert not chart_mode.has_data([empty, Chart("Rete", "misurato", False, 1.0,
                                                 [Series("Invio", "bps", [None], None)])])
    assert chart_mode.has_data([empty, nones])
