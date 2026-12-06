# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PC microphone and transcription, always on the PC with Whisper."""

import logging
import threading
from typing import Callable

import numpy as np
import sounddevice as sd

from .config import CONFIG
from .languages import profile

log = logging.getLogger("grillo.stt")

RATE = 16000


class Recorder:
    """Records from the microphone between start() and stop()."""

    def __init__(self, on_level: Callable[[float], None] | None = None):
        self._on_level = on_level
        self._chunks: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._stream:
                return
            self._chunks = []
            device = CONFIG.mic_device or None
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                          device=device, callback=self._callback)
            self._stream.start()

    def stop(self) -> np.ndarray:
        with self._lock:
            if self._stream:
                self._stream.stop()
                self._stream.close()
                self._stream = None
            return np.concatenate(self._chunks)[:, 0] if self._chunks else np.zeros(0, np.float32)

    def _callback(self, data, frames, time_info, status) -> None:
        self._chunks.append(data.copy())
        if self._on_level:
            rms = float(np.sqrt(np.mean(data ** 2)))
            self._on_level(min(100.0, rms * 600))


class Transcriber:
    """Always on the PC, with Whisper: the microphone audio does not leave the PC."""

    def __init__(self):
        self._whisper = None
        self._load_whisper()

    def _load_whisper(self) -> None:
        from faster_whisper import WhisperModel

        log.info("Loading Whisper '%s' (the first time it downloads it)...", CONFIG.whisper_model)
        folder = CONFIG.models_dir / "whisper"
        # If it is already there (for example in the package for colleagues) it asks nothing from the internet:
        # in a company the update check can hang for a long time.
        have = any(folder.glob(f"models--*--faster-whisper-{CONFIG.whisper_model}/snapshots/*/model.bin"))
        self._whisper = WhisperModel(CONFIG.whisper_model, device="cpu", compute_type="int8",
                                     download_root=str(folder), local_files_only=have)

    def __call__(self, audio: np.ndarray) -> str:
        if len(audio) < RATE * 0.4:  # under 0.4 s: accidental press
            return ""
        segments, _ = self._whisper.transcribe(audio, language=profile().whisper, beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()
