# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Where the voice models are downloaded from. A small module with no heavy imports: both
grillo/tts.py and tools/download_models.py use it (which must be able to run before all the libraries are installed)."""

PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/{revision}/{lang}/{loc}/{name}/{q}/{voice}{ext}"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{name}"
# fp32 and not int8: int8 is smaller but here it is 3 times slower, because onnxruntime on CPU
# has no fast version of its 8-bit convolutions (ConvInteger).
KOKORO_MODEL, KOKORO_VOICES = "kokoro-v1.0.onnx", "voices-v1.0.bin"

# The Piper voices of the catalog, one tuple per language, in the order the settings show them: PIPER_VOICES
# the Italian ones, ENGLISH_PIPER_VOICES the English ones (PIPER_CATALOG per language, ALL_PIPER_VOICES all of them: all
# go in the package, the settings show those of Grillo's language). name is the file in
# modelli\piper (without extension); onnx and json are the paths in the Hugging Face repository, pinned at the
# revision in PIPER_REVISIONS. sha256 and size say what the files must be: both
# tools/download_models.py (the package) and grillo/download_voices.py (the voices that are missing for whoever already has
# Grillo) use them. They must match modelli.sha256 (tests/test_voci.py checks it). The licenses are in THIRD_PARTY.md.
_COLLECTION, _UGO = "rhasspy/piper-voices", "Einrich99/PiperTTS-UGO-Italian"
PIPER_REVISIONS = {  # commits of the Hugging Face repositories
    _COLLECTION: "9642c3d66c983be64ac78d7c95eaa30aee17f638",  # as of 2026-12-03
    _UGO: "9866449b3c8ff677289816ffbb784709a5662a43",       # as of 2026-12-04
}
HF_URL = "https://huggingface.co/{repo}/resolve/{revision}/{file}"


def _official(name: str, quality: str, loc: str = "it_IT") -> dict:
    base = f"{loc.split('_')[0]}/{loc}/{name}/{quality}/{loc}-{name}-{quality}"
    return {"repo": _COLLECTION, "onnx": base + ".onnx", "json": base + ".onnx.json"}


PIPER_VOICES = (
    {"nome": "it_IT-paola-medium", "etichetta": "Paola", "lingua": "it", "licenza": "CC0", **_official("paola", "medium"),
     "sha256": {"onnx": "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20",
                "json": "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa"},
     "dimensione": {"onnx": 63221984, "json": 6114}},
    {"nome": "it_IT-serena-medium", "etichetta": "Serena", "lingua": "it", "licenza": "CC-BY-4.0", **_official("serena", "medium"),
     "sha256": {"onnx": "fe4e26b2c1236e2a44d2e295cad564d94a0d8b0a9fca1ccdfd70dd4af3116eb5",
                "json": "14cb4995874138b2792ae07753b5540942124761af9ae6609f9b520f28837881"},
     "dimensione": {"onnx": 63516051, "json": 5254}},
    {"nome": "it_IT-ugo-medium", "etichetta": "Ugo", "lingua": "it", "licenza": "CC-BY-4.0", "repo": _UGO,
     "onnx": "medium/it_IT-ugo-medium.onnx", "json": "medium/it_IT-ugo-medium.onnx.json",
     "sha256": {"onnx": "8be36a89f0f11f8a87751e7cf25ae5c07d1ff1c46c3ccb0fd3541102a1e9476d",
                "json": "c317d2dc05042750dab17b5e49a4af0662dd6671810cf72b7729ee1c7cf23dc8"},
     "dimensione": {"onnx": 63516050, "json": 5094}},
)
ENGLISH_PIPER_VOICES = (
    # Training data: LJ Speech, public domain; trained from scratch (voice card).
    {"nome": "en_US-ljspeech-medium", "etichetta": "Linda", "lingua": "en", "licenza": "dominio pubblico",
     **_official("ljspeech", "medium", "en_US"),
     "sha256": {"onnx": "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22",
                "json": "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860"},
     "dimensione": {"onnx": 63531379, "json": 4972}},
)
PIPER_CATALOG = {"it": PIPER_VOICES, "en": ENGLISH_PIPER_VOICES}
ALL_PIPER_VOICES = PIPER_VOICES + ENGLISH_PIPER_VOICES
