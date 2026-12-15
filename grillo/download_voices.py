# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The Piper voices in the catalog that are missing on the PC, downloaded and checked.

Updates carry only the code (aggiorna.py): whoever installed Grillo before a voice
entered the package would never get it. The new code knows which voices are in the catalog
(model_urls.PIPER_CATALOG, by language) and what their files must be like (SHA-256 and size): those
of Grillo's language that are missing in modelli\piper are downloaded from Hugging Face, pinned to the catalog's
revision. A file that does not match is discarded: the trust is the same as the signed code that carries the SHA-256.

When: with Grillo plus U (updater.py), if updates are not turned off, or when a
voice "to download" is chosen in the settings. Never on its own without the user asking.

In the all-users install modelli\ is in Program Files, where the user cannot write: the voice is downloaded and
checked in the user's folder, then the system task \Grillo\Aggiorna (system_task.py) checks it again against the
installed catalog and puts it in place.

Standard library only: the supervisor and the settings window use it.
"""

import hashlib
import logging
import os
import threading
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import install_mode, system_task
from .i18n import _
from .model_urls import HF_URL, KOKORO_MODEL, KOKORO_URL, KOKORO_VOICES, PIPER_REVISIONS, PIPER_VOICES, ENGLISH_PIPER_VOICES

log = logging.getLogger("grillo.download_voices")

# Hugging Face redirects large files to its distribution network (for example us.aws.cdn.hf.co).
ALLOWED = ("huggingface.co", ".huggingface.co", ".hf.co")
_EXTENSIONS = (("onnx", ".onnx"), ("json", ".onnx.json"))
# One download at a time in a process: in the supervisor Grillo plus U (updater.py) and the requested models
# (model_fetch.py) may ask for the same voice, and two would write the same .parte files.
_ONE_AT_A_TIME = threading.Lock()


class VoiceError(Exception):
    """The text is already fit to be said to the user."""


def folder() -> Path:
    from .config import CONFIG

    return CONFIG.models_dir / "piper"


def present(voice: dict, where: Path) -> bool:
    """The voice is all there: the two files, of the right size (the SHA-256 costs too much to check at every
    start: it is checked when downloading)."""
    for key, ext in _EXTENSIONS:
        f = where / (voice["nome"] + ext)
        try:
            if f.stat().st_size != voice["dimensione"][key]:
                return False
        except OSError:
            return False
    return True


def catalog(language: str | None = None) -> tuple[dict, ...]:
    """The catalog voices in Grillo's language (or the one given): those to download if missing."""
    from .i18n import current_language

    return {"it": PIPER_VOICES, "en": ENGLISH_PIPER_VOICES}[language or current_language()]


def missing_ones(where: Path | None = None) -> list[dict]:
    where = folder() if where is None else where
    return [v for v in catalog() if not present(v, where)]


def from_catalog(name: str) -> dict | None:
    """The catalog voice with that name, in any language (a voice from another language can be chosen too)."""
    return next((v for v in PIPER_VOICES + ENGLISH_PIPER_VOICES if v["nome"] == name), None)


def megabyte(voices: list[dict]) -> int:
    return round(sum(sum(v["dimensione"].values()) for v in voices) / 1e6)


def names(voices: list[dict]) -> str:
    """"Serena", "Serena e Ugo", "Paola, Serena e Ugo" (the Italian "e" is "and")."""
    e = [v["etichetta"] for v in voices]
    if len(e) < 3:
        return _("{first} and {second}").format(first=e[0], second=e[1]) if len(e) == 2 else "".join(e)
    return _("{names} and {last}").format(names=", ".join(e[:-1]), last=e[-1])


def url(voice: dict, key: str) -> str:
    return HF_URL.format(repo=voice["repo"], revision=PIPER_REVISIONS[voice["repo"]], file=quote(voice[key]))


def _allowed(address: str) -> bool:
    u = urlparse(address)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == a or (a.startswith(".") and host.endswith(a)) for a in ALLOWED)


class _AllowedOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(urljoin(req.full_url, newurl)):
            raise VoiceError(_("The voice address is not one of the allowed ones"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(address: str):
    if not _allowed(address):
        raise VoiceError(_("The voice address is not one of the allowed ones"))
    from .version import VERSION

    r = build_opener(_AllowedOnly()).open(Request(address, headers={"User-Agent": f"Grillo/{VERSION}"}), timeout=30)
    if not _allowed(r.geturl()):
        r.close()
        raise VoiceError(_("The voice address is not one of the allowed ones"))
    return r


def download(voice: dict, where: Path | None = None, progress: Callable[[float], None] | None = None,
            stopped: Callable[[], bool] | None = None, open_=_open) -> None:
    """Downloads the voice's files into where, checked. A half-downloaded or wrong file does not stay; the .json, which
    makes the voice appear in the lists, is put last. progress: from 0 to 1. stop: True to
    quit (VoiceError). If the voice is already there it does nothing; if another thread is downloading a voice, it
    waits for it first."""
    to_task = where is None and install_mode.all_users()
    where = folder() if where is None else where
    with _ONE_AT_A_TIME:
        if present(voice, where):
            return
        if to_task:
            _download_for_task(voice, progress, stopped, open_)
            return
        _download_into(voice, where, progress, stopped, open_)


def _download_for_task(voice: dict, progress, stopped, open_) -> None:
    """All-users install: downloaded and checked in the user's folder, put in place by the system task."""
    staging = install_mode.data_dir() / "voci_da_installare"
    names = [voice["nome"] + ext for _key, ext in _EXTENSIONS]
    try:
        _download_into(voice, staging, progress, stopped, open_)
        outcome = system_task.request({"azione": "voce", "nome": voice["nome"]}, [staging / n for n in names])
    finally:
        for n in names:
            (staging / n).unlink(missing_ok=True)
    if outcome.get("esito") != "voce_installata":
        log.warning("Voice %s not installed by the task: %s", voice["nome"], outcome)
        raise VoiceError(system_task.text(outcome))
    log.info("Voice %s installed by the system task", voice["nome"])


def _download_into(voice: dict, where: Path, progress, stopped, open_) -> None:
    where.mkdir(parents=True, exist_ok=True)
    total = sum(voice["dimensione"].values())
    done = 0
    ready_ones: list[tuple[Path, Path]] = []
    try:
        for key, ext in _EXTENSIONS:
            final = where / (voice["nome"] + ext)
            part = where / (voice["nome"] + ext + ".parte")
            ready_ones.append((part, final))
            expected = voice["dimensione"][key]
            h, n = hashlib.sha256(), 0
            try:
                with open_(url(voice, key)) as r, open(part, "wb") as f:
                    while lock := r.read(1 << 16):
                        if stopped and stopped():
                            raise VoiceError(_("Download of {voice} stopped").format(voice=voice["etichetta"]))
                        n += len(lock)
                        if n > expected:
                            break
                        h.update(lock)
                        f.write(lock)
                        if progress:
                            progress((done + n) / total)
            except OSError as e:
                raise VoiceError(_("Cannot download the voice {voice}: check the connection and try again.")
                                 .format(voice=voice["etichetta"])) from e
            if n != expected or h.hexdigest() != voice["sha256"][key]:
                log.warning("Voice %s%s: %d bytes of %d, SHA-256 %s", voice["nome"], ext, n, expected, h.hexdigest())
                raise VoiceError(_("The downloaded voice {voice} fails the check: discarding it.")
                                 .format(voice=voice["etichetta"]))
            done += n
        for part, final in ready_ones:  # the .onnx first, then the .json
            os.replace(part, final)
        log.info("Voice %s downloaded and checked", voice["nome"])
    finally:
        for part, __ in ready_ones:
            part.unlink(missing_ok=True)


def download_all(voices: list[dict], where: Path | None = None, progress: Callable[[float], None] | None = None,
                  stopped: Callable[[], bool] | None = None, open_=_open) -> list[dict]:
    """The voices one after the other. Returns those downloaded; at the first that fails, VoiceError."""
    total = sum(sum(v["dimensione"].values()) for v in voices) or 1
    done, ok = 0, []
    for v in voices:
        weight = sum(v["dimensione"].values())
        download(v, where, (lambda x, f=done, p=weight: progress((f + x * p) / total)) if progress else None,
                stopped, open_)
        done += weight
        ok.append(v)
    return ok


def install_kokoro(fetch=None) -> None:
    """All-users install: the two Kokoro files, downloaded in the user's folder and put in modelli\\kokoro by the
    system task, which checks them against modelli.sha256 of the install. VoiceError if it does not install them."""
    import urllib.request

    staging = install_mode.data_dir() / "voci_da_installare"
    staging.mkdir(parents=True, exist_ok=True)
    files = [staging / name for name in (KOKORO_MODEL, KOKORO_VOICES)]
    try:
        for f in files:
            log.info("Downloading %s...", f.name)
            (fetch or urllib.request.urlretrieve)(KOKORO_URL.format(name=f.name), f)
        outcome = system_task.request({"azione": "voce", "nome": "kokoro"}, files, timeout=600.0)
    finally:
        for f in files:
            f.unlink(missing_ok=True)
    if outcome.get("esito") != "voce_installata":
        log.warning("Kokoro not installed by the task: %s", outcome.get("esito"))
        error = VoiceError(system_task.text(outcome))
        error.outcome = str(outcome.get("esito", ""))  # tts.py remembers a refusal, not a task that was busy
        raise error
