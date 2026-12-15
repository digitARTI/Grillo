# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's modules load on every system: on macOS the Windows libraries are simply not created."""

import importlib

import pytest

READER_MODULES = ["keys", "key_guard", "events", "speech", "web", "page", "understand", "review", "touchpad",
                  "labels", "commands", "app_modules.programs", "platform", "reader"]


@pytest.mark.parametrize("name", READER_MODULES)
def test_reader_modules_load_on_every_system(name):
    importlib.import_module(f"grillo.{name}")
