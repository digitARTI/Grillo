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
    def _load_catalog():
        import gettext

        language = os.environ.get("GRILLO_LANGUAGE", "").strip().lower()
        if language not in ("en", "it"):
            try:
                import ctypes

                language = "it" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10 else "en"
            except Exception:
                language = "en"
        try:
            if language == "en":
                raise OSError
            # GNUTranslations reads the whole .mo into memory: nothing stays open in the folder.
            return gettext.translation("grillo", str(Path(__file__).resolve().parent / "locale"), languages=[language])
        except OSError:
            return gettext.NullTranslations()
        except Exception as e:  # a damaged .mo (struct.error...): untranslated texts, but this file still loads
            logging.getLogger("grillo.aggiorna").warning("Update texts not translated: %s: %s", type(e).__name__, e)
            return gettext.NullTranslations()

    _catalog = _load_catalog()

    def _(text: str) -> str:
        return _catalog.gettext(text)

log = logging.getLogger("grillo.aggiorna")

# Le chiavi pubbliche (Ed25519, in esadecimale): quella in uso e quella di riserva. Una release vale se il
# manifesto è firmato da una qualsiasi delle due.
KEYS: tuple[str, ...] = (
    "89a8a76ffd3c5c50a112c6d158ece4117778c20ee51967931c390adb0ef17831",  # in uso
    "8a6281c7e26fc1a5c101be5fcb2df4e27d46ce374d9f86dbb0320dc724e95f9e",  # di riserva
)
MAX_ZIP = 50 << 20            # un aggiornamento del solo codice è di pochi MB
MAX_UNPACKED = 200 << 20
FORBIDDEN = {".exe", ".dll", ".pyd", ".bat", ".cmd", ".lnk", ".msi", ".scr", ".ps1", ".vbs", ".com"}
START_TRIES = 2               # avvii senza successo dopo un aggiornamento prima di tornare indietro
RETRIES = 5                   # tentativi di rinominare le cartelle (un antivirus può tenerle un attimo)
FOLDER = "aggiornamenti"
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
last_outcome = ""             # dell'ultimo controllo(): «ok» (c'è una versione nuova), «aggiornato» o «errore»


class ErroreAggiornamento(Exception):
    pass


@dataclass(frozen=True)
class Source:
    api: str
    allowed: tuple[str, ...]  # host ammessi; «.x.com» ammette anche i sottodomini
    https: bool = True


SOURCE = Source("https://api.github.com/repos/digitARTI/Grillo/releases/latest",
              ("api.github.com", "github.com", ".githubusercontent.com"))


@dataclass(frozen=True)
class Available:
    version: str
    note: str
    base: int
    minimums: dict
    url_zip: str
    sha256: str
    size: int


# --- versioni e firme -----------------------------------------------------------------------------------

def numbers(v: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(v).strip().lstrip("v")):
        raise ErroreAggiornamento(_('The version number "{version}" is not valid').format(version=v))
    return tuple(int(p) for p in str(v).strip().lstrip("v").split("."))


def verify_manifest(data: bytes, signature: bytes, public_keys: tuple[str, ...]) -> dict:
    """Il manifesto come dizionario, se la firma è di una delle chiavi. Altrimenti ErroreAggiornamento."""
    try:
        from nacl.exceptions import BadSignatureError
        from nacl.signing import VerifyKey
    except ImportError:
        raise ErroreAggiornamento(_("The library that checks updates is missing")) from None
    for public_key in public_keys:
        try:
            VerifyKey(bytes.fromhex(public_key)).verify(data, signature)
            return json.loads(data)
        except (BadSignatureError, ValueError):
            continue
    raise ErroreAggiornamento(_("The update signature is not valid"))


def packages_ok(minimums: dict) -> bool:
    """Le librerie che il codice nuovo richiede ci sono, almeno alla versione indicata?"""
    for name, minima in minimums.items():
        try:
            if numbers(metadata.version(name)) < numbers(minima):
                return False
        except (metadata.PackageNotFoundError, ErroreAggiornamento):
            return False
    return True


# --- rete -----------------------------------------------------------------------------------------------

def _allowed(url: str, source: Source) -> bool:
    u = urlparse(url)
    if u.scheme != ("https" if source.https else u.scheme) or u.scheme not in ("https", "http"):
        return False
    host = (u.hostname or "").lower()
    return any(host == a or (a.startswith(".") and host.endswith(a)) for a in source.allowed)


def _current_version() -> tuple[str, int]:
    from . import version

    return version.VERSION, version.BASE


class _AllowedOnly(HTTPRedirectHandler):
    """Anche i reindirizzamenti devono restare tra gli host ammessi, a ogni passo."""

    def __init__(self, source: Source):
        self.source = source

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl, self.source):
            raise ErroreAggiornamento(_("The update address is not allowed"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_request(url: str, source: Source):
    if not _allowed(url, source):
        raise ErroreAggiornamento(_("The update address is not allowed"))
    r = build_opener(_AllowedOnly(source)).open(
        Request(url, headers={"User-Agent": f"Grillo/{_current_version()[0]}"}), timeout=20)
    if not _allowed(r.geturl(), source):  # anche dopo i reindirizzamenti
        r.close()
        raise ErroreAggiornamento(_("The update address is not allowed"))
    return r


def _fetch(url: str, source: Source, maximum: int) -> bytes:
    with _open_request(url, source) as r:
        data = r.read(maximum + 1)
    if len(data) > maximum:
        raise ErroreAggiornamento(_("The answer is bigger than expected"))
    return data


def check(source: Source = SOURCE, public_keys: tuple[str, ...] | None = None, now_base: int | None = None,
              now_version: str | None = None) -> "Available | str | None":
    """Una versione nuova: Disponibile; un testo da dire se serve il pacchetto completo; None se non c'è
    niente (o se non si riesce a controllare: gli errori di rete vanno solo nel diario)."""
    global last_outcome
    public_keys = KEYS if public_keys is None else public_keys
    if now_version is None or now_base is None:
        now_version, now_base = _current_version()
    last_outcome = "aggiornato"
    try:
        rel = json.loads(_fetch(source.api, source, 1 << 20))
        v = str(rel["tag_name"]).lstrip("v")
        url = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        name = f"grillo-{v}"
        man = verify_manifest(_fetch(url[f"{name}.json"], source, 1 << 16),
                                 _fetch(url[f"{name}.json.sig"], source, 1 << 10), public_keys)
        # Si da' retta solo al manifesto firmato, non al resto di quello che dice l'API.
        if str(man["versione"]) != v:
            raise ErroreAggiornamento(_("The manifest does not match the release"))
        if numbers(v) <= numbers(now_version) or v in fixed_discarded():
            return None
        base = int(man["base"])
        if base < now_base:
            return None
        last_outcome = "ok"
        if base > now_base or not packages_ok(man.get("pacchetti_minimi", {})):
            return _("Grillo {version} is available, but it needs the full package: download it from the releases page.").format(version=v)
        return Available(v, str(man.get("note", "")), base, man.get("pacchetti_minimi", {}), url[f"{name}.zip"],
                           str(man["sha256"]), int(man["dimensione"]))
    except ErroreAggiornamento as e:
        last_outcome = "errore"
        log.warning("Controllo degli aggiornamenti: %s", e)
    except Exception as e:  # rete assente, proxy, risposta strana: non è un problema dell'utente
        last_outcome = "errore"
        log.info("Controllo degli aggiornamenti non riuscito: %s", e)
    return None


def fixed_discarded() -> set[str]:
    """Versioni da non riproporre (le scrive all_avvio): ognuno le ha nella sua installazione."""
    try:
        return set(discarded(_root()))
    except Exception:
        return set()


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def download(d: Available, folder: Path, source: Source = SOURCE, progress=None) -> Path:
    """Lo zip in cartella, controllato (dimensione e SHA-256). Un file a metà non resta."""
    if d.size > MAX_ZIP:
        raise ErroreAggiornamento(_("The update is bigger than expected: I am not downloading it"))
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"grillo-{d.version}.zip.parte"
    h, tot = hashlib.sha256(), 0
    try:
        with _open_request(d.url_zip, source) as r, open(part, "wb") as f:
            while lock := r.read(1 << 16):
                tot += len(lock)
                if tot > d.size:
                    raise ErroreAggiornamento(_("The downloaded update does not match: I am discarding it"))
                h.update(lock)
                f.write(lock)
                if progress:
                    progress(tot / max(1, d.size))
        if tot != d.size or h.hexdigest() != d.sha256:
            raise ErroreAggiornamento(_("The downloaded update fails the check: I am discarding it"))
        final = folder / f"grillo-{d.version}.zip"
        os.replace(part, final)
        return final
    finally:
        part.unlink(missing_ok=True)


def check_zip(path: Path) -> None:
    """Solo voci sotto grillo/, senza .., senza percorsi assoluti né collegamenti, senza eseguibili."""
    try:
        with zipfile.ZipFile(path) as z:
            names, total = [], 0
            for i in z.infolist():
                p = PurePosixPath(i.filename.replace("\\", "/"))
                if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != "grillo" or ":" in i.filename:
                    raise ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it"))
                # Windows toglie punti e spazi finali dai nomi, e certi nomi sono dispositivi.
                if any(s != s.rstrip(". ") or s.split(".")[0].upper() in RESERVED for s in p.parts):
                    raise ErroreAggiornamento(_("The update has a name that is not allowed: I am discarding it"))
                if (i.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ErroreAggiornamento(_("The update has a link: I am discarding it"))
                if PurePosixPath(p.name.rstrip(". ")).suffix.lower() in FORBIDDEN:
                    raise ErroreAggiornamento(_("The update has a program in it: I am discarding it"))
                total += i.file_size
                names.append(i.filename)
            if total > MAX_UNPACKED:
                raise ErroreAggiornamento(_("The update is bigger than expected: I am discarding it"))
            if "grillo/__init__.py" not in names:
                raise ErroreAggiornamento(_("The update is not a version of Grillo: I am discarding it"))
    except zipfile.BadZipFile:
        raise ErroreAggiornamento(_("The update file is damaged: I am discarding it")) from None


# --- stato sul disco --------------------------------------------------------------------------------------

def _cart(root: Path) -> Path:
    return root / FOLDER


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def discarded(root: Path) -> list[str]:
    return list(_read(_cart(root) / "stato.json", {}).get("scartate", []))


def _discard(root: Path, version: str) -> None:
    state = _read(_cart(root) / "stato.json", {})
    state["scartate"] = sorted(set(state.get("scartate", [])) | {version})
    _write(_cart(root) / "stato.json", state)


def prepare(path: Path, d: Available, root: Path) -> None:
    """Estrae lo zip (già scaricato e controllato) in aggiornamenti\\nuova e lo segna pronto."""
    check_zip(path)
    new_one = _cart(root) / "nuova"
    shutil.rmtree(new_one, ignore_errors=True)
    with zipfile.ZipFile(path) as z:
        z.extractall(new_one)
    _write(_cart(root) / "pronto.json", {"versione": d.version, "base": d.base, "note": d.note})


def _rename(since: Path, a: Path) -> None:
    for attempt in range(RETRIES):
        try:
            os.replace(since, a)
            return
        except PermissionError:
            if attempt == RETRIES - 1:
                raise
            time.sleep(1)


def applica(root: Path) -> str | None:
    """Scambia grillo\\ con la versione pronta (Grillo deve essere fermo). La versione applicata, o None."""
    ready_flag = _cart(root) / "pronto.json"
    new_one = _cart(root) / "nuova" / "grillo"
    grillo, old = root / "grillo", root / "grillo.vecchia"
    if not ready_flag.exists() or not grillo.is_dir():  # senza grillo\\ non si tocca niente: la vecchia è l'unica copia
        return None
    info = _read(ready_flag, {})
    if not new_one.is_dir() or not info.get("versione"):
        ready_flag.unlink(missing_ok=True)
        return None
    trial = _cart(root) / "in_prova.json"
    try:
        _write(trial, {"versione": info["versione"], "avvii": 0})  # prima dello scambio: la rete di sicurezza c'è già
        shutil.rmtree(old, ignore_errors=True)
        _rename(grillo, old)
        try:
            _rename(new_one, grillo)
        except OSError:  # non è entrata: la vecchia torna al suo posto subito
            _rename(old, grillo)
            raise
    except OSError as e:
        log.exception("Aggiornamento non applicato")
        trial.unlink(missing_ok=True)
        raise ErroreAggiornamento(_("I could not apply the update: a Grillo folder was locked. I will try again at the next start.")) from e
    try:
        _write(_cart(root) / "stato.json", {**_read(_cart(root) / "stato.json", {}), "ultima": info["versione"]})
        ready_flag.unlink(missing_ok=True)
        shutil.rmtree(_cart(root) / "nuova", ignore_errors=True)
    except OSError:
        log.exception("Aggiornamento applicato, ma lo stato non si scrive")
    return info["versione"]


def _swap_with_old(root: Path) -> None:
    grillo, old, faulty = root / "grillo", root / "grillo.vecchia", root / "grillo.guasta"
    shutil.rmtree(faulty, ignore_errors=True)
    if grillo.exists():
        _rename(grillo, faulty)
    _rename(old, grillo)
    shutil.rmtree(faulty, ignore_errors=True)


def all_avvio(root: Path) -> str | None:
    """Da chiamare a ogni avvio, prima di tutto. Il testo da dire all'utente, o None."""
    grillo, old = root / "grillo", root / "grillo.vecchia"
    if not grillo.exists() and old.is_dir():  # l'applicazione si è interrotta tra le due rinomine
        _rename(old, grillo)
        return _("The update did not finish: I put the previous version back.")
    trial = _cart(root) / "in_prova.json"
    info = _read(trial, None)
    if not info:
        return None
    info["avvii"] = int(info.get("avvii", 0)) + 1
    if not old.is_dir():
        trial.unlink(missing_ok=True)
        return None
    if info["avvii"] <= START_TRIES and not info.get("fallita"):
        _write(trial, info)
        return None
    return _go_back(root, info.get("versione", ""), bool(info.get("richiesto")))


def _go_back(root: Path, version: str, requested: bool = False) -> str:
    _swap_with_old(root)
    if version:
        _discard(root, version)
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)
    return _("I put the previous version back.") if requested else _("The update did not start: I put the previous version back.")


def mark_succeeded(root: Path) -> None:
    """La versione nuova ha girato bene: da qui non si torna più indietro da sola."""
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)


def on_trial(root: Path) -> bool:
    return bool(_read(_cart(root) / "in_prova.json", None)) and (root / "grillo.vecchia").is_dir()


def mark_failed(root: Path) -> bool:
    """La versione nuova non funziona (lo dice chi la vede girare): al prossimo avvio, che avvio.py fa
    con Grillo fermo, torna la vecchia. False se non c'era niente in prova."""
    trial = _cart(root) / "in_prova.json"
    info = _read(trial, None)
    if not info or not (root / "grillo.vecchia").is_dir():
        return False
    _write(trial, {**info, "fallita": True})
    return True


def fallita(root: Path) -> str | None:
    """Come segna_fallita, ma subito (solo con Grillo fermo: lo chiama avvio.py quando la versione
    nuova non si carica). Il testo da dire, o None se non c'era niente in prova."""
    info = _read(_cart(root) / "in_prova.json", None)
    if not info or not (root / "grillo.vecchia").is_dir():
        return None
    return _go_back(root, info.get("versione", ""))


def ask_rollback(root: Path) -> bool:
    """L'utente vuole la versione precedente: si fa al prossimo avvio, con Grillo fermo. False se non c'è."""
    if not (root / "grillo.vecchia").is_dir():
        return False
    version = _read(_cart(root) / "stato.json", {}).get("ultima", "")
    _write(_cart(root) / "in_prova.json", {"versione": version, "avvii": 0, "fallita": True, "richiesto": True})
    return True


def go_back(root: Path) -> bool:
    """A richiesta dell'utente: rimette la versione precedente, se c'è. Vale dal prossimo avvio."""
    if not (root / "grillo.vecchia").is_dir():
        return False
    version = _read(_cart(root) / "stato.json", {}).get("ultima", "")
    _swap_with_old(root)
    if version:
        _discard(root, version)
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)
    return True
