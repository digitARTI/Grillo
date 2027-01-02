# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prepares and publishes a release with the code-only update.

    python tools/publish_release.py VERSION --key ~/.grillo-firma/uso.key [--notes TEXT] [--dry-run]

VERSION must be higher than the one in grillo/version.py. It builds in dist/release/ the zip of the files of
grillo\\ that git knows (with the new version), the manifest and the signature; then it saves the version with a commit,
pushes and creates the DRAFT `gh release create vVERSION --draft --target <commit>`. It does not start the CI: the
workflows on GitHub are turned off, so the installer is built on a Windows PC and added to the draft by hand (--ci
starts rilascio.yml, if it is turned on again). The release is published by hand, at the end. With --dry-run it
builds and checks everything without touching anything. Without --dry-run the tree must be clean. It refuses to start if the key file is
inside the repository, and to upload if a release file contains the bytes of the secret key. It also refuses
(with --dry-run too) when nativo/ or modelli.sha256 changed since the last release tag but BASE did not; the documents
(*.md), the sources of the programs in nativo/ and the liblouis of the Mac (two files, MAC_NATIVE) do not count. A
changed library or avvio.py, which a code-only update does not bring to Windows, is only a note. It refuses too when requirements-mac.lock (the libraries of the
Mac package) changed since that tag but MAC_BASE did not. Once the tag has the Mac app, also when mac/, avvio.py, APP_MAC or
liblouis changed without a higher MAC_BASE, and when mac/launcher.c, mac/Info.plist.in, mac/Grillo.icns or mac/*.lproj changed
without a higher APP_MAC.
The Italian spellings of 0.2.1 and earlier (--chiave, --note, --prova) still work, hidden from --help.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from grillo import aggiorna  # noqa: E402
from package_check import package_problem  # noqa: E402

SKIP = {"__pycache__"}


def bump_version(text: str, version: str) -> str:
    """The text of grillo/version.py with VERSION set to the new version (an error if it is not there)."""
    new, n = re.subn(r'(?m)^VERSION = "[^"]*"', f'VERSION = "{version}"', text)
    if n != 1:
        raise SystemExit("grillo/version.py has no VERSION = \"...\" line to bump")
    return new


def key_outside_repo(signing_key: Path, repo: Path = ROOT) -> bool:
    return not signing_key.resolve().is_relative_to(repo.resolve())


def contains_key(file: Path, secret_hex: str) -> bool:
    """Whether the secret key is in the file, or in an entry of a zip (compressed, its bytes cannot be seen outside)."""
    def found(data: bytes) -> bool:
        return bytes.fromhex(secret_hex) in data or secret_hex.encode() in data

    if found(file.read_bytes()):
        return True
    if not zipfile.is_zipfile(file):
        return False
    with zipfile.ZipFile(file) as z:
        return any(found(z.read(name)) for name in z.namelist())


# A code-only update replaces grillo\ alone: new files here need the full package, so a higher BASE.
NEEDS_BASE = ("nativo/", "modelli.sha256")
# Not these, in nativo/: the documents, which no code reads, and the sources of the programs, which are not in the
# package. The programs built from them (nativo/*.exe) are in the repo too, and count.
PROGRAM_SOURCES = ("nativo/lettore/", "nativo/nvdactl/", "nativo/protetto/")
SOURCE_SUFFIXES = (".c", ".idl", ".acf", ".manifest", ".ps1")
# Nor these two files, and no other: liblouis for the Mac and how it is built. The Windows package does not hold them;
# the Mac package does (liblouis.dylib), so they count for MAC_BASE (mac_app_problems).
MAC_NATIVE = ("nativo/liblouis/liblouis.dylib", "nativo/liblouis/build_mac.sh")


def needs_base(file: str) -> bool:
    """Whether a change to this file of the repo reaches the installs only with the full package."""
    if file in MAC_NATIVE or file.startswith("nativo/") and file.endswith(".md"):
        return False
    if file.startswith(PROGRAM_SOURCES) and file.endswith(SOURCE_SUFFIXES):
        return False
    return file.startswith(NEEDS_BASE)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def previous_tag(repo: Path = ROOT) -> str | None:
    """The highest vX.Y.Z tag in the history of HEAD: the last published release (drafts have no tag)."""
    tags = [t for t in _git(repo, "tag", "--merged", "HEAD", "--list", "v*").split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    return max(tags, key=lambda t: aggiorna.numbers(t[1:]), default=None)


def base_of(text: str) -> int | None:
    m = re.search(r"(?m)^BASE = (\d+)", text)
    return int(m.group(1)) if m else None


def base_problem(changed: list[str], old_base: int | None, new_base: int, tag: str) -> str | None:
    """An explanation if files outside grillo\\ changed since the tag but BASE did not; otherwise None."""
    outside = sorted(f for f in changed if needs_base(f))
    if not outside or old_base is None or new_base > old_base:
        return None
    shown = ", ".join(outside[:5]) + (f" and {len(outside) - 5} more" if len(outside) > 5 else "")
    return (f"Files in nativo/ or modelli.sha256 changed since {tag} ({shown}), but BASE is still {new_base}. "
            "A code-only update replaces only grillo\\, so the installs that take it would miss these files. "
            "Raise BASE in grillo/version.py: older versions will then say that the full package is needed.")


LIBRARIES = ("requirements.txt", "requirements-windows.lock")


def libraries_note(changed: list[str], tag: str) -> str | None:
    """Notes on what changed since the tag and a code-only update does not bring: the libraries, avvio.py. They do not
    stop the release: BASE goes up only if the new code does not run with the old ones."""
    notes = []
    if files := [f for f in changed if f in LIBRARIES]:
        notes.append(f"NOTE: {', '.join(files)} changed since {tag}. Whoever updates only the code keeps the old "
                     "libraries: if one fixes a vulnerability, or the code needs it, raise BASE or ask for the full "
                     "installer in the notes.")
    if "avvio.py" in changed:
        notes.append(f"NOTE: avvio.py changed since {tag}. Installed Windows copies keep the old avvio.py until a full "
                     "installer, so the new grillo\\ code must keep working with the old one.")
    return "\n".join(notes) or None


MAC_LIBRARIES = "requirements-mac.lock"


def mac_base_of(text: str) -> int:
    """MAC_BASE in the text of grillo/version.py; 1 where it is not there yet (up to 0.2.19), as a manifest without
    base_mac counts."""
    m = re.search(r"(?m)^MAC_BASE = (\d+)", text)
    return int(m.group(1)) if m else 1


def _at_tag(repo: Path, tag: str, name: str) -> str | None:
    """The file as it was at the tag; None if it was not there."""
    r = subprocess.run(["git", "-C", str(repo), "show", f"{tag}:{name}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def mac_base_problem(changed: list[str], existed: bool, old_mac_base: int, new_mac_base: int, tag: str) -> str | None:
    """An explanation if the libraries of the Mac package changed since the tag but MAC_BASE did not; otherwise None.
    A file that was not there at the tag is the first one: no Mac package has other libraries."""
    if MAC_LIBRARIES not in changed or not existed or new_mac_base > old_mac_base:
        return None
    return (f"{MAC_LIBRARIES} changed since {tag}, but MAC_BASE is still {new_mac_base}. A code-only update replaces "
            "only grillo/, so the Macs installed as an app would run the new code with the old libraries. Raise "
            "MAC_BASE in grillo/version.py: those Macs will then ask for the whole package.")


def app_mac_of(text: str) -> int:
    """APP_MAC in the text of grillo/version.py; 1 where it is not written."""
    m = re.search(r"(?m)^APP_MAC = (\d+)", text)
    return int(m.group(1)) if m else 1


# What of the Mac app is outside grillo/: it reaches an installed Mac only with the whole package.
MAC_OUTSIDE = ("mac/", "avvio.py")
# The files the app is built from. The install script replaces Grillo.app only for a higher APP_MAC.
APP_SOURCES = re.compile(r"mac/(launcher\.c|Info\.plist\.in|Grillo\.icns|[^/]+\.lproj/.+)")
MAC_APP = "mac/launcher.c"  # at the last tag: Macs may have Grillo installed as an app


def of_mac_package(file: str) -> bool:
    """Whether the Mac package holds this file of the repo outside grillo/, or is built from it. Of nativo/, liblouis
    with its tables and its license (tools/create_mac_package.py copy_liblouis)."""
    return (file.startswith(MAC_OUTSIDE) or file in MAC_NATIVE or file == "nativo/liblouis/COPYING.LESSER"
            or file.startswith("nativo/liblouis/tables/"))


def mac_app_problems(changed: list[str], old: str, new: str, tag: str) -> list[str]:
    """What the installed Macs would never receive, old and new being grillo/version.py at the tag and now: files of
    the app, avvio.py and liblouis without a higher MAC_BASE, a changed app without a higher APP_MAC."""
    problems = []
    outside = sorted(f for f in changed if of_mac_package(f))
    if app_mac_of(new) != app_mac_of(old):
        outside.append("APP_MAC")
    if outside and mac_base_of(new) <= mac_base_of(old):
        shown = ", ".join(outside[:5]) + (f" and {len(outside) - 5} more" if len(outside) > 5 else "")
        problems.append(f"What an installed Mac gets only with the whole package changed since {tag} ({shown}), but "
                        f"MAC_BASE is still {mac_base_of(new)}: raise it in grillo/version.py.")
    app = sorted(f for f in changed if APP_SOURCES.fullmatch(f))
    if app and app_mac_of(new) <= app_mac_of(old):
        problems.append(f"Grillo.app changed since {tag} ({', '.join(app)}), but APP_MAC is still {app_mac_of(new)}: "
                        "the install script would keep the old app. Raise APP_MAC in grillo/version.py.")
    return problems


def needs_mac_base(changed: list[str], tag: str, repo: Path = ROOT) -> str | None:
    """What the files changed since the tag ask of MAC_BASE and APP_MAC, one problem per line; None if nothing.
    Stricter than the rule for the Windows libraries, which is only a note. Where the tag has no Mac app, only the
    libraries count: no Mac has an app or an avvio.py to replace."""
    old = _at_tag(repo, tag, "grillo/version.py") or ""
    new = (repo / "grillo" / "version.py").read_text(encoding="utf-8")
    problems = []
    if MAC_LIBRARIES in changed:
        problems.append(mac_base_problem(changed, _at_tag(repo, tag, MAC_LIBRARIES) is not None, mac_base_of(old),
                                         mac_base_of(new), tag))
    if _at_tag(repo, tag, MAC_APP) is not None:
        problems += mac_app_problems(changed, old, new, tag)
    return "\n".join(p for p in problems if p) or None


def check_base(repo: Path = ROOT) -> str | None:
    """base_problem() and needs_mac_base() against the previous release tag, one per line if both; None if there
    is no tag to compare with."""
    if base_of((repo / "grillo" / "version.py").read_text(encoding="utf-8")) == 5:
        return "BASE 5 was only 0.2.6's, which would take this release without its new files: use 6."
    tag = previous_tag(repo)
    if tag is None:
        return None
    # --no-renames: of a file moved elsewhere, the old name too.
    changed = _git(repo, "diff", "--name-only", "--no-renames", f"{tag}..HEAD").splitlines()
    if note := libraries_note(changed, tag):
        print(note)
    old = None
    for name in ("grillo/version.py", "grillo/versione.py"):  # versione.py up to 0.1.19
        r = subprocess.run(["git", "-C", str(repo), "show", f"{tag}:{name}"], capture_output=True, text=True)
        if r.returncode == 0:
            old = base_of(r.stdout)
            break
    new = base_of((repo / "grillo" / "version.py").read_text(encoding="utf-8"))
    problems = [base_problem(changed, old, new if new is not None else 0, tag), needs_mac_base(changed, tag, repo)]
    return "\n".join(p for p in problems if p) or None  # both, not the second only after the first is fixed


PUSH_COMMAND = ["git", "push", "origin", "HEAD:main"]


def push_problem(repo: Path = ROOT) -> str | None:
    """Why HEAD cannot be pushed to main as it is, or None. Fetches origin/main and wants it to be an ancestor of HEAD:
    HEAD is then main's tip plus our commits, and nobody pushed to main meanwhile."""
    r = subprocess.run(["git", "-C", str(repo), "fetch", "--quiet", "origin", "main"], capture_output=True, text=True)
    if r.returncode:
        return "Could not fetch origin/main: " + (r.stderr.strip() or "git fetch failed")
    r = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", "origin/main", "HEAD"])
    if r.returncode:
        return ("origin/main is not an ancestor of HEAD: someone pushed to main, or this branch does not start from it. "
                "Rebase on origin/main and run the script again.")
    return None


def push_failed_message() -> str:
    """What to do when the push is rejected: version.py is already committed locally, and a re-run would say that the
    version is not higher."""
    return ("The push failed (someone may have pushed to main meanwhile): not publishing the release. The version commit "
            "is still local. Undo it with `git reset --hard HEAD~1`, update from origin/main (`git pull --ff-only origin "
            "main`), and run the script again.")


def release_commands(version: str) -> list[list[str]]:
    """The git commands that save the version and push it to main (the push is explicit: a local branch such as
    rilascio-X has no upstream of the same name, and a plain `git push` fails)."""
    return [["git", "add", "grillo/version.py"], ["git", "commit", "-m", f"Version {version}"], PUSH_COMMAND]


def tracked(repo: Path) -> list[str]:
    """The files of grillo\\ that git knows: no local files, .DS_Store or forgotten secrets."""
    r = subprocess.run(["git", "-C", str(repo), "ls-files", "grillo"], capture_output=True, text=True, check=True)
    return [f for f in r.stdout.splitlines() if f and not SKIP & set(Path(f).parts) and not f.endswith(".pyc")]


def build(version: str, base: int, minimums: dict, note: str, output: Path, repo: Path = ROOT,
               py_version: str | None = None, base_mac: int | None = None) -> Path:
    """The zip and its manifest. base_mac (MAC_BASE of grillo/version.py, if not given) is for the Macs installed as
    an app, which do not look at base; the versions that do not know the key ignore it."""
    if base_mac is None:
        from grillo import version as v

        base_mac = v.MAC_BASE
    output.mkdir(parents=True, exist_ok=True)
    z = output / f"grillo-{version}.zip"
    names = sorted(tracked(repo))
    missing = {"grillo/__init__.py", "grillo/version.py", "grillo/aggiorna.py"} - set(names)
    if missing:
        raise SystemExit(f"These files are not in git, so they would not go into the update: {sorted(missing)}")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            if name == "grillo/version.py" and py_version is not None:
                zf.writestr(name, py_version)  # the new version, without touching the file before the commit
            else:
                zf.write(repo / name, name)
    aggiorna.check_zip(z)
    data = z.read_bytes()
    manifest = {"versione": version, "base": base, "base_mac": base_mac, "pacchetti_minimi": minimums, "file": z.name,
                 "dimensione": len(data), "sha256": hashlib.sha256(data).hexdigest(), "note": note}
    (output / f"grillo-{version}.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return z


def signature(version: str, key_hex: str, output: Path) -> Path:
    from nacl.signing import SigningKey

    k = SigningKey(bytes.fromhex(key_hex))
    m = (output / f"grillo-{version}.json").read_bytes()
    s = output / f"grillo-{version}.json.sig"
    s.write_bytes(k.sign(m).signature)
    if k.verify_key.encode().hex() not in aggiorna.KEYS:
        raise SystemExit("The key you sign with is not among KEYS in grillo/aggiorna.py: nobody would accept the release.")
    return s


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--key", type=Path, dest="signing_key", help="the Ed25519 secret key file (required)")
    ap.add_argument("--notes", default="", dest="note", help="the text of the release")
    ap.add_argument("--package", type=Path, default=ROOT / "dist" / "Grillo",
                    help="the package folder to check, if it exists (default dist/Grillo)")
    ap.add_argument("--dry-run", action="store_true", dest="trial", help="build and check, change nothing")
    ap.add_argument("--ci", action="store_true", dest="ci",
                    help="also start rilascio.yml on GitHub (turned off for now: by default the installer is built on a "
                         "Windows PC and added to the draft by hand)")
    hidden = {"help": argparse.SUPPRESS, "default": argparse.SUPPRESS}
    ap.add_argument("--chiave", type=Path, dest="signing_key", **hidden)
    ap.add_argument("--note", dest="note", **hidden)
    ap.add_argument("--prova", action="store_true", dest="trial", **hidden)
    ap.add_argument("--no-ci", action="store_true", dest="no_ci", **hidden)  # the default since the CI was turned off
    a = ap.parse_args(argv)
    if a.signing_key is None:
        ap.error("the following arguments are required: --key")
    return a


def main() -> int:
    a = parse_arguments()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print("The version has the form 1.2.3")
        return 1
    signing_key = a.signing_key.expanduser()
    if not key_outside_repo(signing_key):
        print("The secret key file is inside the repository: move it out.")
        return 1
    secret = signing_key.read_text().strip()
    from grillo import version as v

    if aggiorna.numbers(a.version) <= aggiorna.numbers(v.VERSION):
        print(f"The version must be higher than the one in grillo/version.py ({v.VERSION}).")
        return 1
    # The local tags may be behind GitHub: fetch them first (offline, the check uses what there is).
    subprocess.run(["git", "-C", str(ROOT), "fetch", "--tags", "--quiet"], capture_output=True)
    problem = check_base()
    if problem:
        print(problem)
        return 1
    if a.package.is_dir():
        problem = package_problem(a.package)
        if problem:
            print(problem)
            return 1
    else:
        print(f"Package check skipped: there is no folder {a.package} (the installer's package is built with "
              "tools/create_package.py, which checks it itself).")
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
    if dirty and not a.trial:
        print("There are uncommitted changes: commit first, then publish.\n" + dirty)
        return 1
    text = (ROOT / "grillo" / "version.py").read_text(encoding="utf-8")
    new = bump_version(text, a.version)
    output = ROOT / "dist" / "release"
    z = build(a.version, v.BASE, {}, a.note, output, py_version=new, base_mac=v.MAC_BASE)
    s = signature(a.version, secret, output)
    file = [z, output / f"grillo-{a.version}.json", s]
    if any(contains_key(f, secret) for f in file):
        print("A release file contains the secret key: not publishing.")
        return 1
    print("Ready:", *[str(f) for f in file], sep="\n  ")
    if a.trial:
        return 0
    # The tag must sit on the commit that contains the zip's code: first the commit and the push.
    problem = push_problem()
    if problem:
        print(problem)
        return 1
    (ROOT / "grillo" / "version.py").write_text(new, encoding="utf-8")
    for command in release_commands(a.version):
        if subprocess.run(command, cwd=ROOT).returncode:
            print(push_failed_message() if command == PUSH_COMMAND
                  else "The commit failed: not publishing the release.")
            return 1
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    # A DRAFT: nobody sees the new version (not even the updater) until you publish it by hand, after
    # the CI has also added the signed installer.
    r = subprocess.run(["gh", "release", "create", f"v{a.version}", *map(str, file), "--draft", "--title", f"Grillo {a.version}",
                        "--target", sha, "--notes", a.note or f"Grillo {a.version}"])
    if r.returncode:
        return r.returncode
    if not a.ci:
        print(f"\nDraft created, CI not started. Build the installer from {sha} on a Windows PC,\n"
              "sign it, add its files to the draft and publish by hand: the steps are in docs/releasing.md.")
        return 0
    r = subprocess.run(["gh", "workflow", "run", "rilascio.yml", "-f", f"version={a.version}", "-f", f"tag=v{a.version}",
                        "-f", f"commit={sha}"])
    print("\nDraft created. The CI is building and signing the installer (twenty or thirty minutes): `gh run list --workflow=rilascio.yml`.\n"
          "When it has finished, open the draft on GitHub, check the files and press «Publish release».")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
