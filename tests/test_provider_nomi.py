# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The service names in the sentences of provider.py are said in the language of Grillo (the tests speak
Italian): «Ollama, sul PC», not the English msgid of the settings schema."""

import importlib.util
import sys
import types

import pytest


@pytest.fixture
def provider(monkeypatch):
    if importlib.util.find_spec("openai") is None:  # macOS may lack it: provider.py only needs these names
        finto = types.ModuleType("openai")
        for nome in ("AuthenticationError", "BadRequestError", "PermissionDeniedError"):
            setattr(finto, nome, type(nome, (Exception,), {}))
        finto.OpenAI = object
        monkeypatch.setitem(sys.modules, "openai", finto)
        monkeypatch.delitem(sys.modules, "grillo.provider", raising=False)
    from grillo import provider

    return provider


def test_cerca_modelli_dice_il_nome_italiano(provider, impostazioni_tmp):
    modelli, frase = provider.cerca_modelli("compatibile")
    assert modelli == [] and "Altro servizio compatibile con OpenAI" in frase
    assert "Other service" not in frase


def test_chiave_rifiutata_dice_il_nome_italiano(provider, impostazioni_tmp, monkeypatch):
    class Rifiutata(Exception):
        pass

    impostazioni_tmp.imposta("motori.cervello.servizio", "ollama")
    monkeypatch.setattr(provider, "AuthenticationError", Rifiutata)

    def profilo(ruolo="cervello"):
        raise Rifiutata("401")

    monkeypatch.setattr(provider, "profilo", profilo)
    frase = provider.prova_collegamento()
    assert "Ollama, sul PC" in frase and "on the PC" not in frase
