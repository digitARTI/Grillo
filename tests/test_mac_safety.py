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
        self.calls, self.answers, self.broken, self.timeouts = [], {}, False, {}

    def __call__(self, args, timeout=None):
        self.calls.append(list(args))
        self.timeouts[tuple(args)] = timeout
        if self.broken:
            raise subprocess.CalledProcessError(1, args)
        if isinstance(self.answers.get(tuple(args)), BaseException):
            raise self.answers[tuple(args)]
        return self.answers.get(tuple(args), "")

    def answer(self, args, text):
        self.answers[tuple(args)] = text

    def answer_get(self, pairs):
        self.answer(GET, _plist(pairs))

    def fail_everything(self):
        self.broken = True

    def sets(self):
        return [c for c in self.calls if c[:3] == ["hidutil", "property", "--set"]]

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
    assert runs.sets() == []  # already as wanted: nothing is written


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
    assert runs.calls[:2] == [["open", "-b", "com.apple.VoiceOver"], ["pkill", "-x", "VoiceOver"]]
    assert all(c == ["pgrep", "-x", "VoiceOver"] for c in runs.calls[2:])


def test_voiceover_is_turned_off_quickly_and_without_an_automation_prompt(runs):
    """An AppleScript to VoiceOver asks the user for the Automation permission, and waits for the answer while the
    guardian watches: the process is ended instead, within QUIT_WITHIN seconds."""
    from grillo.mac import safety
    safety.voiceover(False)
    assert not [c for c in runs.calls if c[0] == "osascript"]
    assert 0 < runs.timeouts[("pkill", "-x", "VoiceOver")] <= 3 and safety.QUIT_WITHIN <= 3


def test_a_voiceover_just_started_is_ended_too(runs, monkeypatch):
    """Live test 18/12: VoiceOver just started by the guardian ignores the first SIGTERM (it ended 2-20 s later, or
    never), so the core restarted after a fall left it on and two voices spoke. The signal is sent again until it
    has gone."""
    from grillo.mac import safety
    monkeypatch.setattr(safety.time, "sleep", lambda s: None)
    alive = iter(["123\n"] * 3 + [""])
    runs.answers[("pgrep", "-x", "VoiceOver")] = None
    monkeypatch.setattr(safety, "voiceover_running", lambda: bool(next(alive)))
    safety.voiceover(False)
    assert runs.calls.count(["pkill", "-x", "VoiceOver"]) >= 2


def test_a_voiceover_that_never_ends_raises(runs, monkeypatch):
    from grillo.mac import safety
    clock = iter(range(0, 1000))
    monkeypatch.setattr(safety.time, "sleep", lambda s: None)
    monkeypatch.setattr(safety.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(safety, "voiceover_running", lambda: True)
    with pytest.raises(subprocess.SubprocessError):
        safety.voiceover(False)


def test_voiceover_already_off_is_not_an_error(runs):
    from grillo.mac import safety
    runs.answer(["pkill", "-x", "VoiceOver"], subprocess.CalledProcessError(1, ["pkill"]))  # no such process
    safety.voiceover(False)


@pytest.mark.parametrize("failure", [subprocess.CalledProcessError(3, ["pkill"]),
                                     subprocess.TimeoutExpired(["pkill"], 3)])
def test_voiceover_not_turned_off_raises(runs, failure):
    from grillo.mac import safety
    runs.answer(["pkill", "-x", "VoiceOver"], failure)
    with pytest.raises(subprocess.SubprocessError):
        safety.voiceover(False)


def test_a_command_is_stopped_at_its_timeout(monkeypatch):
    from grillo.mac import safety
    seen = {}

    def run(args, **options):
        seen.update(options)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    safety._run(["true"], timeout=2)
    assert seen["timeout"] == 2
    safety._run(["true"])
    assert seen["timeout"] == 15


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


OTHER = {"HIDKeyboardModifierMappingSrc": 0x700000064, "HIDKeyboardModifierMappingDst": 0x700000035}


def test_remap_on_keeps_the_other_mappings_and_appends_grillo_s_pair(runs):
    from grillo.mac import safety
    runs.answer_get([OTHER])
    safety.remap_caps_lock(True)
    assert runs.last_set() == [OTHER, GRILLO_PAIR]


def test_remap_off_without_grillo_s_pair_writes_nothing(runs):
    from grillo.mac import safety
    runs.answer_get([OTHER])
    safety.remap_caps_lock(False)
    assert runs.sets() == []


@pytest.mark.parametrize("empty", ["", "(null)\n", "(\n)\n", "( )", "()"])
def test_the_empty_answers_of_hidutil_mean_no_mappings(runs, empty):
    from grillo.mac import safety
    runs.answer(GET, empty)
    safety.remap_caps_lock(True)
    assert runs.last_set() == [GRILLO_PAIR]


@pytest.mark.parametrize("garbled", [
    "(\n    {\n        HIDKeyboardModifierMappingDst = 0x70000006D;\n    }\n)",  # hex, and half a pair
    "(\n    {\n        HIDKeyboardModifierMappingSrc = 30064771129;\n    }\n)",  # half a pair
    "<UserKeyMapping: HIDKeyboardModifierMapping something new>",
])
def test_an_unreadable_answer_never_wipes_the_user_s_mappings(runs, garbled):
    from grillo.mac import safety
    runs.answer(GET, garbled)
    for on in (True, False):
        with pytest.raises(ValueError):
            safety.remap_caps_lock(on)
    assert runs.sets() == []


def test_restore_with_an_unreadable_answer_writes_nothing_and_still_turns_voiceover_on(runs):
    from grillo.mac import safety
    runs.answer(GET, "HIDKeyboardModifierMapping ???")
    safety.restore()
    assert runs.sets() == []
    assert ["open", "-b", "com.apple.VoiceOver"] in runs.calls
