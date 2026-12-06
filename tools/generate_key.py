# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Creates the two Ed25519 key pairs to sign releases: the one in use and the spare one.

    python tools/generate_key.py FOLDER

The secret keys (uso.key and riserva.key, permissions 600) stay in FOLDER, which must be OUTSIDE every
git repository: both must also be copied to a safe place. The script prints the public
keys to put in KEYS (grillo/aggiorna.py). Without the key in use no update can be
published; with that one compromised the complete package is needed (see docs/aggiornamenti.md).
"""

import os
import subprocess
import sys
from pathlib import Path

from nacl.signing import SigningKey


def inside_repo(folder: Path) -> bool:
    r = subprocess.run(["git", "-C", str(folder), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if inside_repo(folder):
        print(f"{folder} is inside a git repository: choose a folder outside.")
        return 1
    public = []
    for name in ("uso", "riserva"):
        if (folder / f"{name}.key").exists():
            print(f"{folder / (name + '.key')} already exists: not overwriting anything.")
            return 1
    for name in ("uso", "riserva"):
        path = folder / f"{name}.key"
        k = SigningKey.generate()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(k.encode().hex() + "\n")
        public.append(k.verify_key.encode().hex())
        print(f"Chiave segreta «{name}»: {path}")
    print("\nDa mettere in CHIAVI (grillo/aggiorna.py):")
    for p in public:
        print(f'    "{p}",')
    return 0


if __name__ == "__main__":
    sys.exit(main())
