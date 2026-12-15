# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Apple voices (Alice, Federica, Luca...) as the reader's backup voice on macOS, when Piper does not start.

The text is synthesized in memory, never on the speakers: the audio goes into the same always-open,
low-latency stream as Piper's (speech.py), so silencing and the timings work in the same way.

NSSpeechSynthesizer writes the sentence to a temporary file, read back at once with AVAudioFile: it works on
any thread and needs no run loop (about 25 ms for "Invia, pulsante" with Alice, once the voice is loaded).
AVSpeechSynthesizer (writeUtterance:toBufferCallback:) is not used: its callbacks arrive only on the main
queue (measured: called from another thread, even one turning its own run loop, they never come), and the
reader speaks from its voice thread.

The voice is chosen among AVSpeechSynthesisVoice's: the one of Grillo's language, the best quality first.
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
_voice_lock = threading.Lock()
_ns = None                     # the NSSpeechSynthesizer and its temporary file, made on first use
_ns_file: str | None = None
_ns_lock = threading.Lock()   # one sentence at a time in the file


def _factor(rate: int) -> float:
    """The reader's speed (-10..10) as a factor of the normal pace, the same as Piper's: 10 -> 2, -10 -> 0.5."""
    return 1 + 0.1 * rate if rate >= 0 else 1 / (1 - 0.1 * rate)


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
    """The AVSpeechSynthesisVoice of Grillo's language, chosen once. None: the system's default voice."""
    import AVFoundation

    from ..languages import profile

    global _chosen, _voice_id
    with _voice_lock:
        if _chosen is not None or _voice_id is not None:
            return _chosen
        code = profile().code
        default = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(code)
        voice = _pick(list(AVFoundation.AVSpeechSynthesisVoice.speechVoices()), code,
                      str(default.identifier()) if default is not None else None)
        if voice is None:
            log.warning("No Apple voice for the language %s: using the system's default voice", code)
            voice = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(None)
        # Even the system's default can be missing: then NSSpeechSynthesizer chooses ("" = chosen, none).
        _chosen, _voice_id = voice, (str(voice.identifier()) if voice is not None else "")
        return voice


def voice_name() -> str:
    """The name of the voice used, for the log ("Alice (it-IT)")."""
    try:
        v = _voice()
        return f"{v.name()} ({v.language()})" if v is not None else "Apple"
    except Exception:
        log.debug("Apple voice name not available", exc_info=True)
        return "Apple"


def _with_ns(text: str, rate: int) -> tuple[np.ndarray, int]:
    """NSSpeechSynthesizer to a temporary file, read back with AVAudioFile as 16-bit samples."""
    import AppKit
    import AVFoundation
    import Foundation

    global _ns, _ns_file
    if _ns is None:
        _voice()
        _ns = AppKit.NSSpeechSynthesizer.alloc().initWithVoice_(_voice_id or None)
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
    import objc

    from ..speech import _resample

    with _ns_lock, objc.autorelease_pool():  # the voice's thread never ends: nothing else would free its objects
        pcm, since = _with_ns(text, rate)
    return _resample(pcm, since, hz)
