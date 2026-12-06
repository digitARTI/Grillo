# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Test of the avvio.py launcher on a fake installation: applies a ready update, and if the
new version does not load puts the old one back and restarts. No network, no keys.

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
    (r / "grillo" / "__main__.py").write_text(f"import os\nopen(r'{r}/log.txt','a').write('vecchia avviso=' + os.environ.get('GRILLO_NOTICE','') + '\\n')\n")
    z = tmp / f"{name}.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(r / "grillo" / "aggiorna.py", "grillo/aggiorna.py")
        zf.writestr("grillo/__init__.py", "")
        zf.writestr("grillo/__main__.py", new_main.replace("@LOG@", str(r / "log.txt")))
    d = A.Available("0.2.0", "n", 2, {}, "", "", 0)
    A.prepare(z, d, r)
    return r

def launch(r: Path, language: str = "it"):
    env = {k: v for k, v in os.environ.items() if k != "GRILLO_NOTICE"}
    env["GRILLO_LANGUAGE"] = language
    subprocess.run([sys.executable, "-m", "avvio"], cwd=r, env=env, timeout=60)
    time.sleep(2)  # the launch after the rollback is detached
    p = r / "log.txt"
    return p.read_text() if p.exists() else ""

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    r = installation(t, "import os\nopen(r'@LOG@','a').write('nuova avviso=' + os.environ.get('GRILLO_NOTICE','') + '\\n')\n", "buona")
    log = launch(r)
    outcome("nuova avviso=Grillo è aggiornato alla versione 0.2.0" in log and (r / "grillo.vecchia").is_dir(), "new version applied and announced:" + " " + log.strip())
    r = installation(t, "import os\nopen(r'@LOG@','a').write('nuova avviso=' + os.environ.get('GRILLO_NOTICE','') + '\\n')\n", "buona-en")
    log = launch(r, "en")
    outcome("nuova avviso=Grillo is updated to version 0.2.0" in log and (r / "grillo.vecchia").is_dir(), "in English, announced in English:" + " " + log.strip())
    r = installation(t, "def (:\n", "rotta")
    log = launch(r)
    outcome("vecchia" in log and not (r / "grillo.guasta").exists() and "0.2.0" in A.discarded(r), "broken new version: the old one returns and restarts:" + " " + log.strip())

    # The application was interrupted between the two renames: without grillo\\ Grillo must not stay mute.
    r = installation(t, "pass\n", "interrotta")
    A.applica(r)
    (r / "grillo").rename(r / "grillo.sparita")
    log = launch(r)
    outcome("vecchia" in log and (r / "grillo").is_dir(), "grillo missing: the old one is put back and Grillo starts: " + log.strip())

    # The new version has a broken aggiorna.py: the rollback must work all the same.
    r = installation(t, "def (:\n", "aggiorna-rotto")
    A.applica(r)
    (r / "grillo" / "aggiorna.py").write_text("def (:\n")
    log = launch(r)
    outcome("vecchia" in log and "0.2.0" in "".join(A.discarded(r)), "the new version's aggiorna.py is broken: the old one returns: " + log.strip())

sys.exit(1 if failed else 0)
