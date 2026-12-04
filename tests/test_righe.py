# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove di righe.py: la riga del cursore dentro un testo di più righe (girano ovunque)."""

from grillo import righe


def test_una_riga_sola_resta_com_e():
    assert righe.riga_al("Seconda riga qui\r", 3) == "Seconda riga qui\r"
    assert righe.riga_al("", 0) == ""


def test_in_un_testo_di_piu_righe_vale_quella_del_cursore():
    # l'area di testo di una pagina in Chrome: come «riga» arriva tutto il campo
    testo = "riga uno\nriga due\nriga tre"
    assert righe.riga_al(testo, 0) == "riga uno"
    assert righe.riga_al(testo, 8) == "riga uno"      # in fondo alla prima riga, prima dell'a capo
    assert righe.riga_al(testo, 9) == "riga due"      # all'inizio della seconda
    assert righe.riga_al(testo, 12) == "riga due"
    assert righe.riga_al(testo, len(testo)) == "riga tre"


def test_a_capo_di_windows_e_righe_vuote():
    assert righe.riga_al("uno\r\n\r\ntre", 5) == ""
    assert righe.riga_al("uno\r\ndue", 6) == "due"


def test_posizione_fuori_dal_testo_non_rompe():
    assert righe.riga_al("uno\ndue", 99) == "due" and righe.riga_al("uno\ndue", -3) == "uno"
