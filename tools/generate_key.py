# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Crea le due coppie di chiavi Ed25519 per firmare le release: quella in uso e quella di riserva.

    python tools/generate_key.py CARTELLA

Le chiavi segrete (uso.key e riserva.key, permessi 600) restano in CARTELLA, che deve stare FUORI da ogni
repository git: l'una e l'altra vanno anche copiate in un posto sicuro. Lo script stampa le chiavi
pubbliche da mettere in CHIAVI (grillo/aggiorna.py). Senza la chiave in uso non si può pubblicare
nessun aggiornamento; con quella compromessa serve il pacchetto completo (vedi docs/aggiornamenti.md).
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
        print(f"{folder} sta dentro un repository git: scegli una cartella fuori.")
        return 1
    public = []
    for name in ("uso", "riserva"):
        if (folder / f"{name}.key").exists():
            print(f"{folder / (name + '.key')} esiste già: non sovrascrivo niente.")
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
