# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Scarica in modelli\ tutto quello che Grillo usa sul PC: voce Piper, voce Kokoro, Whisper, il classificatore
dei comandi detti e il decisore.

    .venv\Scripts\python tools\scarica_modelli.py [--solo-lettore] [--genera-hash]

È quello che serve prima di tools\crea_pacchetto.py. I file già presenti non si riscaricano. Ogni file si
scarica in un .part e si rinomina solo se la dimensione è quella dichiarata dal server.

Per una build ripetibile i modelli sono bloccati: ogni repository di Hugging Face si scarica a una revisione
precisa (REVISIONI) e, a download finito, ogni file si confronta con il suo SHA-256 in modelli.sha256. Un file
che non combacia ferma tutto (exit 1). Quando si sceglie di aggiornare un modello si cambia la revisione e si
rigenera la lista con --genera-hash, controllando il diff di modelli.sha256. Le licenze sono in THIRD_PARTY.md.
"""

import argparse
import hashlib
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grillo import url_modelli as U  # noqa: E402

MODELLI = ROOT / "modelli"
LISTA = ROOT / "modelli.sha256"
HF = "https://huggingface.co/{repo}/resolve/{revisione}/{file}"
REVISIONI = {  # commit dei repository di Hugging Face, al 2026-12-03
    "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1": "1427fd652930e4ba29e8149678df786c240d8825",
    "intfloat/multilingual-e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "Systran/faster-whisper-small": "536b0662742c02347bc0e980a01041f333bce120",
    **U.REVISIONI_PIPER,  # le voci Piper: le stesse che usa Grillo per scaricare quelle che mancano
}
# (repo, file nel repo, dove va sotto modelli\)
DECISORE = [("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", f, f"decisore/mmarco-mMiniLMv2-L12/{f}")
            for f in ("config.json", "tokenizer.json", "onnx/model_qint8_avx512_vnni.onnx")]
CLASSIFICATORE = [("intfloat/multilingual-e5-small", f, f"classificatore/multilingual-e5-small/{f}")
                  for f in ("onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json")]
WHISPER_FILE = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]  # come faster-whisper


def scarica(url: str, percorso: Path, tentativi: int = 3) -> None:
    """Scarica un file, riprovando se la rete cade: da un runner o da casa capita che un download si interrompa."""
    for n in range(1, tentativi + 1):
        try:
            return _scarica(url, percorso)
        except (OSError, TimeoutError) as e:
            if n == tentativi:
                raise SystemExit(f"{percorso.name}: non riesco a scaricarlo ({type(e).__name__}: {e}).")
            print(f"  {percorso.name}: {type(e).__name__}, riprovo ({n} di {tentativi - 1})…", flush=True)


def _scarica(url: str, percorso: Path) -> None:
    if percorso.exists() and percorso.stat().st_size > 0:
        print(f"  c'è già: {percorso.name}")
        return
    percorso.parent.mkdir(parents=True, exist_ok=True)
    parte = percorso.with_name(percorso.name + ".part")
    print(f"  scarico {percorso.name}…", flush=True)
    with urllib.request.urlopen(url, timeout=60) as r, open(parte, "wb") as f:
        atteso = int(r.headers.get("Content-Length", 0))
        totale = 0
        while blocco := r.read(1 << 20):
            f.write(blocco)
            totale += len(blocco)
    if atteso and totale != atteso:
        parte.unlink(missing_ok=True)
        raise SystemExit(f"{percorso.name}: scaricati {totale} byte su {atteso}. Riprova.")
    parte.replace(percorso)


def whisper(nome: str) -> list[Path]:
    """Whisper al commit bloccato, nella stessa struttura che usa faster-whisper (models--Systran--...)."""
    from huggingface_hub import snapshot_download

    repo = f"Systran/faster-whisper-{nome}"
    revisione = REVISIONI.get(repo)
    if not revisione:
        raise SystemExit(f"Whisper «{nome}» non è tra i modelli bloccati: per ora solo {sorted(r for r in REVISIONI if 'whisper' in r)}")
    cache = MODELLI / "whisper"
    cartella = Path(snapshot_download(repo, revision=revisione, allow_patterns=WHISPER_FILE, cache_dir=str(cache)))
    ref = cache / ("models--" + repo.replace("/", "--")) / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(revisione)  # faster-whisper cerca «main»: deve puntare a questo commit
    return sorted(p for p in cartella.iterdir() if p.is_file() or p.is_symlink())


def file_da_controllare(solo_lettore: bool) -> dict[str, Path]:
    """Il nome nella lista -> il file sul disco, per tutto quello che questo script scarica."""
    voci = {}
    for p in sorted((MODELLI / "piper").glob("*")) if (MODELLI / "piper").is_dir() else []:
        voci[f"piper/{p.name}"] = p
    if solo_lettore:
        return voci
    for p in sorted((MODELLI / "kokoro").glob("*")) if (MODELLI / "kokoro").is_dir() else []:
        voci[f"kokoro/{p.name}"] = p
    for _, _, dove in CLASSIFICATORE + DECISORE:
        voci[dove] = MODELLI / dove
    for cartella in sorted((MODELLI / "whisper").glob("models--*/snapshots/*")):
        for p in sorted(cartella.iterdir()):
            voci[f"whisper/{cartella.parent.parent.name}/{p.name}"] = p
    return voci


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while blocco := f.read(1 << 20):
            h.update(blocco)
    return h.hexdigest()


def controlla(voci: dict[str, Path], genera: bool) -> int:
    calcolati = {nome: sha256(p) for nome, p in voci.items()}
    if genera:
        LISTA.write_text("".join(f"{h}  {n}\n" for n, h in sorted(calcolati.items())), encoding="utf-8")
        print(f"Scritto {LISTA.name}: {len(calcolati)} file.")
        return 0
    if not LISTA.exists():
        print(f"Manca {LISTA.name}: si crea con --genera-hash, dopo aver controllato i modelli.")
        return 1
    attesi = dict(r.split("  ", 1)[::-1] for r in LISTA.read_text(encoding="utf-8").splitlines() if r.strip())
    attesi = {n.strip(): h for n, h in attesi.items()}
    errori = [f"{n}: {'non è nella lista' if n not in attesi else 'SHA-256 diverso'}" for n, h in calcolati.items()
              if attesi.get(n) != h]
    errori += [f"{n}: è nella lista ma non è stato scaricato" for n in attesi if n not in calcolati and n.split("/")[0] in {x.split("/")[0] for x in calcolati}]
    if errori:
        print("I modelli non corrispondono a modelli.sha256:\n  " + "\n  ".join(errori))
        return 1
    print(f"Controllati {len(calcolati)} file: tutti corrispondono a modelli.sha256.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solo-lettore", action="store_true", help="solo la voce Piper del lettore")
    ap.add_argument("--genera-hash", action="store_true", help="riscrive modelli.sha256 con i file scaricati (senza controllare)")
    a = ap.parse_args()
    from grillo.impostazioni import leggi
    from grillo.languages import profile

    print("Voci Piper")
    assistente = leggi("assistente.voce_piper") or profile().piper_voice  # «»: la predefinita della lingua
    for voce in sorted({assistente, leggi("lettore.voce_piper") or assistente}):
        loc, nome, q = voce.split("-")
        for ext in (".onnx", ".onnx.json"):
            scarica(U.PIPER_URL.format(revisione=REVISIONI["rhasspy/piper-voices"], lang=loc.split("_")[0], loc=loc, name=nome,
                                       q=q, voice=voce, ext=ext), MODELLI / "piper" / (voce + ext))
    print("Voci Piper del pacchetto")
    for voce in U.TUTTE_LE_VOCI_PIPER:  # di tutte le lingue: quelle che le impostazioni fanno scegliere (grillo/voci.py)
        for chiave, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
            scarica(HF.format(repo=voce["repo"], revisione=REVISIONI[voce["repo"]], file=urllib.parse.quote(voce[chiave])),
                    MODELLI / "piper" / (voce["nome"] + ext))
    if not a.solo_lettore:
        print("Voce Kokoro")
        for nome in (U.KOKORO_MODELLO, U.KOKORO_VOCI):
            scarica(U.KOKORO_URL.format(name=nome), MODELLI / "kokoro" / nome)
        print("Whisper")
        whisper(leggi("ascolto.whisper"))
        print("Classificatore dei comandi detti e decisore")
        for repo, file, dove in CLASSIFICATORE + DECISORE:
            scarica(HF.format(repo=repo, revisione=REVISIONI[repo], file=file), MODELLI / dove)
    return controlla(file_da_controllare(a.solo_lettore), a.genera_hash)


if __name__ == "__main__":
    sys.exit(main())
