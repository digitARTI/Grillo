# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""tools/check_release_assets.py: the files a release must have before it is published. A fake gh stands for GitHub:
no network, and no git but in the one test that reads a repository made here."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("grillo.aggiorna")
import check_release_assets as C  # noqa: E402

SCRIPT = (ROOT / "install-grillo.sh").read_bytes()
VERSION = "1.2.3"


class Gh:
    """What `gh release view` and `gh release download` answer."""

    def __init__(self, names=None, draft=True, script=SCRIPT, commit="c0ffee", error=""):
        self.names = C.expected_assets(VERSION) if names is None else names
        self.draft, self.script, self.commit, self.error = draft, script, commit, error
        self.calls: list[list[str]] = []

    def __call__(self, command, **options):
        assert command[0] == "gh" and command[1] == "release"
        self.calls.append(list(command))
        if self.error:
            return subprocess.CompletedProcess(command, 1, "", self.error)
        if command[2] == "view":
            answer = {"assets": [{"name": n} for n in self.names], "isDraft": self.draft,
                      "targetCommitish": self.commit}
            return subprocess.CompletedProcess(command, 0, json.dumps(answer), "")
        assert command[2] == "download"
        (Path(command[command.index("--dir") + 1]) / "install-grillo.sh").write_bytes(self.script)
        return subprocess.CompletedProcess(command, 0, "", "")


@pytest.fixture
def committed(monkeypatch):
    """The script at the release's commit, without git. .asked: the revisions looked at; only .known are there."""
    class Repo:
        script, asked, known = SCRIPT, [], (f"v{VERSION}", "c0ffee")

        def read(self, revision):
            self.asked.append(revision)
            return self.script if revision in self.known else None

    repo = Repo()
    repo.asked = []
    monkeypatch.setattr(C, "committed_script", repo.read)
    return repo


def check(monkeypatch, capsys, gh, *arguments):
    monkeypatch.setattr(C, "run_gh", gh)
    code = C.main([VERSION, *arguments])
    return code, capsys.readouterr().out.splitlines()


def test_a_release_with_everything_passes(monkeypatch, capsys, committed):
    gh = Gh()
    code, out = check(monkeypatch, capsys, gh)
    assert code == 0 and len(out) == 1 and "16" in out[0] and "draft" in out[0]
    assert gh.calls[0][:4] == ["gh", "release", "view", f"v{VERSION}"] and "--repo" not in gh.calls[0]


def test_the_repository_given_goes_to_gh(monkeypatch, capsys, committed):
    gh = Gh(draft=False)
    code, out = check(monkeypatch, capsys, gh, "--repo", "owner/name")
    assert code == 0 and "published" in out[0]
    assert all(call[-2:] == ["--repo", "owner/name"] for call in gh.calls)


def test_missing_and_unexpected_files_are_said_one_per_line(monkeypatch, capsys, committed):
    names = [n for n in C.expected_assets(VERSION) if "x86_64" not in n] + ["notes.txt"]
    code, out = check(monkeypatch, capsys, Gh(names))
    assert code == 1
    assert [line for line in out if line.startswith("Missing: ")] == [
        f"Missing: {n}" for n in C.expected_assets(VERSION) if "x86_64" in n]
    assert "Unexpected: notes.txt" in out


def test_an_unexpected_file_alone_does_not_fail(monkeypatch, capsys, committed):
    code, out = check(monkeypatch, capsys, Gh([*C.expected_assets(VERSION), "notes.txt"]))
    assert code == 0 and "Unexpected: notes.txt" in out


def test_a_signed_installer_has_names_of_its_own(monkeypatch, capsys, committed):
    names = [n.replace("-unsigned", "") for n in C.expected_assets(VERSION)]
    code, out = check(monkeypatch, capsys, Gh(names))
    assert code == 0 and not [line for line in out if line.startswith(("Missing", "Unexpected"))]


def test_without_the_script_nothing_is_downloaded(monkeypatch, capsys, committed):
    gh = Gh([n for n in C.expected_assets(VERSION) if n != "install-grillo.sh"])
    code, out = check(monkeypatch, capsys, gh)
    assert code == 1 and out == ["Missing: install-grillo.sh"]
    assert [call[2] for call in gh.calls] == ["view"]


def test_a_script_that_differs_by_one_byte_fails(monkeypatch, capsys, committed):
    code, out = check(monkeypatch, capsys, Gh(script=SCRIPT.replace(b"\n", b"\r\n", 1)))
    assert code == 1 and any("differs" in line for line in out)


def test_a_draft_without_a_tag_is_compared_with_its_target_commit(monkeypatch, capsys, committed):
    committed.known = ("c0ffee",)
    assert check(monkeypatch, capsys, Gh())[0] == 0
    assert committed.asked == [f"v{VERSION}", "c0ffee"]


def test_a_commit_that_is_not_here_fails(monkeypatch, capsys, committed):
    committed.known = ()
    code, out = check(monkeypatch, capsys, Gh())
    assert code == 1 and any("git fetch" in line for line in out)


def test_the_development_key_fails_even_if_it_is_the_committed_one(monkeypatch, capsys, committed):
    development = re.search(rb"(?m)^DEVELOPMENT_CERT='([0-9a-f]{40})'", SCRIPT).group(1)
    ours = re.search(rb"(?m)^GRILLO_CERT='([0-9a-f]{40})'", SCRIPT).group(1)
    committed.script = SCRIPT.replace(b"GRILLO_CERT='" + ours, b"GRILLO_CERT='" + development)
    code, out = check(monkeypatch, capsys, Gh(script=committed.script))
    assert code == 1 and any("development" in line for line in out)


def test_a_script_without_the_key_block_fails(monkeypatch, capsys, committed):
    committed.script = b"#!/bin/bash\n"
    code, out = check(monkeypatch, capsys, Gh(script=committed.script))
    assert code == 1 and any("KEY block" in line for line in out)


def test_what_gh_says_when_it_fails_is_shown(monkeypatch, capsys, committed):
    code, out = check(monkeypatch, capsys, Gh(error="release not found"))
    assert code == 1 and "release not found" in out[0]


def test_without_gh_it_says_so(monkeypatch, capsys, committed):
    def missing(command, **options):
        raise FileNotFoundError("gh")

    code, out = check(monkeypatch, capsys, missing)
    assert code == 1 and "gh" in out[0]


def test_the_version_has_three_numbers(capsys):
    assert C.main(["v1.2.3"]) == 1
    assert "1.2.3" in capsys.readouterr().out


def test_the_script_is_read_from_the_commit_byte_for_byte(tmp_path):
    if not shutil.which("git"):
        pytest.skip("needs git")

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "core.autocrlf=false", *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "install-grillo.sh").write_bytes(b"#!/bin/bash\n# \xc3\xa8\n")
    git("add", "-A")
    git("commit", "-qm", "first")
    git("tag", "v1.2.3")
    (tmp_path / "install-grillo.sh").write_bytes(b"changed since\n")
    assert C.committed_script("v1.2.3", tmp_path) == b"#!/bin/bash\n# \xc3\xa8\n"
    assert C.committed_script("v9.9.9", tmp_path) is None


# --- the one list, and whoever else names these files -------------------------------------------

def test_the_names_are_those_the_tools_and_the_updater_use():
    import create_mac_package

    names = C.expected_assets(VERSION)
    assert len(names) == len(set(names)) == 16
    for arch in ("arm64", "x86_64"):
        package = create_mac_package.package_name(VERSION, arch)
        manifest = f"grillo-{VERSION}-mac-{arch}.json"
        assert {package, f"{package}.sig", manifest, f"{manifest}.sig"} <= set(names)
    assert {f"grillo-{VERSION}.zip", f"grillo-{VERSION}.json", f"grillo-{VERSION}.json.sig",
            f"grillo-{VERSION}-installer.json", f"grillo-{VERSION}-installer.json.sig", "install-grillo.sh"} <= set(names)


def test_the_documentation_lists_the_same_files():
    text = (ROOT / "docs" / "releasing.md").read_text(encoding="utf-8")
    section = text[text.index("**Check the draft**"):text.index("**Publish:**")]
    listed = re.findall(r"(?m)^ +- `([^`]+)`$", section)
    assert sorted(listed) == sorted(n.replace(VERSION, "X.Y.Z") for n in C.expected_assets(VERSION))
    assert "tools/check_release_assets.py X.Y.Z" in section
