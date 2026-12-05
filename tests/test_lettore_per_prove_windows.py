# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettore.per_prove: il lettore vero con tutto il suo stato, ma senza thread, ganci, voce né dispositivi.
È quello di conftest.lettore_finto: un campo nuovo del lettore arriva da sé anche nelle prove."""

import sys
import threading
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class Voce:
    def __init__(self):
        self.detto = []

    def di(self, testo, *a, **k):
        self.detto.append(testo)


def test_per_prove_non_avvia_niente(impostazioni_tmp):
    from grillo import lettore

    prima = threading.active_count()
    l = lettore.Lettore.per_prove(Voce())
    assert threading.active_count() == prima
    assert l.tasti is None and l.java is None and l.barre is None and l.canale is None


def test_per_prove_ha_lo_stato_del_lettore(impostazioni_tmp):
    from grillo import lettore

    l = lettore.Lettore.per_prove(Voce())
    assert l._q.empty() and not l.chiuso.is_set() and l.modulo is l.moduli.predefinito
    assert l.rotore is not None and l._scrittura is not None and l._mappa_barra is not None
    assert (l._richiesta, l._gen_finestra, l._ultimo, l._riga) == (0, 0, None, None)


def test_per_prove_non_guarda_cosa_c_e_in_primo_piano(impostazioni_tmp):
    from grillo import lettore

    l = lettore.Lettore.per_prove(Voce())
    console = {"classe": "", "tipo": 50030}
    assert l.moduli.per(console, 1).nome == "predefinito"


def test_con_il_lettore_per_prove_i_comandi_funzionano(impostazioni_tmp, language):
    from grillo import lettore
    from grillo.i18n import _

    l = lettore.Lettore.per_prove(Voce())
    l.web = SimpleNamespace(indice=None, scrittura=False, dentro=False)
    l.leggi_ora()
    assert l.voce.detto and l.voce.detto[0].startswith(_("It is {hour}:{minute:02d}, {weekday} {month} {day}")
                                                       .split("{")[0])
    if language == "it":
        assert l.voce.detto[0].startswith("Sono le")
