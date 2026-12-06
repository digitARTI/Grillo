# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prepara e pubblica una release con l'aggiornamento del solo codice.

    python tools/pubblica_release.py VERSIONE --chiave ~/.grillo-firma/uso.key [--prova]

VERSIONE deve essere più alta di quella in grillo/versione.py. Costruisce in dist/release/ lo zip dei file di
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

SALTA = {"__pycache__"}


def chiave_fuori_dal_repo(signing_key: Path, repo: Path = ROOT) -> bool:
    return not signing_key.resolve().is_relative_to(repo.resolve())


def contiene_chiave(file: Path, segreta_hex: str) -> bool:
    dati = file.read_bytes()
    return bytes.fromhex(segreta_hex) in dati or segreta_hex.encode() in dati


def tracciati(repo: Path) -> list[str]:
    """I file di grillo\\ che git conosce: niente file locali, .DS_Store o segreti dimenticati."""
    r = subprocess.run(["git", "-C", str(repo), "ls-files", "grillo"], capture_output=True, text=True, check=True)
    return [f for f in r.stdout.splitlines() if f and not SALTA & set(Path(f).parts) and not f.endswith(".pyc")]


def costruisci(versione: str, base: int, minimi: dict, note: str, uscita: Path, repo: Path = ROOT,
               versione_py: str | None = None) -> Path:
    uscita.mkdir(parents=True, exist_ok=True)
    z = uscita / f"grillo-{versione}.zip"
    nomi = sorted(tracciati(repo))
    mancano = {"grillo/__init__.py", "grillo/versione.py", "grillo/aggiorna.py"} - set(nomi)
    if mancano:
        raise SystemExit(f"Questi file non sono in git, quindi non entrerebbero nell'aggiornamento: {sorted(mancano)}")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome in nomi:
            if nome == "grillo/versione.py" and versione_py is not None:
                zf.writestr(nome, versione_py)  # la versione nuova, senza toccare il file prima del commit
            else:
                zf.write(repo / nome, nome)
    aggiorna.controlla_zip(z)
    dati = z.read_bytes()
    manifesto = {"versione": versione, "base": base, "pacchetti_minimi": minimi, "file": z.name,
                 "dimensione": len(dati), "sha256": hashlib.sha256(dati).hexdigest(), "note": note}
    (uscita / f"grillo-{versione}.json").write_text(json.dumps(manifesto, ensure_ascii=False), encoding="utf-8")
    return z


def firma(versione: str, chiave_hex: str, uscita: Path) -> Path:
    from nacl.signing import SigningKey

    k = SigningKey(bytes.fromhex(chiave_hex))
    m = (uscita / f"grillo-{versione}.json").read_bytes()
    s = uscita / f"grillo-{versione}.json.sig"
    s.write_bytes(k.sign(m).signature)
    if k.verify_key.encode().hex() not in aggiorna.CHIAVI:
        raise SystemExit("La chiave con cui firmi non è tra CHIAVI in grillo/aggiorna.py: nessuno accetterebbe la release.")
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("versione")
    ap.add_argument("--chiave", required=True, type=Path, dest="signing_key")
    ap.add_argument("--note", default="")
    ap.add_argument("--prova", action="store_true")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.versione):
        print("La versione ha la forma 1.2.3")
        return 1
    signing_key = a.chiave.expanduser()
    if not chiave_fuori_dal_repo(signing_key):
        print("Il file della chiave segreta sta dentro il repository: spostalo fuori.")
        return 1
    segreta = signing_key.read_text().strip()
    from grillo import versione as v

    if aggiorna.numeri(a.versione) <= aggiorna.numeri(v.VERSIONE):
        print(f"La versione deve essere più alta di quella in grillo/versione.py ({v.VERSIONE}).")
        return 1
    sporco = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
    if sporco and not a.prova:
        print("Ci sono modifiche non salvate: fai prima il commit, poi pubblica.\n" + sporco)
        return 1
    testo = (ROOT / "grillo" / "versione.py").read_text(encoding="utf-8")
    nuovo = re.sub(r'VERSIONE = "[^"]*"', f'VERSIONE = "{a.versione}"', testo)
    uscita = ROOT / "dist" / "release"
    z = costruisci(a.versione, v.BASE, {}, a.note, uscita, versione_py=nuovo)
    s = firma(a.versione, segreta, uscita)
    file = [z, uscita / f"grillo-{a.versione}.json", s]
    if any(contiene_chiave(f, segreta) for f in file):
        print("Un file della release contiene la chiave segreta: non pubblico.")
        return 1
    print("Pronti:", *[str(f) for f in file], sep="\n  ")
    if a.prova:
        return 0
    # Il tag deve stare sul commit che contiene il codice dello zip: prima il commit e il push.
    (ROOT / "grillo" / "versione.py").write_text(nuovo, encoding="utf-8")
    for comando in (["git", "add", "grillo/versione.py"], ["git", "commit", "-m", f"Versione {a.versione}"], ["git", "push"]):
        if subprocess.run(comando, cwd=ROOT).returncode:
            print("Il commit o il push non sono andati a buon fine: non pubblico la release.")
            return 1
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    # Una BOZZA: nessuno vede la versione nuova (nemmeno l'aggiornatore) finché non la pubblichi tu a mano, dopo
    # che la CI ha aggiunto anche l'installatore firmato.
    r = subprocess.run(["gh", "release", "create", f"v{a.versione}", *map(str, file), "--draft", "--title", f"Grillo {a.versione}",
                        "--target", sha, "--notes", a.note or f"Grillo {a.versione}"])
    if r.returncode:
        return r.returncode
    r = subprocess.run(["gh", "workflow", "run", "rilascio.yml", "-f", f"versione={a.versione}", "-f", f"tag=v{a.versione}",
                        "-f", f"commit={sha}"])
    print("\nBozza creata. La CI sta costruendo e firmando l'installatore (venti o trenta minuti): `gh run list --workflow=rilascio.yml`.\n"
          "Quando ha finito, apri la bozza su GitHub, controlla i file e premi «Publish release».")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
