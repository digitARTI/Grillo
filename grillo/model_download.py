# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The assistant's models (model_files.GROUPS) downloaded into a modelli folder, one group at a time.

Every file comes from its pinned revision and takes its place (os.replace) only once its size and SHA-256 match the
catalog; until then it is a .parte next to it. An interrupted download goes on from where it stopped (Range), also at
the next start; a server that does not honour Range starts the file again. The room on the disk is checked before
downloading. Only the allowed hosts, over https, at every redirect too: Hugging Face, and for Kokoro the GitHub
releases. Whisper's refsmain, which tells faster-whisper which snapshot to use, is written last.

Never on its own: the caller downloads only what the user asked for. Standard library only (the supervisor calls it
from a thread). The exception texts are already fit to be said to the user.
"""

import errno
import hashlib
import logging
import os
import re
import shutil
from http.client import HTTPException
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import certificates, model_files
from .download_voices import ALLOWED as HUGGING_FACE
from .i18n import _
from .model_files import ModelFile

log = logging.getLogger("grillo.model_download")

GITHUB = ("github.com", ".githubusercontent.com")  # the Kokoro files are assets of a GitHub release
SPARE = 200 << 20  # room left on the disk after the download
BLOCK = 1 << 16
WHISPER_REF = f"{model_files.WHISPER_DIR}/refs/main"  # its content: the revision, without a newline


class DownloadError(Exception):
    """The text is already fit to be said to the user."""


class NoRoom(DownloadError):
    pass


class _Network(Exception):
    """The network failed (the cause says how): what is in the .parte stays."""


def _network(call, *args):
    """call(*args), with its network errors as _Network; the local disk's errors are not wrapped."""
    try:
        return call(*args)
    except (OSError, HTTPException) as e:
        raise _Network() from e


def _allowed(url: str, group: str) -> bool:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    hosts = HUGGING_FACE + (GITHUB if group == "kokoro" else ())
    return u.scheme == "https" and any(host == a or (a.startswith(".") and host.endswith(a)) for a in hosts)


def _not_allowed() -> DownloadError:
    return DownloadError(_("The address of a model is not one of the allowed ones."))


class _AllowedOnly(HTTPRedirectHandler):
    """The redirects too must stay among the hosts allowed for the group, at every step."""

    def __init__(self, group: str):
        self.group = group

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(urljoin(req.full_url, newurl), self.group):
            raise _not_allowed()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, group: str, start: int):
    """The answer for url, from byte start on (Range) if start is not 0."""
    from .version import VERSION

    headers = {"User-Agent": f"Grillo/{VERSION}", **({"Range": f"bytes={start}-"} if start else {})}
    r = build_opener(_AllowedOnly(group), certificates.handler()).open(Request(url, headers=headers), timeout=30)
    if not _allowed(r.geturl(), group):  # also after the redirects
        r.close()
        raise _not_allowed()
    return r


def _offset(r) -> int | None:
    """Where in the file the body of the answer starts: 0 for a whole file, None if it cannot be told."""
    if r.status == 200:
        return 0
    m = re.match(r"bytes (\d+)-", r.headers.get("Content-Range") or "") if r.status == 206 else None
    return int(m.group(1)) if m else None


def _end(r, offset: int) -> int | None:
    """Where in the file the answer says its body ends (Content-Range, else Content-Length); None if it does not say."""
    m = re.match(r"bytes \d+-(\d+)/", r.headers.get("Content-Range") or "") if r.status == 206 else None
    if m:
        return int(m.group(1)) + 1
    length = r.headers.get("Content-Length")
    return offset + int(length) if length and length.isdigit() else None


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def _part(path: Path) -> Path:
    return path.with_name(path.name + ".parte")


def _piece(final: Path, f: ModelFile) -> int:
    """The bytes of f already in its .parte. One as long as the file or longer is thrown away: it is wrong (a right one
    would have taken its place)."""
    done = _size(_part(final)) or 0
    if done >= f.size:
        _part(final).unlink()
        return 0
    return done


def _sha256(path: Path) -> "hashlib._Hash":
    h = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(1 << 20):
            h.update(block)
    return h


def download_group(group: str, folder: Path, stopped: Callable[[], bool],
                   progress: Callable[[int], None] | None = None, open_=_open) -> bool:
    """Every file of the group in folder (a modelli folder), checked. False if stopped() said to stop: the .parte stays
    for the next time. A file already there with the right size is trusted (it was checked when it was put there).
    progress: the bytes of the group present so far, never going back, up to model_files.size(group).
    DownloadError (NoRoom if the disk is full) if it cannot: what was downloaded and right stays."""
    try:
        return _download_group(group, folder, stopped, progress, open_)
    except _Network as e:
        cause = e.__cause__
        log.info("Download of %s stopped: %r", group, cause)
        if isinstance(cause, HTTPError):  # the server answered, with an error
            raise DownloadError(_("The server of the models answered with error {code}: try again later.")
                                .format(code=cause.code)) from cause
        raise DownloadError(certificates.refusal(cause)
                            or _("Cannot download the models: check the connection and try again.")) from cause
    except OSError as e:  # the disk, not the network
        log.warning("Download of %s: the disk: %r", group, e)
        if e.errno == errno.ENOSPC:
            raise NoRoom(_("There is not enough room on the disk to download the models.")) from e
        raise DownloadError(_("I cannot write the models on the disk.")) from e


def _download_group(group: str, folder: Path, stopped: Callable[[], bool], progress: Callable[[int], None] | None,
                    open_) -> bool:
    files = model_files.GROUPS[group]
    missing = [f for f in files if _size(folder / f.path) != f.size]
    for f in files:
        if f not in missing:
            _part(folder / f.path).unlink(missing_ok=True)
    if any(not _allowed(f.url, group) for f in missing):
        raise _not_allowed()
    pieces = {f.path: _piece(folder / f.path, f) for f in missing}
    present = model_files.size(group) - sum(f.size - pieces[f.path] for f in missing)
    shown = -1

    def report(n: int) -> None:
        nonlocal shown
        if progress and n > shown:
            shown = n
            progress(n)

    report(present)
    if missing:
        folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(folder).free < model_files.size(group) - present + SPARE:
            raise NoRoom(_("There is not enough room on the disk to download the models."))
    for f in missing:
        if stopped():
            return False
        before = present - pieces[f.path]  # the bytes of the group outside this file
        if not _download(f, folder / f.path, group, pieces[f.path], stopped, lambda n: report(before + n), open_):
            return False
        present = before + f.size
    if group == "whisper":
        ref, revision = folder / WHISPER_REF, model_files.WHISPER_REVISION.encode("ascii")
        if _size(ref) != len(revision) or ref.read_bytes() != revision:
            ref.parent.mkdir(parents=True, exist_ok=True)
            ref.write_bytes(revision)
    log.info("Models %s ready in %s", group, folder)
    return True


def _download(f: ModelFile, final: Path, group: str, done: int, stopped: Callable[[], bool],
              report: Callable[[int], None], open_) -> bool:
    """f into final, from byte done of its .parte on. False if stopped."""
    part = _part(final)
    final.parent.mkdir(parents=True, exist_ok=True)
    h = _sha256(part) if done else hashlib.sha256()
    while True:
        with _network(open_, f.url, group, done) as r:
            offset = _offset(r)
            if offset != done:
                if offset != 0 and done:  # not where it was asked: once more, from the beginning
                    log.info("%s: asked from byte %d, the answer starts at %s", f.path, done, offset)
                    part.unlink()
                    done, h = 0, hashlib.sha256()
                    continue
                if offset != 0:
                    break  # an answer that is not the file: the check below says so
                if _end(r, 0) != f.size:  # a whole answer that is not the file (a web page): the piece stays
                    raise _Network() from ConnectionError(f"{f.path}: asked from byte {done}, a whole answer of "
                                                          f"{_end(r, 0)} bytes instead of {f.size}")
                done, h = 0, hashlib.sha256()  # the server sends the whole file
            end = _end(r, offset)
            with open(part, "ab" if done else "wb") as out:
                while block := _network(r.read, BLOCK):
                    if done + len(block) > f.size:
                        done = f.size + 1
                        break
                    out.write(block)
                    h.update(block)
                    done += len(block)
                    report(done)
                    if done < f.size and stopped():  # a whole file takes its place: a whole .parte would be thrown away
                        return False
            if end is not None and done < min(end, f.size):  # it promised more: the connection closed midway
                raise _Network() from ConnectionError(f"{f.path}: the answer ended at byte {done} of {end}")
        break
    if done != f.size or h.hexdigest() != f.sha256:
        log.warning("%s: %d bytes of %d, SHA-256 %s", f.path, done, f.size, h.hexdigest())
        part.unlink(missing_ok=True)
        raise DownloadError(_("A downloaded model fails the check: I am discarding it."))
    os.replace(part, final)
    return True
