# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Checks the files of a release, before its draft is published.

    python tools/check_release_assets.py X.Y.Z [--repo OWNER/NAME]

It asks `gh` what the release vX.Y.Z (a draft too) holds, and says one per line which files are missing and which are
there without being expected. Then it downloads install-grillo.sh from the release and compares it, byte for byte,
with the file of the release's commit in this repository (the tag; a draft has none yet, so the commit it targets), and
looks that it does not carry the development key. Exit code 0 only when nothing is missing and the script is that one;
an unexpected file is only said. It changes nothing."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = "install-grillo.sh"

# The one list of what a release holds; {v} is the version. docs/releasing.md lists the same, and a test compares them.
# The Mac names are fixed: installed copies look only for them (docs/compat-contracts.md, 17.5).
ASSETS = (
    "grillo-{v}.zip", "grillo-{v}.json", "grillo-{v}.json.sig",                      # tools/publish_release.py
    "grillo-{v}-installer.json", "grillo-{v}-installer.json.sig",                    # tools/sign_installer.py
    "Grillo-Setup-{v}-unsigned.exe", "Grillo-Setup-{v}-unsigned.exe.sha256",         # the Windows installer
    *(name.replace("{arch}", arch) for arch in ("arm64", "x86_64") for name in (    # tools/sign_mac_package.py
        "Grillo-mac-{arch}-{v}.tar.gz", "Grillo-mac-{arch}-{v}.tar.gz.sig",
        "grillo-{v}-mac-{arch}.json", "grillo-{v}-mac-{arch}.json.sig")),
    SCRIPT,
)


def expected_assets(version: str) -> list[str]:
    return [name.format(v=version) for name in ASSETS]


def run_gh(command: list[str], **options) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT,
                          **options)


def gh(*arguments: str, repo: str | None) -> str:
    command = ["gh", "release", *arguments, *(["--repo", repo] if repo else [])]
    try:
        r = run_gh(command)
    except OSError as e:
        raise SystemExit(f"gh cannot be run: {e}")
    if r.returncode:
        raise SystemExit(f"gh release {arguments[0]} failed: {r.stderr.strip()}")
    return r.stdout


def committed_script(revision: str, repo: Path = ROOT) -> bytes | None:
    """install-grillo.sh as it is at the revision; None if git, the revision or the file is not there."""
    try:
        r = subprocess.run(["git", "-C", str(repo), "show", f"{revision}:{SCRIPT}"], capture_output=True)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def key_problem(script: bytes) -> str | None:
    """Why the script's KEY block cannot be released, or None."""
    block = re.search(rb"(?ms)^# BEGIN GRILLO KEY$(.*?)^# END GRILLO KEY$", script)
    cert = block and re.search(rb"(?m)^GRILLO_CERT='([0-9a-f]{40})'", block.group(1))
    if not cert or not re.search(rb"(?m)^GRILLO_KEY='-----BEGIN PUBLIC KEY-----", block.group(1)):
        return f"{SCRIPT} has no complete KEY block"
    development = re.search(rb"(?m)^DEVELOPMENT_CERT='([0-9a-f]{40})'", script)
    if development and development.group(1) == cert.group(1):
        return f"{SCRIPT} carries the development key: nobody can sign packages it accepts"
    return None


def script_problems(tag: str, target: str, repo: str | None) -> list[str]:
    """What is wrong with the release's install-grillo.sh."""
    with tempfile.TemporaryDirectory(prefix="grillo-release-") as folder:
        gh("download", tag, "--pattern", SCRIPT, "--dir", folder, repo=repo)
        try:
            script = (Path(folder) / SCRIPT).read_bytes()
        except OSError:
            return [f"{SCRIPT} was not downloaded"]
    committed = committed_script(tag)
    if committed is None and target:
        committed = committed_script(target)
    problems = []
    if committed is None:
        problems.append(f"{SCRIPT} cannot be compared: neither {tag} nor {target or 'its commit'} is in this "
                        "repository (git fetch, in a git checkout)")
    elif committed != script:
        problems.append(f"{SCRIPT} of the release differs from the one of its commit: upload that one again")
    if problem := key_problem(script):
        problems.append(problem)
    return problems


def check(version: str, repo: str | None = None) -> int:
    tag = f"v{version}"
    release = json.loads(gh("view", tag, "--json", "assets,isDraft,targetCommitish", repo=repo))
    names = [a["name"] for a in release["assets"]]
    expected = expected_assets(version)
    if f"Grillo-Setup-{version}.exe" in names:  # signed with a commercial certificate: no "-unsigned" in its names
        expected = [n.replace("-unsigned", "") for n in expected]
    missing = [n for n in expected if n not in names]
    for name in missing:
        print(f"Missing: {name}")
    for name in sorted(set(names) - set(expected)):
        print(f"Unexpected: {name}")
    problems = script_problems(tag, release.get("targetCommitish", ""), repo) if SCRIPT in names else []
    for problem in problems:
        print(problem)
    if missing or problems:
        return 1
    state = "draft" if release["isDraft"] else "published"
    print(f"Release {tag} ({state}): the {len(expected)} expected files are there, and {SCRIPT} is the committed one.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--repo", metavar="OWNER/NAME", help="the repository of the release (default: this checkout's)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print("The version has the form 1.2.3")
        return 1
    try:
        return check(a.version, a.repo)
    except SystemExit as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
