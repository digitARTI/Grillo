# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Downloads into modelli\ everything Grillo uses on the PC: Piper voice, Kokoro voice, Whisper, the spoken-command
classifier and the decider.

    .venv\Scripts\python tools\download_models.py [--reader-only] [--generate-hash]

It is what is needed before tools\create_package.py. Files already present are not downloaded again. Each file is
downloaded into a .part and renamed only if the size is the one declared by the server.

For a repeatable build the models are pinned: every Hugging Face repository is downloaded at a precise
revision (REVISIONS) and, when the download is done, every file is compared with its SHA-256 in modelli.sha256. A file
that does not match stops everything (exit 1). When you choose to update a model you change the revision and
regenerate the list with --generate-hash, checking the diff of modelli.sha256. The licenses are in THIRD_PARTY.md.
"""

import argparse

from cliflags import add_flag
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
REVISIONS = {  # commits of the Hugging Face repositories, as of 2026-12-03
    "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1": "1427fd652930e4ba29e8149678df786c240d8825",
    "intfloat/multilingual-e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "Systran/faster-whisper-small": "536b0662742c02347bc0e980a01041f333bce120",
    **U.PIPER_REVISIONS,  # the Piper voices: the same ones Grillo uses to download the missing ones
}
# (repo, file in the repo, where it goes under modelli\)
DECIDER = [("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", f, f"decisore/mmarco-mMiniLMv2-L12/{f}")
            for f in ("config.json", "tokenizer.json", "onnx/model_qint8_avx512_vnni.onnx")]
CLASSIFIER = [("intfloat/multilingual-e5-small", f, f"classificatore/multilingual-e5-small/{f}")
                  for f in ("onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json")]
WHISPER_FILE = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]  # come faster-whisper


def download(url: str, path: Path, attempts: int = 3) -> None:
    """Downloads a file, retrying if the network drops: from a runner or from home a download sometimes gets interrupted."""
    for n in range(1, attempts + 1):
        try:
            return _download(url, path)
        except (OSError, TimeoutError) as e:
            if n == attempts:
                raise SystemExit(f"{path.name}: cannot download it ({type(e).__name__}: {e}).")
            print(f"  {path.name}: {type(e).__name__}, retrying ({n} of {attempts - 1})…", flush=True)


def _download(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        print(f"  already there: {path.name}")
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
    """Whisper at the pinned commit, in the same structure faster-whisper uses (models--Systran--...)."""
    from huggingface_hub import snapshot_download

    repo = f"Systran/faster-whisper-{name}"
    revision = REVISIONS.get(repo)
    if not revision:
        raise SystemExit(f"Whisper «{name}» is not among the pinned models: for now only {sorted(r for r in REVISIONS if 'whisper' in r)}")
    cache = MODELS / "whisper"
    folder = Path(snapshot_download(repo, revision=revision, allow_patterns=WHISPER_FILE, cache_dir=str(cache)))
    ref = cache / ("models--" + repo.replace("/", "--")) / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(revision)  # faster-whisper looks for «main»: it must point to this commit
    return sorted(p for p in folder.iterdir() if p.is_file() or p.is_symlink())


def files_to_check(reader_only: bool) -> dict[str, Path]:
    """The name in the list -> the file on disk, for everything this script downloads."""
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
        print(f"Written {LIST.name}: {len(computed)} files.")
        return 0
    if not LIST.exists():
        print(f"{LIST.name} is missing: create it with --generate-hash, after checking the models.")
        return 1
    expected = dict(r.split("  ", 1)[::-1] for r in LIST.read_text(encoding="utf-8").splitlines() if r.strip())
    expected = {n.strip(): h for n, h in expected.items()}
    errors = [f"{n}: {'is not in the list' if n not in expected else 'different SHA-256'}" for n, h in computed.items()
              if expected.get(n) != h]
    errors += [f"{n}: is in the list but was not downloaded" for n in expected if n not in computed and n.split("/")[0] in {x.split("/")[0] for x in computed}]
    if errors:
        print("The models do not match modelli.sha256:\n  " + "\n  ".join(errors))
        return 1
    print(f"Checked {len(computed)} files: all match modelli.sha256.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_flag(ap, "--reader-only", "--solo-lettore", action="store_true", help="only the reader's Piper voice", dest='reader_only')
    add_flag(ap, "--generate-hash", "--genera-hash", action="store_true", help="rewrite modelli.sha256 with the downloaded files (without checking)")
    a = ap.parse_args()
    from grillo.settings import read
    from grillo.languages import profile

    print("Piper voices")
    assistant = read("assistant.voice_piper") or profile().piper_voice  # «»: the language's default
    for voice in sorted({assistant, read("reader.voice_piper") or assistant}):
        loc, name, q = voice.split("-")
        for ext in (".onnx", ".onnx.json"):
            download(U.PIPER_URL.format(revision=REVISIONS["rhasspy/piper-voices"], lang=loc.split("_")[0], loc=loc, name=name,
                                       q=q, voice=voice, ext=ext), MODELS / "piper" / (voice + ext))
    print("Piper voices of the package")
    for voice in U.ALL_PIPER_VOICES:  # of all languages: those the settings let you choose (grillo/voices.py)
        for key, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
            download(HF.format(repo=voice["repo"], revision=REVISIONS[voice["repo"]], file=urllib.parse.quote(voice[key])),
                    MODELS / "piper" / (voice["nome"] + ext))
    if not a.reader_only:
        print("Kokoro voice")
        for name in (U.KOKORO_MODEL, U.KOKORO_VOICES):
            download(U.KOKORO_URL.format(name=name), MODELS / "kokoro" / name)
        print("Whisper")
        whisper(read("listening.whisper"))
        print("Spoken-command classifier and decider")
        for repo, file, where in CLASSIFIER + DECIDER:
            download(HF.format(repo=repo, revision=REVISIONS[repo], file=file), MODELS / where)
    return check(files_to_check(a.reader_only), a.generate_hash)


if __name__ == "__main__":
    sys.exit(main())
