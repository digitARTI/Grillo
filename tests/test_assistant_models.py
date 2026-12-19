# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant finds its models in the install or in the user's data (model_files.find), and on Windows never
downloads Whisper small or Kokoro by itself: only the supervisor does, when the person asked (model_fetch.py)."""

import dataclasses
import logging
import sys
import threading
import time
import urllib.request
from types import SimpleNamespace

import numpy as np
import pytest

from grillo import install_mode, local_decider, model_fetch, model_files, route
from grillo.i18n import _
from grillo.model_files import GROUPS
from grillo.model_urls import KOKORO_MODEL, KOKORO_VOICES


def _import(name):
    """grillo.stt or grillo.tts, imported in a thread of its own: sounddevice starts PortAudio, which sets the COM mode
    of the thread that imports it (on Windows), and the UI Automation tests that follow need the main thread untouched."""
    found = {}

    def target():
        try:
            found["module"] = __import__(f"grillo.{name}", fromlist=[name])
        except ImportError as e:
            found["error"] = e
    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if "error" in found:
        pytest.skip(f"could not import grillo.{name}: {found['error']}")
    return found["module"]


def _fill(folder, group):
    for f in GROUPS[group]:
        p = folder / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as out:
            out.truncate(f.size)  # sparse: no real bytes


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """The install folder and the user's data folder, both empty."""
    root, data = tmp_path / "root", tmp_path / "data"
    monkeypatch.setattr(install_mode, "ROOT", root)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: data)
    return SimpleNamespace(root=root / "modelli", data=data / "modelli")


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("nothing is downloaded")
    monkeypatch.setattr(urllib.request, "urlretrieve", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    try:
        import huggingface_hub
    except ImportError:
        return
    monkeypatch.setattr(huggingface_hub, "snapshot_download", refuse)


@pytest.fixture
def whisper(monkeypatch):
    """faster_whisper.WhisperModel replaced: the arguments of each load."""
    loads = []

    def model(path, **k):
        loads.append((path, k))
        return SimpleNamespace()
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=model))
    return loads


@pytest.fixture
def kokoro(monkeypatch):
    """kokoro_onnx.Kokoro replaced: the files of each load."""
    loads = []

    class Kokoro:
        def __init__(self, model, voices):
            loads.append((model, voices))
    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=Kokoro))
    return loads


def _stt(monkeypatch, size="small"):
    stt = _import("stt")
    monkeypatch.setattr(stt, "CONFIG", dataclasses.replace(stt.CONFIG, whisper_model=size))
    return stt


def _speaker(tts, monkeypatch, output=None, piper_voice="it_IT-paola-medium"):
    """A Speaker with Kokoro as the assistant's voice, and its first sentence ("Pronto.") not said."""
    monkeypatch.setattr(tts, "CONFIG", dataclasses.replace(tts.CONFIG, tts_backend="kokoro",
                                                         models_dir=install_mode.ROOT / "modelli",
                                                         piper_voice_choice=piper_voice))
    monkeypatch.setattr(tts.Speaker, "_kokoro_audio", lambda self, text: None)
    monkeypatch.setattr(tts.Speaker, "_kokoro_worker", lambda self: None)
    return tts.Speaker(output=output)


@pytest.mark.parametrize("where", ["root", "data"])
def test_models_are_found_in_either_folder(folders, monkeypatch, no_network, whisper, kokoro, where):
    modelli = getattr(folders, where)
    for group in GROUPS:
        _fill(modelli, group)
    assert route.folder() == modelli / "classificatore" / "multilingual-e5-small"
    assert local_decider.folder() == modelli / "decisore"
    assert local_decider.available()
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    stt = _stt(monkeypatch)
    assert not stt.whisper_missing()
    stt.Transcriber()
    snapshot = modelli / GROUPS["whisper"][0].path.rsplit("/", 1)[0]
    assert whisper == [(str(snapshot), {"device": "cpu", "compute_type": "int8", "download_root": str(modelli / "whisper"),
                                        "local_files_only": True})]
    tts = _import("tts")
    assert _speaker(tts, monkeypatch)._kokoro is not None
    assert kokoro == [(str(modelli / "kokoro" / KOKORO_MODEL), str(modelli / "kokoro" / KOKORO_VOICES))]


def test_without_the_classifier_and_the_decider_the_install_folder_is_named(folders):
    # Missing everywhere: the same paths as before, for the log; the grammar and the network model decide.
    assert route.folder() == folders.root / "classificatore" / "multilingual-e5-small"
    assert local_decider.folder() == folders.root / "decisore"
    assert not local_decider.available()
    route._classifier = None
    route.prepare(wait=True)
    assert route._classifier is None


def test_on_windows_kokoro_and_whisper_small_never_download_by_themselves(folders, monkeypatch, no_network, whisper,
                                                                          kokoro):
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    stt = _stt(monkeypatch)
    assert stt.whisper_missing()
    with pytest.raises(stt.WhisperMissing):
        stt.Transcriber()
    assert whisper == []
    _fill(folders.data, "whisper")
    (folders.data / GROUPS["whisper"][1].path).unlink()   # a download not finished is not Whisper
    assert stt.whisper_missing()
    tts = _import("tts")
    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(PiperVoice=None))   # no Piper voice on the disk either
    assert _speaker(tts, monkeypatch)._kokoro is None
    assert kokoro == []
    assert not (folders.root / "kokoro").exists() and not (folders.data / "kokoro").exists()


def test_another_whisper_still_downloads(folders, monkeypatch, whisper):
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    _fill(folders.data, "whisper")   # the small one is there, but the person chose another
    stt = _stt(monkeypatch, "base")
    assert not stt.whisper_missing()
    stt.Transcriber()
    assert whisper == [("base", {"device": "cpu", "compute_type": "int8", "download_root": str(stt.CONFIG.whisper_dir),
                                 "local_files_only": False})]


def test_on_the_mac_whisper_small_and_kokoro_still_download(folders, monkeypatch, whisper, kokoro):
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: False)
    stt = _stt(monkeypatch)
    assert not stt.whisper_missing()
    stt.Transcriber()
    assert whisper[0][0] == "small" and whisper[0][1]["local_files_only"] is False
    tts = _import("tts")
    fetched = []

    def urlretrieve(url, path):
        fetched.append(url)
        open(path, "wb").close()
    monkeypatch.setattr(tts.urllib.request, "urlretrieve", urlretrieve)
    assert _speaker(tts, monkeypatch)._kokoro is not None
    assert len(fetched) == 2 and (folders.root / "kokoro" / KOKORO_MODEL).exists()


class _Link:
    """The channel to the supervisor: what the assistant sends."""
    made = []

    def __init__(self, who, on_message, on_closed=None):
        self.on_message, self.on_closed, self.sent = on_message, on_closed, []
        _Link.made.append(self)

    def send(self, msg, data=b""):
        self.sent.append(msg)
        return True


def test_without_whisper_the_assistant_says_why(folders, monkeypatch):
    assistant = pytest.importorskip("grillo.assistant")
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    stt = _stt(monkeypatch)
    monkeypatch.setattr(assistant, "Link", _Link)
    _Link.made.clear()
    asked = ["whisper", "kokoro"]
    monkeypatch.setattr(model_fetch, "requested", lambda: list(asked))
    run = threading.Thread(target=assistant.main, args=(lambda **k: pytest.fail("no Grillo without Whisper"),))
    run.start()
    try:
        for _wait in range(200):
            if _Link.made:
                break
            time.sleep(0.01)
        link = _Link.made[0]

        def answer():
            link.sent.clear()
            link.on_message({"t": "talk"}, b"")
            return [m["msg"] for m in link.sent if m.get("t") == "avviso"]
        starting = [_("The assistant is still getting ready, try again shortly.")]
        for _wait in range(500):   # until main() has looked for Whisper
            said = answer()
            if said != starting:
                break
            time.sleep(0.01)
        assert said == [_("The assistant is getting ready: its models are being downloaded. It will start by itself "
                          "when they are ready.")]
        asked[:] = ["kokoro"]   # Whisper is no longer asked for: the request was withdrawn
        said = answer()
        assert len(said) == 1 and _("Download the missing models") in said[0]
        assert stt.whisper_missing()
    finally:
        _Link.made[0].on_closed()
        run.join(5)
    assert not run.is_alive()


def test_without_kokoro_the_reader_voice_answers(folders, monkeypatch, no_network, kokoro):
    monkeypatch.setattr(model_files, "downloaded_on_request", lambda: True)
    tts = _import("tts")
    output = SimpleNamespace(texts=[], played=[], display=lambda text: None,
                             silence=lambda: None)
    output.text = lambda text, stop: output.texts.append(text)
    output.play = lambda audio, rate, stop, on_level=None: output.played.append(rate)
    loaded = []

    class Voice:
        def synthesize(self, sentence):
            return [SimpleNamespace(audio_int16_bytes=np.zeros(10, np.int16).tobytes(), sample_rate=22050)]
    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(PiperVoice=SimpleNamespace(
        load=lambda path: loaded.append(path) or Voice())))
    speaker = _speaker(tts, monkeypatch, output)
    speaker.say("Ciao.")
    assert output.texts == ["Ciao."] and output.played == [] and loaded == []
    piper = folders.root / "piper"   # the Piper voice in reserve is there: it speaks instead of the reader
    piper.mkdir(parents=True)
    for ext in (".onnx", ".onnx.json"):
        (piper / ("it_IT-paola-medium" + ext)).write_bytes(b"")
    speaker = _speaker(tts, monkeypatch, output)
    speaker.say("Ciao.")
    assert output.texts == ["Ciao."] and output.played == [22050]
    assert loaded == [str(piper / "it_IT-paola-medium.onnx")]


def test_transcription_logs_its_times_and_not_the_words(caplog):
    """The log says how long the audio was and how long Whisper took: numbers only, never what was said."""
    stt = _import("stt")
    t = stt.Transcriber.__new__(stt.Transcriber)
    t._whisper = SimpleNamespace(transcribe=lambda *a, **k: ([SimpleNamespace(text=" ciao mondo ")], None))
    with caplog.at_level(logging.INFO, logger="grillo.stt"):
        assert t(np.zeros(stt.RATE * 2, dtype=np.float32)) == "ciao mondo"
    line = next(r.getMessage() for r in caplog.records if "Transcribed" in r.getMessage())
    assert "2.0 s of audio" in line
    assert "ciao" not in line
