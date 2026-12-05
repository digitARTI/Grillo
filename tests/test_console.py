# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle regole della console che non dipendono da Windows: quali righe sono nuove, il tetto sugli
output lunghi, il raccoglitore delle raffiche (grillo/moduli/console.py)."""

from grillo.moduli.console import OLTRE, Raccoglitore, da_dire, righe_nuove

P = "C:\\Windows\\System32>"


def test_scrivere_sul_prompt_non_e_output():
    assert righe_nuove([P + "ech"], [P + "echo"], cursore=0) == []
    assert righe_nuove([P + "echo"], [P + "ech"], cursore=0) == []          # Backspace


def test_il_risultato_e_il_prompt_nuovo_sono_output():
    assert righe_nuove([P + "echo ciao"], [P + "echo ciao", "ciao", P], cursore=2) == ["ciao", P]


def test_lo_schermo_che_scorre_dice_solo_le_righe_arrivate():
    prima = [f"riga {i}" for i in range(30)]
    assert righe_nuove(prima, prima[3:] + ["a", "b", "c"], cursore=29) == ["a", "b", "c"]


def test_dopo_cls_non_si_dice_niente():
    # Dal testo è uguale a cancellare «cls» con Backspace: meglio un prompt non ripetuto che un eco sbagliato.
    assert righe_nuove([P + "cls"], [P], cursore=0) == []


def test_un_comando_senza_output_dice_il_prompt_nuovo():
    assert righe_nuove([P + "cd .."], [P + "cd ..", "C:\\Windows>"], cursore=1) == ["C:\\Windows>"]


def test_le_righe_vuote_sotto_il_cursore_non_contano():
    assert righe_nuove([P + "x"], [P + "x", "ok", P, "", "   ", ""], cursore=2) == ["ok", P]


def test_senza_cursore_si_tolgono_le_righe_vuote_in_fondo():
    assert righe_nuove([P + "x"], [P + "x", "ok", P, "", ""]) == ["ok", P]


def test_gli_spazi_in_fondo_alle_righe_non_contano():
    assert righe_nuove([P + "x"], [P + "x   ", "ok   ", P + " "], cursore=2) == ["ok", P]


def test_il_prompt_che_va_a_capo_scrivendo_non_e_output():
    # Le righe lette dalla console sono lunghe quanto la console (120): la riga piena prosegue sotto.
    lungo = P + "x" * 120
    sotto = lungo[120:].ljust(120)
    assert righe_nuove([lungo[:120]], [lungo[:120], sotto, " " * 120], cursore=1) == []
    assert righe_nuove([lungo[:120], lungo[120:]], [lungo[:120], (lungo[120:] + "y").ljust(120)], cursore=1) == []


def test_da_dire_sotto_e_sopra_la_soglia():
    assert da_dire(["a", "", " ", "b"]) == ["a", "b"]
    r = da_dire([str(i) for i in range(80)])
    assert r[0] == "altre 60 righe sopra" and r[1:] == [str(i) for i in range(60, 80)]
    assert da_dire([str(i) for i in range(50)]) == [str(i) for i in range(50)]   # 50 non supera la soglia


def test_il_raccoglitore_unisce_una_raffica_e_aspetta_la_calma():
    r = Raccoglitore()
    r.aggiungi(["a"], 0.0)
    r.aggiungi(["b"], 0.1)
    assert r.tempo(0.2) is None and r.tempo(0.26) == ["a", "b"] and r.tempo(0.5) is None


def test_con_l_output_che_non_si_ferma_si_legge_dopo_l_attesa_massima():
    r, lette = Raccoglitore(), []
    for i in range(20):                      # una riga ogni 0,06 s: la calma non arriva mai
        r.aggiungi([str(i)], i * 0.06)
        lette.append(r.tempo(i * 0.06))
    assert lette[17] == [str(i) for i in range(18)] and all(x is None for x in lette[:17])


def test_un_tasto_svuota_il_raccoglitore():
    r = Raccoglitore()
    r.aggiungi(["a"], 0.0)
    r.svuota()
    assert r.tempo(5.0) is None


def test_comando_scritto_veloce_e_invio_nella_stessa_lettura():
    # Tra una lettura e l'altra si è scritto il comando e premuto Invio: il comando non è output.
    assert righe_nuove([P], [P + "echo ciao", "ciao", P], cursore=2) == ["ciao", P]


def test_comando_scritto_veloce_con_lo_schermo_che_scorre():
    prima = [f"riga {i}" for i in range(29)] + [P]
    dopo = prima[2:-1] + [P + "dir", "a", "b", P]
    assert righe_nuove(prima, dopo, cursore=len(dopo) - 1) == ["a", "b", P]


def test_l_output_piu_lungo_dello_schermo_dice_che_sopra_ce_n_e_altro():
    prima = [f"riga {i}" for i in range(29)] + [P]
    dopo = [f"file {i}" for i in range(29)] + [P]
    assert righe_nuove(prima, dopo, cursore=29, segna_oltre=True) == [OLTRE, *dopo]
    assert righe_nuove(prima, dopo, cursore=29) == dopo                       # senza segno, come prima
    assert righe_nuove([P + "x"], [P + "x", "ok", P], cursore=2, segna_oltre=True) == ["ok", P]
