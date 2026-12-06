# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Scarica in modelli\ tutto quello che Grillo usa sul PC: voce Piper, voce Kokoro, Whisper, il classificatore
dei comandi detti e il decisore.

    .venv\Scripts\python tools\download_models.py [--solo-lettore] [--genera-hash]

È quello che serve prima di tools\create_package.py. I file già presenti non si riscaricano. Ogni file si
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

from grillo import model_urls as U  # noqa: E402

MODELS = ROOT / "modelli"
LIST = ROOT / "modelli.sha256"
HF = "https://huggingface.co/{repo}/resolve/{revision}/{file}"
REVISIONS = {  # commit dei repository di Hugging Face, al 2026-12-03
    "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1": "1427fd652930e4ba29e8149678df786c240d8825",
    "intfloat/multilingual-e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "Systran/faster-whisper-small": "536b0662742c02347bc0e980a01041f333bce120",
    **U.PIPER_REVISIONS,  # le voci Piper: le stesse che usa Grillo per scaricare quelle che mancano
}
# (repo, file nel repo, dove va sotto modelli\)
DECIDER = [("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", f, f"decisore/mmarco-mMiniLMv2-L12/{f}")
            for f in ("config.json", "tokenizer.json", "onnx/model_qint8_avx512_vnni.onnx")]
CLASSIFIER = [("intfloat/multilingual-e5-small", f, f"classificatore/multilingual-e5-small/{f}")
                  for f in ("onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json")]
WHISPER_FILE = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]  # come faster-whisper


def download(url: str, path: Path, attempts: int = 3) -> None:
    """Scarica un file, riprovando se la rete cade: da un runner o da casa capita che un download si interrompa."""
    for n in range(1, attempts + 1):
        try:
            return _download(url, path)
        except (OSError, TimeoutError) as e:
            if n == attempts:
                raise SystemExit(f"{path.name}: non riesco a scaricarlo ({type(e).__name__}: {e}).")
            print(f"  {path.name}: {type(e).__name__}, riprovo ({n} di {attempts - 1})…", flush=True)


def _download(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        print(f"  c'è già: {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    print(f"  scarico {path.name}…", flush=True)
    with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
        expected = int(r.headers.get("Content-Length", 0))
        total = 0
        while lock := r.read(1 << 20):
            f.write(lock)
            total += len(lock)
    if expected and total != expected:
        part.unlink(missing_ok=True)
        raise SystemExit(f"{path.name}: scaricati {total} byte su {expected}. Riprova.")
    part.replace(path)


def whisper(name: str) -> list[Path]:
    """Whisper al commit bloccato, nella stessa struttura che usa faster-whisper (models--Systran--...)."""
    from huggingface_hub import snapshot_download

    repo = f"Systran/faster-whisper-{name}"
    revision = REVISIONS.get(repo)
    if not revision:
        raise SystemExit(f"Whisper «{name}» non è tra i modelli bloccati: per ora solo {sorted(r for r in REVISIONS if 'whisper' in r)}")
    cache = MODELS / "whisper"
    folder = Path(snapshot_download(repo, revision=revision, allow_patterns=WHISPER_FILE, cache_dir=str(cache)))
    ref = cache / ("models--" + repo.replace("/", "--")) / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(revision)  # faster-whisper cerca «main»: deve puntare a questo commit
    return sorted(p for p in folder.iterdir() if p.is_file() or p.is_symlink())


def files_to_check(reader_only: bool) -> dict[str, Path]:
    """Il nome nella lista -> il file sul disco, per tutto quello che questo script scarica."""
    voices = {}
    for p in sorted((MODELS / "piper").glob("*")) if (MODELS / "piper").is_dir() else []:
        voices[f"piper/{p.name}"] = p
    if reader_only:
        return voices
    for p in sorted((MODELS / "kokoro").glob("*")) if (MODELS / "kokoro").is_dir() else []:
        voices[f"kokoro/{p.name}"] = p
    for _, _, where in CLASSIFIER + DECIDER:
        voices[where] = MODELS / where
    for folder in sorted((MODELS / "whisper").glob("models--*/snapshots/*")):
        for p in sorted(folder.iterdir()):
            voices[f"whisper/{folder.parent.parent.name}/{p.name}"] = p
    return voices


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while lock := f.read(1 << 20):
            h.update(lock)
    return h.hexdigest()


def check(voices: dict[str, Path], generate: bool) -> int:
    computed = {name: sha256(p) for name, p in voices.items()}
    if generate:
        LIST.write_text("".join(f"{h}  {n}\n" for n, h in sorted(computed.items())), encoding="utf-8")
        print(f"Scritto {LIST.name}: {len(computed)} file.")
        return 0
    if not LIST.exists():
        print(f"Manca {LIST.name}: si crea con --genera-hash, dopo aver controllato i modelli.")
        return 1
    expected = dict(r.split("  ", 1)[::-1] for r in LIST.read_text(encoding="utf-8").splitlines() if r.strip())
    expected = {n.strip(): h for n, h in expected.items()}
    errors = [f"{n}: {'non è nella lista' if n not in expected else 'SHA-256 diverso'}" for n, h in computed.items()
              if expected.get(n) != h]
    errors += [f"{n}: è nella lista ma non è stato scaricato" for n in expected if n not in computed and n.split("/")[0] in {x.split("/")[0] for x in computed}]
    if errors:
        print("I modelli non corrispondono a modelli.sha256:\n  " + "\n  ".join(errors))
        return 1
    print(f"Controllati {len(computed)} file: tutti corrispondono a modelli.sha256.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solo-lettore", action="store_true", help="solo la voce Piper del lettore", dest='reader_only')
    ap.add_argument("--genera-hash", action="store_true", help="riscrive modelli.sha256 con i file scaricati (senza controllare)")
    a = ap.parse_args()
    from grillo.settings import read
    from grillo.languages import profile

    print("Voci Piper")
    assistant = read("assistant.voice_piper") or profile().piper_voice  # «»: la predefinita della lingua
    for voice in sorted({assistant, read("reader.voice_piper") or assistant}):
        loc, name, q = voice.split("-")
        for ext in (".onnx", ".onnx.json"):
            download(U.PIPER_URL.format(revision=REVISIONS["rhasspy/piper-voices"], lang=loc.split("_")[0], loc=loc, name=name,
                                       q=q, voice=voice, ext=ext), MODELS / "piper" / (voice + ext))
    print("Voci Piper del pacchetto")
    for voice in U.ALL_PIPER_VOICES:  # di tutte le lingue: quelle che le impostazioni fanno scegliere (grillo/voci.py)
        for key, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
            download(HF.format(repo=voice["repo"], revision=REVISIONS[voice["repo"]], file=urllib.parse.quote(voice[key])),
                    MODELS / "piper" / (voice["nome"] + ext))
    if not a.reader_only:
        print("Voce Kokoro")
        for name in (U.KOKORO_MODEL, U.KOKORO_VOICES):
            download(U.KOKORO_URL.format(name=name), MODELS / "kokoro" / name)
        print("Whisper")
        whisper(read("listening.whisper"))
        print("Classificatore dei comandi detti e decisore")
        for repo, file, where in CLASSIFIER + DECIDER:
            download(HF.format(repo=repo, revision=REVISIONS[repo], file=file), MODELS / where)
    return check(files_to_check(a.reader_only), a.genera_hash)


if __name__ == "__main__":
    sys.exit(main())
