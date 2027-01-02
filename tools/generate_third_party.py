# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Regenerates the lists of libraries in THIRD_PARTY.md from requirements-windows.lock and requirements-mac.lock.

    python tools/generate_third_party.py              rewrites the list (reads the licenses from PyPI)
    python tools/generate_third_party.py --check  without network: does the list in THIRD_PARTY.md match the file?

The second list, of the Mac package, holds only what the first one does not: other libraries or other versions.

Licenses are read from PyPI's metadata; where PyPI does not say enough (or says too little, as for
packages that bundle other programs: FFmpeg, espeak-ng, Qt) the NOTE table below applies, written by
hand after reading the license files inside the Windows packages. A new library with the license
«to be verified» must be looked at by hand and added to NOTES.
"""

import argparse

from cliflags import add_flag
import concurrent.futures as cf
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements-windows.lock"
DOC = ROOT / "THIRD_PARTY.md"
HOME, END = "<!-- inizio-librerie -->", "<!-- fine-librerie -->"
MAC_LOCK = ROOT / "requirements-mac.lock"
MAC_HOME, MAC_END = "<!-- inizio-librerie-mac -->", "<!-- fine-librerie-mac -->"
TO_VERIFY = "to be verified"  # a license PyPI does not give: to read by hand and add to NOTES

NOTES = {
    "espeakng-loader": "MIT (the loader); contains espeak-ng, GPL-3.0-or-later",
    "kokoro-onnx": "MIT",
    "omegaconf": "BSD-3-Clause",
    "tokenizers": "Apache-2.0",
    "av": "BSD-3-Clause; contains FFmpeg built with GPL parts (x264, x265)",
    "opencv-python-headless": "Apache-2.0; contains FFmpeg (LGPL-2.1)",
    "onnxruntime": "MIT (with ThirdPartyNotices.txt)",
    "phonemizer": "GPL-3.0-or-later",
    "piper-tts": "GPL-3.0-or-later (with g2pW, Apache-2.0)",
    "pyside6-essentials": "LGPL-3.0 (chosen among LGPL-3.0, GPL-2.0 and GPL-3.0)",
    "shiboken6": "LGPL-3.0 (like PySide6)",
    "tqdm": "MPL-2.0 and MIT",
    "certifi": "MPL-2.0",
    "colorlog": "MIT",
    "pathvalidate": "MIT",
    "pillow": "MIT-CMU",
    "protobuf": "BSD-3-Clause",
    "flatbuffers": "Apache-2.0",
}


def canonical_name(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def read_lock(lock: Path | None = None) -> list[tuple[str, str]]:
    out = []
    for line in (lock or LOCK).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            n, v = line.split("==")
            out.append((n, v))
    return sorted(out, key=lambda r: r[0].lower())


def short_version(v: str) -> str:
    return v.split("!")[-1]  # winrt has an «epoch» in the version: the reader does not need it


def pypi_license(n: str, v: str) -> str:
    try:
        d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{n}/{v}/json", timeout=30))["info"]
    except Exception:
        d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{n}/json", timeout=30))["info"]
    lic = d.get("license_expression") or (d.get("license") or "").split("\n")[0][:70]
    cl = "; ".join(c.split(" :: ")[-1] for c in d.get("classifiers", []) if c.startswith("License ::"))
    return lic.strip() or cl or TO_VERIFY


def line(n: str, v: str, lic: str) -> str:
    return f"- {n} {short_version(v)}: {lic}"


def mac_only() -> list[tuple[str, str]]:
    """What the Mac package holds and the Windows one does not, at that version."""
    windows = {(canonical_name(n), short_version(v)) for n, v in read_lock()}
    return [(n, v) for n, v in read_lock(MAC_LOCK) if (canonical_name(n), short_version(v)) not in windows]


def list_from_pypi(voices: list[tuple[str, str]]) -> list[str]:
    with cf.ThreadPoolExecutor(12) as ex:
        licenses = list(ex.map(lambda r: NOTES.get(canonical_name(r[0])) or pypi_license(*r), voices))
    return [line(n, v, lic) for (n, v), lic in zip(voices, licenses)]


def list_in_document(home: str = HOME, end: str = END) -> list[str]:
    t = DOC.read_text(encoding="utf-8")
    if home not in t or end not in t:
        sys.exit(f"The placeholders {home} and {end} are missing in THIRD_PARTY.md")
    body = t.split(home, 1)[1].split(end, 1)[0]
    return [r for r in body.splitlines() if r.startswith("- ")]


def mac_list_in_document() -> list[str]:
    return list_in_document(MAC_HOME, MAC_END)


def differences(lock: list[tuple[str, str]], lines: list[str], lock_name: str) -> list[str]:
    in_lock = {(canonical_name(n), short_version(v)) for n, v in lock}
    in_doc = {(canonical_name(r[2:].split(" ")[0]), r[2:].split(" ")[1].rstrip(":")) for r in lines}
    if in_lock == in_doc:
        return []
    return [f"THIRD_PARTY.md does not match {lock_name}: regenerate it with tools/generate_third_party.py"] + [
        f"   {'only in the lock file' if x in in_lock else 'only in the document'} {x}" for x in sorted(in_lock ^ in_doc)]


def replace_list(t: str, home: str, end: str, lines: list[str]) -> str:
    before, rest = t.split(home, 1)
    _, after = rest.split(end, 1)
    return f"{before}{home}\n" + "\n".join(lines) + f"\n{end}{after}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_flag(ap, "--check", "--controlla", action="store_true", dest='check')
    a = ap.parse_args()
    if a.check:
        wrong = (differences(read_lock(), list_in_document(), "requirements-windows.lock")
                 + differences(mac_only(), mac_list_in_document(), "requirements-mac.lock"))
        if wrong:
            print("\n".join(wrong))
            return 1
        missing_ones = [r for r in list_in_document() + mac_list_in_document() if TO_VERIFY in r]
        if missing_ones:
            print("Licenses still to be verified:\n  " + "\n  ".join(missing_ones))
            return 1
        print(f"THIRD_PARTY.md matches the lock files: {len(read_lock())} libraries on Windows, "
              f"{len(mac_only())} more or at other versions on the Mac.")
        return 0
    lines, mac_lines = list_from_pypi(read_lock()), list_from_pypi(mac_only())
    t = replace_list(DOC.read_text(encoding="utf-8"), HOME, END, lines)
    t = replace_list(t, MAC_HOME, MAC_END, mac_lines)
    t = re.sub(r"\(the \d+ in the package", f"(the {len(lines)} in the package", t)
    DOC.write_text(t, encoding="utf-8")
    print(f"{len(lines)} and {len(mac_lines)} libraries written in THIRD_PARTY.md")
    for r in lines + mac_lines:
        if TO_VERIFY in r:
            print("  to verify:", r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
