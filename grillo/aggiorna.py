# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Updates from the GitHub releases: the code only (the grillo\ folder), signed.

The design is in docs/updates.md. In short:
- check(): an anonymous request to the releases; the manifest of the new one is read only if the
  Ed25519 signature is from one of the KEYS written below;
- download(), prepare(): the zip is checked (signature, SHA-256, size, entries) before touching
  any file outside aggiornamenti\;
- applica(), all_avvio(), mark_succeeded(): the folders are swapped with Grillo stopped (avvio.py
  calls them; it lives outside grillo\ and so is never replaced); if the new version does not
  start, the old one comes back.

This file must be loadable on its own (avvio.py reads it by path): applica(), all_avvio() and
mark_succeeded() use only the standard library. PyNaCl is needed only to check signatures. The
addresses and the keys are fixed: no environment variable changes them. Whoever makes a fork
changes them here. The exception texts are already fit to be said to the user.
"""

import contextlib
import errno
import hashlib
import json
import logging
import os
import posixpath
import re
import shutil
import tarfile
import time
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from importlib import metadata
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .i18n import _
    from .install_mode import state_dir as _state_dir
    from .mac import app_install as _app_install   # standard library only, on every system
else:
    _app_install = None   # check() is never called from here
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

    def _state_dir(root: Path) -> Path:
        """install_mode.state_dir, which cannot be imported from here."""
        if not (root / "all-users.json").exists():
            return root / FOLDER
        return Path(os.environ["PROGRAMDATA"]) / "Grillo" / "stato"

log = logging.getLogger("grillo.aggiorna")

# The public keys (Ed25519, in hexadecimal): the one in use and the spare one. A release is valid if the
# manifest is signed by either of them.
KEYS: tuple[str, ...] = (
    "89a8a76ffd3c5c50a112c6d158ece4117778c20ee51967931c390adb0ef17831",  # in use
    "8a6281c7e26fc1a5c101be5fcb2df4e27d46ce374d9f86dbb0320dc724e95f9e",  # spare
)
MAX_ZIP = 50 << 20            # a code-only update is a few MB
MAX_UNPACKED = 200 << 20
MAX_INSTALLER = 4 << 30       # the full installer is about 1.7 GB
INSTALLER_TRIES = 5           # network errors in a row, without a byte in between, before giving up
MAC_ARCHITECTURES = ("arm64", "x86_64")
FORBIDDEN = {".exe", ".dll", ".pyd", ".bat", ".cmd", ".lnk", ".msi", ".scr", ".ps1", ".vbs", ".com"}
START_TRIES = 2               # unsuccessful starts after an update before going back
RETRIES = 5                   # attempts to rename the folders (an antivirus may hold them for a moment)
FOLDER = "aggiornamenti"
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", *(f"COM{i}" for i in (*range(1, 10), "¹", "²", "³")),
            *(f"LPT{i}" for i in (*range(1, 10), "¹", "²", "³"))}
NOT_IN_NAMES = set('<>"|?*') | {chr(i) for i in range(32)}  # Windows refuses them, or reads them as something else
last_outcome = ""             # of the last check(): "ok" (there is a new version), "aggiornato" (up to date) or "errore" (error)


class ErroreAggiornamento(Exception):
    pass


@dataclass(frozen=True)
class Source:
    api: str
    allowed: tuple[str, ...]  # allowed hosts; ".x.com" also allows subdomains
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
    manifest: bytes = b""     # the signed manifest and its signature, as downloaded: the system task checks them again
    signature: bytes = b""


@dataclass(frozen=True)
class Installer:
    """The full installer of a release, from its own signed manifest (tools/sign_installer.py)."""
    version: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class MacPackage:
    """The whole package of a Mac installed as an app, from its own signed manifest (tools/sign_mac_package.py)."""
    version: str
    url: str
    sha256: str
    size: int
    arch: str


class NeedsInstaller(str):
    """The text of check() when the code alone is not enough; installer is None if Grillo cannot download it.
    mac_package is the whole package of a Mac installed as an app, None if Grillo cannot download it."""
    installer: "Installer | None" = None
    mac_package = None


# --- versions and signatures -----------------------------------------------------------------------------------

def numbers(v: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(v).strip().lstrip("v")):
        raise ErroreAggiornamento(_('The version number "{version}" is not valid').format(version=v))
    return tuple(int(p) for p in str(v).strip().lstrip("v").split("."))


def verify_manifest(data: bytes, signature: bytes, public_keys: tuple[str, ...]) -> dict:
    """The manifest as a dictionary, if the signature is from one of the keys. Otherwise ErroreAggiornamento."""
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
    """Are the libraries the new code requires present, at least at the stated version?"""
    for name, minima in minimums.items():
        try:
            if numbers(metadata.version(name)) < numbers(minima):
                return False
        except (metadata.PackageNotFoundError, ErroreAggiornamento):
            return False
    return True


# --- network -----------------------------------------------------------------------------------------------

def _allowed(url: str, source: Source) -> bool:
    u = urlparse(url)
    if u.scheme != ("https" if source.https else u.scheme) or u.scheme not in ("https", "http"):
        return False
    host = (u.hostname or "").lower()
    return any(host == a or (a.startswith(".") and host.endswith(a)) for a in source.allowed)


def _current_version() -> tuple[str, int]:
    from . import version

    return version.VERSION, version.BASE


def _mac_app() -> dict | None:
    """What mac-app.json says when this Grillo is installed as a Mac app; None everywhere else."""
    return _app_install.info(_root()) if _app_install is not None else None


def _mac_base(value) -> int:
    """base_mac of a manifest or of mac-app.json: 1 when it is missing (the releases up to 0.2.19) or not a number."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 1


class _AllowedOnly(HTTPRedirectHandler):
    """The redirects too must stay among the allowed hosts, at every step."""

    def __init__(self, source: Source):
        self.source = source

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl, self.source):
            raise ErroreAggiornamento(_("The update address is not allowed"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_request(url: str, source: Source, headers: dict | None = None):
    if not _allowed(url, source):
        raise ErroreAggiornamento(_("The update address is not allowed"))
    r = build_opener(_AllowedOnly(source)).open(
        Request(url, headers={"User-Agent": f"Grillo/{_current_version()[0]}", **(headers or {})}), timeout=20)
    if not _allowed(r.geturl(), source):  # also after the redirects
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
    """A new version: Available; a text to say if the full package is needed; None if there is
    nothing (or if the check cannot be done: network errors go only to the log).

    A Mac installed as an app (mac-app.json) does not look at `base`, which is of the Windows libraries: it compares
    the manifest's `base_mac` (1 if missing) with the one of its package, and needs the whole package only if the
    manifest's is higher."""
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
        manifest, signature = _fetch(url[f"{name}.json"], source, 1 << 16), _fetch(url[f"{name}.json.sig"], source, 1 << 10)
        man = verify_manifest(manifest, signature, public_keys)
        # Only the signed manifest is trusted, not the rest of what the API says.
        if str(man["versione"]) != v:
            raise ErroreAggiornamento(_("The manifest does not match the release"))
        if numbers(v) <= numbers(now_version) or v in fixed_discarded():
            return None
        base = int(man["base"])
        mac = _mac_app()
        if mac is not None:
            # `base` is of the Windows libraries: here only base_mac counts, against the one of the package installed
            whole = _mac_base(man.get("base_mac")) > _mac_base(mac.get("base_mac"))
        elif base < now_base:
            return None
        else:
            whole = base > now_base or not packages_ok(man.get("pacchetti_minimi", {}))
        last_outcome = "ok"
        if whole:
            text = NeedsInstaller(_("Grillo {version} is available, but it needs the full package: download it from the "
                                    "releases page.").format(version=v))
            if mac is None:
                text.installer = _installer(v, url, source, public_keys)
            else:
                text.mac_package = _mac_package(v, url, source, public_keys, mac.get("arch"),
                                                _mac_base(man.get("base_mac")))
            return text
        return Available(v, str(man.get("note", "")), base, man.get("pacchetti_minimi", {}), url[f"{name}.zip"],
                           str(man["sha256"]), int(man["dimensione"]), manifest, signature)
    except ErroreAggiornamento as e:
        last_outcome = "errore"
        log.warning("Update check: %s", e)
    except Exception as e:  # no network, proxy, odd response: not a problem for the user
        last_outcome = "errore"
        log.info("Update check failed: %s", e)
    return None


def _installer(version: str, url: dict, source: Source, public_keys: tuple[str, ...]) -> Installer | None:
    """The full installer of this version, if the release has its signed manifest (since 0.2.7). Any error: None, and
    the user is sent to the releases page, as before."""
    name = f"grillo-{version}-installer.json"
    if name not in url or name + ".sig" not in url:
        return None
    try:
        manifest, signature = _fetch(url[name], source, 1 << 16), _fetch(url[name + ".sig"], source, 1 << 10)
        man = verify_manifest(manifest, signature, public_keys)
        file, sha256, size = str(man["installatore"]), str(man["sha256"]), int(man["dimensione"])
        names = (f"Grillo-Setup-{version}.exe", f"Grillo-Setup-{version}-unsigned.exe")
        if str(man["versione"]) != version or file not in names:
            raise ErroreAggiornamento(_("The manifest does not match the release"))
        if not 0 < size <= MAX_INSTALLER:
            raise ErroreAggiornamento(_("The update is bigger than expected: I am not downloading it"))
        return Installer(version, url[file], sha256, size)
    except Exception as e:
        log.warning("The installer of %s cannot be downloaded from here: %s", version, e)
        return None


def _mac_package(version: str, url: dict, source: Source, public_keys: tuple[str, ...], arch,
                 base_mac: int) -> MacPackage | None:
    """The package of this version for this Mac's chip, if the release has it with its signed manifest. Only the exact
    release names count, a manifest signed for trials is refused, and so is a package whose libraries are older than
    the code asks for (base_mac). Any error: None, and the user is sent to the releases page."""
    if arch not in MAC_ARCHITECTURES:
        log.warning("No package to download: mac-app.json names no known chip")
        return None
    name = f"grillo-{version}-mac-{arch}.json"
    file = f"Grillo-mac-{arch}-{version}.tar.gz"
    if name not in url or name + ".sig" not in url:
        return None
    try:
        manifest, signature = _fetch(url[name], source, 1 << 16), _fetch(url[name + ".sig"], source, 1 << 10)
        man = verify_manifest(manifest, signature, public_keys)
        if "trial" in man and man["trial"] is not False:
            raise ErroreAggiornamento("A trial package is never installed")
        sha256, size = str(man["sha256"]), int(man["dimensione"])
        if (str(man["versione"]) != version or man["arch"] != arch or man["pacchetto"] != file
                or not re.fullmatch(r"[0-9a-f]{64}", sha256)):
            raise ErroreAggiornamento(_("The manifest does not match the release"))
        if not 0 < size <= MAX_INSTALLER:
            raise ErroreAggiornamento(_("The update is bigger than expected: I am not downloading it"))
        if _mac_base(man.get("base_mac")) < base_mac:
            raise ErroreAggiornamento("The package's libraries are older than the code asks for")
        return MacPackage(version, url[file], sha256, size, arch)
    except Exception as e:
        log.warning("The Mac package of %s cannot be downloaded from here: %s", version, e)
        return None


def installer_path(i: Installer, folder: Path) -> Path:
    return folder / f"Grillo-Setup-{i.version}.exe"


def _sha256(path: Path) -> "hashlib._Hash":
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h


def installer_ready(i: Installer, folder: Path) -> bool:
    """The whole installer is in the folder and is the signed one. A wrong file is deleted."""
    return _ready(installer_path(i, folder), i)


def mac_package_path(p: MacPackage, folder: Path) -> Path:
    return folder / f"Grillo-mac-{p.arch}-{p.version}.tar.gz"


def mac_package_ready(p: MacPackage, folder: Path) -> bool:
    """The whole package is in the folder and is the signed one. A wrong file is deleted."""
    return _ready(mac_package_path(p, folder), p)


def _ready(path: Path, i) -> bool:
    try:
        if path.stat().st_size == i.size and _sha256(path).hexdigest() == i.sha256:
            return True
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        log.exception("The downloaded installer cannot be read")
    return False


def download_installer(i: Installer, folder: Path, source: Source = SOURCE, progress=None,
                       stopped=lambda: False) -> Path | None:
    """The installer in the folder, checked. It goes on from where an earlier download stopped, and tries again when the
    network drops. None if Grillo is closing (the piece stays for the next time)."""
    return _download_whole(i, installer_path(i, folder), "Grillo-Setup-*", source, progress, stopped)


def download_mac_package(p: MacPackage, folder: Path, source: Source = SOURCE, progress=None,
                         stopped=lambda: False) -> Path | None:
    """As download_installer, for the package of a Mac."""
    return _download_whole(p, mac_package_path(p, folder), "Grillo-mac-*", source, progress, stopped)


def _download_whole(i, final: Path, others: str, source: Source, progress, stopped) -> Path | None:
    """A big file (i: url, sha256, size) as `final`, going on from final.parte; `others` are the files of other
    versions, removed first."""
    folder = final.parent
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{final.name}.parte"
    for old in folder.glob(others):  # the ones of other versions: hundreds of MB or more each
        if old not in (part, final) and old.is_file():
            old.unlink(missing_ok=True)
    done = part.stat().st_size if part.exists() else 0
    if done > i.size:
        part.unlink()
        done = 0
    if shutil.disk_usage(folder).free < i.size - done + (200 << 20):
        raise ErroreAggiornamento(_("There is not enough room on the disk to download the installer."))
    h = _sha256(part) if done else hashlib.sha256()
    failures = 0
    while done < i.size:
        before = done
        try:
            with _open_request(i.url, source, {"Range": f"bytes={done}-"} if done else None) as r:
                if done and r.status != 206:  # this server starts again from the beginning
                    h, done = hashlib.sha256(), 0
                with open(part, "ab" if done else "wb") as f:
                    while block := r.read(1 << 18):
                        if done + len(block) > i.size:
                            done = i.size + 1
                            break
                        f.write(block)
                        h.update(block)
                        done += len(block)
                        if progress:
                            progress(done / i.size)
                        if stopped():
                            return None
        except ErroreAggiornamento:
            raise
        except (OSError, HTTPException) as e:
            if isinstance(e, PermissionError) or getattr(e, "errno", None) == 28:  # the disk, not the network
                raise
            log.info("Installer download interrupted at %d bytes: %s", done, e)
        failures = 0 if done > before else failures + 1
        if failures >= INSTALLER_TRIES:
            raise ErroreAggiornamento(_("The download of the installer stopped. Press Grillo plus U to go on from "
                                        "where it was."))
        if done < i.size:
            time.sleep(min(2 * failures, 10))
    if done != i.size or h.hexdigest() != i.sha256:
        part.unlink(missing_ok=True)
        raise ErroreAggiornamento(_("The downloaded update fails the check: I am discarding it"))
    os.replace(part, final)
    return final


def extract_mac_package(p: MacPackage, folder: Path) -> Path:
    """The package, checked again (size and SHA-256), extracted into folder/extracted, which only this user can enter.
    Nothing may lead out of it: absolute paths, "..", links to the outside and device files refuse the whole package,
    which is then deleted."""
    if not mac_package_ready(p, folder):
        raise ErroreAggiornamento(_("The downloaded update fails the check: I am discarding it"))
    archive, out = mac_package_path(p, folder), folder / "extracted"
    shutil.rmtree(out, ignore_errors=True)
    try:
        with tarfile.open(archive, "r:gz") as t:
            members = t.getmembers()
            for m in members:
                _check_member(m)
            if not any(m.name == "install-grillo.sh" and m.isfile() for m in members):
                raise ErroreAggiornamento(_("The update is not a version of Grillo: I am discarding it"))
            # Twice the package: here, and the copy the install script makes before it swaps the folders
            if shutil.disk_usage(folder).free < 2 * sum(m.size for m in members) + (200 << 20):
                raise _NoRoom(_("There is not enough room on the disk to install Grillo."))
            os.chmod(folder, 0o700)
            out.mkdir(mode=0o700)
            t.extractall(out, members, filter="data")
        inside = out.resolve()
        # Once more on what is really on the disk: a link through another link reads inside and leads outside
        if any(q.is_symlink() and not q.resolve().is_relative_to(inside) for q in out.rglob("*")):
            raise ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it"))
        return out
    except _NoRoom:
        raise  # the file is good: it stays
    except (ErroreAggiornamento, tarfile.TarError, EOFError) as e:
        shutil.rmtree(out, ignore_errors=True)
        archive.unlink(missing_ok=True)
        if isinstance(e, tarfile.FilterError):
            raise ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it")) from e
        if isinstance(e, ErroreAggiornamento):
            raise
        raise ErroreAggiornamento(_("The update file is damaged: I am discarding it")) from e
    except OSError as e:  # the disk, not the package: the file stays
        shutil.rmtree(out, ignore_errors=True)
        if e.errno in (errno.ENOSPC, errno.EDQUOT):
            raise _NoRoom(_("There is not enough room on the disk to install Grillo.")) from e
        raise


class _NoRoom(ErroreAggiornamento):
    pass


def _check_member(m: tarfile.TarInfo) -> None:
    """Refuses an entry that is not a plain file, folder or link staying inside the package. The "data" filter of
    tarfile, applied while extracting, takes the leading slash off instead of refusing."""
    refused = ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it"))
    p = PurePosixPath(m.name)
    if p.is_absolute() or ".." in p.parts or not (m.isfile() or m.isdir() or m.issym() or m.islnk()):
        raise refused
    if m.issym() or m.islnk():
        link = PurePosixPath(m.linkname)
        if link.is_absolute() or (m.islnk() and ".." in link.parts):
            raise refused
        # A symbolic link is read from its own folder, a hard link from the top of the archive
        start = posixpath.dirname(m.name) if m.issym() else ""
        if posixpath.normpath(posixpath.join(start, m.linkname)).split("/")[0] == "..":
            raise refused


def fixed_discarded() -> set[str]:
    """Versions not to be proposed again (written by all_avvio): each installation has its own."""
    try:
        return set(discarded(_root()))
    except Exception:
        return set()


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def download(d: Available, folder: Path, source: Source = SOURCE, progress=None) -> Path:
    """The zip in the folder, checked (size and SHA-256). A half-downloaded file does not stay."""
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
    """Only entries under grillo/, without .., without absolute paths or links, without executables."""
    try:
        with zipfile.ZipFile(path) as z:
            names, total = [], 0
            for i in z.infolist():
                p = PurePosixPath(i.filename.replace("\\", "/"))
                if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != "grillo" or ":" in i.filename:
                    raise ErroreAggiornamento(_("The update has a path that is not allowed: I am discarding it"))
                # Windows strips trailing dots and spaces from names, and some names are devices.
                if any(s != s.rstrip(". ") or s.split(".")[0].upper() in RESERVED or NOT_IN_NAMES & set(s)
                       for s in p.parts):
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


# --- state on disk --------------------------------------------------------------------------------------

def _cart(root: Path) -> Path:
    """<root>/aggiornamenti; for all users %PROGRAMDATA%\\Grillo\\stato, written only by the system task."""
    return _state_dir(root)


def _new_dir(root: Path) -> Path:
    """Where the new version is extracted: aggiornamenti\\nuova; for all users grillo.nuova next to grillo\\ (same
    volume for the rename, and the permissions of Program Files)."""
    return root / "grillo.nuova" if (root / "all-users.json").exists() else _cart(root) / "nuova"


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


def _write_over(path: Path, data) -> None:
    """Writes data in the place of what the file holds, which takes no room on the disk. Only if it is not longer: a
    file that had to grow could be left cut in the middle. Spaces fill the rest: every version reads them."""
    new = json.dumps(data, ensure_ascii=False).encode("utf-8")
    with open(path, "r+b") as f:
        size = f.seek(0, os.SEEK_END)
        if len(new) > size:
            raise OSError(errno.ENOSPC, "It does not fit in the place of the old contents", str(path))
        f.seek(0)
        f.write(new.ljust(size))
        f.flush()
        os.fsync(f.fileno())


def _make_room(root: Path) -> None:
    """Deletes what Grillo can do without: the download already unpacked and the .pyc, which Python makes again."""
    shutil.rmtree(_cart(root) / "scarico", ignore_errors=True)
    for version in ("grillo.vecchia", "grillo"):
        for folder in list((root / version).rglob("__pycache__")):
            shutil.rmtree(folder, ignore_errors=True)


def _write_anyway(root: Path, path: Path, data, short=None) -> None:
    """_write(), for what the going back depends on: it must be written with a full disk too. First in the place of the
    old contents (short instead of data, if given: what says the same in the same room), then after making room. An
    OSError if nothing helps."""
    try:
        _write(path, data)
        return
    except OSError as e:
        log.warning("The state of the update cannot be written (%s): trying without more room on the disk", e.strerror)
        with contextlib.suppress(OSError):
            path.with_suffix(".tmp").unlink(missing_ok=True)
    try:
        _write_over(path, data if short is None else short)
        return
    except OSError as e:
        log.warning("Nor over its old contents (%s): making room", e.strerror)
    _make_room(root)
    _write(path, data)


def discarded(root: Path) -> list[str]:
    """The discarded versions. All-users install: the users cannot read stato.json (the system task's alone), they read
    the copy the administrator's rollback publishes, scartate.json."""
    state = _read(_cart(root) / "stato.json", None)
    if not isinstance(state, dict):
        found = _read(_cart(root) / "scartate.json", [])
        return [str(v) for v in found] if isinstance(found, list) else []
    return list(state.get("scartate", []))


def _discard(root: Path, version: str) -> None:
    state = _read(_cart(root) / "stato.json", {})
    state["scartate"] = sorted(set(state.get("scartate", [])) | {version})
    _write(_cart(root) / "stato.json", state)


def prepare(path: Path, d: Available, root: Path) -> None:
    """Extracts the zip (already downloaded and checked) into aggiornamenti\\nuova and marks it ready."""
    check_zip(path)
    new_one = _new_dir(root)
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
    """Swaps grillo\\ with the ready version (Grillo must be stopped). The version applied, or None."""
    ready_flag = _cart(root) / "pronto.json"
    new_one = _new_dir(root) / "grillo"
    grillo, old = root / "grillo", root / "grillo.vecchia"
    if not ready_flag.exists() or not grillo.is_dir():  # without grillo\\ nothing is touched: the old one is the only copy
        return None
    info = _read(ready_flag, {})
    if not new_one.is_dir() or not info.get("versione"):
        ready_flag.unlink(missing_ok=True)
        return None
    trial = _cart(root) / "in_prova.json"
    try:
        _write(trial, {"versione": info["versione"], "avvii": 0})  # before the swap: the safety net is already in place
        shutil.rmtree(old, ignore_errors=True)
        _rename(grillo, old)
        try:
            _rename(new_one, grillo)
        except OSError:  # did not go in: the old one goes straight back to its place
            _rename(old, grillo)
            raise
    except OSError as e:
        log.exception("Update not applied")
        trial.unlink(missing_ok=True)
        raise ErroreAggiornamento(_("I could not apply the update: a Grillo folder was locked. I will try again at the next start.")) from e
    try:
        _write(_cart(root) / "stato.json", {**_read(_cart(root) / "stato.json", {}), "ultima": info["versione"]})
        ready_flag.unlink(missing_ok=True)
        shutil.rmtree(_new_dir(root), ignore_errors=True)
    except OSError:
        log.exception("Update applied, but the state file cannot be written")
    return info["versione"]


def _rename_anyway(root: Path, since: Path, a: Path) -> None:
    """_rename(), and again after making room: on a Mac's full disk (APFS) a rename fails too."""
    try:
        _rename(since, a)
    except PermissionError:
        raise  # a file in use: already tried more than once
    except OSError as e:
        log.warning("A Grillo folder cannot be renamed (%s): making room", e.strerror)
        _make_room(root)
        _rename(since, a)


def _swap_with_old(root: Path) -> None:
    grillo, old, faulty = root / "grillo", root / "grillo.vecchia", root / "grillo.guasta"
    shutil.rmtree(faulty, ignore_errors=True)
    if grillo.exists():
        _rename_anyway(root, grillo, faulty)
    try:
        _rename_anyway(root, old, grillo)
    except OSError:  # better the version that does not work well than no Grillo at all
        if faulty.exists():
            _rename(faulty, grillo)
        raise
    shutil.rmtree(faulty, ignore_errors=True)


def all_avvio(root: Path) -> str | None:
    """To be called at every start, before anything else. The text to say to the user, or None."""
    grillo, old = root / "grillo", root / "grillo.vecchia"
    if not grillo.exists() and old.is_dir():  # the application was interrupted between the two renames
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
        try:
            _write_anyway(root, trial, info)
        except OSError:
            # Not counted: a full disk alone is no reason to undo an update that may be good, but it is not kept quiet.
            log.exception("The starts of the new version cannot be counted")
            return _("I cannot write on the disk, maybe it is full: if the update does not work, I may not go back to the "
                     "previous version by myself. Free some space and restart Grillo.")
        return None
    try:
        return _go_back(root, info.get("versione", ""), bool(info.get("richiesto")))
    except OSError:
        log.exception("The previous version cannot be put back")
        return _("I could not go back to the previous version. If the disk is full, free some space and restart Grillo.")


def _go_back(root: Path, version: str, requested: bool = False) -> str:
    _swap_with_old(root)
    if version:
        try:
            _discard(root, version)
        except OSError:  # the previous version is back all the same, and it must be said
            log.exception("The version that did not work cannot be marked as discarded")
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)
    return _("I put the previous version back.") if requested else _("The update did not start: I put the previous version back.")


def mark_succeeded(root: Path) -> None:
    """The new version ran fine: from here on it does not go back by itself."""
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)


def on_trial(root: Path) -> bool:
    return bool(_read(_cart(root) / "in_prova.json", None)) and (root / "grillo.vecchia").is_dir()


def mark_failed(root: Path) -> bool:
    """The new version does not work (said by whoever sees it run): at the next start, which avvio.py does
    with Grillo stopped, the old one comes back. False if nothing was on trial."""
    trial = _cart(root) / "in_prova.json"
    info = _read(trial, None)
    if not info or not (root / "grillo.vecchia").is_dir():
        return False
    # In the short form, more starts than START_TRIES of any version: all_avvio goes back for that too.
    _write_anyway(root, trial, {**info, "fallita": True}, short={**info, "avvii": 9})
    return True


def marked_failed(root: Path) -> bool:
    """The version on trial is marked as not working, or the user asked for the previous one: the next start goes back."""
    info = _read(_cart(root) / "in_prova.json", None)
    return isinstance(info, dict) and (bool(info.get("fallita")) or info.get("avvii") == 9)


def fallita(root: Path) -> str | None:
    """Like mark_failed, but at once (only with Grillo stopped: avvio.py calls it when the new
    version does not load). The text to say, or None if nothing was on trial."""
    info = _read(_cart(root) / "in_prova.json", None)
    if not info or not (root / "grillo.vecchia").is_dir():
        return None
    return _go_back(root, info.get("versione", ""))


def ask_rollback(root: Path) -> bool:
    """The user wants the previous version: done at the next start, with Grillo stopped. False if there is none."""
    if not (root / "grillo.vecchia").is_dir():
        return False
    version = _read(_cart(root) / "stato.json", {}).get("ultima", "")
    _write_anyway(root, _cart(root) / "in_prova.json",
                  {"versione": version, "avvii": 0, "fallita": True, "richiesto": True})
    return True


def go_back(root: Path) -> bool:
    """At the user's request: puts the previous version back, if there is one. Valid from the next start."""
    if not (root / "grillo.vecchia").is_dir():
        return False
    version = _read(_cart(root) / "stato.json", {}).get("ultima", "")
    _swap_with_old(root)
    if version:
        _discard(root, version)
    (_cart(root) / "in_prova.json").unlink(missing_ok=True)
    return True
