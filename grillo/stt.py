# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PC microphone and transcription, always on the PC with Whisper."""

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

from . import model_files
from .config import CONFIG
from .languages import profile
from .private_log import said

log = logging.getLogger("grillo.stt")

RATE = 16000
SMALL = "small"   # the Whisper of the catalog (model_files.GROUPS["whisper"])
_SNAPSHOT = Path(model_files.GROUPS["whisper"][0].path).parent   # under modelli\, the folder faster-whisper loads


class WhisperMissing(RuntimeError):
    """Windows: Whisper small is not on the disk yet; the supervisor downloads it when the person asks."""


def whisper_missing() -> bool:
    """The assistant cannot listen until a download brings Whisper (Windows, Whisper small)."""
    return (model_files.downloaded_on_request() and CONFIG.whisper_model == SMALL
            and model_files.find("whisper") is None)


def open_input(callback, finished_callback=None) -> tuple[sd.InputStream, int]:
    """The chosen microphone (see audio_devices.py) at 16 kHz; if that fails (WDM-KS opens only at its
    own rate) at its own rate, and the caller brings the audio to 16 kHz; if it does not open, the Windows one."""
    from . import audio_devices

    device = audio_devices.resolve(audio_devices.INPUT, CONFIG.mic_device, CONFIG.mic_api)
    tries = [(device, RATE)]
    if device is not None and (rate := audio_devices.device_rate(device)) and rate != RATE:
        tries.append((device, rate))
    if device is not None:
        tries.append((None, RATE))
    for n, (d, rate) in enumerate(tries):
        try:
            return sd.InputStream(samplerate=rate, channels=audio_devices.input_channels(d), dtype="float32",
                                  device=d, extra_settings=audio_devices.extra_settings(d),
                                  callback=callback, finished_callback=finished_callback), rate
        except Exception as e:
            if n == len(tries) - 1:
                raise
            log.warning("Microphone %s at %d Hz not available (%s)", d, rate, e)
    raise AssertionError("unreachable")


class Recorder:
    """Records from the microphone between start() and stop()."""

    def __init__(self, on_level: Callable[[float], None] | None = None):
        self._on_level = on_level
        self._chunks: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._rate = RATE
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._stream:
                return
            self._chunks = []
            self._stream, self._rate = open_input(self._callback)
            self._stream.start()

    def stop(self) -> np.ndarray:
        with self._lock:
            if self._stream:
                self._stream.stop()
                self._stream.close()
                self._stream = None
            if not self._chunks:
                return np.zeros(0, np.float32)
            audio = np.concatenate(self._chunks)[:, 0]
            if self._rate != RATE:  # Whisper wants 16 kHz
                n = int(len(audio) * RATE / self._rate)
                audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
            return audio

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

        model, folder = CONFIG.whisper_model, CONFIG.whisper_dir
        found = model_files.find("whisper") if model == SMALL else None
        if found is not None:
            # The catalog's files, in the install or in the user's data: loaded from their folder, nothing asked
            # from the internet.
            model = str(found / _SNAPSHOT)
            folder, have = found / "whisper", True
        elif model == SMALL and model_files.downloaded_on_request():
            raise WhisperMissing(f"Whisper {SMALL} is missing in {', '.join(map(str, model_files.folders()))}")
        else:
            # If it is already there (for example in the package for colleagues) it asks nothing from the internet:
            # in a company the update check can hang for a long time.
            have = any(folder.glob(f"models--*--faster-whisper-{model}/snapshots/*/model.bin"))
        log.info("Loading Whisper '%s'%s...", CONFIG.whisper_model, "" if have else " (the first time it downloads it)")
        self._whisper = WhisperModel(model, device="cpu", compute_type="int8", download_root=str(folder),
                                     local_files_only=have)

    def __call__(self, audio: np.ndarray) -> str:
        if len(audio) < RATE * 0.4:  # under 0.4 s: accidental press
            return ""
        start = time.monotonic()
        segments, _ = self._whisper.transcribe(audio, language=profile().whisper, beam_size=1, vad_filter=True)
        text = " ".join(s.text.strip() for s in segments).strip()   # the segments are a generator: this runs Whisper
        log.info("Transcribed %.1f s of audio in %.1f s: %s", len(audio) / RATE, time.monotonic() - start,
                 said(text))
        return text
