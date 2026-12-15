# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Apple voices (Alice, Federica, Luca...) as the reader's backup voice on macOS, when Piper does not start.

The text is synthesized in memory, never on the speakers: the audio goes into the same always-open,
low-latency stream as Piper's (speech.py), so silencing and the timings work in the same way.

- AVSpeechSynthesizer (writeUtterance:toBufferCallback:) is Apple's voice of today. Its callbacks arrive only
  on the main queue (measured: with the call and a run loop on another thread they never come), so it is
  used on the main thread, whose run loop we turn ourselves while waiting.
- On any other thread, like the reader's voice thread, NSSpeechSynthesizer writes the sentence to a
  temporary file, read back at once: it needs no run loop, and it is as fast (measured with Alice: about
  25 ms for "Invia, pulsante" both ways, once the voice is loaded).

Both use the same voice: the one of Grillo's language, the best quality first.
"""

import atexit
import logging
import os
import tempfile
import threading
import time

import numpy as np

log = logging.getLogger("grillo.mac")

WAIT = 5.0          # seconds at most for a sentence: a voice that does not answer must not block the reader
_NORMAL_WPM = 180   # NSSpeechSynthesizer's normal rate, in words per minute

_chosen = None                 # the chosen AVSpeechSynthesisVoice and its identifier, once found
_voice_id: str | None = None
_av = None                     # the AVSpeechSynthesizer, made on first use
_ns = None                     # the NSSpeechSynthesizer and its temporary file, made on first use
_ns_file: str | None = None
_ns_lock = threading.Lock()   # one sentence at a time in the file


# AVSpeechUtterance's rate (0..1, 0.5 the normal one) is not proportional to the pace: the pace (relative to
# 0.5) measured for each rate with Alice, to find the rate of a wanted pace.
_AV_PACES = (0.5, 0.59, 0.72, 0.77, 0.91, 1.0, 1.29, 1.58, 1.82, 2.1)
_AV_RATES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7)


def _factor(rate: int) -> float:
    """The reader's speed (-10..10) as a factor of the normal pace, the same as Piper's: 10 -> 2, -10 -> 0.5."""
    return 1 + 0.1 * rate if rate >= 0 else 1 / (1 - 0.1 * rate)


def _av_rate(rate: int) -> float:
    """The AVSpeechUtterance rate for the reader's speed."""
    return float(np.interp(_factor(rate), _AV_PACES, _AV_RATES))


def _pick(voices: list, code: str, default_id: str | None = None):
    """The voice for the language code ("it", "en"): the best quality, then Apple's real voices (not the
    Eloquence or novelty ones), then the system's default for the language. None if no voice speaks it."""
    def language(v) -> str:
        return str(v.language()).replace("_", "-").split("-")[0].lower()

    def rank(v):
        ident = str(v.identifier())
        return (int(v.quality()), ident.startswith("com.apple.voice."), ident == default_id)

    ours = [v for v in voices if language(v) == code]
    return max(ours, key=rank) if ours else None


def _voice():
    """The AVSpeechSynthesisVoice of Grillo's language (or the system's default voice), chosen once."""
    import AVFoundation

    from ..languages import profile

    global _chosen, _voice_id
    if _chosen is not None:
        return _chosen
    code = profile().code
    default = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(code)
    voice = _pick(list(AVFoundation.AVSpeechSynthesisVoice.speechVoices()), code,
                  str(default.identifier()) if default is not None else None)
    if voice is None:
        log.warning("No Apple voice for the language %s: using the system's default voice", code)
        voice = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(None)
    _chosen, _voice_id = voice, str(voice.identifier())
    return voice


def voice_name() -> str:
    """The name of the voice used, for the log ("Alice (it-IT)")."""
    try:
        v = _voice()
        return f"{v.name()} ({v.language()})"
    except Exception:
        log.debug("Apple voice name not available", exc_info=True)
        return "Apple"


def _with_av(text: str, rate: int) -> tuple[np.ndarray, int]:
    """AVSpeechSynthesizer: the buffers as they come, until the empty one that ends the sentence. Main thread only."""
    import AVFoundation
    import Foundation

    global _av
    if _av is None:
        _av = AVFoundation.AVSpeechSynthesizer.alloc().init()
    utterance = AVFoundation.AVSpeechUtterance.speechUtteranceWithString_(text)
    utterance.setVoice_(_voice())
    utterance.setRate_(_av_rate(rate))
    parts, hz, done = [], [0], threading.Event()

    def arrived(buffer) -> None:
        n = buffer.frameLength()
        if not n:
            done.set()
            return
        hz[0] = int(buffer.format().sampleRate())
        if (data := buffer.int16ChannelData()) is not None:
            parts.append(np.frombuffer(data[0].as_buffer(n), np.int16).copy())
        elif (data := buffer.floatChannelData()) is not None:
            wave = np.frombuffer(data[0].as_buffer(n), np.float32)
            parts.append(np.clip(wave * 32767, -32768, 32767).astype(np.int16))

    _av.writeUtterance_toBufferCallback_(utterance, arrived)
    end = time.monotonic() + WAIT
    while not done.is_set():  # the callbacks come through the main thread's run loop: this one
        if time.monotonic() > end:
            _av.stopSpeakingAtBoundary_(AVFoundation.AVSpeechBoundaryImmediate)
            raise TimeoutError("the Apple voice did not finish the sentence")
        Foundation.NSRunLoop.currentRunLoop().runMode_beforeDate_(
            Foundation.NSDefaultRunLoopMode, Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.005))
    return (np.concatenate(parts) if parts else np.zeros(0, np.int16)), hz[0] or 22050


def _with_ns(text: str, rate: int) -> tuple[np.ndarray, int]:
    """NSSpeechSynthesizer to a temporary file, read back with AVAudioFile as 16-bit samples."""
    import AppKit
    import AVFoundation
    import Foundation

    global _ns, _ns_file
    if _ns is None:
        if _voice_id is None:
            _voice()
        _ns = AppKit.NSSpeechSynthesizer.alloc().initWithVoice_(_voice_id)
        if _ns is None:  # a voice NSSpeechSynthesizer does not know: the system's one
            log.warning("NSSpeechSynthesizer does not know the voice %s: using the system's voice", _voice_id)
            _ns = AppKit.NSSpeechSynthesizer.alloc().initWithVoice_(None)
        fd, _ns_file = tempfile.mkstemp(prefix="grillo-voice-", suffix=".aiff")
        os.close(fd)
        atexit.register(_remove, _ns_file)
    _ns.setRate_(_NORMAL_WPM * _factor(rate))
    url = Foundation.NSURL.fileURLWithPath_(_ns_file)
    if not _ns.startSpeakingString_toURL_(text, url):
        raise RuntimeError("the Apple voice did not start")
    end = time.monotonic() + WAIT
    while _ns.isSpeaking():
        if time.monotonic() > end:
            _ns.stopSpeaking()
            raise TimeoutError("the Apple voice did not finish the sentence")
        time.sleep(0.002)
    audio, error = AVFoundation.AVAudioFile.alloc().initForReading_commonFormat_interleaved_error_(
        url, AVFoundation.AVAudioPCMFormatInt16, False, None)
    if audio is None:
        raise RuntimeError(f"the Apple voice's audio cannot be read: {error}")
    n = audio.length()
    if not n:
        return np.zeros(0, np.int16), 22050
    buffer = AVFoundation.AVAudioPCMBuffer.alloc().initWithPCMFormat_frameCapacity_(audio.processingFormat(), n)
    ok, error = audio.readIntoBuffer_error_(buffer, None)
    if not ok:
        raise RuntimeError(f"the Apple voice's audio cannot be read: {error}")
    pcm = np.frombuffer(buffer.int16ChannelData()[0].as_buffer(buffer.frameLength()), np.int16).copy()
    return pcm, int(audio.processingFormat().sampleRate())


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def synthesize(text: str, rate: int, hz: int) -> np.ndarray:
    """The sentence spoken by the Apple voice: 16-bit mono samples at hz. rate: the reader's speed (-10..10)."""
    from ..speech import _resample

    main = threading.current_thread() is threading.main_thread()
    if main:
        pcm, since = _with_av(text, rate)
    else:
        with _ns_lock:
            pcm, since = _with_ns(text, rate)
    return _resample(pcm, since, hz)
