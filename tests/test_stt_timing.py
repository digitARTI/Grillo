# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The transcription logs how long the audio was and how long Whisper took: numbers only, never what was said."""
import logging
from types import SimpleNamespace

import numpy as np
import pytest

stt = pytest.importorskip("grillo.stt")


def test_transcription_logs_its_times_and_not_the_words(caplog):
    t = stt.Transcriber.__new__(stt.Transcriber)
    t._whisper = SimpleNamespace(transcribe=lambda *a, **k: ([SimpleNamespace(text=" ciao mondo ")], None))
    with caplog.at_level(logging.INFO, logger="grillo.stt"):
        assert t(np.zeros(stt.RATE * 2, dtype=np.float32)) == "ciao mondo"
    line = next(r.getMessage() for r in caplog.records if "Transcribed" in r.getMessage())
    assert "2.0 s of audio" in line
    assert "ciao" not in line
