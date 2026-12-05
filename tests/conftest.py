# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Attrezzi comuni ai test del lettore: impostazioni su file temporanei e un Lettore finto.

Le fixture che toccano lettore.py servono Windows: altrove, chi le usa si salta insieme al suo file.
"""

import importlib
import json
import os
import sys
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


def importa_o_salta(nome: str, minversion: str | None = None, reason: str | None = None):
    """Come pytest.importorskip, ma solo per le librerie esterne: se a non caricarsi è un modulo di Grillo
    (un nome sbagliato, un import rotto) la prova fallisce invece di saltare. Su GitHub le prove girano
    senza PySide6 e il programma di NVDA, e quelle si devono saltare; un errore dentro Grillo no."""
    try:
        return importlib.import_module(nome)
    except ImportError as e:
        if (e.name or "").split(".")[0] == "grillo":
            raise
        pytest.skip(reason or f"non si carica {nome!r}: {e}", allow_module_level=True)


if sys.platform == "win32":
    # Le prove usano pytest.importorskip in tanti posti: su Windows vale la regola qui sopra. Altrove i
    # moduli di Windows non si caricano per niente, e le prove di Windows si saltano già da sole.
    pytest.importorskip = importa_o_salta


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
    """Il lettore vero senza avviare niente (Lettore.per_prove): voce finta, nessun canale, nessuna pagina
    web davanti, impostazioni di prova. I campi del lettore sono quelli veri: uno nuovo arriva da sé."""
    lettore = pytest.importorskip("grillo.lettore")
    l = lettore.Lettore.per_prove(_VoceFinta())
    l.inviati = []
    l.web = SimpleNamespace(indice=None, scrittura=False, dentro=False)  # nessuna pagina web davanti
    return l
