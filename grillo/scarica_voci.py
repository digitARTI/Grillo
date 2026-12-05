# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Le voci Piper del catalogo che mancano sul PC, scaricate e controllate.

Gli aggiornamenti portano solo il codice (aggiorna.py): chi ha installato Grillo prima che una voce
entrasse nel pacchetto non l'avrebbe mai. Il codice nuovo sa quali voci ci sono nel catalogo
(url_modelli.CATALOGO_PIPER, per lingua) e come devono essere i loro file (SHA-256 e dimensione): quelle
della lingua di Grillo che mancano in modelli\piper si scaricano da Hugging Face, ferme alla revisione del
catalogo. Un file che non combacia si scarta: la fiducia è la stessa del codice firmato che porta gli SHA-256.

Quando: con Grillo più U (aggiornatore.py), se gli aggiornamenti non sono spenti, o quando si sceglie una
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
from .url_modelli import HF_URL, REVISIONI_PIPER, VOCI_PIPER, VOCI_PIPER_INGLESI

log = logging.getLogger("grillo.scarica_voci")

# Hugging Face reindirizza i file grandi alla sua rete di distribuzione (per esempio us.aws.cdn.hf.co).
AMMESSI = ("huggingface.co", ".huggingface.co", ".hf.co")
_ESTENSIONI = (("onnx", ".onnx"), ("json", ".onnx.json"))


class ErroreVoce(Exception):
    """Il testo è già adatto a essere detto all'utente."""


def cartella() -> Path:
    from .config import CONFIG

    return CONFIG.models_dir / "piper"


def presente(voce: dict, dove: Path) -> bool:
    """La voce c'è tutta: i due file, della dimensione giusta (lo SHA-256 costa troppo per controllarlo a ogni
    apertura: si controlla quando si scarica)."""
    for chiave, ext in _ESTENSIONI:
        f = dove / (voce["nome"] + ext)
        try:
            if f.stat().st_size != voce["dimensione"][chiave]:
                return False
        except OSError:
            return False
    return True


def catalogo(lingua: str | None = None) -> tuple[dict, ...]:
    """Le voci del catalogo nella lingua di Grillo (o in quella indicata): quelle da scaricare se mancano."""
    from .i18n import current_language

    return {"it": VOCI_PIPER, "en": VOCI_PIPER_INGLESI}[lingua or current_language()]


def mancanti(dove: Path | None = None) -> list[dict]:
    dove = cartella() if dove is None else dove
    return [v for v in catalogo() if not presente(v, dove)]


def del_catalogo(nome: str) -> dict | None:
    """La voce del catalogo con quel nome, di qualunque lingua (si può scegliere anche una voce di un'altra)."""
    return next((v for v in VOCI_PIPER + VOCI_PIPER_INGLESI if v["nome"] == nome), None)


def megabyte(voci: list[dict]) -> int:
    return round(sum(sum(v["dimensione"].values()) for v in voci) / 1e6)


def nomi(voci: list[dict]) -> str:
    """«Serena», «Serena e Ugo», «Paola, Serena e Ugo»."""
    e = [v["etichetta"] for v in voci]
    if len(e) < 3:
        return _("{first} and {second}").format(first=e[0], second=e[1]) if len(e) == 2 else "".join(e)
    return _("{names} and {last}").format(names=", ".join(e[:-1]), last=e[-1])


def url(voce: dict, chiave: str) -> str:
    return HF_URL.format(repo=voce["repo"], revisione=REVISIONI_PIPER[voce["repo"]], file=quote(voce[chiave]))


def _ammesso(indirizzo: str) -> bool:
    u = urlparse(indirizzo)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == a or (a.startswith(".") and host.endswith(a)) for a in AMMESSI)


class _SoloAmmessi(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _ammesso(urljoin(req.full_url, newurl)):
            raise ErroreVoce(_("The voice address is not one of the allowed ones"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _apri(indirizzo: str):
    if not _ammesso(indirizzo):
        raise ErroreVoce(_("The voice address is not one of the allowed ones"))
    from .versione import VERSIONE

    r = build_opener(_SoloAmmessi()).open(Request(indirizzo, headers={"User-Agent": f"Grillo/{VERSIONE}"}), timeout=30)
    if not _ammesso(r.geturl()):
        r.close()
        raise ErroreVoce(_("The voice address is not one of the allowed ones"))
    return r


def scarica(voce: dict, dove: Path | None = None, avanzamento: Callable[[float], None] | None = None,
            fermo: Callable[[], bool] | None = None, apri=_apri) -> None:
    """Scarica i file della voce in dove, controllati. Un file a metà o sbagliato non resta; il .json, che
    fa comparire la voce negli elenchi, si mette per ultimo. avanzamento: da 0 a 1. fermo: True per
    smettere (ErroreVoce). Se la voce c'è già non fa niente."""
    dove = cartella() if dove is None else dove
    if presente(voce, dove):
        return
    dove.mkdir(parents=True, exist_ok=True)
    totale = sum(voce["dimensione"].values())
    fatto = 0
    pronti: list[tuple[Path, Path]] = []
    try:
        for chiave, ext in _ESTENSIONI:
            finale = dove / (voce["nome"] + ext)
            parte = dove / (voce["nome"] + ext + ".parte")
            pronti.append((parte, finale))
            atteso = voce["dimensione"][chiave]
            h, n = hashlib.sha256(), 0
            try:
                with apri(url(voce, chiave)) as r, open(parte, "wb") as f:
                    while blocco := r.read(1 << 16):
                        if fermo and fermo():
                            raise ErroreVoce(_("Download of {voice} stopped").format(voice=voce["etichetta"]))
                        n += len(blocco)
                        if n > atteso:
                            break
                        h.update(blocco)
                        f.write(blocco)
                        if avanzamento:
                            avanzamento((fatto + n) / totale)
            except OSError as e:
                raise ErroreVoce(_("Cannot download the voice {voice}: check the connection and try again.")
                                 .format(voice=voce["etichetta"])) from e
            if n != atteso or h.hexdigest() != voce["sha256"][chiave]:
                log.warning("Voice %s%s: %d bytes of %d, SHA-256 %s", voce["nome"], ext, n, atteso, h.hexdigest())
                raise ErroreVoce(_("The downloaded voice {voice} fails the check: discarding it.")
                                 .format(voice=voce["etichetta"]))
            fatto += n
        for parte, finale in pronti:  # prima l'.onnx, poi il .json
            os.replace(parte, finale)
        log.info("Voice %s downloaded and checked", voce["nome"])
    finally:
        for parte, __ in pronti:
            parte.unlink(missing_ok=True)


def scarica_tutte(voci: list[dict], dove: Path | None = None, avanzamento: Callable[[float], None] | None = None,
                  fermo: Callable[[], bool] | None = None, apri=_apri) -> list[dict]:
    """Le voci una dopo l'altra. Restituisce quelle scaricate; alla prima che non riesce, ErroreVoce."""
    totale = sum(sum(v["dimensione"].values()) for v in voci) or 1
    fatto, ok = 0, []
    for v in voci:
        peso = sum(v["dimensione"].values())
        scarica(v, dove, (lambda x, f=fatto, p=peso: avanzamento((f + x * p) / totale)) if avanzamento else None,
                fermo, apri)
        fatto += peso
        ok.append(v)
    return ok
