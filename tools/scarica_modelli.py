# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Scarica in modelli\ tutto quello che Grillo usa sul PC: voce Piper, voce Kokoro, Whisper, il classificatore
dei comandi detti e il decisore.

    .venv\Scripts\python tools\scarica_modelli.py [--solo-lettore]

È quello che serve prima di tools\crea_pacchetto.py. I file già presenti non si riscaricano. Ogni file si
scarica in un .part e si rinomina solo se la dimensione è quella dichiarata dal server: una connessione
interrotta non lascia un modello rotto. Le licenze dei modelli sono in THIRD_PARTY.md.
"""

import argparse
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HF = "https://huggingface.co/{repo}/resolve/main/{file}"
# (repo, file nel repo, dove va sotto modelli\)
DECISORE = [("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", f, f"decisore/mmarco-mMiniLMv2-L12/{f}")
            for f in ("config.json", "tokenizer.json", "onnx/model_qint8_avx512_vnni.onnx")]
CLASSIFICATORE = [("intfloat/multilingual-e5-small", f, f"classificatore/multilingual-e5-small/{f}")
                  for f in ("onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json")]


def scarica(url: str, percorso: Path) -> None:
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solo-lettore", action="store_true", help="solo la voce Piper del lettore")
    a = ap.parse_args()
    from grillo import tts
    from grillo.impostazioni import leggi

    modelli = ROOT / "modelli"
    print("Voci Piper")
    for voce in sorted({leggi("assistente.voce_piper"), leggi("lettore.voce_piper") or leggi("assistente.voce_piper")}):
        loc, nome, q = voce.split("-")
        for ext in (".onnx", ".onnx.json"):
            scarica(tts._PIPER_URL.format(lang=loc.split("_")[0], loc=loc, name=nome, q=q, voice=voce, ext=ext),
                    modelli / "piper" / (voce + ext))
    if a.solo_lettore:
        return 0
    print("Voce Kokoro")
    for nome in (tts._KOKORO_MODEL, tts._KOKORO_VOICES):
        scarica(tts._KOKORO_URL.format(name=nome), modelli / "kokoro" / nome)
    print("Whisper")
    from faster_whisper import WhisperModel

    WhisperModel(leggi("ascolto.whisper"), device="cpu", compute_type="int8", download_root=str(modelli / "whisper"))
    print("Classificatore dei comandi detti e decisore")
    for repo, file, dove in CLASSIFICATORE + DECISORE:
        scarica(HF.format(repo=repo, file=file), modelli / dove)
    print("Fatto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
