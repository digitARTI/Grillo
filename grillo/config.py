# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Configurazione dell'assistente. I valori vengono da impostazioni.py: schema, file dell'utente,
criteri dell'IT, variabili d'ambiente e, in sviluppo, il .env (vedi .env.example)."""

from dataclasses import dataclass
from pathlib import Path

from .impostazioni import ROOT, leggi
from .languages import profile

INSTANCE_MUTEX = "Local\\Grillo"  # c'è finché Grillo è aperto (lo guarda anche l'agente)


@dataclass(frozen=True)
class Config:
    # Il motore del cervello, del decisore e della vista si sceglie in provider.py (motori.*).
    # Trascrizione e voce sono sempre sul PC: l'audio non va a nessun servizio in rete.
    whisper_model: str = leggi("ascolto.whisper")

    tts_backend: str = leggi("assistente.motore_voce")      # kokoro | piper | lettore («windows» di prima vale lettore)
    # «» vuol dire la voce predefinita della lingua: si decide quando serve (kokoro_voice, piper_voice).
    kokoro_voice_scelta: str = leggi("assistente.voce_kokoro")
    piper_voice_scelta: str = leggi("assistente.voce_piper")

    decider: str = leggi("decisore.motore")                 # llm (il motore del ruolo «decisore») | jev
    decider_timeout: float = leggi("decisore.attesa")       # secondi
    ocr_engine: str = leggi("intelligenti.ocr")             # windows | rapidocr (vedi ocr.py)
    typesafe_url: str = leggi("decisore.typesafe_indirizzo")
    jev_model: str = leggi("decisore.jev_modello")

    serial_port: str = leggi("scheda.porta")                # auto | COM7 | off
    mic_device: str = leggi("ascolto.microfono")
    attesa_conferma: int = leggi("sicurezza.attesa_conferma")  # secondi

    models_dir: Path = ROOT / "modelli"

    @property
    def kokoro_voice(self) -> str:
        return self.kokoro_voice_scelta or profile().kokoro_voices[0]

    @property
    def piper_voice(self) -> str:
        return self.piper_voice_scelta or profile().piper_voice

    @property
    def typesafe_api_key(self) -> str:
        # Dalle credenziali di Windows solo quando serve: il lettore importa questo modulo e non la usa.
        return leggi("decisore.typesafe_chiave")


CONFIG = Config()
