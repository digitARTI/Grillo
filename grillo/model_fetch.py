# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The assistant's models and the Piper voices the user asked for, downloaded in the background.

The items: "whisper", "decisore", "classificatore", "kokoro" (model_files.GROUPS) and "piper:<voice>" (a voice of the
catalog). wanted() says which ones the settings use, missing() which of them are not on the disk.

Nothing is downloaded unless asked: by the installer (first_run.prepare), by the first-run guide on the Mac, by the
menu item, or by a change of the settings, which the window confirms with the megabytes before writing it. The request is remembered in <data>\modelli\richiesta.json
(install_mode.data_dir(): each account has its own) until every item is there, so it goes on at the next start.
The groups go into <data>\modelli, never into the install folder; a Piper voice goes where the reader loads it
(download_voices.download, through the system task in an all-users install).

What is said: at the start the megabytes, at the end that it is ready, one error per session; never percentages.
Without network it tries again after RETRIES; with no room on the disk (also for a Piper voice) at the next start. A
Piper voice the system task of an all-users install does not put in place is not downloaded again in this session
(Refused): its reason is said once; the menu item asks for it again. Whisper first: once it is
there the assistant can start (on_ready), the rest follows.

Standard library only (the supervisor runs it in a thread): no models are loaded here. The assistant reads the
request too (requested()), as data: a broken or foreign file is an empty request.
"""

import json
import logging
import os
import sys
import threading
from typing import Any, Callable

from . import download_voices, install_mode, model_files
from .i18n import _, current_language
from .model_download import DownloadError, NoRoom, download_group
from .model_urls import PIPER_CATALOG

log = logging.getLogger("grillo.model_fetch")

PIPER = "piper:"
ORDER = ("whisper", "decisore", "classificatore", "kokoro")   # then the Piper voices
REQUEST = "richiesta.json"
TOLD = "mancanti-detti.json"   # the Mac: what was already said to be missing, written as the request
VERSION = 1
MAX_FILE = 4096
RETRIES = (60.0, 300.0, 900.0, 3600.0)   # seconds between the tries without network; then the last one again
# The settings that change which items are needed (wanted): a change of one made by the person brings a download.
KEYS = frozenset({"general.start_assistant", "assistant.voice_engine", "assistant.voice_piper", "reader.engine",
                  "reader.voice_piper", "reader.voice_by_language",
                  "reader.voice_by_language_download"})


def _voice(item: str) -> dict | None:
    return download_voices.from_catalog(item[len(PIPER):]) if item.startswith(PIPER) else None


def _known(item: Any) -> bool:
    return type(item) is str and (item in ORDER or _voice(item) is not None)


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _piper(name: str) -> list[str]:
    """The item of a Piper voice, if the catalog has it: one of the user's own cannot be downloaded."""
    return [PIPER + name] if download_voices.from_catalog(name) is not None else []


def for_assistant(read: Callable[[str], Any], default_voice: str) -> list[str]:
    """What the assistant uses, if it is on."""
    if not read("general.start_assistant"):
        return []
    items = []
    if read("listening.whisper") == "small":   # the other sizes are downloaded by faster-whisper, as before
        items.append("whisper")
    if read("decider.engine") == "local":
        items.append("decisore")
    if read("smart.classifier"):
        items.append("classificatore")
    engine, voice = read("assistant.voice_engine"), read("assistant.voice_piper")
    if engine == "kokoro":
        items.append("kokoro")
        if voice:   # in reserve, when Kokoro does not start
            items += _piper(voice)
    elif engine == "piper":
        items += _piper(voice or default_voice)
    return items


def reader_voice(read: Callable[[str], Any], default_voice: str) -> list[str]:
    """The reader's own Piper voice, if it reads with Piper: as speech.py chooses it. Nothing for one of the user's
    own, which the catalog does not have."""
    if read("reader.engine") != "piper":
        return []
    return _piper(read("reader.voice_piper") or read("assistant.voice_piper") or default_voice)


def other_voices(read: Callable[[str], Any], default_voice: str) -> list[str]:
    """The catalog's voice of the other language, for the pages in it, unless it is the reader's own."""
    if read("reader.engine") != "piper" or not read("reader.voice_by_language") \
            or not read("reader.voice_by_language_download"):
        return []
    items = [PIPER + voices[0]["nome"] for language, voices in PIPER_CATALOG.items() if language != current_language()]
    return [i for i in items if i not in reader_voice(read, default_voice)]


def for_reader(read: Callable[[str], Any], default_voice: str) -> list[str]:
    """The Piper voices the reader uses: its own and the one of the other language."""
    return reader_voice(read, default_voice) + other_voices(read, default_voice)


def wanted(read: Callable[[str], Any], default_voice: str) -> list[str]:
    """Every item the settings use, in the order of the download, once each."""
    return _unique(for_assistant(read, default_voice) + for_reader(read, default_voice))


def brought(keys: set[str], read: Callable[[str], Any], default_voice: str) -> list[str]:
    """What a change of these KEYS brings, with the values of read: turning the assistant on, everything the settings
    use; its voice, its voice items; the reader's, the reader's Piper voice. The supervisor asks for it (also what is
    on the disk: missing() says what is not), the settings window confirms its megabytes first."""
    items = []
    if "general.start_assistant" in keys and read("general.start_assistant"):
        items += wanted(read, default_voice)
    if keys & {"assistant.voice_engine", "assistant.voice_piper"}:
        items += [i for i in for_assistant(read, default_voice) if i == "kokoro" or i.startswith(PIPER)]
    if keys & {"reader.engine", "reader.voice_piper", "reader.voice_by_language",
               "reader.voice_by_language_download"}:
        items += for_reader(read, default_voice)
    return _unique(items)


def _present(item: str) -> bool:
    voice = _voice(item)
    if voice is not None:
        return download_voices.present(voice, download_voices.folder())
    return item not in ORDER or model_files.find(item) is not None


def missing(items: list[str]) -> list[str]:
    return [i for i in items if not _present(i)]


def megabytes(items: list[str]) -> int:
    total = 0
    for item in items:
        voice = _voice(item)
        total += sum(voice["dimensione"].values()) if voice is not None else model_files.size(item)
    return round(total / 1e6)


def _sorted(items: list[str]) -> list[str]:
    return sorted(items, key=lambda i: ORDER.index(i) if i in ORDER else len(ORDER))


def _file(name: str = REQUEST):
    return install_mode.data_dir() / "modelli" / name


def requested(name: str = REQUEST) -> list[str]:
    """The items asked for and not yet downloaded; [] if there is no request, or the file is not one of ours."""
    try:
        with open(_file(name), "rb") as f:
            raw = f.read(MAX_FILE + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_FILE else None
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(data, dict) or type(data.get("versione")) is not int or data["versione"] != VERSION:
        return []
    items = data.get("elementi")
    return _unique([i for i in items if _known(i)]) if isinstance(items, list) else []


def _save(items: list[str], name: str = REQUEST) -> None:
    """The request on the disk, for the next start; none, when it is complete. An error only goes in the log: the
    request in memory goes on."""
    f = _file(name)
    try:
        if not items:
            f.unlink(missing_ok=True)
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        part = f.with_name(f.name + ".parte")
        part.write_text(json.dumps({"versione": VERSION, "elementi": items}), encoding="utf-8")
        os.replace(part, f)
    except OSError as e:
        log.warning("Models: %s not saved: %s", f, e)


class Refused(DownloadError):
    """The system task did not put a Piper voice in place: final for the session (each try would download it again)."""


def ask_at_start(items: list[str]) -> None:
    """The settings window without Grillo running (--settings): what was confirmed there joins the request, written as
    the Fetcher writes it; the download starts with Grillo."""
    _save(_sorted(_unique(requested() + [i for i in items if _known(i)])))


def fetch(item: str, stopped: Callable[[], bool]) -> bool:
    """Downloads one item, checked. False if stopped; DownloadError (NoRoom, Refused) if it cannot."""
    voice = _voice(item)
    if voice is None:
        return download_group(item, install_mode.data_dir() / "modelli", stopped)
    try:
        download_voices.download(voice, stopped=stopped)
    except download_voices.NoRoomForVoice as e:
        raise NoRoom(str(e)) from e
    except download_voices.TaskRefused as e:
        raise Refused(str(e)) from e
    except download_voices.VoiceError as e:
        if stopped():
            return False
        # The sentence is for the person; the log keeps what really happened (a refused connection, a full disk...).
        log.warning("Download of %s stopped: %r", item, e.__cause__ if e.__cause__ is not None else e)
        raise DownloadError(str(e)) from e
    return True


class Fetcher:
    """The download thread of the supervisor (loop), and the requests that reach it from the other threads."""

    def __init__(self, say: Callable[[str], None], stopped: threading.Event, read: Callable[[str], Any],
                 on_ready: Callable[[str], None], download: Callable[[str, Callable[[], bool]], bool] = fetch):
        self.say, self.stopped, self.read, self.on_ready, self.download = say, stopped, read, on_ready, download
        self._lock = threading.Lock()
        self._wake = threading.Event()   # a new request, or Grillo closing: a wait ends at once
        self._items: list[str] | None = None   # the request; read from the disk when first needed
        self._current: str | None = None
        self._withdrawn = False          # the item being downloaded is no longer asked for
        self._started = False            # the start was said, the end is still to say
        self._error_said = False
        self._no_room = False            # until a new request, or the next start
        self._failed: set[str] = set()   # failed in this round: the others go first, then the wait
        self._refused: set[str] = set()  # Refused: not tried again in this session, unless asked again
        self._refusal_said = False
        self._failures = 0               # rounds in a row in which everything failed (RETRIES)
        self._requests = 0               # requests so far: one arriving during a download counts after it
        self._seen = 0                   # ...the value when the item being downloaded was chosen

    def wanted(self) -> list[str]:
        from .languages import profile

        return wanted(self.read, profile().piper_voice)

    def _load(self) -> list[str]:
        if self._items is None:
            self._items = requested()
        return self._items

    def pending(self) -> list[str]:
        with self._lock:
            return list(self._load())

    def request(self, items: list[str]) -> None:
        """Adds to the request what of items is missing; nothing, if everything is there. Asking again for what is
        already asked for (the menu item) tries it now, and the waits start again from the shortest."""
        with self._lock:
            current = self._load()
            asked = [i for i in _unique(items) if _known(i)]
            new = missing([i for i in asked if i not in current])
            again = [i for i in asked if i in current]
            if not new and not again:
                return
            if new:
                self._items = _sorted(current + new)
                _save(self._items)
            self._no_room, self._failures = False, 0
            self._refused -= set(asked)
            self._requests += 1
        log.info("Models asked for: %s", ", ".join(new + again))
        self._wake.set()

    def limit(self, items: list[str]) -> None:
        """Only what is in items stays asked for (the assistant was turned off): the one being downloaded, if it is
        not among them, stops."""
        with self._lock:
            current = self._load()
            kept = [i for i in current if i in items]
            if kept == current:
                return
            self._items = kept
            _save(kept)
            if self._current is not None and self._current not in kept:
                self._withdrawn = True
        log.info("Models no longer asked for: %s", ", ".join(i for i in current if i not in kept))
        self._wake.set()

    def _pause(self, seconds: float) -> None:
        self._wake.wait(seconds)

    def _when_closing(self) -> None:
        self.stopped.wait()
        self._wake.set()

    def loop(self) -> None:
        threading.Thread(target=self._when_closing, name="modelli-chiusura", daemon=True).start()
        # On the Mac the first-run guide asks for the models of the assistant: before it is done the sentence would only
        # talk over it.
        if sys.platform == "win32" or self.read("general.first_start_done"):
            self.tell_what_is_missing()
        while not self.stopped.is_set():
            self._wake.clear()
            pause, item, announce = self._next()
            if pause is not None:
                self._pause(pause)
                continue
            if item is None:
                self._wake.wait()
                continue
            if announce:
                self.say(announce)
            try:
                done = self.download(item, lambda: self.stopped.is_set() or self._withdrawn)
            except Refused as e:   # downloading it again would not help: its reason, said once
                with self._lock:
                    self._refused.add(item)
                log.warning("Models: %s", e)
                if not self._refusal_said:
                    self._refusal_said = True
                    self.say(str(e))
                continue
            except NoRoom as e:
                with self._lock:
                    self._failed.add(item)
                    self._no_room = self._requests == self._seen   # a request that came meanwhile goes on
                self._error(str(e), _("I will try again when Grillo starts again."))
                continue
            except Exception as e:   # the network, a file that fails the check, or anything else: the others go on
                if not isinstance(e, DownloadError):
                    log.exception("Download of %s", item)
                    e = DownloadError(_("Something went wrong while downloading the models."))
                with self._lock:
                    self._failed.add(item)
                self._error(str(e), _("I will keep trying by myself."))
                continue
            finally:
                with self._lock:
                    self._current = None
            if not done or self._withdrawn:
                continue
            with self._lock:
                self._items = [i for i in self._load() if i != item]
                _save(self._items)
                last = not self._items
                if last:
                    self._started = False
            log.info("Model %s ready", item)
            try:
                self.on_ready(item)
            except Exception:
                log.exception("After %s was downloaded", item)
            if last:
                self.say(_("The download is finished: everything is ready."))

    def _next(self) -> tuple[float | None, str | None, str]:
        """What the loop does now: (seconds to wait, None, "") when every item asked for has failed in this round;
        else (None, the item to download or None, the sentence of the start if it is the first). The items keep their
        order; one that failed waits for the next round, after the others."""
        with self._lock:
            items = list(self._load())
            if not items:
                self._started, self._failures = False, 0
                self._failed.clear()
            active = [i for i in items if i not in self._refused]
            todo = [i for i in active if i not in self._failed]
            if active and not todo and not self._no_room:
                self._failed.clear()
                pause = RETRIES[min(self._failures, len(RETRIES) - 1)]
                self._failures += 1
                return pause, None, ""
            item = todo[0] if todo and not self._no_room else None
            self._current, self._withdrawn, self._seen = item, False, self._requests
            announce = item is not None and not self._started
            if announce:
                self._started = True
        if not announce:
            return None, item, ""
        try:
            mb = megabytes(items)
        except Exception:
            log.exception("Size of %s", items)
            mb = 0
        return None, item, _("I am downloading what your settings need, about {mb} megabytes. You can keep working: "
                             "I will tell you when it is ready.").format(mb=mb)

    def _error(self, text: str, then: str) -> None:
        log.warning("Models: %s", text)
        if not self._error_said:
            self._error_said = True
            self.say(f"{text} {then}")

    def tell_what_is_missing(self) -> None:
        """Something the settings use is missing and nobody asked for it: said at the start, and when a policy changes
        what the settings use (a policy is not the person's request). On the Mac once for each set of missing things:
        there the defaults want voices and models that whoever already has Grillo may never have had, nor want."""
        try:
            asked = self.pending()
            lacking = [i for i in missing(self.wanted()) if i not in asked]
        except Exception:
            log.exception("What the settings need")
            return
        if sys.platform == "darwin":
            told = requested(TOLD)
            if set(lacking) != set(told):   # also when something came: if it goes missing again, it is said again
                _save(lacking, TOLD)
            if set(lacking) <= set(told):
                return
        if lacking:
            log.info("Missing and not asked for: %s", ", ".join(lacking))
            self.say(_("Something your settings need is missing. To download it, choose {item} in the Grillo menu.")
                     .format(item=_("Download the missing models")))
