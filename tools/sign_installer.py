# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Signs the full installer of a release, so that Grillo plus U can download it when the code alone is not enough.

    python tools/sign_installer.py VERSION --key ~/.grillo-firma/uso.key --installer Grillo-Setup-VERSION-unsigned.exe

The installer is built after the draft (docs/updates.md), so it has its own manifest: it writes in dist/release/
grillo-VERSION-installer.json and its Ed25519 signature .sig, to add to the draft with the installer. The name of the
file must be the one it has in the release.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from grillo import aggiorna  # noqa: E402
from publish_release import contains_key, key_outside_repo  # noqa: E402


def write_manifest(version: str, installer: Path, key_hex: str, output: Path,
                   keys: tuple[str, ...] = aggiorna.KEYS) -> list[Path]:
    from nacl.signing import SigningKey

    if installer.name not in (f"Grillo-Setup-{version}.exe", f"Grillo-Setup-{version}-unsigned.exe"):
        raise SystemExit(f"{installer.name} is not the installer of version {version}")
    k = SigningKey(bytes.fromhex(key_hex))
    if k.verify_key.encode().hex() not in keys:
        raise SystemExit("The key you sign with is not among KEYS in grillo/aggiorna.py: nobody would accept the "
                         "installer.")
    size = installer.stat().st_size
    if not 0 < size <= aggiorna.MAX_INSTALLER:
        raise SystemExit(f"The installer is {size} bytes: Grillo would refuse it")
    h = hashlib.sha256()
    with open(installer, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    data = json.dumps({"versione": version, "installatore": installer.name, "dimensione": size,
                       "sha256": h.hexdigest()}).encode()
    output.mkdir(parents=True, exist_ok=True)
    manifest, signature = output / f"grillo-{version}-installer.json", output / f"grillo-{version}-installer.json.sig"
    manifest.write_bytes(data)
    signature.write_bytes(k.sign(data).signature)
    return [manifest, signature]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--key", type=Path, required=True, dest="signing_key")
    ap.add_argument("--installer", type=Path, required=True)
    a = ap.parse_args()
    signing_key = a.signing_key.expanduser()
    if not key_outside_repo(signing_key):
        print("The secret key file is inside the repository: move it out.")
        return 1
    secret = signing_key.read_text().strip()
    files = write_manifest(a.version, a.installer, secret, ROOT / "dist" / "release")
    if any(contains_key(f, secret) for f in files):
        print("A release file contains the secret key: do not publish it.")
        return 1
    print("Ready:", *files, sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
