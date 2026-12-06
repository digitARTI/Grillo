# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prepara e pubblica una release con l'aggiornamento del solo codice.

    python tools/publish_release.py VERSIONE --chiave ~/.grillo-firma/uso.key [--prova]

VERSIONE deve essere più alta di quella in grillo/version.py. Costruisce in dist/release/ lo zip dei file di
grillo\\ che git conosce (con la versione nuova), il manifesto e la firma; poi salva la versione con un commit,
fa il push, crea la BOZZA `gh release create vVERSIONE --draft --target <commit>` e avvia la CI, che aggiunge
l'installatore firmato. La release si pubblica a mano, alla fine. Con --prova costruisce e controlla tutto
senza toccare niente. Senza --prova l'albero deve essere pulito. Rifiuta di partire se il file della chiave sta
dentro il repository, e di caricare se un file della release contiene i byte della chiave segreta.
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

from grillo import aggiorna  # noqa: E402

SKIP = {"__pycache__"}


def key_outside_repo(signing_key: Path, repo: Path = ROOT) -> bool:
    return not signing_key.resolve().is_relative_to(repo.resolve())


def contains_key(file: Path, secret_hex: str) -> bool:
    data = file.read_bytes()
    return bytes.fromhex(secret_hex) in data or secret_hex.encode() in data


def tracked(repo: Path) -> list[str]:
    """I file di grillo\\ che git conosce: niente file locali, .DS_Store o segreti dimenticati."""
    r = subprocess.run(["git", "-C", str(repo), "ls-files", "grillo"], capture_output=True, text=True, check=True)
    return [f for f in r.stdout.splitlines() if f and not SKIP & set(Path(f).parts) and not f.endswith(".pyc")]


def build(version: str, base: int, minimums: dict, note: str, output: Path, repo: Path = ROOT,
               py_version: str | None = None) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    z = output / f"grillo-{version}.zip"
    names = sorted(tracked(repo))
    missing = {"grillo/__init__.py", "grillo/version.py", "grillo/aggiorna.py"} - set(names)
    if missing:
        raise SystemExit(f"Questi file non sono in git, quindi non entrerebbero nell'aggiornamento: {sorted(missing)}")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            if name == "grillo/version.py" and py_version is not None:
                zf.writestr(name, py_version)  # la versione nuova, senza toccare il file prima del commit
            else:
                zf.write(repo / name, name)
    aggiorna.check_zip(z)
    data = z.read_bytes()
    manifest = {"versione": version, "base": base, "pacchetti_minimi": minimums, "file": z.name,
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
        raise SystemExit("La chiave con cui firmi non è tra CHIAVI in grillo/aggiorna.py: nessuno accetterebbe la release.")
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--chiave", required=True, type=Path, dest="signing_key")
    ap.add_argument("--note", default="")
    ap.add_argument("--prova", action="store_true", dest='trial')
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print("La versione ha la forma 1.2.3")
        return 1
    signing_key = a.key.expanduser()
    if not key_outside_repo(signing_key):
        print("Il file della chiave segreta sta dentro il repository: spostalo fuori.")
        return 1
    secret = signing_key.read_text().strip()
    from grillo import version as v

    if aggiorna.numbers(a.version) <= aggiorna.numbers(v.VERSION):
        print(f"La versione deve essere più alta di quella in grillo/version.py ({v.VERSION}).")
        return 1
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
    if dirty and not a.trial:
        print("Ci sono modifiche non salvate: fai prima il commit, poi pubblica.\n" + dirty)
        return 1
    text = (ROOT / "grillo" / "version.py").read_text(encoding="utf-8")
    new = re.sub(r'VERSIONE = "[^"]*"', f'VERSIONE = "{a.version}"', text)
    output = ROOT / "dist" / "release"
    z = build(a.version, v.BASE, {}, a.note, output, py_version=new)
    s = signature(a.version, secret, output)
    file = [z, output / f"grillo-{a.version}.json", s]
    if any(contains_key(f, secret) for f in file):
        print("Un file della release contiene la chiave segreta: non pubblico.")
        return 1
    print("Pronti:", *[str(f) for f in file], sep="\n  ")
    if a.trial:
        return 0
    # Il tag deve stare sul commit che contiene il codice dello zip: prima il commit e il push.
    (ROOT / "grillo" / "version.py").write_text(new, encoding="utf-8")
    for command in (["git", "add", "grillo/version.py"], ["git", "commit", "-m", f"Versione {a.version}"], ["git", "push"]):
        if subprocess.run(command, cwd=ROOT).returncode:
            print("Il commit o il push non sono andati a buon fine: non pubblico la release.")
            return 1
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    # Una BOZZA: nessuno vede la versione nuova (nemmeno l'aggiornatore) finché non la pubblichi tu a mano, dopo
    # che la CI ha aggiunto anche l'installatore firmato.
    r = subprocess.run(["gh", "release", "create", f"v{a.version}", *map(str, file), "--draft", "--title", f"Grillo {a.version}",
                        "--target", sha, "--notes", a.note or f"Grillo {a.version}"])
    if r.returncode:
        return r.returncode
    r = subprocess.run(["gh", "workflow", "run", "rilascio.yml", "-f", f"versione={a.version}", "-f", f"tag=v{a.version}",
                        "-f", f"commit={sha}"])
    print("\nBozza creata. La CI sta costruendo e firmando l'installatore (venti o trenta minuti): `gh run list --workflow=rilascio.yml`.\n"
          "Quando ha finito, apri la bozza su GitHub, controlla i file e premi «Publish release».")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
