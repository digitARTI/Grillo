# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Attrezzi comuni ai test del lettore: impostazioni su file temporanei e un Lettore finto.

Le fixture che toccano reader.py servono Windows: altrove, chi le usa si salta insieme al suo file.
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


def import_or_skip(name: str, minversion: str | None = None, reason: str | None = None):
    """Come pytest.importorskip, ma solo per le librerie esterne: se a non caricarsi è un modulo di Grillo
    (un nome sbagliato, un import rotto) la prova fallisce invece di saltare. Su GitHub le prove girano
    senza PySide6 e il programma di NVDA, e quelle si devono saltare; un errore dentro Grillo no."""
    try:
        return importlib.import_module(name)
    except ImportError as e:
        if (e.name or "").split(".")[0] == "grillo":
            raise
        pytest.skip(reason or f"non si carica {name!r}: {e}", allow_module_level=True)


if sys.platform == "win32":
    # Le prove usano pytest.importorskip in tanti posti: su Windows vale la regola qui sopra. Altrove i
    # moduli di Windows non si caricano per niente, e le prove di Windows si saltano già da sole.
    pytest.importorskip = import_or_skip


@pytest.fixture
def settings_tmp(tmp_path, monkeypatch):
    """Impostazioni vere, ma su file in tmp_path (GRILLO_IMPOSTAZIONI e GRILLO_CRITERI): niente
    criteri e niente file dell'utente, né variabili d'ambiente che spostino i valori."""
    from grillo import settings

    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    new = settings._open()
    monkeypatch.setattr(settings, "SETTINGS", new)
    return new


@pytest.fixture
def policies_lock_speed(tmp_path, settings_tmp):
    """I criteri dell'IT fissano la velocità a 3."""
    (tmp_path / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.velocita": 3}}), encoding="utf-8")
    settings_tmp.reload()
    return settings_tmp


class _FakeVoice:
    """Quanto basta della Voce: dice in una lista, e velocità e volume si cambiano come nella vera."""

    def __init__(self):
        from grillo.speech import Speaker

        self._Voice = Speaker
        self.spoken = []
        self.speed = 3
        self.volume = 100
        self.activate = True
        self._short_phrases = []
        self._to_prepare = []

    def say(self, text, *args, **kw):
        self.spoken.append(text)

    def _wake(self):
        pass

    def silence(self):
        self.silenced = True

    def generation(self):
        return 0

    def change_speed(self, step):
        return self._Voice.change_speed(self, step)

    def change_volume(self, step):
        return self._Voice.change_volume(self, step)


class _FakeDisplay:
    """Una barra braille di 20 celle che ricorda le righe scritte (vedi braille.Display)."""

    def __init__(self, cells=20):
        self.cells = cells
        self.written_ones = []

    def write(self, cells, cursor):
        assert len(cells) == self.cells  # la riga si scrive sempre intera, con gli spazi in fondo
        self.written_ones.append(("".join(cells), cursor))

    @property
    def line(self):
        return self.written_ones[-1][0].rstrip()

    @property
    def cursor(self):
        return self.written_ones[-1][1]


@pytest.fixture
def fake_display():
    return _FakeDisplay()


@pytest.fixture
def fake_reader(settings_tmp):
    """Il lettore vero senza avviare niente (Lettore.per_prove): voce finta, nessun canale, nessuna pagina
    web davanti, impostazioni di prova. I campi del lettore sono quelli veri: uno nuovo arriva da sé."""
    reader = pytest.importorskip("grillo.reader")
    l = reader.Reader.for_tests(_FakeVoice())
    l.sent = []
    l.web = SimpleNamespace(index=None, typing=False, inside=False)  # nessuna pagina web davanti
    return l
