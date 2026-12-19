# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which keys of a page go to the reader (keys.quick_match): pure, the same on both systems."""

from grillo.keys import VK, quick_match

VK_H, VK_LEFT, VK_RIGHT = VK["h"], VK["sinistra"], VK["destra"]
Q = frozenset({(False, VK_H), (True, VK_LEFT), ("bare", VK_LEFT), ("bare", VK_RIGHT),
               ("word", VK_LEFT), ("word", VK_RIGHT)})


def test_plain_arrow_is_taken():
    assert quick_match(Q, False, False, False, VK_RIGHT, mac=True) == (False, False)


def test_shift_arrow_passes():
    assert quick_match(Q, False, False, True, VK_RIGHT, mac=True) is None


def test_option_arrow_is_word_on_mac():
    assert quick_match(Q, False, True, False, VK_RIGHT, mac=True) == (False, True)


def test_ctrl_arrow_passes_on_mac():
    assert quick_match(Q, True, False, False, VK_RIGHT, mac=True) is None


def test_ctrl_arrow_is_word_on_windows():
    assert quick_match(Q, True, False, False, VK_RIGHT, mac=False) == (False, True)


def test_alt_arrow_passes_on_windows():
    assert quick_match(Q, False, True, False, VK_RIGHT, mac=False) is None


def test_shift_option_arrow_passes():
    assert quick_match(Q, False, True, True, VK_RIGHT, mac=True) is None


def test_ctrl_alt_arrow_is_table():
    assert quick_match(Q, True, True, False, VK_LEFT, mac=False) == (True, False)


def test_shift_h_still_taken():
    assert quick_match(Q, False, False, True, VK_H, mac=True) == (False, False)
