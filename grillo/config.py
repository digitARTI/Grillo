# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Configurazione dell'assistente. I valori vengono da settings.py: schema, file dell'utente,
criteri dell'IT, variabili d'ambiente e, in sviluppo, il .env (vedi .env.example)."""

from dataclasses import dataclass
from pathlib import Path

from .settings import ROOT, read
from .languages import profile

INSTANCE_MUTEX = "Local\\Grillo"  # c'è finché Grillo è aperto (lo guarda anche l'agente)


@dataclass(frozen=True)
class Config:
    # Il motore del cervello, del decisore e della vista si sceglie in provider.py (engines.*).
    # Trascrizione e voce sono sempre sul PC: l'audio non va a nessun servizio in rete.
    whisper_model: str = read("listening.whisper")

    tts_backend: str = read("assistant.voice_engine")      # kokoro | piper | reader («windows» di prima vale reader)
    # «» vuol dire la voce predefinita della lingua: si decide quando serve (kokoro_voice, piper_voice).
    kokoro_voice_choice: str = read("assistant.voice_kokoro")
    piper_voice_choice: str = read("assistant.voice_piper")

    decider: str = read("decider.engine")                 # local | llm (il motore del ruolo «decisore») | jev
    decider_timeout: float = read("decider.timeout")       # secondi
    ocr_engine: str = read("smart.ocr")             # windows | rapidocr (vedi ocr.py)
    typesafe_url: str = read("decider.typesafe_url")
    jev_model: str = read("decider.jev_model")

    serial_port: str = read("board.port")                # auto | COM7 | off
    mic_device: str = read("listening.microphone")
    confirm_wait: int = read("security.confirm_timeout")  # secondi

    models_dir: Path = ROOT / "modelli"

    @property
    def kokoro_voice(self) -> str:
        return self.kokoro_voice_choice or profile().kokoro_voices[0]

    @property
    def piper_voice(self) -> str:
        return self.piper_voice_choice or profile().piper_voice

    @property
    def typesafe_api_key(self) -> str:
        # Dalle credenziali di Windows solo quando serve: il lettore importa questo modulo e non la usa.
        return read("decider.typesafe_key")


CONFIG = Config()
