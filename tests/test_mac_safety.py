# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

GRILLO_PAIR = {"HIDKeyboardModifierMappingSrc": 0x700000039, "HIDKeyboardModifierMappingDst": 0x70000006D}
GET = ["hidutil", "property", "--get", "UserKeyMapping"]


def _plist(pairs):
    body = ",\n".join("    {\n        HIDKeyboardModifierMappingDst = %d;\n        HIDKeyboardModifierMappingSrc = %d;\n    }"
                      % (p["HIDKeyboardModifierMappingDst"], p["HIDKeyboardModifierMappingSrc"]) for p in pairs)
    return "(\n%s\n)" % body


class Runs:
    def __init__(self):
        self.calls, self.answers, self.broken = [], {}, False

    def __call__(self, args):
        self.calls.append(list(args))
        if self.broken:
            raise subprocess.CalledProcessError(1, args)
        return self.answers.get(tuple(args), "")

    def answer(self, args, text):
        self.answers[tuple(args)] = text

    def answer_get(self, pairs):
        self.answer(GET, _plist(pairs))

    def fail_everything(self):
        self.broken = True

    def last_set(self):
        sets = [c for c in self.calls if c[:3] == ["hidutil", "property", "--set"]]
        return json.loads(sets[-1][3])["UserKeyMapping"]


@pytest.fixture
def runs(monkeypatch):
    from grillo.mac import safety
    r = Runs()
    monkeypatch.setattr(safety, "_run", r)
    return r


def test_remap_adds_only_grillo_s_pair(runs):
    from grillo.mac import safety
    runs.answer(GET, "(null)")
    safety.remap_caps_lock(True)
    assert runs.last_set() == [GRILLO_PAIR]


def test_remap_keeps_the_other_mappings(runs):
    from grillo.mac import safety
    other = {"HIDKeyboardModifierMappingSrc": 0x700000064, "HIDKeyboardModifierMappingDst": 0x700000035}
    runs.answer_get([other, GRILLO_PAIR])
    safety.remap_caps_lock(False)
    assert runs.last_set() == [other]


def test_remap_on_twice_does_not_duplicate(runs):
    from grillo.mac import safety
    runs.answer_get([GRILLO_PAIR])
    safety.remap_caps_lock(True)
    assert runs.last_set() == [GRILLO_PAIR]


def test_caps_lock_remapped(runs):
    from grillo.mac import safety
    runs.answer(GET, "(null)")
    assert not safety.caps_lock_remapped()
    runs.answer_get([GRILLO_PAIR])
    assert safety.caps_lock_remapped()


def test_voiceover_commands(runs):
    from grillo.mac import safety
    safety.voiceover(True)
    safety.voiceover(False)
    assert runs.calls == [["open", "-b", "com.apple.VoiceOver"],
                          ["osascript", "-e", 'tell application "VoiceOver" to quit']]


def test_voiceover_running(runs):
    from grillo.mac import safety
    runs.answer(["pgrep", "-x", "VoiceOver"], "123\n")
    assert safety.voiceover_running()
    runs.answer(["pgrep", "-x", "VoiceOver"], "")
    assert not safety.voiceover_running()
    runs.fail_everything()
    assert not safety.voiceover_running()


def test_restore_removes_the_pair_and_turns_voiceover_on(runs):
    from grillo.mac import safety
    runs.answer_get([GRILLO_PAIR])
    safety.restore()
    assert runs.last_set() == []
    assert ["open", "-b", "com.apple.VoiceOver"] in runs.calls


def test_restore_never_raises(runs):
    from grillo.mac import safety
    runs.fail_everything()
    safety.restore()
    assert ["open", "-b", "com.apple.VoiceOver"] in runs.calls  # the second step is tried even if the first fails
