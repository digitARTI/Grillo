# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's voice, always on the PC: Kokoro, Piper or the Windows voice."""

import logging
import queue
import re
import threading
import time
import urllib.request

import numpy as np
import sounddevice as sd

from typing import Callable

from .config import CONFIG
from .languages import is_voice_language, profile

log = logging.getLogger("grillo.tts")

from .model_urls import KOKORO_MODEL as _KOKORO_MODEL  # noqa: E402
from .model_urls import KOKORO_URL as _KOKORO_URL  # noqa: E402
from .model_urls import KOKORO_VOICES as _KOKORO_VOICES  # noqa: E402

# All-users install: the system task refused (or did not install) the Kokoro files once. For the rest of the process
# Grillo does not download them again (they are 340 MB): Piper speaks.
_kokoro_refused = False
KOKORO_REFUSED = "kokoro_rifiutato.json"  # in %LOCALAPPDATA%\\Grillo: the task refused Kokoro for this version


def _kokoro_refused_before() -> bool:
    """The task refused the Kokoro files for this version of Grillo (another start): with the same installed
    modelli.sha256 it would refuse them again. A new version tries again."""
    import json

    from . import install_mode
    from .version import VERSION

    try:
        path = install_mode.data_dir() / KOKORO_REFUSED
        return json.loads(path.read_text(encoding="utf-8")).get("versione") == VERSION
    except (OSError, ValueError, AttributeError):
        return False


def _remember_kokoro_refused() -> None:
    import json

    from . import install_mode
    from .version import VERSION

    try:
        (install_mode.data_dir() / KOKORO_REFUSED).write_text(json.dumps({"versione": VERSION}), encoding="utf-8")
    except OSError:
        log.warning("The refusal of Kokoro cannot be remembered", exc_info=True)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;:])\s+", text) if s.strip()]


# Kokoro says long sentences one piece at a time, split at the commas: it runs roughly at speech
# speed, and with shorter pieces the first sound arrives sooner and there is less waiting between pieces.
_LONG_SENTENCE = 60  # characters
_MIN_CLAUSE = 20


def _clauses(sentence: str) -> list[str]:
    if len(sentence) <= _LONG_SENTENCE:
        return [sentence]
    out, cur = [], ""
    for part in re.split(r"(?<=,)\s+", sentence):
        cur = f"{cur} {part}" if cur else part
        if len(cur) >= _MIN_CLAUSE:
            out.append(cur)
            cur = ""
    if cur:  # a leftover that is too short stays attached to the previous piece
        if out:
            out[-1] += " " + cur
        else:
            out.append(cur)
    return out


class _Job:
    """A piece of text for Kokoro to say: queued, being prepared or ready."""

    def __init__(self, text: str):
        self.text = text
        self.done = threading.Event()
        self.audio: tuple[np.ndarray, int] | None = None
        self.error: Exception | None = None
        self.dropped = False  # no longer needed: if it has not started yet, it is skipped


def clean_for_speech(text: str) -> str:
    """Removes the markdown and symbols that would sound bad read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_#>|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class Speaker:
    """output: with the whole Grillo (supervisor) the audio does not come out of here but from the core, which has the only
    voice (see assistant.AudioInCore); without it, it plays by itself as before."""

    def __init__(self, on_level: Callable[[float], None] | None = None, output=None):
        self._on_level = on_level
        self._output = output
        self._stop = threading.Event()
        self._piper = None
        self._kokoro = None
        # Pieces asked of Kokoro, also in advance while the model is writing (see prefetch): a single
        # thread prepares them in order, so they do not compete for the CPU.
        self._jobs: dict[str, _Job] = {}
        self._jobs_lock = threading.Lock()
        self._todo: queue.Queue[_Job] = queue.Queue()
        if CONFIG.tts_backend == "kokoro":
            self._load_kokoro()
        if CONFIG.tts_backend == "piper" or (CONFIG.tts_backend == "kokoro" and not self._kokoro) or \
                (CONFIG.tts_backend == "reader" and not output):
            self._load_piper()

    def stop(self) -> None:
        self._stop.set()
        self._drop_jobs()
        if self._output:
            self._output.silence()
        else:
            sd.stop()

    def prefetch(self, partial: str | None) -> None:
        """The text the model is still writing: Kokoro meanwhile prepares the sentences already finished, which
        say() then finds ready. None: it was a comment before a tool, not the answer."""
        if not self._kokoro:
            return
        if partial is None:
            self._drop_jobs()
            return
        # The last sentence may still be half written: it is finished when another begins.
        for sentence in _sentences(clean_for_speech(partial))[:-1]:
            for clause in _clauses(sentence):
                self._request(clause)

    def say(self, text: str) -> None:
        text = clean_for_speech(text)
        if not text:
            return
        self._stop.clear()
        if self._output and hasattr(self._output, "display"):
            self._output.display(text)   # also on the braille display, whatever voice says it
        if CONFIG.tts_backend == "reader" and self._output:
            return self._output.text(text, self._stop)
        if CONFIG.tts_backend == "kokoro" and self._kokoro:
            try:
                return self._say_kokoro(text)
            except Exception as e:
                log.warning("Kokoro failed (%s: %s): using Piper", type(e).__name__, e)
        if CONFIG.tts_backend in ("piper", "kokoro", "reader"):
            if not self._piper:
                self._load_piper()
            if self._piper:
                return self._say_piper(text)
        if self._output:  # the core uses the Windows voice: two system voices would talk over each other
            return self._output.text(text, self._stop)
        self._say_windows(text)

    # --- Piper ---------------------------------------------------------------

    def _load_piper(self) -> None:
        try:
            from piper import PiperVoice
        except ImportError:
            log.warning("piper-tts not installed: using the Windows voice")
            return
        voice = CONFIG.piper_voice  # e.g. it_IT-paola-medium (the language's default, if none is chosen)
        folder = CONFIG.models_dir / "piper"
        # No downloading here: a missing voice is downloaded, checked, when it is chosen in the
        # settings or with Grillo plus U (download_voices.py).
        if not all((folder / (voice + ext)).is_file() for ext in (".onnx", ".onnx.json")):
            log.warning("The Piper voice %s is missing in %s: download it from the settings or with Grillo plus U", voice, folder)
            return
        self._piper = PiperVoice.load(str(folder / (voice + ".onnx")))

    def _say_piper(self, text: str) -> None:
        # Sentence by sentence: the first starts playing sooner and can be interrupted.
        for sentence in _sentences(text):
            if self._stop.is_set():
                return
            chunks = list(self._piper.synthesize(sentence))
            if not chunks:
                continue
            audio = np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in chunks])
            self._play(audio, chunks[0].sample_rate)

    # --- Kokoro ----------------------------------------------------------------

    def _load_kokoro(self) -> None:
        global _kokoro_refused
        try:
            from kokoro_onnx import Kokoro
        except ImportError:
            log.warning("kokoro-onnx not installed: using Piper")
            return
        # phonemizer warns at every English word that it removes the language markers: this is intended (see below)
        logging.getLogger("phonemizer").setLevel(logging.ERROR)
        folder = CONFIG.models_dir / "kokoro"
        try:
            from . import download_voices, install_mode

            if install_mode.all_users() and not all((folder / n).exists() for n in (_KOKORO_MODEL, _KOKORO_VOICES)):
                if _kokoro_refused or _kokoro_refused_before():  # not another 340 MB download for nothing
                    raise RuntimeError("the update task did not install Kokoro")
                try:
                    download_voices.install_kokoro()  # Program Files: the system task puts them in place
                except Exception as e:
                    _kokoro_refused = True
                    if getattr(e, "outcome", "") == "rifiutato":
                        _remember_kokoro_refused()
                    raise
            folder.mkdir(parents=True, exist_ok=True)
            for name in (_KOKORO_MODEL, _KOKORO_VOICES):
                path = folder / name
                if not path.exists():
                    log.info("Downloading %s...", name)
                    part = path.with_name(name + ".part")  # an interrupted download does not leave a broken file
                    urllib.request.urlretrieve(_KOKORO_URL.format(name=name), part)
                    part.replace(path)
            self._kokoro = Kokoro(str(folder / _KOKORO_MODEL), str(folder / _KOKORO_VOICES))
            self._kokoro_audio("Pronto.")  # the first run is slow: better at startup than at the first answer
        except Exception as e:
            log.warning("Kokoro not available (%s: %s): using Piper", type(e).__name__, e)
            self._kokoro = None
            return
        threading.Thread(target=self._kokoro_worker, daemon=True, name="kokoro").start()

    def _kokoro_worker(self) -> None:
        while True:
            job = self._todo.get()
            if not job.dropped:
                try:
                    job.audio = self._kokoro_audio(job.text)
                except Exception as e:
                    job.error = e
            job.done.set()

    def _request(self, text: str) -> _Job:
        """The piece already asked for (maybe already ready), or a new one at the end of the queue."""
        with self._jobs_lock:
            job = self._jobs.get(text)
            if job is None or job.dropped:
                job = self._jobs[text] = _Job(text)
                self._todo.put(job)
            return job

    def _drop_jobs(self) -> None:
        """Drops the pieces asked for: those in the queue do not start, the one being prepared finishes with no output."""
        with self._jobs_lock:
            for job in self._jobs.values():
                job.dropped = True
            self._jobs.clear()

    def _kokoro_audio(self, sentence: str) -> tuple[np.ndarray, int] | None:
        import phonemizer

        # We make the phonemes ourselves: kokoro-onnx leaves espeak's language markers around
        # English words, and Kokoro would read them aloud ("su Teams" became "su intimzit").
        language = profile().phonemizer
        phonemes = phonemizer.phonemize(sentence, language, preserve_punctuation=True, with_stress=True,
                                        language_switch="remove-flags")
        phonemes = self._kokoro.tokenizer.known(phonemes).strip()
        if not phonemes:
            return None
        audio, rate = self._kokoro.create(phonemes, voice=CONFIG.kokoro_voice, lang=language, is_phonemes=True)
        return (np.clip(audio, -1, 1) * 32767).astype(np.int16), rate

    def _say_kokoro(self, text: str) -> None:
        # On this PC Kokoro runs roughly at speech speed: all the pieces go straight into the
        # queue and while one plays the Kokoro thread prepares the next ones. Those already asked for during
        # the streaming of the answer are ready or being prepared.
        jobs = [self._request(c) for s in _sentences(text) for c in _clauses(s)]
        played = 0
        try:
            for job in jobs:
                while not job.done.wait(0.05):
                    if self._stop.is_set():
                        return
                if self._stop.is_set() or (job.dropped and job.audio is None and job.error is None):
                    return
                if job.error:
                    if not played:
                        raise job.error  # nothing said yet: say() repeats everything with Piper
                    log.warning("Kokoro stopped halfway (%s: %s)", type(job.error).__name__, job.error)
                    return
                if job.audio is not None:
                    self._play(*job.audio)
                    played += 1
        finally:
            self._drop_jobs()

    # --- Windows (SAPI, always available) -------------------------------------

    def _say_windows(self, text: str) -> None:
        import win32com.client

        sapi = win32com.client.Dispatch("SAPI.SpVoice")
        for v in sapi.GetVoices():
            if is_voice_language(v.GetAttribute("Language")):  # the first voice in Grillo's language
                sapi.Voice = v
                break
        sapi.Speak(text)

    def _play(self, audio: np.ndarray, rate: int) -> None:
        if self._stop.is_set():
            return
        if self._output:
            self._output.play(audio, rate, self._stop, self._on_level)
            return
        from . import audio_devices  # without the core: this process opens the chosen output

        device = audio_devices.resolve(audio_devices.OUTPUT, CONFIG.output_device, CONFIG.output_api)
        sd.play(audio, rate, device=device, extra_settings=audio_devices.extra_settings(device))
        if self._on_level:
            # Volume every 50 ms, normalized on the peak: animates the sphere in time with the voice.
            win = rate // 20
            frames = audio[: len(audio) // win * win].astype(np.float32).reshape(-1, win)
            env = np.sqrt((frames ** 2).mean(axis=1)) if len(frames) else np.zeros(1)
            env = np.clip(env / (env.max() or 1) * 95, 0, 100)
            start, duration = time.monotonic(), len(audio) / rate
            while not self._stop.is_set() and (elapsed := time.monotonic() - start) < duration:
                self._on_level(float(env[min(int(elapsed * 20), len(env) - 1)]))
                time.sleep(0.03)
            self._on_level(0)
        sd.wait()
