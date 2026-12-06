# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Aggiornamenti dalle release di GitHub: solo il codice (la cartella grillo\), firmato.

Il progetto è in docs/aggiornamenti.md. In breve:
- controlla(): una richiesta anonima alle release; il manifesto di quella nuova si legge solo se la
  firma Ed25519 è di una delle CHIAVI scritte qui sotto;
- scarica(), prepara(): lo zip si controlla (firma, SHA-256, dimensione, voci) prima di toccare
  qualsiasi file fuori da aggiornamenti\;
- applica(), all_avvio(), segna_riuscito(): lo scambio delle cartelle si fa con Grillo fermo (lo
  chiama avvio.py, che sta fuori da grillo\ e quindi non viene mai sostituito); se la versione nuova
  non parte, torna quella vecchia.

Questo file deve poter essere caricato da solo (avvio.py lo legge dal percorso): per applica(),
all_avvio() e segna_riuscito() usa solo la libreria standard. PyNaCl serve soltanto a controllare le
firme. Gli indirizzi e le chiavi sono fissi: nessuna variabile d'ambiente li cambia. Chi fa un fork li
cambia qui. I testi delle eccezioni sono già adatti a essere detti all'utente.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .i18n import _
else:
    # Loaded by path from avvio.py, before the grillo package is in place: nothing of the package may
    # be imported (it would stay in memory across the folder swap). The catalog is read directly, in
    # the language of GRILLO_LANGUAGE or of Windows. It is read now, while this file is loaded: a rollback
    # swaps grillo\ with an older version that may have no locale\ at all (0.1.19 and before), and the
    # texts said after the swap must still be in the user's language.
    def _carica_catalogo():
        import gettext

        lingua = os.environ.get("GRILLO_LANGUAGE", "").strip().lower()
        if lingua not in ("en", "it"):
            try:
                import ctypes

                lingua = "it" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10 else "en"
            except Exception:
                lingua = "en"
        try:
            if lingua == "en":
                raise OSError
            # GNUTranslations reads the whole .mo into memory: nothing stays open in the folder.
            return gettext.translation("grillo", str(Path(__file__).resolve().parent / "locale"), languages=[lingua])
        except OSError:
            return gettext.NullTranslations()
        except Exception as e:  # a damaged .mo (struct.error...): untranslated texts, but this file still loads
            logging.getLogger("grillo.aggiorna").warning("Update texts not translated: %s: %s", type(e).__name__, e)
            return gettext.NullTranslations()

    _catalogo = _carica_catalogo()

    def _(text: str) -> str:
        return _catalogo.gettext(text)

log = logging.getLogger("grillo.aggiorna")

# Le chiavi pubbliche (Ed25519, in esadecimale): quella in uso e quella di riserva. Una release vale se il
# manifesto è firmato da una qualsiasi delle due.
CHIAVI: tuple[str, ...] = (
    "89a8a76ffd3c5c50a112c6d158ece4117778c20ee51967931c390adb0ef17831",  # in uso
    "8a6281c7e26fc1a5c101be5fcb2df4e27d46ce374d9f86dbb0320dc724e95f9e",  # di riserva
)
MAX_ZIP = 50 << 20            # un aggiornamento del solo codice è di pochi MB
MAX_DECOMPRESSO = 200 << 20
VIETATE = {".exe", ".dll", ".pyd", ".bat", ".cmd", ".lnk", ".msi", ".scr", ".ps1", ".vbs", ".com"}
PROVE_AVVIO = 2               # avvii senza successo dopo un aggiornamento prima di tornare indietro
RIPROVE = 5                   # tentativi di rinominare le cartelle (un antivirus può tenerle un attimo)
CARTELLA = "aggiornamenti"
RISERVATI = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
ultimo_esito = ""             # dell'ultimo controllo(): «ok» (c'è una versione nuova), «aggiornato» o «errore»


class ErroreAggiornamento(Exception):
    pass


@dataclass(frozen=True)
class Fonte:
    api: str
    ammessi: tuple[str, ...]  # host ammessi; «.x.com» ammette anche i sottodomini
    https: bool = True


FONTE = Fonte("https://api.github.com/repos/digitARTI/Grillo/releases/latest",
              ("api.github.com", "github.com", ".githubusercontent.com"))


@dataclass(frozen=True)
class Disponibile:
    versione: str
    note: str
    base: int
    minimi: dict
    url_zip: str
    sha256: str
    dimensione: int


# --- versioni e firme -----------------------------------------------------------------------------------

def numeri(v: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(v).strip().lstrip("v")):
        raise ErroreAggiornamento(_('The version number "{version}" is not valid').format(version=v))
    return tuple(int(p) for p in str(v).strip().lstrip("v").split("."))


def verifica_manifesto(dati: bytes, firma: bytes, public_keys: tuple[str, ...]) -> dict:
    """Il manifesto come dizionario, se la firma è di una delle chiavi. Altrimenti ErroreAggiornamento."""
    try:
        from nacl.exceptions import BadSignatureError
        from nacl.signing import VerifyKey
    except ImportError:
        raise ErroreAggiornamento(_("The library that checks updates is missing")) from None
    for public_key in public_keys:
        try:
            VerifyKey(bytes.fromhex(public_key)).verify(dati, firma)
            return json.loads(dati)
        except (BadSignatureError, ValueError):
            continue
    raise ErroreAggiornamento(_("The update signature is not valid"))


def pacchetti_ok(minimi: dict) -> bool:
    """Le librerie che il codice nuovo richiede ci sono, almeno alla versione indicata?"""
    for nome, minima in minimi.items():
        try:
            if numeri(metadata.version(nome)) < numeri(minima):
                return False
        except (metadata.PackageNotFoundError, ErroreAggiornamento):
            return False
    return True


# --- rete -----------------------------------------------------------------------------------------------

def _ammesso(url: str, fonte: Fonte) -> bool:
    u = urlparse(url)
    if u.scheme != ("https" if fonte.https else u.scheme) or u.scheme not in ("https", "http"):
        return False
    host = (u.hostname or "").lower()
    return any(host == a or (a.startswith(".") and host.endswith(a)) for a in fonte.ammessi)


def _versione_attuale() -> tuple[str, int]:
    from . import versione

    return versione.VERSIONE, versione.BASE


class _SoloAmmessi(HTTPRedirectHandler):
    """Anche i reindirizzamenti devono restare tra gli host ammessi, a ogni passo."""

    def __init__(self, fonte: Fonte):
        self.fonte = fonte

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _ammesso(newurl, self.fonte):
            raise ErroreAggiornamento(_("The update address is not allowed"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _richiesta(url: str, fonte: Fonte):
    if not _ammesso(url, fonte):
        raise ErroreAggiornamento(_("The update address is not allowed"))
    r = build_opener(_SoloAmmessi(fonte)).open(
        Request(url, headers={"User-Agent": f"Grillo/{_versione_attuale()[0]}"}), timeout=20)
    if not _ammesso(r.geturl(), fonte):  # anche dopo i reindirizzamenti
        r.close()
        raise ErroreAggiornamento(_("The update address is not allowed"))
    return r


def _prendi(url: str, fonte: Fonte, massimo: int) -> bytes:
    with _richiesta(url, fonte) as r:
        dati = r.read(massimo + 1)
    if len(dati) > massimo:
        raise ErroreAggiornamento(_("The answer is bigger than expected"))
    return dati


def controlla(fonte: Fonte = FONTE, public_keys: tuple[str, ...] | None = None, ora_base: int | None = None,
              ora_versione: str | None = None) -> "Disponibile | str | None":
    """Una versione nuova: Disponibile; un testo da dire se serve il pacchetto completo; None se non c'è
    niente (o se non si riesce a controllare: gli errori di rete vanno solo nel diario)."""
    global ultimo_esito
    public_keys = CHIAVI if public_keys is None else public_keys
    if ora_versione is None or ora_base is None:
        ora_versione, ora_base = _versione_attuale()
    ultimo_esito = "aggiornato"
    try:
        rel = json.loads(_prendi(fonte.api, fonte, 1 << 20))
        v = str(rel["tag_name"]).lstrip("v")
        url = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        nome = f"grillo-{v}"
        man = verifica_manifesto(_prendi(url[f"{nome}.json"], fonte, 1 << 16),
                                 _prendi(url[f"{nome}.json.sig"], fonte, 1 << 10), public_keys)
        # Si da' retta solo al manifesto firmato, non al resto di quello che dice l'API.
        if str(man["versione"]) != v:
            raise ErroreAggiornamento(_("The manifest does not match the release"))
        if numeri(v) <= numeri(ora_versione) or v in scartate_fisse():
            return None
        base = int(man["base"])
        if base < ora_base:
            return None
        ultimo_esito = "ok"
        if base > ora_base or not pacchetti_ok(man.get("pacchetti_minimi", {})):
            return _("Grillo {version} is available, but it needs the full package: download it from the releases page.").format(version=v)
        return Disponibile(v, str(man.get("note", "")), base, man.get("pacchetti_minimi", {}), url[f"{nome}.zip"],
                           str(man["sha256"]), int(man["dimensione"]))
    except ErroreAggiornamento as e:
        ultimo_esito = "errore"
        log.warning("Controllo degli aggiornamenti: %s", e)
    except Exception as e:  # rete assente, proxy, risposta strana: non è un problema dell'utente
        ultimo_esito = "errore"
        log.info("Controllo degli aggiornamenti non riuscito: %s", e)
    return None


def scartate_fisse() -> set[str]:
    """Versioni da non riproporre (le scrive all_avvio): ognuno le ha nella sua installazione."""
    try:
        return set(scartate(_radice()))
    except Exception:
        return set()


def _radice() -> Path:
    return Path(__file__).resolve().parent.parent


def scarica(d: Disponibile, cartella: Path, fonte: Fonte = FONTE, avanzamento=None) -> Path:
    """Lo zip in cartella, controllato (dimensione e SHA-256). Un file a metà non resta."""
    if d.dimensione > MAX_ZIP:
        raise ErroreAggiornamento(_("The update is bigger than expected: I am not downloading it"))
    cartella.mkdir(parents=True, exist_ok=True)
    parte = cartella / f"grillo-{d.versione}.zip.parte"
    h, tot = hashlib.sha256(), 0
    try:
        with _richiesta(d.url_zip, fonte) as r, open(parte, "wb") as f:
            while blocco := r.read(1 << 16):
                tot += len(blocco)
                if tot > d.dimensione:
                    raise ErroreAggiornamento(_("The downloaded update does not match: I am discarding it"))
                h.update(blocco)
                f.write(blocco)
                if avanzamento:
                    avanzamento(tot / max(1, d.dimensione))
        if tot != d.dimensione or h.hexdigest() != d.sha256:
            raise ErroreAggiornamento(_("The downloaded update fails the check: I am discarding it"))
        finale = cartella / f"grillo-{d.versione}.zip"
        os.replace(parte, finale)
        return finale
    finally:
        parte.unlink(missing_ok=True)


def controlla_zip(percorso: Path) -> None:
    """Solo voci sotto grillo/, senza .., senza percorsi assoluti né collegamenti, senza eseguibili."""
    try:
        with zipfile.ZipFile(percorso) as z:
            nomi, totale = [], 0
            for i in z.infolist():
                p = PurePosixPath(i.filename.replace("\\", "/"))
                if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != "grillo" or ":" in i.filename:
                    raise ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it"))
                # Windows toglie punti e spazi finali dai nomi, e certi nomi sono dispositivi.
                if any(s != s.rstrip(". ") or s.split(".")[0].upper() in RISERVATI for s in p.parts):
                    raise ErroreAggiornamento(_("The update has a name that is not allowed: I am discarding it"))
                if (i.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ErroreAggiornamento(_("The update has a link: I am discarding it"))
                if PurePosixPath(p.name.rstrip(". ")).suffix.lower() in VIETATE:
                    raise ErroreAggiornamento(_("The update has a program in it: I am discarding it"))
                totale += i.file_size
                nomi.append(i.filename)
            if totale > MAX_DECOMPRESSO:
                raise ErroreAggiornamento(_("The update is bigger than expected: I am discarding it"))
            if "grillo/__init__.py" not in nomi:
                raise ErroreAggiornamento(_("The update is not a version of Grillo: I am discarding it"))
    except zipfile.BadZipFile:
        raise ErroreAggiornamento(_("The update file is damaged: I am discarding it")) from None


# --- stato sul disco --------------------------------------------------------------------------------------

def _cart(radice: Path) -> Path:
    return radice / CARTELLA


def _leggi(percorso: Path, predefinito):
    try:
        return json.loads(percorso.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return predefinito


def _scrivi(percorso: Path, dati) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    tmp = percorso.with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, percorso)


def scartate(radice: Path) -> list[str]:
    return list(_leggi(_cart(radice) / "stato.json", {}).get("scartate", []))


def _scarta(radice: Path, versione: str) -> None:
    stato = _leggi(_cart(radice) / "stato.json", {})
    stato["scartate"] = sorted(set(stato.get("scartate", [])) | {versione})
    _scrivi(_cart(radice) / "stato.json", stato)


def prepara(percorso: Path, d: Disponibile, radice: Path) -> None:
    """Estrae lo zip (già scaricato e controllato) in aggiornamenti\\nuova e lo segna pronto."""
    controlla_zip(percorso)
    nuova = _cart(radice) / "nuova"
    shutil.rmtree(nuova, ignore_errors=True)
    with zipfile.ZipFile(percorso) as z:
        z.extractall(nuova)
    _scrivi(_cart(radice) / "pronto.json", {"versione": d.versione, "base": d.base, "note": d.note})


def _rinomina(da: Path, a: Path) -> None:
    for tentativo in range(RIPROVE):
        try:
            os.replace(da, a)
            return
        except PermissionError:
            if tentativo == RIPROVE - 1:
                raise
            time.sleep(1)


def applica(radice: Path) -> str | None:
    """Scambia grillo\\ con la versione pronta (Grillo deve essere fermo). La versione applicata, o None."""
    pronto = _cart(radice) / "pronto.json"
    nuova = _cart(radice) / "nuova" / "grillo"
    grillo, vecchia = radice / "grillo", radice / "grillo.vecchia"
    if not pronto.exists() or not grillo.is_dir():  # senza grillo\\ non si tocca niente: la vecchia è l'unica copia
        return None
    info = _leggi(pronto, {})
    if not nuova.is_dir() or not info.get("versione"):
        pronto.unlink(missing_ok=True)
        return None
    prova = _cart(radice) / "in_prova.json"
    try:
        _scrivi(prova, {"versione": info["versione"], "avvii": 0})  # prima dello scambio: la rete di sicurezza c'è già
        shutil.rmtree(vecchia, ignore_errors=True)
        _rinomina(grillo, vecchia)
        try:
            _rinomina(nuova, grillo)
        except OSError:  # non è entrata: la vecchia torna al suo posto subito
            _rinomina(vecchia, grillo)
            raise
    except OSError as e:
        log.exception("Aggiornamento non applicato")
        prova.unlink(missing_ok=True)
        raise ErroreAggiornamento(_("I could not apply the update: a Grillo folder was locked. I will try again at the next start.")) from e
    try:
        _scrivi(_cart(radice) / "stato.json", {**_leggi(_cart(radice) / "stato.json", {}), "ultima": info["versione"]})
        pronto.unlink(missing_ok=True)
        shutil.rmtree(_cart(radice) / "nuova", ignore_errors=True)
    except OSError:
        log.exception("Aggiornamento applicato, ma lo stato non si scrive")
    return info["versione"]


def _scambia_con_vecchia(radice: Path) -> None:
    grillo, vecchia, guasta = radice / "grillo", radice / "grillo.vecchia", radice / "grillo.guasta"
    shutil.rmtree(guasta, ignore_errors=True)
    if grillo.exists():
        _rinomina(grillo, guasta)
    _rinomina(vecchia, grillo)
    shutil.rmtree(guasta, ignore_errors=True)


def all_avvio(radice: Path) -> str | None:
    """Da chiamare a ogni avvio, prima di tutto. Il testo da dire all'utente, o None."""
    grillo, vecchia = radice / "grillo", radice / "grillo.vecchia"
    if not grillo.exists() and vecchia.is_dir():  # l'applicazione si è interrotta tra le due rinomine
        _rinomina(vecchia, grillo)
        return _("The update did not finish: I put the previous version back.")
    prova = _cart(radice) / "in_prova.json"
    info = _leggi(prova, None)
    if not info:
        return None
    info["avvii"] = int(info.get("avvii", 0)) + 1
    if not vecchia.is_dir():
        prova.unlink(missing_ok=True)
        return None
    if info["avvii"] <= PROVE_AVVIO and not info.get("fallita"):
        _scrivi(prova, info)
        return None
    return _ritorna(radice, info.get("versione", ""), bool(info.get("richiesto")))


def _ritorna(radice: Path, versione: str, richiesto: bool = False) -> str:
    _scambia_con_vecchia(radice)
    if versione:
        _scarta(radice, versione)
    (_cart(radice) / "in_prova.json").unlink(missing_ok=True)
    return _("I put the previous version back.") if richiesto else _("The update did not start: I put the previous version back.")


def segna_riuscito(radice: Path) -> None:
    """La versione nuova ha girato bene: da qui non si torna più indietro da sola."""
    (_cart(radice) / "in_prova.json").unlink(missing_ok=True)


def in_prova(radice: Path) -> bool:
    return bool(_leggi(_cart(radice) / "in_prova.json", None)) and (radice / "grillo.vecchia").is_dir()


def segna_fallita(radice: Path) -> bool:
    """La versione nuova non funziona (lo dice chi la vede girare): al prossimo avvio, che avvio.py fa
    con Grillo fermo, torna la vecchia. False se non c'era niente in prova."""
    prova = _cart(radice) / "in_prova.json"
    info = _leggi(prova, None)
    if not info or not (radice / "grillo.vecchia").is_dir():
        return False
    _scrivi(prova, {**info, "fallita": True})
    return True


def fallita(radice: Path) -> str | None:
    """Come segna_fallita, ma subito (solo con Grillo fermo: lo chiama avvio.py quando la versione
    nuova non si carica). Il testo da dire, o None se non c'era niente in prova."""
    info = _leggi(_cart(radice) / "in_prova.json", None)
    if not info or not (radice / "grillo.vecchia").is_dir():
        return None
    return _ritorna(radice, info.get("versione", ""))


def chiedi_ritorno(radice: Path) -> bool:
    """L'utente vuole la versione precedente: si fa al prossimo avvio, con Grillo fermo. False se non c'è."""
    if not (radice / "grillo.vecchia").is_dir():
        return False
    versione = _leggi(_cart(radice) / "stato.json", {}).get("ultima", "")
    _scrivi(_cart(radice) / "in_prova.json", {"versione": versione, "avvii": 0, "fallita": True, "richiesto": True})
    return True


def torna_indietro(radice: Path) -> bool:
    """A richiesta dell'utente: rimette la versione precedente, se c'è. Vale dal prossimo avvio."""
    if not (radice / "grillo.vecchia").is_dir():
        return False
    versione = _leggi(_cart(radice) / "stato.json", {}).get("ultima", "")
    _scambia_con_vecchia(radice)
    if versione:
        _scarta(radice, versione)
    (_cart(radice) / "in_prova.json").unlink(missing_ok=True)
    return True
