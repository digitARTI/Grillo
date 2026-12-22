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
_chosen_for: str | None = None  # the reader.voice_apple the cache was made for: another one makes a new choice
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


def _wanted() -> str:
    from ..settings import read

    try:
        return str(read("reader.voice_apple") or "")
    except Exception:
        log.debug("reader.voice_apple not readable", exc_info=True)
        return ""


def _voice():
    """The AVSpeechSynthesisVoice of reader.voice_apple if it exists, else the one of Grillo's language, chosen
    once for each value of the setting. None: the system's default voice."""
    import AVFoundation

    from ..languages import profile

    global _chosen, _voice_id, _chosen_for
    wanted = _wanted()
    with _voice_lock:
        if (_chosen is not None or _voice_id is not None) and _chosen_for == wanted:
            return _chosen
        if _chosen_for is not None and _chosen_for != wanted:
            _reset_synth()
        voices = list(AVFoundation.AVSpeechSynthesisVoice.speechVoices())
        voice = next((v for v in voices if wanted and str(v.identifier()) == wanted), None)
        if wanted and voice is None:
            log.warning("The Apple voice chosen in the settings is not there: using the best one of the language")
        if voice is None:
            code = profile().code
            default = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(code)
            voice = _pick(voices, code, str(default.identifier()) if default is not None else None)
            if voice is None:
                log.warning("No Apple voice for the language %s: using the system's default voice", code)
                voice = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(None)
        # Even the system's default can be missing: then NSSpeechSynthesizer chooses ("" = chosen, none).
        _chosen, _voice_id, _chosen_for = voice, (str(voice.identifier()) if voice is not None else ""), wanted
        return voice


def _reset_synth() -> None:
    """The NSSpeechSynthesizer was made with the old voice: the next sentence makes a new one."""
    global _ns
    _ns = None


def listing(code: str) -> list[dict]:
    """The voices of the language, as {"id", "nome", "lingua"}, best first (the order of _pick)."""
    import AVFoundation

    default = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(code)
    default_id = str(default.identifier()) if default is not None else None

    def language(v) -> str:
        return str(v.language()).replace("_", "-").split("-")[0].lower()

    def rank(v):
        ident = str(v.identifier())
        return (int(v.quality()), ident.startswith("com.apple.voice."), ident == default_id)

    ours = sorted((v for v in AVFoundation.AVSpeechSynthesisVoice.speechVoices() if language(v) == code),
                  key=rank, reverse=True)
    return [{"id": str(v.identifier()), "nome": str(v.name()), "lingua": str(v.language())} for v in ours]


def voice_name() -> str:
    """The name of the voice used, for the log ("Alice (it-IT)")."""
    try:
        v = _voice()
        return f"{v.name()} ({v.language()})" if v is not None else "Apple"
    except Exception:
        log.debug("Apple voice name not available", exc_info=True)
        return "Apple"


_by_language: dict[str, str] | None = None  # language -> the identifier of its best voice; None: not listed yet
_listing: threading.Thread | None = None
_listing_lock = threading.Lock()


def _list_languages() -> None:
    """The best voice of every language, listed once: it takes seconds."""
    global _by_language
    try:
        import AVFoundation

        voices = list(AVFoundation.AVSpeechSynthesisVoice.speechVoices())
        codes = {str(v.language()).replace("_", "-").split("-")[0].lower() for v in voices}
        _by_language = {code: str(_pick(voices, code).identifier()) for code in codes}
    except Exception:  # without the list the voice just does not change
        log.warning("Apple voices not listed", exc_info=True)
        _by_language = {}


def speaks(language: str) -> bool:
    """A voice of that language is on this Mac (for reader.voice_by_language). It is asked while a key waits: the
    first time it only starts the listing, and says no until that is done."""
    global _listing
    if _by_language is None:
        with _listing_lock:
            if _listing is None:
                _listing = threading.Thread(target=_list_languages, name="voci-apple", daemon=True)
                _listing.start()
        return False
    return language in _by_language


def _with_ns(text: str, rate: int, language: str = "") -> tuple[np.ndarray, int]:
    """NSSpeechSynthesizer to a temporary file, read back with AVAudioFile as 16-bit samples."""
    import AppKit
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
    url = Foundation.NSURL.fileURLWithPath_(_ns_file)
    try:
        if language and not _ns.setVoice_((_by_language or {}).get(language)):
            raise RuntimeError("NSSpeechSynthesizer does not know the voice of the language")
        _ns.setRate_(_NORMAL_WPM * _factor(rate))  # after the voice: choosing one brings back its own rate
        return _speak_and_read(text, url)
    finally:
        if language:
            _ns.setVoice_(_voice_id or None)
        # Removed at once: the reader ends with os._exit, which skips the atexit, and each start left a file.
        _remove(_ns_file)


def _speak_and_read(text: str, url) -> tuple[np.ndarray, int]:
    """The sentence written by _ns to url, read back as 16-bit samples."""
    import AVFoundation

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


def synthesize(text: str, rate: int, hz: int, language: str = "") -> np.ndarray:
    """The sentence spoken by the Apple voice: 16-bit mono samples at hz. rate: the reader's speed (-10..10)."""
    import objc

    from ..speech import _resample

    with _ns_lock, objc.autorelease_pool():  # the voice's thread never ends: nothing else would free its objects
        pcm, since = _with_ns(text, rate, language)
    return _resample(pcm, since, hz)
