# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei gesti del touchpad: sequenze di quadri sintetici (y cresce verso il basso)."""

import math

from grillo import gesti
from grillo.gesti import Gesti


def nuovo():
    emessi = []
    return Gesti(emessi.append), emessi


def due_dita(angolo_gradi, centro=(0.5, 0.5), raggio=0.15):
    a = math.radians(angolo_gradi)
    cx, cy = centro
    return {1: (cx - raggio * math.cos(a), cy - raggio * math.sin(a)),
            2: (cx + raggio * math.cos(a), cy + raggio * math.sin(a))}


def ruota(g, da, a, t0=0.0, passo=1.0, dt=0.01):
    """Ruota in piccoli passi da `da` a `a` gradi; restituisce il tempo raggiunto."""
    t = t0
    n = max(1, int(abs(a - da) / passo))
    for i in range(n + 1):
        g.quadro(due_dita(da + (a - da) * i / n), t)
        t += dt
    return t


def un_dito(g, p0, p1, t0=0.0, durata=0.5, quadri=20):
    for i in range(quadri + 1):
        f = i / quadri
        g.quadro({1: (p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)},
                 t0 + durata * f)
    g.quadro({}, t0 + durata + 0.01)


def tocco(g, t0, pos=(0.5, 0.5), durata=0.1):
    g.quadro({1: pos}, t0)
    g.quadro({1: pos}, t0 + durata / 2)
    g.quadro({}, t0 + durata)


def test_rotazione_due_dita_90_gradi_oraria_fa_tre_passi():
    g, e = nuovo()
    t = ruota(g, 0, 90)
    g.quadro({}, t)
    assert e == ["gira+"] * 3


def test_rotazione_antioraria_fa_passi_negativi():
    g, e = nuovo()
    t = ruota(g, 0, -65)
    g.quadro({}, t)
    assert e == ["gira-"] * 2


def test_rotazione_attraversa_il_salto_di_180_gradi():
    g, e = nuovo()
    t = ruota(g, 160, 250)
    g.quadro({}, t)
    assert e == ["gira+"] * 3


def test_i_passi_si_emettono_durante_il_gesto():
    g, e = nuovo()
    ruota(g, 0, 65)
    assert e == ["gira+"] * 2


def test_due_dita_che_scorrono_insieme_non_girano():
    g, e = nuovo()
    t = 0.0
    for i in range(41):
        y = 0.2 + 0.6 * i / 40
        g.quadro({1: (0.4, y), 2: (0.6, y)}, t)
        t += 0.01
    g.quadro({}, t)
    assert e == []


def test_due_dita_che_scorrono_di_lato_non_girano():
    g, e = nuovo()
    t = 0.0
    for i in range(41):
        x = 0.1 + 0.6 * i / 40
        g.quadro({1: (x, 0.4), 2: (x, 0.6)}, t)
        t += 0.01
    g.quadro({}, t)
    assert e == []


def test_rotazione_lenta_sotto_soglia_non_fa_niente():
    g, e = nuovo()
    t = ruota(g, 0, 20)
    g.quadro({}, t)
    assert e == []
    assert gesti.PASSO_GRADI > 20


def test_rotazione_lenta_non_diventa_tocco_ne_scorrimento():
    g, e = nuovo()
    t = ruota(g, 0, 20, dt=0.05)
    g.quadro({}, t)
    g.tempo(t + 5)
    assert e == []


def test_un_dito_su_e_giu():
    g, e = nuovo()
    un_dito(g, (0.5, 0.7), (0.5, 0.3))
    assert e == ["su"]
    un_dito(g, (0.5, 0.3), (0.5, 0.7), t0=2.0)
    assert e == ["su", "giu"]


def test_un_dito_destra_e_sinistra():
    g, e = nuovo()
    un_dito(g, (0.2, 0.5), (0.7, 0.5))
    un_dito(g, (0.7, 0.5), (0.2, 0.5), t0=2.0)
    assert e == ["destra", "sinistra"]


def test_scorrimento_corto_non_emette():
    g, e = nuovo()
    un_dito(g, (0.5, 0.5), (0.5, 0.5 - gesti.SCORRI_MIN / 2))
    g.tempo(10)
    assert e == []


def test_scorrimento_diagonale_vince_l_asse_dominante():
    g, e = nuovo()
    un_dito(g, (0.3, 0.7), (0.5, 0.2))
    assert e == ["su"]


def test_due_dita_parallele_non_diventano_scorrimento_a_un_dito():
    g, e = nuovo()
    t = 0.0
    for i in range(21):
        y = 0.7 - 0.4 * i / 20
        g.quadro({1: (0.4, y), 2: (0.6, y)}, t)
        t += 0.01
    # si solleva prima un dito, l'altro resta da solo
    for i in range(10):
        g.quadro({1: (0.4, 0.3 - 0.02 * i)}, t)
        t += 0.01
    g.quadro({}, t)
    assert e == []


def test_doppio_tocco():
    g, e = nuovo()
    tocco(g, 0.0)
    assert e == []
    tocco(g, 0.2)
    assert e == ["doppio_tocco"]


def test_tocco_singolo_da_solo_non_emette():
    g, e = nuovo()
    tocco(g, 0.0)
    assert g.scadenza() is not None
    g.tempo(1.0)
    assert e == []
    assert g.scadenza() is None


def test_due_tocchi_troppo_distanti_non_sono_doppio():
    g, e = nuovo()
    tocco(g, 0.0)
    tocco(g, 0.1 + gesti.DOPPIO_S + 0.2)
    assert e == []


def test_tocco_scaduto_con_tempo_e_poi_un_altro_non_fa_doppio():
    g, e = nuovo()
    tocco(g, 0.0)
    g.tempo(g.scadenza() + 0.001)
    tocco(g, 0.3)
    assert e == []


def test_terzo_tocco_dopo_doppio_non_fa_un_altro_doppio():
    g, e = nuovo()
    tocco(g, 0.0)
    tocco(g, 0.2)
    tocco(g, 0.4)
    assert e == ["doppio_tocco"]


def test_scorrimento_tra_due_tocchi_annulla_il_doppio():
    g, e = nuovo()
    tocco(g, 0.0)
    un_dito(g, (0.5, 0.7), (0.5, 0.3), t0=0.15, durata=0.1)
    tocco(g, 0.3)
    assert "doppio_tocco" not in e


def test_un_tocco_non_emette_mai_uno_scorrimento():
    g, e = nuovo()
    tocco(g, 0.0)
    g.tempo(5.0)
    assert e == []


def test_tocco_con_due_dita():
    g, e = nuovo()
    g.quadro({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.0)
    g.quadro({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.05)
    g.quadro({}, 0.1)
    assert e == ["tocco_due"]


def test_tocco_con_due_dita_lungo_non_conta():
    g, e = nuovo()
    g.quadro({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.0)
    g.quadro({1: (0.4, 0.5), 2: (0.6, 0.5)}, 1.0)
    g.quadro({}, 1.1)
    assert e == []


def test_tre_dita_si_ignorano_fino_al_sollevamento():
    g, e = nuovo()
    g.quadro({1: (0.3, 0.5), 2: (0.5, 0.5)}, 0.0)
    t = 0.01
    for i in range(60):
        a = math.radians(i * 3)
        g.quadro({1: (0.3, 0.5), 2: (0.5 + 0.1 * math.cos(a), 0.5 + 0.1 * math.sin(a)),
                  3: (0.7, 0.5)}, t)
        t += 0.01
    g.quadro({1: (0.3, 0.5), 2: (0.5, 0.5)}, t)
    g.quadro({1: (0.3, 0.2)}, t + 0.01)
    g.quadro({}, t + 0.02)
    assert e == []


def test_dopo_tre_dita_il_tocco_successivo_funziona():
    g, e = nuovo()
    g.quadro({1: (0.3, 0.5), 2: (0.5, 0.5), 3: (0.7, 0.5)}, 0.0)
    g.quadro({}, 0.1)
    g.quadro({1: (0.4, 0.5), 2: (0.6, 0.5)}, 1.0)
    g.quadro({}, 1.1)
    assert e == ["tocco_due"]


def test_rotazione_e_scorrimento_non_vengono_dallo_stesso_tocco():
    g, e = nuovo()
    t = ruota(g, 0, 70)
    # un dito si solleva, l'altro scorre in su
    for i in range(20):
        g.quadro({1: (0.5, 0.7 - 0.02 * i)}, t)
        t += 0.01
    g.quadro({}, t)
    assert e == ["gira+"] * 2


def test_dopo_la_rotazione_un_nuovo_tocco_riparte_da_zero():
    g, e = nuovo()
    t = ruota(g, 0, 40)
    g.quadro({}, t)
    t = ruota(g, 0, 20, t0=t + 1)
    g.quadro({}, t)
    assert e == ["gira+"]


def test_nessun_dito_non_fa_niente():
    g, e = nuovo()
    g.quadro({}, 0.0)
    g.tempo(1.0)
    assert e == []
    assert g.scadenza() is None


def test_tocco_breve_che_ha_girato_non_e_anche_tocco_due():
    # Due dita vicine che girano svelte: un passo del rotore, poi il sollevamento non zittisce la voce.
    g, e = nuovo()
    t = 0.0
    for i in range(36):
        g.quadro(due_dita(i, raggio=0.02), t)
        t += 0.005
    g.quadro({}, t)
    assert e == ["gira+"]


def test_tocco_senza_quadri_da_troppo_si_chiude_da_se():
    # Il quadro vuoto si è perso: il tocco si chiude e il prossimo riparte da capo.
    g, e = nuovo()
    g.quadro({1: (0.5, 0.8)}, 0.0)
    g.quadro({1: (0.5, 0.3)}, 0.2)
    assert g.scadenza() == 0.2 + gesti.SENZA_QUADRI_S   # il lettore si sveglia per chiuderlo
    g.tempo(0.2 + gesti.SENZA_QUADRI_S / 2)
    assert e == []
    g.tempo(0.2 + gesti.SENZA_QUADRI_S + 0.01)
    assert e == ["su"]
    tocco(g, 5.0)
    tocco(g, 5.2)
    assert e == ["su", "doppio_tocco"]
