# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Rigenera l'elenco delle librerie in THIRD_PARTY.md da requirements-windows.lock.

    python tools/genera_terze_parti.py              riscrive l'elenco (legge le licenze da PyPI)
    python tools/genera_terze_parti.py --controlla  senza rete: l'elenco in THIRD_PARTY.md combacia con il file?

Le licenze si leggono dai metadati di PyPI; dove PyPI non dice abbastanza (o dice troppo poco, come per i
pacchetti che portano dentro altri programmi: FFmpeg, espeak-ng, Qt) vale la tabella NOTE qui sotto, scritta a
mano dopo aver letto i file di licenza dentro i pacchetti per Windows. Una libreria nuova con la licenza
«da verificare» va guardata a mano e aggiunta a NOTE.
"""

import argparse
import concurrent.futures as cf
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements-windows.lock"
DOC = ROOT / "THIRD_PARTY.md"
INIZIO, FINE = "<!-- inizio-librerie -->", "<!-- fine-librerie -->"

NOTE = {
    "espeakng-loader": "MIT (il caricatore); contiene espeak-ng, GPL-3.0-or-later",
    "kokoro-onnx": "MIT",
    "omegaconf": "BSD-3-Clause",
    "tokenizers": "Apache-2.0",
    "av": "BSD-3-Clause; contiene FFmpeg compilato con parti GPL (x264, x265)",
    "opencv-python-headless": "Apache-2.0; contiene FFmpeg (LGPL-2.1)",
    "onnxruntime": "MIT (con ThirdPartyNotices.txt)",
    "phonemizer": "GPL-3.0-or-later",
    "piper-tts": "GPL-3.0-or-later (con g2pW, Apache-2.0)",
    "pyside6-essentials": "LGPL-3.0 (si sceglie questa tra LGPL-3.0, GPL-2.0 e GPL-3.0)",
    "shiboken6": "LGPL-3.0 (come PySide6)",
    "tqdm": "MPL-2.0 e MIT",
    "certifi": "MPL-2.0",
    "colorlog": "MIT",
    "pathvalidate": "MIT",
    "pillow": "MIT-CMU",
    "protobuf": "BSD-3-Clause",
    "flatbuffers": "Apache-2.0",
}


def nome_canonico(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def leggi_lock() -> list[tuple[str, str]]:
    out = []
    for riga in LOCK.read_text(encoding="utf-8").splitlines():
        riga = riga.strip()
        if riga and not riga.startswith("#"):
            n, v = riga.split("==")
            out.append((n, v))
    return sorted(out, key=lambda r: r[0].lower())


def versione_corta(v: str) -> str:
    return v.split("!")[-1]  # winrt ha un «epoch» nella versione: per chi legge non serve


def licenza_pypi(n: str, v: str) -> str:
    try:
        d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{n}/{v}/json", timeout=30))["info"]
    except Exception:
        d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{n}/json", timeout=30))["info"]
    lic = d.get("license_expression") or (d.get("license") or "").split("\n")[0][:70]
    cl = "; ".join(c.split(" :: ")[-1] for c in d.get("classifiers", []) if c.startswith("License ::"))
    return lic.strip() or cl or "da verificare"


def riga(n: str, v: str, lic: str) -> str:
    return f"- {n} {versione_corta(v)}: {lic}"


def elenco_da_pypi() -> list[str]:
    voci = leggi_lock()
    with cf.ThreadPoolExecutor(12) as ex:
        licenze = list(ex.map(lambda r: NOTE.get(nome_canonico(r[0])) or licenza_pypi(*r), voci))
    return [riga(n, v, lic) for (n, v), lic in zip(voci, licenze)]


def elenco_nel_documento() -> list[str]:
    t = DOC.read_text(encoding="utf-8")
    if INIZIO not in t or FINE not in t:
        sys.exit(f"Mancano i segnaposto {INIZIO} e {FINE} in THIRD_PARTY.md")
    corpo = t.split(INIZIO, 1)[1].split(FINE, 1)[0]
    return [r for r in corpo.splitlines() if r.startswith("- ")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--controlla", action="store_true")
    a = ap.parse_args()
    if a.controlla:
        nel_lock = {(nome_canonico(n), versione_corta(v)) for n, v in leggi_lock()}
        nel_doc = {(nome_canonico(r[2:].split(" ")[0]), r[2:].split(" ")[1].rstrip(":")) for r in elenco_nel_documento()}
        if nel_lock != nel_doc:
            print("THIRD_PARTY.md non combacia con requirements-windows.lock: rigenerarlo con tools/genera_terze_parti.py")
            for x in sorted(nel_lock ^ nel_doc):
                print("  ", "solo nel file" if x in nel_lock else "solo nel documento", x)
            return 1
        mancanti = [r for r in elenco_nel_documento() if "da verificare" in r]
        if mancanti:
            print("Licenze ancora da verificare:\n  " + "\n  ".join(mancanti))
            return 1
        print(f"THIRD_PARTY.md combacia con il file: {len(nel_lock)} librerie.")
        return 0
    righe = elenco_da_pypi()
    t = DOC.read_text(encoding="utf-8")
    prima, resto = t.split(INIZIO, 1)
    _, dopo = resto.split(FINE, 1)
    t = f"{prima}{INIZIO}\n" + "\n".join(righe) + f"\n{FINE}{dopo}"
    t = re.sub(r"\(le \d+ del pacchetto", f"(le {len(righe)} del pacchetto", t)
    DOC.write_text(t, encoding="utf-8")
    print(f"{len(righe)} librerie scritte in THIRD_PARTY.md")
    for r in righe:
        if "da verificare" in r:
            print("  da verificare:", r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
