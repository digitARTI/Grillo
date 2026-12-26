# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Signs a Mac package (tools/create_mac_package.py), twice.

    python tools/sign_mac_package.py X.Y.Z --arch ARCH --package Grillo-mac-ARCH-X.Y.Z.tar.gz
        --mac-key ~/.grillo-firma/mac/grillo-mac.pem --key ~/.grillo-firma/uso.key
        --certificate ~/.grillo-firma/mac/grillo-mac.cer.pem

Beside the package, FILE.sig: RSA-SHA256 with the key of our certificate, which install-grillo.sh checks with the
openssl every Mac has. In dist/release/, grillo-X.Y.Z-mac-ARCH.json and its Ed25519 signature .sig with the update
key: what Grillo plus U checks before it downloads the package. All three go in the release with it.

A package that cannot be released is refused: without install-grillo.sh, or whose Python and Grillo.app are not
signed with our certificate (--certificate: its .cer.pem or its SHA-1; checked with codesign, on macOS). --trial signs
it anyway, for trials, under names no release has: FILE.TRIAL-DO-NOT-RELEASE.sig and, in dist/trial/,
grillo-X.Y.Z-mac-ARCH-TRIAL-DO-NOT-RELEASE.json with its .sig. That manifest says "trial": true, so Grillo refuses it
also under a release's name."""

import argparse
import hashlib
import json
import re
import ssl
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from create_mac_app import ARCHITECTURES, IDENTIFIER, requirement, run  # noqa: E402
from create_mac_package import PYTHON, PYTHON_IDENTIFIER, package_name  # noqa: E402
from publish_release import contains_key, key_outside_repo  # noqa: E402

from grillo import aggiorna  # noqa: E402

OPENSSL = "/usr/bin/openssl"  # the one install-grillo.sh checks with
TRIAL = "TRIAL-DO-NOT-RELEASE"


def certificate_sha1(certificate: str) -> str:
    """The SHA-1 of our certificate, given as such or as its .cer.pem."""
    if re.fullmatch(r"[0-9A-Fa-f]{40}", certificate):
        return certificate.lower()
    der = ssl.PEM_cert_to_DER_cert(Path(certificate).expanduser().read_text(encoding="ascii"))
    return hashlib.sha1(der).hexdigest()


def check_release(package: Path, certificate: str | None) -> None:
    """Stops unless the package is one to release: the install script at its top, and its Python and Grillo.app
    signed with our certificate, each under its own identifier."""
    with tarfile.open(package) as t:
        members = t.getmembers()
        if not any(m.name == "install-grillo.sh" and m.isfile() for m in members):
            raise SystemExit(f"{package.name} has no install-grillo.sh: it cannot be released")
        if certificate is None:
            raise SystemExit("Which certificate must it be signed with? Give it with --certificate")
        if sys.platform != "darwin":
            raise SystemExit("A release is signed on macOS: codesign checks what the package holds")
        leaf = certificate_sha1(certificate)
        with tempfile.TemporaryDirectory(prefix="grillo-sign-") as temporary:
            wanted = [m for m in members if m.name == PYTHON.as_posix() or m.name.split("/")[0] == "Grillo.app"]
            t.extractall(temporary, members=wanted, filter="data")
            for name, identifier in ((PYTHON.as_posix(), PYTHON_IDENTIFIER), ("Grillo.app", IDENTIFIER)):
                item = Path(temporary) / name
                if not item.exists():
                    raise SystemExit(f"{package.name} has no {name}")
                expected = f'identifier "{identifier}" and certificate leaf = H"{leaf}"'
                if requirement(item) != expected:
                    raise SystemExit(f"{name} in {package.name} is not signed with that certificate: its requirement "
                                     f"is {requirement(item)!r}, not {expected!r}")
                run("/usr/bin/codesign", "--verify", "--strict", item)


def read_package(version: str, arch: str, package: Path, secrets: list[bytes]) -> int:
    """MAC_BASE of the package, after checking that it is what its name says and holds no secret key."""
    found = {}
    with tarfile.open(package) as t:
        for member in t:
            if not member.isfile():
                continue
            data = t.extractfile(member).read()
            if any(secret in data for secret in secrets):
                raise SystemExit(f"{member.name} in the package contains the secret key: do not publish it")
            if member.name in ("mac-app.json", "grillo/version.py"):
                found[member.name] = data.decode("utf-8")
    if len(found) != 2:
        raise SystemExit(f"{package.name} has no mac-app.json or no grillo/version.py: not a Mac package")
    mark = json.loads(found["mac-app.json"])
    if mark.get("arch") != arch:
        raise SystemExit(f"mac-app.json of {package.name} says {mark.get('arch')}, not {arch}")
    if f'VERSION = "{version}"' not in found["grillo/version.py"]:
        raise SystemExit(f"The code in {package.name} is not version {version}")
    return int(mark["base_mac"])


def write_signed(version: str, arch: str, package: Path, mac_key: Path, key_hex: str, output: Path,
                 keys: tuple[str, ...] = aggiorna.KEYS, certificate: str | None = None,
                 trial: bool = False) -> list[Path]:
    """FILE.sig, the manifest and the manifest's signature; nothing is written if something is wrong."""
    from nacl.signing import SigningKey

    if package.name != package_name(version, arch):
        raise SystemExit(f"{package.name} is not the {arch} package of version {version}: "
                         f"{package_name(version, arch)}")
    k = SigningKey(bytes.fromhex(key_hex))
    if k.verify_key.encode().hex() not in keys:
        raise SystemExit("The key you sign with is not among KEYS in grillo/aggiorna.py: nobody would accept the "
                         "package.")
    pem = [line for line in mac_key.read_bytes().splitlines() if line and not line.startswith(b"-----")]
    base_mac = read_package(version, arch, package, [bytes.fromhex(key_hex), key_hex.encode(), *pem[1:2]])
    if not trial:
        check_release(package, certificate)
    size = package.stat().st_size
    if not 0 < size <= aggiorna.MAX_INSTALLER:
        raise SystemExit(f"The package is {size} bytes: Grillo would refuse it")
    h = hashlib.sha256()
    with open(package, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    signature = Path(f"{package}.{TRIAL}.sig" if trial else f"{package}.sig")
    r = subprocess.run([OPENSSL, "dgst", "-sha256", "-sign", str(mac_key), "-out", str(signature), str(package)],
                       capture_output=True, text=True, errors="replace")
    if r.returncode:
        signature.unlink(missing_ok=True)
        raise SystemExit(f"openssl could not sign with {mac_key}: {r.stderr.strip()}")
    fields = {"versione": version, "arch": arch, "base_mac": base_mac, "pacchetto": package.name,
              "dimensione": size, "sha256": h.hexdigest()}
    if trial:
        fields["trial"] = True  # signed with the rest: Grillo refuses it whatever the file is called
    data = json.dumps(fields).encode()
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / f"grillo-{version}-mac-{arch}{'-' + TRIAL if trial else ''}.json"
    manifest_signature = output / f"{manifest.name}.sig"
    manifest.write_bytes(data)
    manifest_signature.write_bytes(k.sign(data).signature)
    return [signature, manifest, manifest_signature]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--arch", required=True, choices=ARCHITECTURES)
    ap.add_argument("--package", type=Path, required=True)
    ap.add_argument("--mac-key", type=Path, required=True, help="grillo-mac.pem, the key of our certificate")
    ap.add_argument("--key", type=Path, required=True, dest="signing_key", help="the Ed25519 update key")
    ap.add_argument("--certificate", metavar="CER_PEM|SHA1", help="our certificate, which the package must be signed "
                    "with (needed without --trial)")
    ap.add_argument("--trial", action="store_true", help=f"sign a package that cannot be released, naming the files "
                    f"{TRIAL}")
    ap.add_argument("--output", type=Path, metavar="DIR",
                    help="where the manifest goes (default dist/release; with --trial, dist/trial)")
    a = ap.parse_args(argv)
    if a.certificate is None and not a.trial:
        ap.error("--certificate is required (or --trial)")
    mac_key, signing_key = a.mac_key.expanduser(), a.signing_key.expanduser()
    if not (key_outside_repo(mac_key) and key_outside_repo(signing_key)):
        print("A secret key file is inside the repository: move it out.")
        return 1
    secret = signing_key.read_text().strip()
    output = a.output or ROOT / "dist" / ("trial" if a.trial else "release")
    files = write_signed(a.version, a.arch, a.package, mac_key, secret, output, certificate=a.certificate,
                         trial=a.trial)
    if any(contains_key(f, secret) for f in files):
        print("A release file contains the secret key: do not publish it.")
        return 1
    print("Ready, for trials only:" if a.trial else "Ready:", *files, sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
