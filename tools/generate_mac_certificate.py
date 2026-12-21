# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Make our own code-signing certificate for the Mac: once, outside the repository (~/.grillo-firma/mac), with a
copy kept somewhere else. If it is lost, whoever updates has to give Grillo the permissions again.

    python tools/generate_mac_certificate.py FOLDER

In FOLDER: grillo-mac.pem (the private key, unencrypted), grillo-mac.cer.pem (the certificate), grillo-mac.pub.pem
(the public key, which checks the signatures of the Mac packages) and grillo-mac.keychain-db (key and certificate for
codesign, empty password). It prints the SHA-1 of the certificate, which tools/create_mac_app.py signs with, and the
public key. An existing certificate is never replaced. The user's keychain search list is left as it was."""

import hashlib
import secrets
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

from create_mac_app import KEYCHAIN_PASSWORD, ROOT, keeping_search_list, run, stop_like_ctrl_c

OPENSSL = "/usr/bin/openssl"  # LibreSSL: macOS cannot import the p12 of OpenSSL 4 (Homebrew)
NAMES = ("grillo-mac.pem", "grillo-mac.cer.pem", "grillo-mac.pub.pem", "grillo-mac.keychain-db")
CONFIG = """[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = Grillo Code Signing
[ext]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
"""


def working_trees() -> list[Path]:
    """This repository: this folder and its other working trees (the main one holds the worktrees). Without git's
    list nothing is made: a folder of another tree could not be told apart."""
    r = subprocess.run(["git", "-C", str(ROOT), "worktree", "list", "--porcelain"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"git cannot list the working trees of the repository: {r.stderr.strip()}")
    trees = [ROOT] + [Path(line[len("worktree "):]) for line in r.stdout.splitlines() if line.startswith("worktree ")]
    return [tree for tree in trees if tree.is_dir()]


def inside_repository(folder: Path) -> bool:
    """By the files on disk, not by the text of the path: links and the Mac's case-insensitive names count."""
    trees = working_trees()
    return any(parent.exists() and any(parent.samefile(tree) for tree in trees)
               for parent in (folder, *folder.parents))


def generate(folder: Path) -> str:
    """Make the four files in the folder; the SHA-1 of the certificate, in capitals."""
    folder = Path(folder).expanduser().resolve()
    if inside_repository(folder):
        raise SystemExit(f"{folder} is inside the repository: keys and certificates never go there.")
    key, certificate, public, keychain = (folder / name for name in NAMES)
    present = [p.name for p in (key, certificate, public, keychain) if p.exists()]
    if present:
        raise SystemExit(f"{folder} already holds {', '.join(present)}: a certificate is never replaced.")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.chmod(0o700)
    done = False
    try:
        with tempfile.TemporaryDirectory(prefix="grillo-cert-") as temporary:
            config, p12 = Path(temporary) / "cert.cnf", Path(temporary) / "cert.p12"
            config.write_text(CONFIG, encoding="utf-8")
            key.touch(mode=0o600)
            run(OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "7300",
                "-config", config, "-keyout", key, "-out", certificate)
            key.chmod(0o600)
            public.write_text(run(OPENSSL, "x509", "-pubkey", "-noout", "-in", certificate), encoding="ascii")
            once = secrets.token_hex(16)  # only for the p12, which lives in the temporary folder
            run(OPENSSL, "pkcs12", "-export", "-inkey", key, "-in", certificate, "-out", p12,
                "-passout", f"pass:{once}")
            with keeping_search_list():  # create-keychain may add the new keychain to it
                run("/usr/bin/security", "create-keychain", "-p", KEYCHAIN_PASSWORD, keychain)
                run("/usr/bin/security", "set-keychain-settings", keychain)  # no automatic lock
                run("/usr/bin/security", "unlock-keychain", "-p", KEYCHAIN_PASSWORD, keychain)
                run("/usr/bin/security", "import", p12, "-k", keychain, "-P", once, "-T", "/usr/bin/codesign")
                # without this codesign asks in a window before using the key
                run("/usr/bin/security", "set-key-partition-list", "-S", "apple-tool:,apple:,codesign:", "-s",
                    "-k", KEYCHAIN_PASSWORD, keychain)
        keychain.chmod(0o600)
        der = ssl.PEM_cert_to_DER_cert(certificate.read_text(encoding="ascii"))
        done = True
        return hashlib.sha1(der).hexdigest().upper()
    finally:
        if not done:  # half a certificate would stop the next try
            for path in (key, certificate, public, keychain):
                path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 2
    if sys.platform != "darwin":
        raise SystemExit("The certificate is made on macOS only.")
    sha1 = generate(Path(argv[0]))
    folder = Path(argv[0]).expanduser().resolve()
    print(f"Folder: {folder}\nSHA-1 of the certificate: {sha1}\n")
    print((folder / "grillo-mac.pub.pem").read_text(encoding="ascii"), end="")
    return 0


if __name__ == "__main__":
    stop_like_ctrl_c()
    sys.exit(main())
