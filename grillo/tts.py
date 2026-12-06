# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Voce di Grillo, sempre sul PC: Kokoro, Piper o la voce di Windows."""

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


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;:])\s+", text) if s.strip()]


# Kokoro dice le frasi lunghe un pezzo alla volta, divise alle virgole: va più o meno alla velocità
# del parlato, e con pezzi più corti il primo suono arriva prima e tra un pezzo e l'altro si aspetta meno.
_LONG_SENTENCE = 60  # caratteri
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
    if cur:  # un avanzo troppo corto resta attaccato al pezzo prima
        if out:
            out[-1] += " " + cur
        else:
            out.append(cur)
    return out


class _Job:
    """Un pezzo di testo da far dire a Kokoro: in coda, in preparazione o pronto."""

    def __init__(self, text: str):
        self.text = text
        self.done = threading.Event()
        self.audio: tuple[np.ndarray, int] | None = None
        self.error: Exception | None = None
        self.dropped = False  # non serve più: se non è ancora partito, si salta


def clean_for_speech(text: str) -> str:
    """Toglie il markdown e i simboli che suonerebbero male letti ad alta voce."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_#>|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class Speaker:
    """uscita: con Grillo intero (supervisore) l'audio non esce da qui ma dal nucleo, che ha l'unica
    voce (vedi assistente.AudioNelNucleo); senza, suona da sé come prima."""

    def __init__(self, on_level: Callable[[float], None] | None = None, output=None):
        self._on_level = on_level
        self._output = output
        self._stop = threading.Event()
        self._piper = None
        self._kokoro = None
        # Pezzi chiesti a Kokoro, anche in anticipo mentre il modello scrive (vedi prefetch): un solo
        # thread li prepara in ordine, così non si contendono la CPU.
        self._jobs: dict[str, _Job] = {}
        self._jobs_lock = threading.Lock()
        self._todo: queue.Queue[_Job] = queue.Queue()
        if CONFIG.tts_backend == "kokoro":
            self._load_kokoro()
        if CONFIG.tts_backend == "piper" or (CONFIG.tts_backend == "kokoro" and not self._kokoro) or \
                (CONFIG.tts_backend == "lettore" and not output):
            self._load_piper()

    def stop(self) -> None:
        self._stop.set()
        self._drop_jobs()
        if self._output:
            self._output.silence()
        else:
            sd.stop()

    def prefetch(self, partial: str | None) -> None:
        """Il testo che il modello sta ancora scrivendo: Kokoro intanto prepara le frasi già finite, che
        say() poi trova pronte. None: era un commento prima di uno strumento, non la risposta."""
        if not self._kokoro:
            return
        if partial is None:
            self._drop_jobs()
            return
        # L'ultima frase può essere ancora a metà: è finita quando ne comincia un'altra.
        for sentence in _sentences(clean_for_speech(partial))[:-1]:
            for clause in _clauses(sentence):
                self._request(clause)

    def say(self, text: str) -> None:
        text = clean_for_speech(text)
        if not text:
            return
        self._stop.clear()
        if self._output and hasattr(self._output, "display"):
            self._output.display(text)   # anche sulla barra braille, qualunque voce la dica
        if CONFIG.tts_backend == "lettore" and self._output:
            return self._output.text(text, self._stop)
        if CONFIG.tts_backend == "kokoro" and self._kokoro:
            try:
                return self._say_kokoro(text)
            except Exception as e:
                log.warning("Kokoro failed (%s: %s): using Piper", type(e).__name__, e)
        if CONFIG.tts_backend in ("piper", "kokoro", "lettore"):
            if not self._piper:
                self._load_piper()
            if self._piper:
                return self._say_piper(text)
        if self._output:  # la voce di Windows la usa il nucleo: due voci di sistema si parlerebbero sopra
            return self._output.text(text, self._stop)
        self._say_windows(text)

    # --- Piper ---------------------------------------------------------------

    def _load_piper(self) -> None:
        try:
            from piper import PiperVoice
        except ImportError:
            log.warning("piper-tts not installed: using the Windows voice")
            return
        voice = CONFIG.piper_voice  # es. it_IT-paola-medium (la predefinita della lingua, se non è scelta)
        folder = CONFIG.models_dir / "piper"
        # Niente scaricamento qui: una voce che manca si scarica, controllata, quando la si sceglie nelle
        # impostazioni o con Grillo più U (scarica_voci.py).
        if not all((folder / (voice + ext)).is_file() for ext in (".onnx", ".onnx.json")):
            log.warning("The Piper voice %s is missing in %s: download it from the settings or with Grillo plus U", voice, folder)
            return
        self._piper = PiperVoice.load(str(folder / (voice + ".onnx")))

    def _say_piper(self, text: str) -> None:
        # Frase per frase: la prima parte inizia a suonare prima e si può interrompere.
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
        try:
            from kokoro_onnx import Kokoro
        except ImportError:
            log.warning("kokoro-onnx not installed: using Piper")
            return
        # phonemizer avvisa a ogni parola inglese che toglie i marcatori di lingua: è voluto (vedi sotto)
        logging.getLogger("phonemizer").setLevel(logging.ERROR)
        folder = CONFIG.models_dir / "kokoro"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            for name in (_KOKORO_MODEL, _KOKORO_VOICES):
                path = folder / name
                if not path.exists():
                    log.info("Downloading %s...", name)
                    part = path.with_name(name + ".part")  # un download interrotto non lascia un file rotto
                    urllib.request.urlretrieve(_KOKORO_URL.format(name=name), part)
                    part.replace(path)
            self._kokoro = Kokoro(str(folder / _KOKORO_MODEL), str(folder / _KOKORO_VOICES))
            self._kokoro_audio("Pronto.")  # il primo giro è lento: meglio all'avvio che alla prima risposta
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
        """Il pezzo già chiesto (magari già pronto), o uno nuovo in fondo alla coda."""
        with self._jobs_lock:
            job = self._jobs.get(text)
            if job is None or job.dropped:
                job = self._jobs[text] = _Job(text)
                self._todo.put(job)
            return job

    def _drop_jobs(self) -> None:
        """Lascia perdere i pezzi chiesti: quelli in coda non partono, quello in preparazione finisce a vuoto."""
        with self._jobs_lock:
            for job in self._jobs.values():
                job.dropped = True
            self._jobs.clear()

    def _kokoro_audio(self, sentence: str) -> tuple[np.ndarray, int] | None:
        import phonemizer

        # I fonemi li facciamo noi: kokoro-onnx lascia i marcatori di lingua di espeak attorno alle
        # parole inglesi, e Kokoro li leggerebbe ("su Teams" diventava "su intimzit").
        language = profile().phonemizer
        phonemes = phonemizer.phonemize(sentence, language, preserve_punctuation=True, with_stress=True,
                                        language_switch="remove-flags")
        phonemes = self._kokoro.tokenizer.known(phonemes).strip()
        if not phonemes:
            return None
        audio, rate = self._kokoro.create(phonemes, voice=CONFIG.kokoro_voice, lang=language, is_phonemes=True)
        return (np.clip(audio, -1, 1) * 32767).astype(np.int16), rate

    def _say_kokoro(self, text: str) -> None:
        # Su questo PC Kokoro va più o meno alla velocità del parlato: tutti i pezzi vanno subito in
        # coda e mentre uno suona il thread di Kokoro prepara i successivi. Quelli già chiesti durante
        # lo streaming della risposta sono pronti o in preparazione.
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
                        raise job.error  # niente detto ancora: say() ripete tutto con Piper
                    log.warning("Kokoro stopped halfway (%s: %s)", type(job.error).__name__, job.error)
                    return
                if job.audio is not None:
                    self._play(*job.audio)
                    played += 1
        finally:
            self._drop_jobs()

    # --- Windows (SAPI, sempre disponibile) -------------------------------------

    def _say_windows(self, text: str) -> None:
        import win32com.client

        sapi = win32com.client.Dispatch("SAPI.SpVoice")
        for v in sapi.GetVoices():
            if is_voice_language(v.GetAttribute("Language")):  # la prima voce della lingua di Grillo
                sapi.Voice = v
                break
        sapi.Speak(text)

    def _play(self, audio: np.ndarray, rate: int) -> None:
        if self._stop.is_set():
            return
        if self._output:
            self._output.play(audio, rate, self._stop, self._on_level)
            return
        from . import audio_devices  # senza il nucleo: l'uscita scelta la apre questo processo

        device = audio_devices.resolve(audio_devices.OUTPUT, CONFIG.output_device, CONFIG.output_api)
        sd.play(audio, rate, device=device, extra_settings=audio_devices.extra_settings(device))
        if self._on_level:
            # Volume ogni 50 ms, normalizzato sul picco: anima la sfera a tempo con la voce.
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
