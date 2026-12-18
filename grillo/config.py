# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant's configuration. The values come from settings.py: schema, the user's file,
IT policies, environment variables and, in development, the .env (see .env.example)."""

from dataclasses import dataclass
from pathlib import Path

from .install_mode import all_users, data_dir
from .settings import ROOT, read
from .languages import profile

INSTANCE_MUTEX = "Local\\Grillo"  # it exists while Grillo is open (the agent looks at it too)


@dataclass(frozen=True)
class Config:
    # The engine of the brain, the decider and the vision is chosen in provider.py (engines.*).
    # Transcription and voice are always on the PC: the audio goes to no online service.
    whisper_model: str = read("listening.whisper")

    tts_backend: str = read("assistant.voice_engine")      # kokoro | piper | reader (the earlier "windows" is the same as reader)
    # "" means the language's default voice: decided when needed (kokoro_voice, piper_voice).
    kokoro_voice_choice: str = read("assistant.voice_kokoro")
    piper_voice_choice: str = read("assistant.voice_piper")

    decider: str = read("decider.engine")                 # local | llm (the engine of the "decisore" role) | jev
    decider_timeout: float = read("decider.timeout")       # seconds
    ocr_engine: str = read("smart.ocr")             # windows | apple (Mac) | rapidocr (see ocr.py)
    typesafe_url: str = read("decider.typesafe_url")
    jev_model: str = read("decider.jev_model")

    serial_port: str = read("board.port")                # auto | COM7 | off
    mic_device: str = read("listening.microphone")
    mic_api: str = read("audio.microphone_api")          # auto | wasapi | mme | directsound | wdmks
    output_device: str = read("audio.speech_output")     # only without the core: with the core, the core speaks
    output_api: str = read("audio.speech_output_api")
    confirm_wait: int = read("security.confirm_timeout")  # seconds

    models_dir: Path = ROOT / "modelli"
    # Where faster-whisper downloads a Whisper at the first use (for an all-users install, the user's data): on Windows
    # only the sizes other than small, which comes checked from model_fetch.py (see stt.py).
    whisper_dir: Path = (data_dir() / "modelli" / "whisper") if all_users() else (ROOT / "modelli" / "whisper")

    @property
    def kokoro_voice(self) -> str:
        return self.kokoro_voice_choice or profile().kokoro_voices[0]

    @property
    def piper_voice(self) -> str:
        return self.piper_voice_choice or profile().piper_voice

    @property
    def typesafe_api_key(self) -> str:
        # From the Windows credentials only when needed: the reader imports this module and does not use it.
        return read("decider.typesafe_key")


CONFIG = Config()
