# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della traduzione di riserva e della logica pura del driver HID (braille_traduci, braille_hid).

Girano ovunque: la parte di Windows (hid.dll, liblouis.dll) si prova in test_braille_bar_windows.py.
"""

from grillo import braille_hid as h
from grillo.braille_translate import UNKNOWN, choose, table_8_dots


def test_the_fallback_table_is_the_italian_8_dot_computer_braille():
    cells, since, a = table_8_dots("aA1 ?")
    assert cells == [0x01, 0x41, 0x21, 0x00, 0x22]   # a: 1; A: 1-7; 1: 1-6; spazio; ?: 2-6
    assert since == a == [0, 1, 2, 3, 4]


def test_the_fallback_table_lets_braille_characters_through_and_marks_the_unknown_ones():
    cells, _, _ = table_8_dots("⣿⠁\U0001F600")
    assert cells == [0xFF, 0x01, UNKNOWN]


def test_without_liblouis_the_fallback_table_is_used(tmp_path):
    translate, description = choose("it-it-comp8", tmp_path)  # cartella senza DLL
    assert translate is table_8_dots and "fallback" in description
    assert choose("grillo8")[0] is table_8_dots


def _cap(page, use, index, amount=1, collection=1, collection_usage=h.LINE):
    return {"pagina": page, "uso_min": use, "uso_max": use + amount - 1 if amount > 1 else use,
            "indice_min": index, "indice_max": index + amount - 1, "collezione": collection,
            "uso_collezione": collection_usage}


def test_the_descriptor_buttons_have_a_name_and_the_routing_keys_a_cell():
    caps = [
        _cap(h.PAGE, 0x201, 10, amount=8),                                   # punti 1-8
        _cap(h.PAGE, 0x21A, 20, amount=2),                                   # indietro, avanti
        _cap(h.PAGE, h.ROUTING_KEY, 30, amount=1, collection=5,
             collection_usage=h.ROUTING_1),
        _cap(h.PAGE, h.ROUTING_KEY, 31, amount=1, collection=5,
             collection_usage=h.ROUTING_1),
        _cap(0x09, 0x01, 40),                                                  # un pulsante fuori standard
    ]
    p = h.buttons(caps)
    assert p[10].name == "punto1" and p[17].name == "punto8"
    assert p[20].name == "indietro" and p[21].name == "avanti"
    # Windows dà le capacità in ordine inverso: la prima cella è quella che viene per ultima nell'elenco.
    assert {p[30].cell, p[31].cell} == {0, 1} and p[31].cell == 0
    assert p[40].name == "9:1"


def test_routing_keys_in_a_range_are_cells_in_a_row():
    p = h.buttons([_cap(h.PAGE, 0x100, 50, amount=40, collection=3, collection_usage=h.ROUTING_1)])
    assert [p[50 + i].cell for i in range(40)] == list(range(40))


def test_a_gesture_starts_at_the_first_release_and_contains_the_whole_combination():
    sig = {1: h.Button("spazio"), 2: h.Button("punto1"), 3: h.Button(None, 7)}
    a = h.Chords()
    assert a.report(frozenset({1}), sig) is None
    assert a.report(frozenset({1, 2}), sig) is None
    g = a.report(frozenset({1}), sig)   # si lascia punto1
    assert g == h.Gesture(frozenset({"spazio", "punto1"}))
    assert str(g) == "punto1+spazio"
    assert a.report(frozenset(), sig) is None   # il resto della stessa combinazione non conta
    assert a.report(frozenset({3}), sig) is None
    assert a.report(frozenset(), sig) == h.Gesture(frozenset(), (7,))


def test_the_cursor_is_dots_7_and_8_of_its_cell_when_on():
    assert h.with_cursor([0x01, 0x02], 1, True) == [0x01, 0xC2]
    assert h.with_cursor([0x01, 0x02], 1, False) == [0x01, 0x02]
    assert h.with_cursor([0x01, 0x02], None, True) == [0x01, 0x02]
    assert h.with_cursor([0x01, 0x02], 5, True) == [0x01, 0x02]


def test_the_hid_dll_structures_have_the_sizes_of_hidpi_h():
    import ctypes

    assert ctypes.sizeof(h.HIDP_BUTTON_CAPS) == 72
    assert ctypes.sizeof(h.HIDP_VALUE_CAPS) == 72
    assert ctypes.sizeof(h.HIDP_DATA) == 8
    assert ctypes.sizeof(h.HIDP_CAPS) == 64


def test_the_cells_of_a_multi_line_bar_go_line_by_line_in_their_reports():
    lines = [(1, 10, h.CELL_8, 4), (1, 11, h.CELL_8, 4), (2, 12, h.CELL_8, 4)]
    assert h.per_report(lines, list(range(1, 11))) == [
        (1, [(10, h.CELL_8, [1, 2, 3, 4]), (11, h.CELL_8, [5, 6, 7, 8])]),
        (2, [(12, h.CELL_8, [9, 10, 0, 0])]),                 # quello che manca resta vuoto
    ]
    assert h.per_report([(0, 1, h.CELL_6, 3)], [7, 7, 7, 7]) == [(0, [(1, h.CELL_6, [7, 7, 7])])]


def test_on_a_multi_line_bar_the_routing_key_cells_continue_from_one_line_to_the_next():
    caps = [_cap(h.PAGE, h.ROUTING_KEY, 200, amount=32, collection=9, collection_usage=h.ROUTING_1),
            _cap(h.PAGE, h.ROUTING_KEY, 100, amount=32, collection=8, collection_usage=h.ROUTING_1)]
    p = h.buttons(caps)   # Windows le dà al contrario: la riga 1 (collezione 8) è l'ultima dell'elenco
    assert p[100].cell == 0 and p[131].cell == 31
    assert p[200].cell == 32 and p[231].cell == 63


def test_the_bluetooth_address_of_an_output_port_and_nothing_for_input_ones():
    from grillo import braille_io

    output = r"BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&0002\7&1D2A3B4C&0&0007800C1234_C00000000"
    intake = r"BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&0000\7&1D2A&0&000000000000_00000000"
    assert braille_io.bluetooth_address(output) == "0007800C1234"
    assert braille_io.bluetooth_address(intake) is None
    assert braille_io.bluetooth_address(r"USB\VID_0403&PID_6001\A1") is None


def test_bluetooth_names_choose_the_right_driver():
    from grillo import braille_io, braille_vendors

    app_modules = braille_vendors.driver()
    for name, family in (("Esys 40", "Eurobraille"), ("Actilino AL123", "Help Tech"), ("VarioUltra 20", "Baum"),
                           ("Brailliant B 40", "HumanWare Brailliant"), ("Cuffie", None)):
        t = braille_io.Found("seriale", 0, 0, "COM3", name)
        t.bluetooth = True
        assert [m.NAME for m in braille_vendors.for_device(t, app_modules)] == ([family] if family else [])
