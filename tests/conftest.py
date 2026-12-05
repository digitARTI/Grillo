# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Attrezzi comuni ai test del lettore: impostazioni su file temporanei e un Lettore finto.

Le fixture che toccano lettore.py servono Windows: altrove, chi le usa si salta insieme al suo file.
"""

import json
import os
from types import SimpleNamespace

import pytest

# Le prove parlano italiano, prima di ogni import di grillo: le asserzioni sui messaggi italiani
# restano una guardia della traduzione (grillo/i18n.py).
os.environ["GRILLO_LANGUAGE"] = "it"


@pytest.fixture(params=("it", "en"))
def language(request, monkeypatch):
    """Esegue la prova una volta in italiano e una in inglese («it», «en»): la lingua vale per tutto Grillo
    (variabile d'ambiente e i18n.set_language) e alla fine torna l'italiano, come per le altre prove.
    Le asserzioni sui testi detti confrontano con `_("msgid inglese")`, che dà il testo giusto in entrambe;
    qualche asserzione con l'italiano scritto per esteso, solo con `language == "it"`, fa da ancora: un
    catalogo rotto non passa in silenzio."""
    from grillo import i18n

    monkeypatch.setenv("GRILLO_LANGUAGE", request.param)
    i18n.set_language(request.param)
    try:
        yield request.param
    finally:
        i18n.set_language("it")


@pytest.fixture
def impostazioni_tmp(tmp_path, monkeypatch):
    """Impostazioni vere, ma su file in tmp_path (GRILLO_IMPOSTAZIONI e GRILLO_CRITERI): niente
    criteri e niente file dell'utente, né variabili d'ambiente che spostino i valori."""
    from grillo import impostazioni

    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    for imp in impostazioni.SCHEMA.values():
        for nome in imp.env:
            monkeypatch.delenv(nome, raising=False)
    nuove = impostazioni._apri()
    monkeypatch.setattr(impostazioni, "IMPOSTAZIONI", nuove)
    return nuove


@pytest.fixture
def criteri_bloccano_velocita(tmp_path, impostazioni_tmp):
    """I criteri dell'IT fissano la velocità a 3."""
    (tmp_path / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.velocita": 3}}), encoding="utf-8")
    impostazioni_tmp.ricarica()
    return impostazioni_tmp


class _VoceFinta:
    """Quanto basta della Voce: dice in una lista, e velocità e volume si cambiano come nella vera."""

    def __init__(self):
        from grillo.parlato import Voce

        self._Voce = Voce
        self.detto = []
        self.velocita = 3
        self.volume = 100
        self.attiva = True
        self._frasi_corte = []
        self._da_preparare = []

    def di(self, testo, *args, **kw):
        self.detto.append(testo)

    def _sveglia(self):
        pass

    def taci(self):
        self.taciuta = True

    def generazione(self):
        return 0

    def cambia_velocita(self, passo):
        return self._Voce.cambia_velocita(self, passo)

    def cambia_volume(self, passo):
        return self._Voce.cambia_volume(self, passo)


class _DisplayFinto:
    """Una barra braille di 20 celle che ricorda le righe scritte (vedi braille.Display)."""

    def __init__(self, celle=20):
        self.celle = celle
        self.scritte = []

    def scrivi(self, celle, cursore):
        assert len(celle) == self.celle  # la riga si scrive sempre intera, con gli spazi in fondo
        self.scritte.append(("".join(celle), cursore))

    @property
    def riga(self):
        return self.scritte[-1][0].rstrip()

    @property
    def cursore(self):
        return self.scritte[-1][1]


@pytest.fixture
def display_finto():
    return _DisplayFinto()


@pytest.fixture
def lettore_finto(impostazioni_tmp):
    """Un Lettore senza avviare niente: voce finta, nessun canale, eco come da impostazioni, rotore nuovo."""
    lettore = pytest.importorskip("grillo.lettore")
    from grillo.braille import Braille
    from grillo.rotore import Rotore

    l = lettore.Lettore.__new__(lettore.Lettore)
    l.voce = _VoceFinta()
    l.canale = None
    l.inviati = []
    l.eco_caratteri = impostazioni_tmp.valore("tastiera.eco_caratteri")
    l.eco_parole = impostazioni_tmp.valore("tastiera.eco_parole")
    l.rotore = Rotore()
    l.braille = Braille(None)  # nessuna barra: tiene lo stato e non mostra niente
    l.barre = None
    # I moduli per programma, senza guardare che cosa c'è in primo piano sul PC che fa le prove.
    from grillo.moduli import Registro

    l.moduli = Registro.di_serie(l, nome_finestra=lambda hwnd: "")
    l.modulo = l.moduli.predefinito
    from grillo import braille_tasti

    l._mappa_barra = braille_tasti.mappa(None, lettore._metodi_comandi())
    l._scrittura = braille_tasti.Scrittura(l._indietro)
    l._studio, l._intestazione, l._conferma = False, "", None
    l._eco, l._assistente = None, ("", 0.0)
    l._formattazione, l._formati = False, None
    l._barra_cursore = False
    l._riga = None
    l.web = SimpleNamespace(indice=None, scrittura=False, dentro=False)  # nessuna pagina web davanti
    l._ultimo = None
    return l
