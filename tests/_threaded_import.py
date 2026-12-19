# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Imports grillo.stt, grillo.tts or grillo.open_mic in a thread of its own."""

import threading

import pytest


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
