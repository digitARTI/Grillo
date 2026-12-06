# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle regole della console che non dipendono da Windows: quali righe sono nuove, il tetto sugli
output lunghi, il raccoglitore delle raffiche (grillo/moduli/console.py)."""

from grillo.i18n import ngettext
from grillo.moduli.console import Raccoglitore, da_dire, oltre, righe_nuove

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


def test_da_dire_sotto_e_sopra_la_soglia(language):
    assert da_dire(["a", "", " ", "b"]) == ["a", "b"]
    r = da_dire([str(i) for i in range(80)])
    assert r[0] == ngettext("{n} more line above", "{n} more lines above", 60).format(n=60)
    assert r[1:] == [str(i) for i in range(60, 80)]
    if language == "it":
        assert r[0] == "altre 60 righe sopra"
    assert da_dire([str(i) for i in range(50)]) == [str(i) for i in range(50)]   # 50 non supera la soglia


def test_il_raccoglitore_unisce_una_raffica_e_aspetta_la_calma():
    r = Raccoglitore()
    r.aggiungi(["a"], 0.0)
    r.aggiungi(["b"], 0.1)
    assert r.ready_lines(0.2) is None and r.ready_lines(0.26) == ["a", "b"] and r.ready_lines(0.5) is None


def test_con_l_output_che_non_si_ferma_si_legge_dopo_l_attesa_massima():
    r, lette = Raccoglitore(), []
    for i in range(20):                      # una riga ogni 0,06 s: la calma non arriva mai
        r.aggiungi([str(i)], i * 0.06)
        lette.append(r.ready_lines(i * 0.06))
    assert lette[17] == [str(i) for i in range(18)] and all(x is None for x in lette[:17])


def test_un_tasto_svuota_il_raccoglitore():
    r = Raccoglitore()
    r.aggiungi(["a"], 0.0)
    r.svuota()
    assert r.ready_lines(5.0) is None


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
    assert righe_nuove(prima, dopo, cursore=29, segna_oltre=True) == [oltre(), *dopo]
    assert righe_nuove(prima, dopo, cursore=29) == dopo                       # senza segno, come prima
    assert righe_nuove([P + "x"], [P + "x", "ok", P], cursore=2, segna_oltre=True) == ["ok", P]



# --- dalla revisione finale: il prompt di prima si ritrova, e finché il cursore ci resta non c'è output --------

L = 40  # larghezza della console nelle prove: le righe lette sono riempite di spazi fino a qui


def schermo(*righe):
    return [r.ljust(L) for r in righe]


def pieno(n=29):
    return [f"riga {i}" for i in range(n)]


def test_richiamare_un_comando_con_le_frecce_non_e_output():
    prima = schermo(*pieno(), P + "dir")
    dopo = schermo(*pieno(), P + "cd foo")
    assert righe_nuove(prima, dopo, cursore=29, segna_oltre=True) == []


def test_correggere_in_mezzo_alla_riga_non_e_output():
    assert righe_nuove(schermo(P + "dir"), schermo(P + "dXir"), cursore=0, segna_oltre=True) == []


def test_cancellare_la_parte_andata_a_capo_non_e_output():
    lungo = (P + "x" * 40)
    prima = schermo(*pieno(5), lungo[:L], lungo[L:])
    dopo = schermo(*pieno(5), lungo[:L - 3], "")
    assert righe_nuove(prima, dopo, cursore=5, segna_oltre=True) == []


def test_andare_a_capo_scrivendo_con_lo_schermo_pieno_non_e_output():
    lungo = P + "y" * 40
    prima = schermo(*pieno(29), lungo[:L - 1])
    dopo = schermo(*pieno(29)[1:], lungo[:L], lungo[L:])     # il prompt va a capo: lo schermo scorre di uno
    assert righe_nuove(prima, dopo, cursore=29, segna_oltre=True) == []


def test_incollare_oltre_il_bordo_prima_della_lettura_non_e_output():
    lungo = P + "z" * 50
    prima = schermo(*pieno(5), P)
    dopo = schermo(*pieno(5), lungo[:L], lungo[L:])
    assert righe_nuove(prima, dopo, cursore=6, segna_oltre=True) == []


def test_cls_su_uno_schermo_pieno_non_dice_niente():
    assert righe_nuove(schermo(*pieno(), P + "cls"), schermo(P), cursore=0, segna_oltre=True) == []


def test_output_dopo_un_comando_su_uno_schermo_con_righe_riempite():
    prima = schermo(*pieno(5), P + "echo ciao")
    dopo = schermo(*pieno(5), P + "echo ciao", "ciao", P, "", "")
    assert righe_nuove(prima, dopo, cursore=7, segna_oltre=True) == ["ciao", P]


def test_output_che_scavalca_lo_schermo_su_righe_riempite():
    prima = schermo(*pieno(), P + "dir")
    dopo = schermo(*[f"file {i}" for i in range(29)], P)
    assert righe_nuove(prima, dopo, cursore=29, segna_oltre=True) == [oltre(), *[f"file {i}" for i in range(29)], P]


def test_una_riga_spezzata_tra_due_pezzi_si_ricompone():
    # Windows Terminal può spezzare una riga tra un avviso e l'altro.
    r = Raccoglitore()
    r.aggiungi_testo("vgasys.fon\nvga", 0.0)
    r.aggiungi_testo("syse.fon\nvgasysg.fon\n", 0.05)
    assert r.ready_lines(0.3) == ["vgasys.fon", "vgasyse.fon", "vgasysg.fon"]


def test_l_ultimo_pezzo_senza_a_capo_si_dice_lo_stesso():
    r = Raccoglitore()
    r.aggiungi_testo("ciao\nC:\\>", 0.0)
    assert r.ready_lines(0.3) == ["ciao", "C:\\>"]


def test_svuotare_butta_anche_il_pezzo_a_meta():
    r = Raccoglitore()
    r.aggiungi_testo("mez", 0.0)
    r.svuota()
    r.aggiungi_testo("zo\n", 1.0)
    assert r.ready_lines(2.0) == ["zo"]
