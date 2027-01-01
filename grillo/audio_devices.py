# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Microphones and audio outputs: which ones to show in the settings and which one to open.

Windows shows each device once per audio API (MME, DirectSound, WASAPI, WDM-KS), with slightly
different names: MME cuts them at 31 characters, WDM-KS has its own. Listing them all gave people
with many devices very long lists, with the same microphone three or four times; and the name of a
microphone present in more than one API did not open ("Multiple input devices found", tried on
Reborn on 6/12/2026).

Basic version (API "auto"): a single API, WASAPI (full names, one row per real device), or MME if
WASAPI is missing; without the system aliases ("Microsoft Sound Mapper", "Primary Sound Driver"...)
and, for microphones, without the inputs that record the speakers ("Stereo Mix").
Advanced version: the user chooses the API, and everything that API has is shown.

The device name is saved (or a number, as before): resolve() looks for it first in the chosen API,
then in the others, so names saved by earlier versions still work.
"""

import logging
import re
from dataclasses import dataclass

log = logging.getLogger("grillo.audio")

INPUT, OUTPUT = "input", "output"

# The saved choice -> the API name in PortAudio. The order is the one in which a name is searched.
APIS = {"wasapi": "Windows WASAPI", "mme": "MME", "directsound": "Windows DirectSound", "wdmks": "Windows WDM-KS"}
API_CHOICES = ("auto", *APIS)
AUTO_ORDER = ("wasapi", "mme", "directsound")  # never WDM-KS alone: it opens only at the device's rate

# The system aliases: not a device but "the default one", which is already the first row.
_ALIAS = re.compile(r"^(microsoft sound mapper|driver primario|primary sound|primärer soundtreiber|"
                    r"pilote de capture audio principal|pilote audio principal|controlador primario)", re.I)
# The inputs that record what comes out of the speakers: they are not microphones.
_LOOPBACK = re.compile(r"stereo ?mix|missaggio stereo|mezcla estéreo|mixage stéréo|stereomix|what u hear|"
                       r"wave out mix|loopback", re.I)


@dataclass(frozen=True)
class Device:
    index: int     # the PortAudio number: valid only until the devices change
    name: str
    api: str       # the choice ("wasapi", "mme"...), "" for an API Grillo does not know
    channels: int  # in the requested direction (input or output)
    rate: int      # the device's rate


def _query():
    import sounddevice as sd

    return sd.query_devices(), sd.query_hostapis()


def _api_key(name: str) -> str:
    return next((k for k, v in APIS.items() if v == name), "")


def _all(kind: str, query=None) -> list[Device]:
    devices, apis = (query or _query)()
    field = "max_input_channels" if kind == INPUT else "max_output_channels"
    return [Device(i, d["name"], _api_key(apis[d["hostapi"]]["name"]), int(d[field]), int(d["default_samplerate"]))
            for i, d in enumerate(devices) if d[field] > 0]


def auto_api(kind: str, query=None) -> str:
    """The API of the basic version: the first in AUTO_ORDER with devices in that direction."""
    present = {d.api for d in _all(kind, query)}
    return next((a for a in AUTO_ORDER if a in present), "")


def listing(kind: str, api: str = "auto", query=None) -> list[Device]:
    """The devices to show, sorted by name. api "auto": the basic version, cleaned up;
    a chosen API: everything it has, aliases and speaker inputs included."""
    everything = _all(kind, query)
    basic = api not in APIS
    if basic:
        api = auto_api(kind, query)
    found = [d for d in everything if d.api == api]
    if basic:
        found = [d for d in found if not _ALIAS.match(d.name) and not (kind == INPUT and _LOOPBACK.search(d.name))]
    seen, unique = set(), []
    for d in sorted(found, key=lambda d: d.name.casefold()):
        if d.name not in seen:  # two rows with the same name in the same API: the second could not be chosen
            seen.add(d.name)
            unique.append(d)
    return unique


def resolve(kind: str, saved: str, api: str = "auto", query=None) -> int | None:
    """The PortAudio number of the saved device. None: the Windows default (also when the saved
    device is gone: better a microphone than none)."""
    saved = (saved or "").strip()
    chosen = api if api in APIS else ""
    if not saved:
        if chosen:  # the default, but of the chosen API
            try:
                __, apis = (query or _query)()
                info = next(a for a in apis if a["name"] == APIS[chosen])
                index = info["default_input_device" if kind == INPUT else "default_output_device"]
                return index if index >= 0 else None
            except Exception:
                return None
        return None
    if saved.isdigit():
        return int(saved)  # as before: the number typed by hand
    everything = _all(kind, query)
    first = chosen or auto_api(kind, query)
    folded = saved.casefold()

    def same(d: Device) -> bool:
        return d.name == saved

    def cut(d: Device) -> bool:  # MME cuts names at 31 characters: "Headset Microphone (2- High De..."
        n = d.name.casefold()
        return len(n) >= 8 and (folded.startswith(n) or n.startswith(folded))

    # First the chosen API (also with the cut name), then the others: so a name saved by an earlier
    # version opens in the API the list shows, and the list finds it selected.
    for group in ([d for d in everything if d.api == first], [d for d in everything if d.api != first]):
        for match in (same, cut):
            if found := next((d for d in group if match(d)), None):
                return found.index
    log.warning("The %s chosen in the settings was not found: using the Windows default", kind)
    return None


def is_wasapi(index: int | None, query=None) -> bool:
    if index is None:
        return False
    try:
        devices, apis = (query or _query)()
        return apis[devices[index]["hostapi"]]["name"] == APIS["wasapi"]
    except Exception:
        return False


def extra_settings(index: int | None):
    """Shared WASAPI opens only at the device's rate: with auto_convert Windows converts it
    (16 kHz for Whisper, 48 kHz for the voice). Tried on Reborn on 6/12/2026."""
    if not is_wasapi(index):
        return None
    import sounddevice as sd

    return sd.WasapiSettings(auto_convert=True)


def input_channels(index: int | None, query=None) -> int:
    """1, except with WDM-KS: a stereo microphone opened with one channel opens but sends nothing
    (tried on Reborn on 6/12/2026). There its own channels, up to 2; the recorder keeps the first."""
    try:
        devices, apis = (query or _query)()
        d = devices[index]
        if apis[d["hostapi"]]["name"] == APIS["wdmks"]:
            return max(1, min(2, int(d["max_input_channels"])))
    except Exception:
        pass
    return 1


def device_rate(index: int | None, query=None) -> int:
    try:
        devices, __ = (query or _query)()
        return int(devices[index]["default_samplerate"]) if index is not None else 0
    except Exception:
        return 0
