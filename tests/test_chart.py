# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The chart model, its statistics and the phrases that describe it (grillo/chart.py)."""

import pytest

from grillo import chart, i18n
from grillo.chart import Chart, Series


@pytest.fixture(autouse=True)
def _italian():
    i18n.set_language("it")
    yield
    i18n.set_language("it")


def test_stats_positions_and_mean():
    s = chart.stats([1, 5, None, 3])
    assert (s.minimum, s.minimum_at, s.maximum, s.maximum_at, s.last) == (1, 0, 5, 1, 3)
    assert s.mean == 3


def test_stats_empty_is_none():
    assert chart.stats([]) is None and chart.stats([None, None]) is None


def test_flat_series_is_stable():
    s = chart.stats([0.0] * 60)
    assert s.trend == "stable" and s.minimum == s.maximum == 0


def test_trend():
    assert chart.trend(list(range(60))) == "rising"
    assert chart.trend(list(range(60, 0, -1))) == "falling"
    assert chart.trend([10] * 56 + [90, 95, 92, 97]) == "spiky"
    assert chart.trend([10] * 57 + [90, 10, 95]) != "spiky"  # only two spikes


def test_non_flat_stable_trend():
    assert chart.trend([0, 50] + [20] * 58) == "stable"


def test_trend_of_fewer_than_two_points():
    assert chart.trend([]) == "stable" and chart.trend([5]) == "stable"


def test_units_like_task_manager():
    assert chart.format_value(48.4, "%") == "48%"
    assert chart.format_value(850_000, "bps") == "850 Kbps"
    assert chart.format_value(12_500_000, "bps") == "12,5 Mbps"
    assert chart.format_value(0, "bps") == "0 Kbps"
    assert chart.format_value(33_280, "B/s") == "32,5 KB/s"
    assert chart.format_value(1_572_864, "B/s") == "1,5 MB/s"
    assert chart.format_value(4.31, "GB") == "4,3 GB"
    assert chart.format_value(3_300_000, "bytes/s") == "3,3 MB/s"  # thousands, as Activity Monitor
    assert chart.format_value(1184, "/s") == "1184 al secondo"
    assert chart.format_value(None, "%") == "nessun dato"


def test_units_below_one_kbps_and_borders():
    assert chart.format_value(500, "bps") == "0 Kbps"
    assert chart.format_value(999_999, "bps") == "1 Mbps"
    assert chart.format_value(1_048_575, "B/s") == "1 MB/s"
    assert chart.format_value(1_023_999, "B/s") == "1000 KB/s"  # still reads below 1024 once rounded


def test_halves_round_up():
    assert chart.format_value(48.5, "%") == "49%"
    assert chart.format_value(0.5, "%") == "1%"
    assert chart.format_value(2.5, "GB") == "2,5 GB"


def test_decimal_separator_follows_the_language():
    i18n.set_language("en")
    assert chart.format_value(12_500_000, "bps") == "12.5 Mbps"


def test_when():
    assert chart.when(59, 60, 1) == "adesso"
    assert chart.when(46, 60, 1) == "meno 13 secondi"
    assert chart.when(58, 60, 1) == "meno 1 secondo"
    assert chart.when(0, 60, 10) == "meno 9 minuti e 50 secondi"
    assert chart.when(46, 60, None) == "punto 47 di 60"


def test_point_phrase_marks_extremes():
    c = Chart("CPU", "misurato", False, 1, [Series("Utilizzo", "%", [10, 85, 20])])
    assert chart.point_phrase(c, 0, 1) == "meno 1 secondo, 85%, massimo"
    assert chart.point_phrase(c, 0, 0) == "meno 2 secondi, 10%, minimo"
    assert chart.point_phrase(c, 0, 2) == "adesso, 20%"


def test_summary_phrase():
    c = Chart("GPU, 3D", "misurato", False, 1, [Series("3D", "%", [2] * 47 + [87] + [40] * 11 + [34])])
    p = chart.summary_phrase(c, 0)
    assert p.startswith("Grafico GPU, 3D, ultimi 60 secondi, valori misurati da Grillo. Adesso 34%")
    assert "massimo 87%, 12 secondi fa" in p


def test_summary_in_minutes():
    c = Chart("Disco", "misurato", False, 10, [Series("Lettura", "B/s", [0.0] * 60)])
    assert "ultimi 10 minuti" in chart.summary_phrase(c, 0)


def test_summary_approximate_says_circa():
    c = Chart("Rete", "pixel", True, None, [Series("linea 1", None, [10, 20])])
    assert "valori letti dal disegno, approssimati" in chart.summary_phrase(c, 0)
    assert "per cento dell'altezza" in chart.summary_phrase(c, 0)


def test_summary_without_data():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [None, None])])
    assert "nessun dato" in chart.summary_phrase(c, 0)


def test_stats_phrase():
    c = Chart("CPU", "misurato", False, 1, [Series("Utilizzo", "%", [10, 85, 20])])
    p = chart.stats_phrase(c, 0)
    assert "Minimo 10%" in p and "Massimo 85%" in p and "Media 38%" in p


def test_resample_from_the_end():
    # groups start from the end; the incomplete first group is dropped; None does not count in the mean
    assert chart.resample(list(range(25)), 10) == ([9.5, 19.5], [14, 24])
    assert chart.resample([None] * 10, 10) == ([None], [None])


def test_as_text():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [0, 8000]), Series("Ricezione", "bps", [0, 0])])
    assert chart.as_text(c).splitlines() == ["\tInvio\tRicezione", "meno 1 secondo\t0 Kbps\t0 Kbps",
                                             "adesso\t8 Kbps\t0 Kbps"]


def test_resample_rejects_a_bad_factor():
    with pytest.raises(ValueError):
        chart.resample([1, 2, 3], 0)


def test_stats_phrase_without_data():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [None, None])])
    assert chart.stats_phrase(c, 0) == "nessun dato"


def test_point_phrase_on_a_gap():
    c = Chart("CPU", "misurato", False, 1, [Series("Utilizzo", "%", [10, None, 20])])
    assert chart.point_phrase(c, 0, 1) == "meno 1 secondo, nessun dato"


def test_peak_is_said_when_it_is_well_above_the_value():
    s = Series("CPU", "%", [10.0, 40.0, 20.0], 100.0, peaks=[12.0, 95.0, 21.0])
    c = Chart("CPU", "misurato", False, 10, [s])
    assert chart.point_phrase(c, 0, 1).endswith(", massimo, punta 95%")
    assert "punta" not in chart.point_phrase(c, 0, 0)  # 2 above a range of 30: under 10%
    assert "punta" not in chart.point_phrase(c, 0, 2)


def test_no_peaks_no_peak_phrase_and_no_column():
    c = Chart("CPU", "misurato", False, 1, [Series("CPU", "%", [1.0, 2.0])])
    assert "punta" not in chart.point_phrase(c, 0, 1)
    assert chart.as_text(c).splitlines()[0] == "\tCPU"


def test_as_text_has_a_peak_column():
    c = Chart("CPU", "misurato", False, 10, [Series("CPU", "%", [10.0, 20.0], 100.0, peaks=[15.0, 90.0])])
    lines = chart.as_text(c).splitlines()
    assert lines[0] == "\tCPU\tCPU (punta)"
    assert lines[2].endswith("20%\t90%")


# A line whose minimum and maximum are said the same is flat for whoever listens: no trend, no extremes,
# no peak (seen live: memory "minimum 4.5 GB, maximum 4.5 GB, rising", disk "maximum 0%, 27 seconds ago").
FLAT_GB = [4.52, 4.48, 4.51, 4.53, 4.54]


def test_summary_of_a_line_flat_as_said():
    c = Chart("Utilizzo memoria", "misurato", False, 1, [Series("Utilizzo memoria", "GB", FLAT_GB)])
    assert chart.summary_phrase(c, 0) == ("Grafico Utilizzo memoria, ultimi 5 secondi, valori misurati da Grillo. "
                                          "Sempre 4,5 GB")


def test_stats_of_a_line_flat_as_said():
    c = Chart("Disco", "misurato", False, 1, [Series("Tempo di attività", "%", [0.0, 0.01, 0.0, 0.02], 100.0)])
    assert chart.stats_phrase(c, 0) == "Sempre 0%."


def test_flat_as_said_has_no_extremes_and_no_peak():
    c = Chart("Utilizzo memoria", "misurato", False, 1, [Series("Utilizzo memoria", "GB", FLAT_GB)])
    assert chart.point_phrase(c, 0, 4) == "adesso, 4,5 GB"
    s = Series("Disco", "%", [0.0, 0.01], 100.0, peaks=[0.0, 0.04])
    assert chart.point_phrase(Chart("Disco", "misurato", False, 10, [s]), 0, 1) == "adesso, 0%"



def test_a_flat_line_of_means_with_real_peaks_is_not_flat():
    # 10 minutes view: means all said "0 Kbps", but bursts up to 9 Kbps inside them: the peaks are said
    s = Series("Invio", "bps", [200.0, 300.0, 250.0], None, peaks=[900.0, 9000.0, 600.0])
    c = Chart("Rete", "misurato", False, 10, [s])
    assert "Sempre" not in chart.summary_phrase(c, 0)
    assert "Sempre" not in chart.stats_phrase(c, 0)
    assert chart.point_phrase(c, 0, 1).endswith("punta 9 Kbps")
    # peaks said the same as the values: still flat
    s = Series("Invio", "bps", [200.0, 300.0], None, peaks=[400.0, 900.0])
    assert chart.stats_phrase(Chart("Rete", "misurato", False, 10, [s]), 0) == "Sempre 0 Kbps."


def test_stats_phrase_says_now_first():
    c = Chart("CPU", "misurato", False, 1, [Series("Utilizzo", "%", [10, 85, 20])])
    assert chart.stats_phrase(c, 0).startswith("Adesso 20%. Minimo 10%, ")
    i18n.set_language("en")
    assert chart.stats_phrase(c, 0).startswith("Now 20%. Minimum 10%, ")
