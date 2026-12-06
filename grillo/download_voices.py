# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Le voci Piper del catalogo che mancano sul PC, scaricate e controllate.

Gli aggiornamenti portano solo il codice (aggiorna.py): chi ha installato Grillo prima che una voce
entrasse nel pacchetto non l'avrebbe mai. Il codice nuovo sa quali voci ci sono nel catalogo
(url_modelli.CATALOGO_PIPER, per lingua) e come devono essere i loro file (SHA-256 e dimensione): quelle
della lingua di Grillo che mancano in modelli\piper si scaricano da Hugging Face, ferme alla revisione del
catalogo. Un file che non combacia si scarta: la fiducia è la stessa del codice firmato che porta gli SHA-256.

Quando: con Grillo più U (updater.py), se gli aggiornamenti non sono spenti, o quando si sceglie una
voce «da scaricare» nelle impostazioni. Mai da solo senza che l'utente lo chieda.

Solo la libreria standard: lo usano il supervisore e la finestra delle impostazioni.
"""

import hashlib
import logging
import os
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .i18n import _
from .model_urls import HF_URL, PIPER_REVISIONS, PIPER_VOICES, ENGLISH_PIPER_VOICES

log = logging.getLogger("grillo.download_voices")

# Hugging Face reindirizza i file grandi alla sua rete di distribuzione (per esempio us.aws.cdn.hf.co).
ALLOWED = ("huggingface.co", ".huggingface.co", ".hf.co")
_EXTENSIONS = (("onnx", ".onnx"), ("json", ".onnx.json"))


class VoiceError(Exception):
    """Il testo è già adatto a essere detto all'utente."""


def folder() -> Path:
    from .config import CONFIG

    return CONFIG.models_dir / "piper"


def present(voice: dict, where: Path) -> bool:
    """La voce c'è tutta: i due file, della dimensione giusta (lo SHA-256 costa troppo per controllarlo a ogni
    apertura: si controlla quando si scarica)."""
    for key, ext in _EXTENSIONS:
        f = where / (voice["nome"] + ext)
        try:
            if f.stat().st_size != voice["dimensione"][key]:
                return False
        except OSError:
            return False
    return True


def catalog(language: str | None = None) -> tuple[dict, ...]:
    """Le voci del catalogo nella lingua di Grillo (o in quella indicata): quelle da scaricare se mancano."""
    from .i18n import current_language

    return {"it": PIPER_VOICES, "en": ENGLISH_PIPER_VOICES}[language or current_language()]


def missing_ones(where: Path | None = None) -> list[dict]:
    where = folder() if where is None else where
    return [v for v in catalog() if not present(v, where)]


def from_catalog(name: str) -> dict | None:
    """La voce del catalogo con quel nome, di qualunque lingua (si può scegliere anche una voce di un'altra)."""
    return next((v for v in PIPER_VOICES + ENGLISH_PIPER_VOICES if v["nome"] == name), None)


def megabyte(voices: list[dict]) -> int:
    return round(sum(sum(v["dimensione"].values()) for v in voices) / 1e6)


def names(voices: list[dict]) -> str:
    """«Serena», «Serena e Ugo», «Paola, Serena e Ugo»."""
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
    """Scarica i file della voce in dove, controllati. Un file a metà o sbagliato non resta; il .json, che
    fa comparire la voce negli elenchi, si mette per ultimo. avanzamento: da 0 a 1. fermo: True per
    smettere (ErroreVoce). Se la voce c'è già non fa niente."""
    where = folder() if where is None else where
    if present(voice, where):
        return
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
        for part, final in ready_ones:  # prima l'.onnx, poi il .json
            os.replace(part, final)
        log.info("Voice %s downloaded and checked", voice["nome"])
    finally:
        for part, __ in ready_ones:
            part.unlink(missing_ok=True)


def download_all(voices: list[dict], where: Path | None = None, progress: Callable[[float], None] | None = None,
                  stopped: Callable[[], bool] | None = None, open_=_open) -> list[dict]:
    """Le voci una dopo l'altra. Restituisce quelle scaricate; alla prima che non riesce, ErroreVoce."""
    total = sum(sum(v["dimensione"].values()) for v in voices) or 1
    done, ok = 0, []
    for v in voices:
        weight = sum(v["dimensione"].values())
        download(v, where, (lambda x, f=done, p=weight: progress((f + x * p) / total)) if progress else None,
                stopped, open_)
        done += weight
        ok.append(v)
    return ok
