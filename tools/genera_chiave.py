# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Crea le due coppie di chiavi Ed25519 per firmare le release: quella in uso e quella di riserva.

    python tools/genera_chiave.py CARTELLA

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


def dentro_un_repo(cartella: Path) -> bool:
    r = subprocess.run(["git", "-C", str(cartella), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    cartella = Path(sys.argv[1]).expanduser().resolve()
    cartella.mkdir(parents=True, exist_ok=True)
    if dentro_un_repo(cartella):
        print(f"{cartella} sta dentro un repository git: scegli una cartella fuori.")
        return 1
    pubbliche = []
    for nome in ("uso", "riserva"):
        if (cartella / f"{nome}.key").exists():
            print(f"{cartella / (nome + '.key')} esiste già: non sovrascrivo niente.")
            return 1
    for nome in ("uso", "riserva"):
        percorso = cartella / f"{nome}.key"
        k = SigningKey.generate()
        fd = os.open(percorso, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(k.encode().hex() + "\n")
        pubbliche.append(k.verify_key.encode().hex())
        print(f"Chiave segreta «{nome}»: {percorso}")
    print("\nDa mettere in CHIAVI (grillo/aggiorna.py):")
    for p in pubbliche:
        print(f'    "{p}",')
    return 0


if __name__ == "__main__":
    sys.exit(main())
