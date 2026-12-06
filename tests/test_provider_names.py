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
        fake = types.ModuleType("openai")
        for name in ("AuthenticationError", "BadRequestError", "PermissionDeniedError"):
            setattr(fake, name, type(name, (Exception,), {}))
        fake.OpenAI = object
        monkeypatch.setitem(sys.modules, "openai", fake)
        monkeypatch.delitem(sys.modules, "grillo.provider", raising=False)
    from grillo import provider

    return provider


def test_find_models_says_the_italian_name(provider, settings_tmp):
    models, phrase = provider.find_models("compatibile")
    assert models == [] and "Altro servizio compatibile con OpenAI" in phrase
    assert "Other service" not in phrase


def test_rejected_key_says_the_italian_name(provider, settings_tmp, monkeypatch):
    class Rejected(Exception):
        pass

    settings_tmp.set("motori.cervello.servizio", "ollama")
    monkeypatch.setattr(provider, "AuthenticationError", Rejected)

    def profile(role="cervello"):
        raise Rejected("401")

    monkeypatch.setattr(provider, "profile", profile)
    phrase = provider.try_link()
    assert "Ollama, sul PC" in phrase and "on the PC" not in phrase
