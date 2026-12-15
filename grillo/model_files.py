# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The catalog of the assistant's models: every file, where it lives under modelli\\, where it comes from, how big it
is and its SHA-256. One place for the installer, the downloader and the lookups. Standard library only (the supervisor
imports it) and cheap to import. The values must match modelli.sha256 (tests/test_model_files.py checks it).

The models are looked up in the install folder first, then in the user's data folder (where a light install puts
what it downloads); a group counts as present only if every file is there with the right size.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

from . import install_mode
from .model_urls import HF_URL, KOKORO_MODEL, KOKORO_URL, KOKORO_VOICES

# Commits of the Hugging Face repositories, as of 2026-12-03 (the Piper ones are in model_urls.PIPER_REVISIONS)
WHISPER_REPO, WHISPER_REVISION = "Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120"
CLASSIFIER_REPO, CLASSIFIER_REVISION = "intfloat/multilingual-e5-small", "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DECIDER_REPO, DECIDER_REVISION = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "1427fd652930e4ba29e8149678df786c240d8825"

WHISPER_DIR = "whisper/models--Systran--faster-whisper-small"  # where faster-whisper looks (its cache layout)
_CLASSIFIER_DIR = "classificatore/multilingual-e5-small"
_DECIDER_DIR = "decisore/mmarco-mMiniLMv2-L12"
_ONNX = "onnx/model_qint8_avx512_vnni.onnx"


@dataclass(frozen=True)
class ModelFile:
    path: str  # under modelli\, with /
    key: str  # its line in modelli.sha256
    url: str
    size: int
    sha256: str


def _hf(repo: str, revision: str, file: str, path: str, key: str, size: int, sha256: str) -> ModelFile:
    return ModelFile(path, key, HF_URL.format(repo=repo, revision=revision, file=file), size, sha256)


def _whisper(file: str, size: int, sha256: str) -> ModelFile:
    return _hf(WHISPER_REPO, WHISPER_REVISION, file, f"{WHISPER_DIR}/snapshots/{WHISPER_REVISION}/{file}",
               f"{WHISPER_DIR}/{file}", size, sha256)


def _plain(repo: str, revision: str, folder: str, file: str, size: int, sha256: str) -> ModelFile:
    return _hf(repo, revision, file, f"{folder}/{file}", f"{folder}/{file}", size, sha256)


def _kokoro(name: str, size: int, sha256: str) -> ModelFile:
    return ModelFile(f"kokoro/{name}", f"kokoro/{name}", KOKORO_URL.format(name=name), size, sha256)


# Whisper's refs/main is not here: it is not a download (it is written locally, pointing to WHISPER_REVISION).
GROUPS: dict[str, tuple[ModelFile, ...]] = {
    "whisper": (
        _whisper("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        _whisper("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        _whisper("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        _whisper("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    ),
    "decisore": (
        _plain(DECIDER_REPO, DECIDER_REVISION, _DECIDER_DIR, "config.json", 891,
               "cc2cfe51aa3fd759d21d21acf5dfd6994aa67a3c9210636d22e143699d336c77"),
        _plain(DECIDER_REPO, DECIDER_REVISION, _DECIDER_DIR, "tokenizer.json", 17082660,
               "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626"),
        _plain(DECIDER_REPO, DECIDER_REVISION, _DECIDER_DIR, _ONNX, 118620017,
               "1825907d6c1a9001ff78124780bbde20a614a8c3df3b63409cf3c72c6fe5c8b4"),
    ),
    "classificatore": (
        _plain(CLASSIFIER_REPO, CLASSIFIER_REVISION, _CLASSIFIER_DIR, _ONNX, 118346824,
               "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
        _plain(CLASSIFIER_REPO, CLASSIFIER_REVISION, _CLASSIFIER_DIR, "onnx/tokenizer.json", 17082730,
               "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    ),
    "kokoro": (
        _kokoro(KOKORO_MODEL, 325532387, "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
        _kokoro(KOKORO_VOICES, 28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
    ),
}


def folders() -> list[Path]:
    """The folders that may hold the models, in order: <install>/modelli, then <data>/modelli; no duplicates."""
    found: list[Path] = []
    for base in (install_mode.ROOT, install_mode.data_dir()):
        folder = base / "modelli"
        if folder not in found:
            found.append(folder)
    return found


def _complete(folder: Path, group: str) -> bool:
    for f in GROUPS[group]:
        try:
            if (folder / f.path).stat().st_size != f.size:
                return False
        except OSError:
            return False
    return True


def find(group: str) -> Path | None:
    """The first modelli folder that has every file of the group with the right size, or None."""
    return next((folder for folder in folders() if _complete(folder, group)), None)


def downloaded_on_request() -> bool:
    """Windows: Whisper small and Kokoro come only from the download the person asked for (model_fetch.py, in the
    supervisor); the assistant never fetches them by itself. On the Mac it still does, as before."""
    return sys.platform == "win32"


def size(group: str) -> int:
    """The bytes the group takes (what a download has to bring)."""
    return sum(f.size for f in GROUPS[group])
