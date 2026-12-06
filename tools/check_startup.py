# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova del lanciatore avvio.py su una finta installazione: applica un aggiornamento pronto, e se la
versione nuova non si carica rimette la vecchia e riparte. Niente rete, niente tasti.

    .venv\\Scripts\\python tools\\check_startup.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from grillo import aggiorna as A  # noqa: E402

failed = []


def outcome(ok: bool, text: str) -> None:
    print("ok " if ok else "NO ", text)
    if not ok:
        failed.append(text)


def installation(tmp: Path, new_main: str, name: str):
    r = tmp / name
    (r / "grillo").mkdir(parents=True)
    shutil.copy(REPO / "avvio.py", r / "avvio.py")
    shutil.copy(REPO / "grillo" / "aggiorna.py", r / "grillo" / "aggiorna.py")
    (r / "grillo" / "__init__.py").write_text("")
    (r / "grillo" / "__main__.py").write_text(f"import os\nopen(r'{r}/log.txt','a').write('vecchia avviso=' + os.environ.get('GRILLO_AVVISO','') + '\\n')\n")
    z = tmp / f"{name}.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(r / "grillo" / "aggiorna.py", "grillo/aggiorna.py")
        zf.writestr("grillo/__init__.py", "")
        zf.writestr("grillo/__main__.py", new_main.replace("@LOG@", str(r / "log.txt")))
    d = A.Available("0.2.0", "n", 2, {}, "", "", 0)
    A.prepare(z, d, r)
    return r

def launch(r: Path, language: str = "it"):
    env = {k: v for k, v in os.environ.items() if k != "GRILLO_AVVISO"}
    env["GRILLO_LANGUAGE"] = language
    subprocess.run([sys.executable, "-m", "avvio"], cwd=r, env=env, timeout=60)
    time.sleep(2)  # il lancio dopo il ritorno indietro è staccato
    p = r / "log.txt"
    return p.read_text() if p.exists() else ""

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    r = installation(t, "import os\nopen(r'@LOG@','a').write('nuova avviso=' + os.environ.get('GRILLO_AVVISO','') + '\\n')\n", "buona")
    log = launch(r)
    outcome("nuova avviso=Grillo è aggiornato alla versione 0.2.0" in log and (r / "grillo.vecchia").is_dir(), "versione nuova applicata e annunciata:" + " " + log.strip())
    r = installation(t, "import os\nopen(r'@LOG@','a').write('nuova avviso=' + os.environ.get('GRILLO_AVVISO','') + '\\n')\n", "buona-en")
    log = launch(r, "en")
    outcome("nuova avviso=Grillo is updated to version 0.2.0" in log and (r / "grillo.vecchia").is_dir(), "in inglese, annunciata in inglese:" + " " + log.strip())
    r = installation(t, "def (:\n", "rotta")
    log = launch(r)
    outcome("vecchia" in log and not (r / "grillo.guasta").exists() and "0.2.0" in A.discarded(r), "versione nuova rotta: torna la vecchia e riparte:" + " " + log.strip())

    # L'applicazione si è interrotta tra le due rinomine: senza grillo\\ Grillo non deve restare muto.
    r = installation(t, "pass\n", "interrotta")
    A.applica(r)
    (r / "grillo").rename(r / "grillo.sparita")
    log = launch(r)
    outcome("vecchia" in log and (r / "grillo").is_dir(), "grillo mancante: si rimette la vecchia e Grillo parte: " + log.strip())

    # La versione nuova ha un aggiorna.py rotto: il ritorno indietro deve funzionare lo stesso.
    r = installation(t, "def (:\n", "aggiorna-rotto")
    A.applica(r)
    (r / "grillo" / "aggiorna.py").write_text("def (:\n")
    log = launch(r)
    outcome("vecchia" in log and "0.2.0" in "".join(A.discarded(r)), "aggiorna.py della versione nuova rotto: torna la vecchia: " + log.strip())

sys.exit(1 if failed else 0)
