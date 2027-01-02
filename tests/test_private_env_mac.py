# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""No key in the memory where macOS keeps the variables a process was started with: any program of the user reads it, the
commands of the assistant too. The processes are real, and so is the question to macOS."""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "darwin":
    pytest.skip("the environment of the Mac's processes", allow_module_level=True)

from grillo import channel, private_env, supervisor

CODE = Path(private_env.__file__).parents[1]


def seen(pid: int) -> str:
    """What macOS says of a process to any program of the same user (KERN_PROCARGS2): its command line and variables."""
    lib, what, size = ctypes.CDLL(None), (ctypes.c_int * 3)(1, 49, pid), ctypes.c_size_t(1 << 20)
    text = ctypes.create_string_buffer(1 << 20)
    assert lib.sysctl(what, 3, text, ctypes.byref(size), None, 0) == 0
    return text.raw[:size.value].decode("utf-8", "replace")


WAIT = "import sys, time; print('pronto', flush=True); time.sleep(20)"


def _python(code, env, **options):
    return subprocess.Popen([sys.executable, "-c", code], env=env, cwd=CODE, stdout=subprocess.PIPE, text=True, **options)


@pytest.fixture
def env(tmp_path):
    return {**os.environ, "GRILLO_SETTINGS": str(tmp_path / "settings.json"), "GRILLO_POLICIES": "none", "VISIBILE": "si",
            "LLM_API_KEY": "FINTA-uno", "ALTRO_TOKEN": "FINTA-due", "LLM_BASE_URL": "https://io:FINTA-tre@esempio.invalid"}


def test_macos_shows_the_variables_also_after_they_are_removed(env):
    """Why all this: if it stops being so, private_env.py can go."""
    p = _python("import os; del os.environ['LLM_API_KEY']; " + WAIT, env)
    try:
        assert p.stdout.readline() == "pronto\n" and "FINTA-uno" in seen(p.pid)
    finally:
        p.kill()
        p.communicate()


def test_a_process_of_grillo_wipes_the_keys_and_still_has_them(env):
    p = _python("import os; from grillo import settings; print(settings.read('engines.brain.key'), settings.read("
                "'engines.brain.url'), 'LLM_API_KEY' in os.environ); " + WAIT, env)
    try:
        assert p.stdout.readline().split() == ["FINTA-uno", "https://io:FINTA-tre@esempio.invalid", "False"]
        p.stdout.readline()
        now = seen(p.pid)
        assert "FINTA" not in now and "VISIBILE=si" in now
    finally:
        p.kill()
        p.communicate()


PROXY = "http://io:FINTA-proxy@127.0.0.1:9"


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "https_proxy", "ALL_PROXY"])
def test_a_proxy_with_a_password_is_used_and_not_shown(env, name):
    """The libraries look for it in the environment by themselves. The programs started from here do not get it."""
    p = _python("import os, subprocess, urllib.request; from grillo import settings; import httpx;"
                "print(urllib.request.getproxies().get(os.environ['CHE']));"
                "print(len([m for m in httpx.Client()._mounts.values() if m]));"
                "print(subprocess.run(['/usr/bin/env'], capture_output=True, text=True).stdout.count('FIN' + 'TA')); " + WAIT,
                {**env, name: PROXY, "CHE": name.lower().removesuffix("_proxy")})
    try:
        assert p.stdout.readline().strip() == PROXY and int(p.stdout.readline()) > 0
        assert p.stdout.readline() == "0\n" and p.stdout.readline() == "pronto\n"
        assert "FINTA" not in seen(p.pid)
    finally:
        p.kill()
        p.communicate()


@pytest.mark.parametrize("address", ["https://esempio.invalid/v1?key=FINTA-url", "https://esempio.invalid/FINTA-via/v1"],
                         ids=["query", "path"])
def test_a_key_in_an_address_is_not_shown(env, address):
    p = _python("from grillo import settings; print(settings.read('engines.brain.url'), flush=True); " + WAIT,
                {**env, "LLM_BASE_URL": address, "ALTRO_INDIRIZZO": "https://esempio.invalid/?api_key=FINTA-altro"})
    try:
        assert p.stdout.readline().strip() == address and p.stdout.readline() == "pronto\n"
        assert "FINTA" not in seen(p.pid)
    finally:
        p.kill()
        p.communicate()


def test_the_env_file_does_not_reach_the_children(tmp_path, monkeypatch):
    for name in ("LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(private_env, "values", {})
    (tmp_path / ".env").write_text("LLM_API_KEY=FINTA-file\nLLM_MODEL=modello\n")
    monkeypatch.setenv("LLM_MODEL", "x")   # so that monkeypatch takes it away at the end
    monkeypatch.delenv("LLM_MODEL")
    private_env.load(tmp_path / ".env")
    assert "LLM_API_KEY" not in os.environ and os.environ["LLM_MODEL"] == "modello"
    assert private_env.everything()["LLM_API_KEY"] == "FINTA-file"


CHILD = """
import json, sys, time
from grillo import channel, private_env, settings
import urllib.request
print(json.dumps([settings.read('engines.brain.key'), channel.present(), urllib.request.getproxies().get("https")]), flush=True)
link = channel.Link(%r, lambda msg, data: None)
time.sleep(20)
"""


@pytest.mark.parametrize("who", ["nucleo", "assistente", "interfaccia"])
def test_the_children_of_the_supervisor_show_no_key(monkeypatch, tmp_path, env, who):
    """The supervisor's real start and the real channel; in the child, the first thing each of them does."""
    monkeypatch.setattr(private_env, "values", {"LLM_API_KEY": "FINTA-uno"})
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    private_env.hide()
    monkeypatch.setenv("GRILLO_SETTINGS", env["GRILLO_SETTINGS"])
    monkeypatch.setenv("GRILLO_POLICIES", "none")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    s = supervisor.Supervisor(processes=[who])
    out = tmp_path / "detto"
    monkeypatch.setattr(s, "_command", lambda name: ["/bin/sh", "-c", 'exec "$0" -c "$1" > "$2"', sys.executable, CHILD % name, str(out)])
    monkeypatch.setattr(s, "_voiceover_environment", lambda f: {})
    child = None
    try:
        s.start(who)
        child = s.children[who].process
        end = time.monotonic() + 20
        while who not in s.hub.linked() and time.monotonic() < end:
            time.sleep(0.05)
        assert who in s.hub.linked()   # the key of the channel arrived
        assert json.loads(out.read_text()) == ["FINTA-uno", True, PROXY]
        now = seen(child.pid)
        assert "FINTA" not in now and s.hub.key.hex() not in now and channel.ENVIRONMENT + "=" not in now
    finally:
        if child:
            child.kill()
            child.wait()
        s.hub.close()


def test_a_child_that_falls_at_once_does_not_stop_the_supervisor():
    p = private_env.start(["/usr/bin/true"], {"X": "y" * 200_000}, dict(os.environ))
    assert p.wait(5) == 0
